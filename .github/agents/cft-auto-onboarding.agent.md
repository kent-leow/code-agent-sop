---
description: "The one CFT onboarding command. Onboards an agency to CFT from its FormSG onboarding export (CSV, or the form attached to a Jira card): checks the form, then enters plan mode — one ordered plan that says which steps the agent runs and which you do in the CFT portal — and only after your go creates applications and workflows one approved call at a time from inside our network, records IDs, writes ready-to-paste job settings and a run report. The Admin API cannot list, so before every create you check the portal first. A Jira card without a form (new team, SFTP→HTTPS, new direction, webhook change, key rotation) gets a read-only checklist from the live guide. Proof of concept on staging; production refused until switched on. Triggers: cft, cft onboarding, cft auto onboarding, onboard agency to cft, cft form csv, create cft application, create cft workflow, cft workflow, sftp to https, cft guide."
tools: [read, search, execute, edit, todo]
argument-hint: "Jira key (form CSV attached) or form export CSV path + env (staging) [+ team, env label, GoBiz SSH public key file]"
---

**Input**: Jira key or FormSG export CSV + env → **Output**: `<DOCS_DIR>/cft-run-<agency>-<env>/` (request, plan, IDs, encrypted secrets, `job-config/`, `run-report.md`) · no form → `<DOCS_DIR>/cft-checklist.md`

Load **docs-folder** and **cft-admin-api** skills; **cft-agency-onboarding** for the live guide (and the no-form checklist); **aws-access** Login when AWS SSO has expired; **jira-ticket** for the Jira intake and comment. `S=.github/skills/cft-admin-api/scripts`. Calls run unsandboxed with `source ~/.zshenv` in the same command.

| Who | Does |
|---|---|
| 🤖 agent | form check, plan, `record` of IDs you give, CFT Admin API creates (applications, workflows) after your yes, job settings files, run report |
| 👤 you | portal check before each create, keys, webhooks, GoBiz SSH key, connection test, KMS values + merge request, hand-over to the agency |

## Phase 1 — Intake

- CALL: DOCS_FOLDER(REQUEST, TICKET=<Jira key>, CAN_CREATE_JIRA=false) → DOCS_DIR
- IF: CSV path → use it. IF: Jira key → jira-ticket: list attachments, download the newest `*.csv` form export into `DOCS_DIR`
- IF: Jira key without a form CSV (change to an existing agency: new team, SFTP→HTTPS, new direction, webhook change, key rotation) → CALL cft-agency-onboarding Phases 1–6 → EMIT `cft-checklist.md` path, guide version, gaps → STOP (read-only, no CFT call)
- STORE: `RUN=<DOCS_DIR>/cft-run-<agency code lower>-<env>` (agency code read in Phase 2)
- IF: env not given → ask; never default to production
- The export holds personal data and the webhook password: never print or quote its cells; read it only through the script

## Phase 2 — Check

- `python3 $S/cft_onboard.py check <csv> --env <env> --out $RUN [--team T] [--env-label L] [--gobiz-ssh-pub FILE]`
- Exit 2 → show the problem list → STOP (nothing written). A name over 24 characters → suggest `--env-label stg` or a shorter `--team`
- GoBiz SSH key not given → the plan marks the GoBiz app ⛔; resolved in Phase 5 (Step 2 key, or the existing GoBiz app's ID)

## Phase 3 — Plan mode (no CFT call yet)

- `python3 $S/cft_onboard.py plan $RUN/request.json --out $RUN` → show `run-plan.md`: one table in run order (`run-plan.json` `order`), column **Who**:
  - `👤 check portal → 🤖 create` — application/workflow: you check the portal, the agent creates it only if it is not there
  - `👤 you → 🤖 records the ID` — keys, webhooks: you create or look them up in the portal, the agent records the ID
  - `👤 you` / `🤖 + 👤` — steps outside the API (SSH key, test, KMS values + merge request, hand-over)
- cft-agency-onboarding Phase 2 (live guide) → if the guide's version or names differ from the plan, report the difference and STOP until the user decides
- EMIT: the plan + "the Admin API cannot list applications or workflows, so I will ask you to check the portal before each create"
- STOP: ask "Start the run on <env>?" → no → end here (the plan stays in `$RUN`); yes → Phase 4

## Phase 4 — Reach

- `python3 $S/cft_call.py --env <env> --run $RUN selftest`, then `health` → both OK, else STOP with the message (SSO expired → aws-access Login)

## Phase 5 — Run the plan (rows of `order`, in order)

- LOOP: each row
  - IF: `👤 you → 🤖 records the ID` → show the step; the user does it in the portal and gives the ID → `python3 $S/cft_onboard.py record $RUN --name "<name>" --id <ID>`
  - IF: `👤 you` → show the step; Step 2 → the user gives the public key file → re-run `check … --gobiz-ssh-pub FILE` + `plan` (recorded IDs stay in `ids.json`); other steps → note them for the report and continue
  - IF: `👤 check portal → 🤖 create` → show the name, body (`run-plan.json`), the quota note (staging 50 apps / 25 workflows) → ask "Is `<name>` already in the CFT portal (<env>, <Applications|Workflows>)? The API cannot list, so please check." Options:
    - **Not there — create it** (= the yes for this one create) → `python3 $S/cft_call.py --env <env> --run $RUN --write create "<name>"`
    - **Already there** → ask its ID → `record` (no create; its one-time secrets stay with whoever created it — say so)
    - **Skip** → stop the loop, go to Phase 6
  - IF: the row is ⛔ (GoBiz app without SSH key) → offer the Step 2 key (molb-util `npm run generate-gobiz-ssh-key`) or **Already there** → record; never create while ⛔
  - IF: exit ≠ 0 → STOP the loop: report the CFT code/message and what was created so far; `409 CONFLICT` → it exists after all: ask its ID → `record`; never retry a create on your own
- Production: refused in the POC (skill `status: poc`). After the switch: two separate confirmations, then `--confirm-prod "create <name>"`

## Phase 6 — Job settings and report

- `python3 $S/cft_onboard.py config $RUN --out $RUN/job-config` → ready-to-paste blocks for both jobs + Terragrunt variable names; the user adds the KMS values and opens the merge request
- `python3 $S/cft_onboard.py report $RUN --out $RUN/run-report.md` → EMIT: report path, call results, steps left for a person, next actions
- IF: Jira key → offer a Jira comment with the report summary (no secrets, no IDs of one-time secrets) → post only after the user's yes
- Remind: delete the form export from `DOCS_DIR` once the run is done (personal data + webhook password)

## Constraints

- Plan mode first: no CFT call (not even `selftest`) before the user's go on the plan
- Never assume an application or workflow is absent: ask for the portal check before each create; one create per explicit "not there — create it"; stop on the first error
- Never print, paste or commit secrets: client secret, tokens, one-time CFT secrets, the form's webhook password
- Never edit `ids.json` by hand to bypass a guard; `record` is the only way to add an ID
- Job settings are files only: no repo change, no merge request from this command
