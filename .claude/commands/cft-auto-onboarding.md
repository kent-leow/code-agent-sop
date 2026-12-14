---
description: "Onboards an agency to CFT from its FormSG onboarding export: checks the form, plans the CFT Admin API calls with guide names, creates applications and workflows one approved call at a time from inside our network, records IDs, writes ready-to-paste job settings and a run report. Proof of concept on staging; production refused until switched on. Triggers: cft auto onboarding, onboard agency to cft from form, cft form csv, create cft application, create cft workflow, run cft onboarding."
tools: [read, search, execute, edit, todo]
argument-hint: "Form export CSV path or Jira key (newest form CSV attachment) + env (staging) [+ team, env label, GoBiz SSH public key file]"
---

**Input**: FormSG export CSV (or Jira key) + env → **Output**: `<DOCS_DIR>/cft-run-<agency>-<env>/` (request, plan, IDs, encrypted secrets, `job-config/`, `run-report.md`)

Load **docs-folder** and **cft-admin-api** skills; **cft-agency-onboarding** for the live guide version; **aws-access** Login when AWS SSO has expired; **jira-ticket** for the Jira intake and comment. `S=.github/skills/cft-admin-api/scripts`. Calls run unsandboxed with `source ~/.zshenv` in the same command.

## Phase 1 — Intake

- CALL: DOCS_FOLDER(REQUEST, TICKET=<Jira key>, CAN_CREATE_JIRA=false) → DOCS_DIR
- IF: CSV path → use it. IF: Jira key → jira-ticket: list attachments, download the newest `*.csv` form export into `DOCS_DIR`
- STORE: `RUN=<DOCS_DIR>/cft-run-<agency code lower>-<env>` (agency code read in Phase 2)
- IF: env not given → ask; never default to production
- The export holds personal data and the webhook password: never print or quote its cells; read it only through the script

## Phase 2 — Check

- `python3 $S/cft_onboard.py check <csv> --env <env> --out $RUN [--team T] [--env-label L] [--gobiz-ssh-pub FILE]`
- Exit 2 → show the problem list → STOP (nothing written). A name over 24 characters → suggest `--env-label stg` or a shorter `--team`
- GoBiz SSH key not generated yet → the plan marks the GoBiz app blocked; offer molb-util `npm run generate-gobiz-ssh-key` (guide Step 2), or `record` the existing GoBiz app ID when the agency already has one

## Phase 3 — Plan

- `python3 $S/cft_onboard.py plan $RUN/request.json --out $RUN` → show `run-plan.md` (call table + steps for a person)
- cft-agency-onboarding Phase 2 (live guide) → if the guide's version or names differ from the plan, report the difference and STOP until the user decides

## Phase 4 — Reach

- `python3 $S/cft_call.py --env <env> --run $RUN selftest`, then `health` → both OK, else STOP with the message (SSO expired → aws-access Login)

## Phase 5 — Approve and call (one create per yes)

- LOOP: each plan step in order
  - IF: it waits for IDs (keys, webhooks) → show the matching step for a person; the user creates it in the portal and gives the ID → `python3 $S/cft_onboard.py record $RUN --name "<name>" --id <ID>`
  - DO: show the step's name and body (`run-plan.json`), the quota note (staging 50 apps / 25 workflows) → ask "Create `<name>` on <env>?"
  - IF: yes → `python3 $S/cft_call.py --env <env> --run $RUN --write create "<name>"` · no → skip and continue to Phase 6
  - IF: exit ≠ 0 → STOP the loop: report the CFT code/message and what was created so far; never retry a create on your own
- Production: refused in the POC (skill `status: poc`). After the switch: two separate confirmations, then `--confirm-prod "create <name>"`

## Phase 6 — Job settings and report

- `python3 $S/cft_onboard.py config $RUN --out $RUN/job-config` → ready-to-paste blocks for both jobs + Terragrunt variable names; the user opens the merge request
- `python3 $S/cft_onboard.py report $RUN --out $RUN/run-report.md` → EMIT: report path, call results, steps left for a person, next actions
- IF: Jira key → offer a Jira comment with the report summary (no secrets, no IDs of one-time secrets) → post only after the user's yes
- Remind: delete the form export from `DOCS_DIR` once the run is done (personal data + webhook password)

## Constraints

- One create per explicit yes; stop on the first error
- Never print, paste or commit secrets: client secret, tokens, one-time CFT secrets, the form's webhook password
- Never edit `ids.json` by hand to bypass a guard; `record` is the only way to add an ID
- Job settings are files only: no repo change, no merge request from this command
