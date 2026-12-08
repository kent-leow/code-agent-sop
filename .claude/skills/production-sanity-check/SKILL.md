---
name: production-sanity-check
description: "Post-deploy sanity check for MOLB / GoBusiness ECS apps (prod default; stg/qa/dev too): per app one verdict PASS / PENDING / WARN / FAIL from ECS rollout + desired/running, image tag, crash-looping new tasks, ALB target health, ALB 5xx before vs after, task-count drop, Spring Boot startup lines and ERROR rate before vs after (OpenSearch). Read-only. Requires VPN + AWS SSO. Use when: sanity check, deploy check, did the deploy succeed, is prod healthy after release, post-release verification, check deployment, verify rollout."
argument-hint: "--apps molb-licence-service,molb-agency-portal-web [--env prod] [--expect <image tag/sha>]"
metadata:
  category: operations
  tier: standard
  status: active
  invocation: explicit
---

# Production Sanity Check

**Input**: env + app list (+ expected image tag) → **Output**: Markdown (or `--json`) verdict table per app with cited check details.

`S=.github/skills/production-sanity-check/scripts` — stdlib Python 3; calls **aws-access** `aws_ro.sh` and **opensearch-logs** `os_query.py` (read-only). `source ~/.zshenv` first; network + unsandboxed (VPN host + `~/.aws`). ~25 s for 4 apps.

## Command

```bash
python3 $S/sanity.py --env prod --apps molb-licence-service,molb-agency-portal-backend [--expect v2.1.68-120011-774523c2] [--deploy-at 2026-12-08T09:50:00Z] [--baseline 3h] [--json]
```

| Flag | Notes |
|---|---|
| `--env` | `prod` (default) · `stg` · `qa` · `dev` → cluster `<prefix>-ecs`, service + index `<prefix>-<app>` |
| `--apps` | repo or short names, comma-separated; `molb-` stripped; `agency-portal-backend/web` → `ap-backend/web`; unknown → error with closest services |
| `--expect` | substring every app's task-definition image must contain (release tag / commit sha); mismatch = FAIL |
| `--deploy-at` | override T0 (ISO UTC); default = PRIMARY ECS deployment `createdAt` |
| `--baseline` | window before T0 used for 5xx / ERROR baseline (default `3h`) |

## Checks (T0 = deploy start, T1 = rollout settled)

| Check | Source | FAIL | WARN | PENDING |
|---|---|---|---|---|
| ecs | `ecs describe-services` | rollout FAILED · running 0 | running < desired · failedTasks > 0 | rollout IN_PROGRESS · >1 deployment · pending > 0 |
| image | `ecs describe-task-definition` | `--expect` not in image | — | — |
| crash | `ecs list-tasks/describe-tasks` STOPPED | task started after T0 and stopped (crash-loop) | — | — |
| targets | `elbv2 describe-target-health` | 0 healthy | some unhealthy · healthy < desired | — |
| 5xx | CloudWatch `AWS/ApplicationELB` `HTTPCode_Target_5XX_Count` / `RequestCount` | — | after-rate > 2× before and > 1% | — |
| tasks | OpenSearch distinct `@log_stream` first seen before / after T0 | — | tasks before deploy > desired now (capacity dropped) | — |
| startup | OpenSearch `Started … in … seconds` since T0 | — | lines < running tasks | — |
| errors | OpenSearch `log_level`/`level` = ERROR per hour, baseline vs [T1, now] | — | after/h > 2× before/h and ≥ 5/h | — |

- Web (nginx) apps have no level field → startup/errors skipped; covered by targets + 5xx
- App verdict = worst check; overall = worst app
- Note `after-window only N min` → re-run ≥ 10 min after settle before calling PASS final

## Reading the output

| Verdict | Meaning → action |
|---|---|
| PASS | deployed and healthy — cite the table |
| PENDING | rollout still running → re-run in 2–3 min (max 15 min, then treat as FAIL) |
| WARN | running but a signal regressed → open the named check: ERROR/5xx up → **opensearch-logs** `agg --field message` before vs after; capacity drop → **aws-access** `application-autoscaling describe-scaling-activities` |
| FAIL | deploy broken → **aws-access** stopped-task reasons + **change-timeline** (what shipped) → **investigate** |

## Constraints

- Read-only: all AWS calls go through `aws_ro.sh` (read class); never redeploy, scale or roll back from this skill
- Compare before vs after — an absolute ERROR count is not a regression (pre-existing noise, e.g. OTel export failures)
- Logs may contain PII — the script prints counts only; mask when quoting messages
- ECS keeps STOPPED tasks ~1 h → run the crash check within an hour of the deploy
