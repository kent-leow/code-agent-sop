---
name: cft-admin-api
description: "Onboard an agency to CFT (Cloud File Transfer) from a FormSG onboarding export (CSV): check the form, plan the CFT Admin API calls with names from the CFT Guide for Devs, create applications and workflows one approved call at a time from inside our network, record IDs, keep one-time secrets encrypted, and write ready-to-paste job settings and a run report. Proof of concept on staging; production is refused until switched on. Use when: cft onboarding from form, cft admin api, create cft application, create cft workflow, cft csv, automate cft onboarding."
argument-hint: "form export CSV path + env (staging) [+ --team, --env-label, --gobiz-ssh-pub]"
metadata:
  category: operations
  tier: advanced
  status: poc
  invocation: explicit
---

# CFT Admin API

**Input**: FormSG export CSV (`Response ID` header row, one response) + env → **Output**: run folder with `request.json`, `run-plan.json` / `run-plan.md`, `ids.json`, `calls.jsonl`, `secrets.enc.json`, `job-config/`, `run-report.md`.

Driven by the `cft-auto-onboarding` command.

Naming and settings follow the Confluence "CFT: Guide for Devs" (page `283475666`). The **cft-agency-onboarding** skill reads the live guide; when the guide and this skill disagree, the live guide wins and this skill is updated.

| Constant | Value |
|---|---|
| API | `https://admin-api.cft.stack.gov.sg` — private only (PrivateLink); a laptop, even on VPN, cannot reach it |
| Operations | `GET /admin/health`, `POST /admin/applications`, `GET /admin/applications/{id}`, `POST /admin/workflows`, `GET /admin/workflows/{id}` — no list, change or delete; no keys or webhooks |
| Token | Entra ID client credentials, scope `api://1d52a527-ce0f-4fc2-9bbe-b6647009a67a/.default` (staging), about 10 minutes, minted per call |
| Limits | 50 applications / 25 workflows per project (`429 QUOTA_EXCEEDED`), 100 calls per 10 minutes (`429 RATE_LIMITED`), names unique (`409 CONFLICT`), workflow name = vanity ID 8–24 characters |
| Staging project | `01HKNY9FQR83XA52QTV0ZTKT3E` |
| Call runner (POC) | ECS Exec into `staging-ecs` / `staging-castle-mock` (container `staging-castle-mock`), AWS profile `staging` |

## Settings

`setup_env.sh` group "CFT Admin API (staging)". `<ENV>` = `STG` or `PROD`.

| Variable | Needed | Default |
|---|---|---|
| `CFT_<ENV>_TENANT_ID`, `CFT_<ENV>_CLIENT_ID`, `CFT_<ENV>_CLIENT_SECRET` | yes | — |
| `CFT_<ENV>_SCOPE` | no (staging) | staging scope above |
| `CFT_<ENV>_PROJECT_ID` | no (staging) | staging project above |
| `CFT_<ENV>_RUNNER_CLUSTER` / `_SERVICE` / `_CONTAINER` | no (staging) | POC runner above |
| `CFT_ONBOARDING_KEY_DIR` | no | `~/.cft-onboarding` |

## Safety

| Class | Operations | Staging | Production |
|---|---|---|---|
| offline | `check`, `plan`, `record`, `config`, `report` | run | run |
| read | `selftest`, `health`, `read-app`, `read-workflow` | run | refused in POC |
| write | `create <step>` | show the step, get the developer's yes, then `--write`; one create per yes | refused in POC; after the switch: `--write --confirm-prod "create <step>"` only after the user confirms twice |

- Every guard runs before any network call: no `--write`, blocked step, missing IDs, a name already recorded (including `unknown` and `exists_in_cft`), production off → refused with the reason, exit 1.
- CFT creates cannot be undone by the API and use quota. Never retry a create on your own; an `unknown` outcome is checked in the portal first.
- Stop on the first error and report what was created so far (`ids.json`).
- Secrets: the client secret goes only in the token request body from this machine. One-time secrets in create responses (`clientSecret`, `sftpClientPassword`) are encrypted inside the runner (RSA-OAEP, this run's key under `~/.cft-onboarding/<run>/key.pem`, 0600) and saved to `secrets.enc.json`. Never print, paste or commit plain secrets. The form's webhook password is never read into any output; the person creating the webhook types it into the portal.
- **POC runner limit**: the short-lived CFT token is part of the ECS Exec command, so CloudTrail records it (valid about 10 minutes). Accepted for staging only. Production needs a proper runner (its own role, no token in the audit log) before `CFT_PROD_RUNNER_READY=1`.
- The form export holds personal data (email) and the webhook password: keep it in the ticket folder only and delete it after the run.

## Scripts

`S=.github/skills/cft-admin-api/scripts` — Python 3.9+ stdlib; `openssl` on this machine and in the runner; AWS CLI v2 + Session Manager plugin for calls.

| Command | Does | Network |
|---|---|---|
| `python3 $S/cft_onboard.py check <csv> --env staging --out <run> [--response-id ID] [--team T] [--env-label L] [--gobiz-ssh-pub FILE] [--allow-test]` | Checks the form (agency, environment, protocol, zone, directions, SSH and PGP keys, webhook, IP list, name lengths); lists every problem at once; writes `request.json` (no secrets) | none |
| `python3 $S/cft_onboard.py plan <run>/request.json --out <run>` | Exact CFT calls (GoBiz app, agency app, workflows) with guide names and bodies, plus the steps for a person → `run-plan.json`, `run-plan.md` | none |
| `python3 $S/cft_call.py --env staging --run <run> selftest` | Runner reachable; in-runner encryption round trip | ECS Exec |
| `python3 $S/cft_call.py --env staging --run <run> health \| read-app ID \| read-workflow ID` | One read through the runner; prints status and non-secret fields | ECS Exec + token |
| `python3 $S/cft_call.py --env staging --run <run> --write create "<step name>"` | One create; records the result in `ids.json`, `calls.jsonl`, `secrets.enc.json` | ECS Exec + token |
| `python3 $S/cft_onboard.py record <run> --name NAME --id ID [--kind app\|workflow\|key\|webhook]` | Records an ID made by a person in the portal (keys, webhooks, an existing GoBiz app); refuses a bad ID or a different ID for a recorded name | none |
| `python3 $S/cft_onboard.py config <run> --out <run>/job-config` | Ready-to-paste `application-<env>.yml` blocks for `molb-sftp-send-to-agency-job` / `molb-sftp-receive-from-agency-job` and the Terragrunt variable names (username = GoBiz app clientId; sensitive values from molb-util `npm run generate-terragrunt-config`) | none |
| `python3 $S/cft_onboard.py report <run> --out <run>/run-report.md` | Request summary, call results and IDs, steps left for a person, where the encrypted secrets are, next actions | none |

Exit codes: 0 ok · 1 refused, usage or runner error · 2 form problems (`check`) · 3 CFT answered with an error (recorded).

Calls need **unsandboxed** execution (AWS SSO cache, network). AWS SSO expired → `aws sso login --profile staging` (aws-access skill, Login).

## Procedure

1. **Check**: `cft_onboard.py check`. Exit 2 → show the problem list, stop; nothing was written.
2. **Plan**: `cft_onboard.py plan` → show `run-plan.md`: one table in run order (`run-plan.json` `order`) with **Who** per row (🤖 agent / 👤 person). Plan mode: no call before the developer's go.
3. **Reach**: `cft_call.py selftest`, then `health`.
4. **Approve and create**, in plan order: show the step's body, then ask whether it is already in the portal (the API has no list operation). Not there → that answer is the yes → `create "<step>" --write`; already there → `record` its ID instead. Steps marked ⛔ or waiting for IDs are done by a person first (portal), then `record`ed before the dependent create.
5. Stop on the first error; never retry a create on your own.
6. **Job settings**: `config` → the user pastes them, adds the KMS values (molb-util) and opens the merge request.
7. **Report**: `report` → `run-report.md` in the ticket folder is the run's record.

## Production switch (POC → active)

All of these, then set `status: active` in this file (one reviewed change):

| # | Needed | Check |
|---|---|---|
| 1 | Production PrivateLink endpoint + private DNS for the CFT Admin API in the production VPC | `health` from the production runner returns 200 |
| 2 | A production call runner with its own least-privilege role that does not put the token in the audit log (not ECS Exec into an app task) | security review done |
| 3 | `CFT_PROD_TENANT_ID`, `CFT_PROD_CLIENT_ID`, `CFT_PROD_CLIENT_SECRET`, `CFT_PROD_SCOPE`, `CFT_PROD_PROJECT_ID`, `CFT_PROD_RUNNER_CLUSTER`, `CFT_PROD_RUNNER_SERVICE`, `CFT_PROD_RUNNER_CONTAINER` | `setup_env.sh` |
| 4 | `CFT_PROD_RUNNER_READY=1` | set only after 1–3 |
| 5 | One staging run end to end with a real create (quota raised) | `run-report.md` in the ticket |

Until then `cft_call.py --env prod` refuses before any network call. After the switch every production call also needs `--confirm-prod "<op> <target>"` after the user confirms twice.

## Errors

| Symptom | Meaning / fix |
|---|---|
| `refused: …` | guard: do what the message says; nothing was sent |
| `no running runner task` | runner service scaled to 0 or SSO expired |
| `no_result_line` | ECS Exec session failed (plugin missing, permission); no raw output is printed |
| `runner_timeout` / `request_failed` on create | outcome unknown: check the portal, then record the ID; the name is locked against re-create |
| `encrypt_failed` | runner could not encrypt; the create was not sent |
| `CFT 400 VALIDATION_ERROR` + field list | fix the form or the plan; nothing created |
| `CFT 401` | token rejected: check `CFT_<ENV>_*` client settings |
| `CFT 403 PROJECT_ACCESS_DENIED` / `FORBIDDEN` | our client lacks the project or the Create role: ask the CFT team |
| `CFT 409 CONFLICT` | name exists in CFT: look up its ID in the portal and record it |
| `CFT 429 QUOTA_EXCEEDED` / `RATE_LIMITED` | quota full (ask the CFT team to raise it) or wait `Retry-After`; never retried automatically |
