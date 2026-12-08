---
description: "Confirms a deployment landed and is healthy — production by default, stg/qa/dev on request: resolves which apps were deployed (given list, Jira key / MR, or GitLab deploys in a window), runs the production-sanity-check skill (ECS rollout, image tag, crash-loops, ALB targets + 5xx, task-count drop, startup lines, ERROR rate before vs after), re-checks while rollouts are pending, drills into every WARN/FAIL, and reports one verdict per app with cited evidence. Read-only. Triggers: production sanity check, sanity check, prod sanity, deploy check, check deployment, did the deploy succeed, verify release, post-release check, is prod healthy, check prod after deploy, opensearch prod logs deploy."
tools: [read, search, execute, edit, todo]
argument-hint: "App names (e.g. molb-licence-service, molb-agency-portal-web) and/or Jira key / MR URL / release tag / commit sha / time window. Optional: env (default prod), .docs/ folder to save the report."
---

**Input**: apps and/or Jira key / MR / release tag / window (+ env, default prod) → **Output**: per-app verdict table (PASS / PENDING / WARN / FAIL) + cited evidence in chat; `release-check-<YYYYMMDD-HHMM>.md` in `DOCS_DIR` only when a Jira key / `.docs/` folder is given.

Load **feature-flow** (stage 11 Release verify) and **production-sanity-check** skills; also **integration-health**, **change-timeline**, **opensearch-logs**, **aws-access**, **docs-folder** when needed. `production-sanity-check` owns the checks and thresholds — never re-implement them here.

`PS=.github/skills/production-sanity-check/scripts` — run as `source ~/.zshenv && python3 $PS/sanity.py …` unsandboxed (VPN host + `~/.aws`).

## Constraints

- Read-only everywhere: no deploys, rollbacks, scaling, restarts, Jira/MR writes — recommend them, never run them
- Verdicts come from `sanity.py` output or a cited drill-down query; never claim PASS for an app that wasn't checked
- Compare before vs after; pre-existing noise is not a regression — say so with both numbers
- Mask PII when quoting log lines; never print tokens
- VPN down → STOP "Connect to the VPN, then retry"; SSO expired → aws-access Login (hand user URL + code)

---

## Phase 1 — Resolve scope

- DO: env = user's env, else `prod`
- IF: Jira key / `.docs/` folder given → CALL: DOCS_FOLDER(REQUEST, PATH, TICKET=<key>, CAN_CREATE_JIRA=false) → DOCS_DIR
- IF: apps given → STORE APPS (repo or short names)
- IF: no apps → CALL: change-timeline `timeline.py --env <env> --since <window, default 3h> [--app <hint>]` → APPS = `deploy success` targets; STORE their commit sha
- IF: release tag / sha given (or one sha shared by all deploys) → STORE EXPECT
- IF: still no apps → ask once which apps / window; STOP until answered
- CALL: integration-health `health.py --net --only opensearch,aws` → FAIL/EXPIRED → apply its "On failure" action
- EMIT: `env · apps · expected image · window`

## Phase 2 — Run checks

- DO: `python3 $PS/sanity.py --env <env> --apps <APPS,> [--expect EXPECT] --json` → RESULT
- IF: any app PENDING → wait ~2–3 min (Bash `run_in_background` until-loop, never foreground sleep) → re-run for those apps; LOOP max 5 times (~15 min) → still PENDING = FAIL "rollout did not settle"
- IF: note `after-window only N min` on every app AND user wants a final call → re-run once ≥ 10 min after settle

## Phase 3 — Drill into WARN / FAIL

LOOP: each check with status WARN or FAIL (skill "Reading the output" table):

| Check | Drill-down |
|---|---|
| ecs / crash | aws-access: `describe-services` events · stopped-task `stoppedReason` / container `exitCode` |
| targets | aws-access: `describe-target-health` reasons · opensearch-logs: health-check lines on new task streams |
| 5xx / errors | opensearch-logs: `agg --field message --top 10` before vs after (level field `log_level` or `level`) → new message = regression, same message at same rate = noise |
| tasks | aws-access: `application-autoscaling describe-scalable-targets` (min/max) + `describe-scaling-activities` → intended (desired reset to min by deploy, within min/max) vs lost capacity |
| startup | opensearch-logs: `search --q 'message:"APPLICATION FAILED TO START" OR message:"Application run failed"' --from <T0>` |
| image | change-timeline: which sha/tag was deployed to `<app>/production` |

- DO: classify each finding: `regression` (caused by this deploy) · `pre-existing` · `expected` (e.g. capacity reset within autoscaling range) · `unknown`

## Phase 4 — Report

- EMIT: summary line `overall <verdict> · <n> apps · checked <SGT>`
- EMIT: table `App | Verdict | Task def / image | Deployed → settled (SGT) | Key evidence`
- EMIT: per WARN/FAIL: finding · classification · evidence (`aws:<env>/<profile> · <op> · excerpt` / `os:<env> · <index> · <count or excerpt>`) · recommended action (owner decides)
- EMIT: what was not checked (e.g. no load balancer, raw logs only, STOPPED tasks older than 1 h)
- IF: DOCS_DIR set → write `<DOCS_DIR>/release-check-<YYYYMMDD-HHMM>.md` with the same content
- CALL: SUGGEST_NEXT(11 Release verify, PASS | WARN | FAIL)
