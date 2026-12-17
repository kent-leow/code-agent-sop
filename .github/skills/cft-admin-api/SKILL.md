---
name: cft-admin-api
description: "Onboard an agency to CFT (Cloud File Transfer) from a FormSG onboarding export (CSV): check the form, plan the CFT Admin API calls with names from the CFT Guide for Devs, create applications and workflows one approved call at a time from inside our network, record IDs, keep one-time secrets encrypted, and write ready-to-paste job settings and a run report. When the agency is already in CFT, compares what is there with the form (update: SFTP→HTTPS or zone change as a replaced channel or a second parallel channel such as nea-https, direction, key rotation, webhooks), asks a question with side effects per difference and suggests the next steps. Proof of concept on staging; production is refused until switched on. Use when: cft onboarding from form, cft admin api, create cft application, create cft workflow, cft csv, automate cft onboarding, cft update existing agency, cft sftp to https, cft second channel, keep sftp and https."
argument-hint: "form export CSV path + env (staging) [+ --team, --env-label, --gobiz-ssh-pub]"
metadata:
  category: operations
  tier: advanced
  status: poc
  invocation: explicit
---

# CFT Admin API

**Input**: FormSG export CSV (`Response ID` header row, one response) + env [+ IDs of what the agency already has in CFT] → **Output**: run folder with `request.json`, `run-plan.json` / `run-plan.md` (progress view on top), `ids.json`, `progress.json`, `calls.jsonl`, `secrets.enc.json`, `existing/` + `reconcile.json` / `reconcile.md` (agency already in CFT), `job-config/`, `run-report.md`.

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

## How agencies, teams and channels map to CFT and our jobs

CFT has no "agency" or "team" object. An application is only a login; the links below are what make `mom-eais` "MOM".

| Piece | Rule | Where it lives |
|---|---|---|
| GoBiz app `gobiz (<agency>)` | One per agency, SFTP Client, Internet, even with many teams or channels (guide Step 3). Its clientId is the SFTP username of both jobs (`MOLB_INTERNET_CFT_<CODE>_USER_NAME`) | CFT |
| Agency app `<agency>[-<team>]` | One per team (guide Step 4): its own login, zone, type (SFTP or HTTPS Client), credentials | CFT |
| Workflow `gobiz-to-<slug>-<env>` / `<slug>-to-gobiz-<env>` | Pairs the GoBiz app with one agency app (sender / receiver). Metadata Sender / Receiver Agency = `<agency>` is the only place CFT records the agency. Its name (vanity ID, 8–24 characters) is the SFTP folder | CFT |
| Keys | KEY 1, 3, 4 one per agency; KEY 2 holds the agency's own public key, `…-to-<slug>`: reuse it when the team or channel sends the same key | CFT |
| Job settings | Keyed by agency code: one `<CODE>:` block, one set of credentials (the GoBiz app), one `upload-folders` / `download-folders` entry per workflow | `molb-sftp-send-to-agency-job`, `molb-sftp-receive-from-agency-job` `application-<env>.yml` |
| File fan-out | The send job copies **every** file of the agency into **every** folder under `<CODE>:` (no routing by licence or team). A new team or channel folder gets all of the agency's files; a folder with `{}` gets them unencrypted | send job `AttachmentFilesCopyService` |
| Onboarding Portal / Agency Portal | No CFT team. OP `Licence.group_id` points to an Agency Portal group (which officers see a licence), unrelated to CFT | monorepo |

Nothing checks these names: a workflow paired with the wrong app, or a folder under the wrong `<CODE>:`, is not caught. `reconcile` follows the same links (names first, then the apps at both ends of a workflow).

### Protocol or zone change: replace or keep both

When the form asks for another type or zone than the agency app in CFT, `reconcile` asks `agency_app`. The agency decides (no option is recommended):

| Answer | CFT | Job settings | Hand-over |
|---|---|---|---|
| `replace` — the agency moves its whole channel | A person edits the **same** application in the portal (the Admin API has no update). Same ID, so the workflows stay; the old connection stops at that moment: agree the time | No change | New credentials from the portal edit |
| `parallel` — the agency keeps both | New app named like a team: `<agency>-<protocol>`, or `<agency>-<team>-<protocol>` with a team (e.g. `nea-https`, `mom-eais-https`). New workflows `gobiz-to-<agency>[-<team>]-<protocol>-<env>` (shortened to `-stg`; `--set` when still over 24), webhook `<agency>[-<team>]-<protocol>-<env>-webhook`; GoBiz app and keys reused. The old app and its workflows stay as they are (no dropped-direction question for them) | Add the new folder(s) under the same `<CODE>:` next to the old ones; the agency then gets each file on both channels (fan-out) | The new app's credentials |
| `keep` | Nothing: the form is wrong, the run stops | — | — |

An app already in CFT with the parallel name and the wanted type (given and read) is taken as the second channel without a question.

**Naming rule — names are plain readable text.** A second item of the same agency adds `-<team>` (guide) or `-<channel>` (protocol in lower case: `https`, `sftp`) to the agency part of the guide name, never a PGP key ID, date or version number:

| Item | Guide name | Second channel / replacement |
|---|---|---|
| Agency app | `nea` | `nea-https` |
| Workflow | `gobiz-to-nea-staging` | `gobiz-to-nea-https-stg` (`-stg` when over 24) |
| KEY 2 (agency's key, also a key rotation) | `cft-uses-this-key-to-encrypt-files-from-gobiz-via-cft-to-nea` | `…-via-cft-to-nea-https` |
| Agency webhook | `nea-staging-webhook` | `nea-https-staging-webhook` |

The PGP key ID goes in the key's tags (guide Step 5a), not in its name. `--set` overrides a name; keep it readable.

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
| offline | `check`, `plan`, `record`, `reconcile`, `config`, `report` | run | run |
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
| `python3 $S/cft_onboard.py plan <run>/request.json --out <run>` | Exact CFT calls (GoBiz app, agency app, workflows) with guide names and bodies, plus the steps for a person, each with its **portal forms** (page, Field \| Value with the guide's labels, then the steps after Submit) → `run-plan.json`, `run-plan.md`; writes the agency's PGP public key to `portal/<KEY 2 name>.asc` for pasting | none |
| `python3 $S/cft_call.py --env staging --run <run> selftest` | Runner reachable; in-runner encryption round trip | ECS Exec |
| `python3 $S/cft_call.py --env staging --run <run> health \| read-app ID \| read-workflow ID` | One read through the runner; prints status and non-secret fields at every depth (workflow keys, webhooks, apps); a read also saves them to `<run>/existing/app-<ID>.json` / `workflow-<ID>.json` for `reconcile` | ECS Exec + token |
| `python3 $S/cft_call.py --env staging --run <run> --write create "<step name>"` | One create; records the result in `ids.json`, `calls.jsonl`, `secrets.enc.json` | ECS Exec + token |
| `python3 $S/cft_onboard.py record <run> --name NAME --id ID [--kind app\|workflow\|key\|webhook]` | Records an ID made by a person in the portal (keys, webhooks, an existing GoBiz app); refuses a bad ID or a different ID for a recorded name; prints the progress view and refreshes `run-plan.md` | none |
| `python3 $S/cft_onboard.py status <run>` | **Progress view**: summary (✅ Done · 👉 Now and what it needs · ▶️ Also ready · ⏳ Waiting, after which rows · ⛔ Blocked) and the plan table with **Status** and **Still needed** per row, then **How to do it**: the portal forms of the rows to do now (👉 + ▶️; `run-plan.md` has them for every row not done) → stdout and `run-plan.md` | none |
| `python3 $S/cft_onboard.py done <run> --row N [--skip --note TEXT] [--undo]` | Marks a person's step without an ID (Step 8 test, Step 9 merge request, Step 10 hand-over, portal edits) done, or skipped with a reason → `progress.json`; refuses CFT calls and steps with IDs (`record` / create only) and a step still waiting for others (unless `--skip`) | none |
| `python3 $S/cft_onboard.py reconcile <run> [--answer QUESTION=OPTION]... [--set agency_app\|gobiz_to_agency\|agency_to_gobiz\|agency_key=NAME]... [--repo <monorepo> [--repo-ref REF]]` | The agency is already in CFT: compares `existing/` with the form → change type (`new-agency`, `new-team`, `update`, `already-onboarded`) and kind (protocol switch, zone change, second channel, new or dropped direction, encryption change, PGP key rotation, webhook change, inactive workflow); one question per difference (`agency_app`: `replace` / `parallel` / `keep`, see the section above) with options and side effects (follow-ups appear as answers come in; answers are kept); records what is reused into `ids.json` (source `existing`); optional repo check of the job settings (names only, never values); suggested next steps → `reconcile.json`, `reconcile.md`; rewrites the plan (reused items ✅, creates held while a question is open, portal edits of applications and workflows and deactivations as steps for a person) | none (git read for `--repo`) |
| `python3 $S/cft_onboard.py config <run> --out <run>/job-config` | Ready-to-paste `application-<env>.yml` blocks for `molb-sftp-send-to-agency-job` / `molb-sftp-receive-from-agency-job` and the Terragrunt variable names (username = GoBiz app clientId; sensitive values from molb-util `npm run generate-terragrunt-config`) | none |
| `python3 $S/cft_onboard.py report <run> --out <run>/run-report.md` | Request summary, call results and IDs, steps left for a person, where the encrypted secrets are, next actions | none |

Exit codes: 0 ok · 1 refused, usage or runner error · 2 form problems (`check`) · 3 CFT answered with an error (recorded).

Calls need **unsandboxed** execution (AWS SSO cache, network). AWS SSO expired → `aws sso login --profile staging` (aws-access skill, Login).

## Procedure

1. **Check**: `cft_onboard.py check`. Exit 2 → show the problem list, stop; nothing was written.
2. **Plan**: `cft_onboard.py plan` → show the progress view (`status`): where the run is (✅ Done · 👉 Now · ▶️ Also ready · ⏳ Waiting · ⛔ Blocked), then one table in run order (`run-plan.json` `order`) with **Status**, **Who** (🤖 agent / 👤 person) and **Still needed** per row. Plan mode: no call before the developer's go.
   Portal forms (per step, labels as in the guide): where (CFT portal → menu → Project Selection → button), a Field | Value table (Key Name, Key Type, Encryption Standard, Key Tags, Public Key; Webhook Name, URL, Password, Zone; for a create: the portal check and what the create sends), then the steps (Submit, copy the ID, test commands, zip). A form for an ID already recorded is dropped; recorded IDs fill the values that need them (Client Id, SFTP username). Secrets are never values: the webhook password and client secret say where to get them.
   Status rules: a create waits for the rows that record the IDs it needs; Step 8 (test), Step 9 (job settings) and Step 10 (hand-over) wait for every create; 👉 Now is the first row in plan order that can start. Show the view again after every step (`record` and `done` print it; `status` after a create or a reconcile).
3. **Reach**: `cft_call.py selftest`, then `health`.
3a. **Already in CFT?** Ask the developer whether the agency already has applications or workflows in CFT on this env (the API cannot list). Yes → `read-app` / `read-workflow` each ID they give → `reconcile` → ask each open question with its options and side effects → `reconcile --answer QUESTION=OPTION` until none is open → show the suggested next steps; the rewritten plan reuses what exists and holds every create until then. A protocol or zone change asks `agency_app`: `replace` (a person edits the same app in the portal), `parallel` (second channel named like a team, its own workflows, extra job folders) or `keep` (form wrong: stops the run). Never answer it for the developer; the agency decides.
4. **Approve and create**, in plan order: show the step's body, then ask whether it is already in the portal (the API has no list operation). Not there → that answer is the yes → `create "<step>" --write`; already there → `record` its ID instead. Steps marked ⛔ or waiting for IDs are done by a person first (portal), then `record`ed before the dependent create.
5. Stop on the first error; never retry a create on your own.
6. **Job settings**: `config` → the user pastes them, adds the KMS values (molb-util) and opens the merge request.
7. **Person steps**: the developer says a step without an ID is done → `done --row N` (`--skip --note WHY` when not needed).
8. **Report**: `report` → `run-report.md` in the ticket folder is the run's record (starts with the progress view).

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
| `CFT 409 CONFLICT` | name exists in CFT: look up its ID in the portal and record it (or read it and run `reconcile`) |
| `reconcile`: `nothing in <run>/existing` | read each existing item first (`read-app` / `read-workflow`) |
| `reconcile`: `--answer X=Y: options are …` / `--set …: workflow names are 8-24 characters` | wrong option or name; nothing written |
| `reconcile`: `no workflow name for <channel> fits 8-24 characters` | `parallel` with a long team name: give one with `--set gobiz_to_agency=NAME` (and `agency_to_gobiz`); nothing written |
| `reconcile`: `note: answer X no longer applies` | an earlier answer removed that question; the answer is kept but unused |
| `CFT 429 QUOTA_EXCEEDED` / `RATE_LIMITED` | quota full (ask the CFT team to raise it) or wait `Retry-After`; never retried automatically |
