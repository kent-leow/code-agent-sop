---
description: "The one CFT onboarding command. Onboards an agency to CFT from its FormSG onboarding export (CSV, or the form attached to a Jira card): checks the form, then enters plan mode — one ordered plan that says which steps the agent runs and which you do in the CFT portal — and only after your go creates applications and workflows one approved call at a time from inside our network, records IDs, opens the job settings merge request in molb-monorepo (fresh worktree off the latest origin/master, team prefix from you), builds the Step 10 hand-over zip and attaches it to the Jira card after your explicit permission, and writes a run report. The Admin API cannot list, so before every create you check the portal first. Agency already in CFT (you give the IDs): it reads them, tells whether this is an update (SFTP→HTTPS or zone: replace the channel, or keep both with a second channel such as nea-https; new or dropped direction, key rotation, webhooks), asks each follow-up question with its side effects, reuses what exists and suggests what to do next. A Jira card without a form (new team, SFTP→HTTPS, new direction, webhook change, key rotation) gets a read-only checklist from the live guide. Proof of concept on staging; production refused until switched on. Triggers: cft, cft onboarding, cft auto onboarding, onboard agency to cft, cft form csv, create cft application, create cft workflow, cft workflow, sftp to https, cft second channel, keep sftp and https, cft update, existing cft agency, cft guide, cft job settings merge request, cft hand-over zip."
tools: [read, search, execute, edit, todo]
argument-hint: "Jira key (form CSV attached) or form export CSV path + env (staging) [+ team, env label, GoBiz SSH public key file]"
---

**Input**: Jira key or FormSG export CSV + env → **Output**: `<DOCS_DIR>/cft-run-<agency>-<env>/` (request, plan with the progress view, IDs, person-step marks, encrypted secrets, `reconcile.md` when the agency is already in CFT, `job-config/`, `evidence/` with blurred screenshots and recordings of every verification, `run-report.md`) · no form → `<DOCS_DIR>/cft-checklist.md`

Load **docs-folder** and **cft-admin-api** skills; molb-monorepo `skills/gitlab-branch-stage-push-mr` for the Step 9 commit, push and merge request (and the repo's `AGENTS.md`); **cft-agency-onboarding** for the live guide (and the no-form checklist); **aws-access** Login when AWS SSO has expired; **jira-ticket** for the Jira intake and comment; **qa-evidence-comment** to post the evidence (audit gate). `S=.github/skills/cft-admin-api/scripts`. Calls run unsandboxed with `source ~/.zshenv` in the same command.

| Who | Does |
|---|---|
| 🤖 agent | form check, plan, reads + comparison of what the agency already has in CFT, `record` of IDs you give, CFT Admin API creates (applications, workflows) after your yes, the job settings change (worktree off the latest `origin/master`, commit, push, merge request link), the hand-over zip + Jira attachment after your permission, evidence of every check (blurred screenshots + recordings), run report |
| 👤 you | IDs of what is already in CFT, answers to the follow-up questions, portal check before each create, portal edits, keys, webhooks, GoBiz SSH key, connection test, team prefix for the branch, KMS values only when new ones are needed, review + merge + deploy, the zip password to the agency over Slack, screenshots of your portal steps (the agent blurs them) |

## Phase 1 — Intake

- CALL: DOCS_FOLDER(REQUEST, TICKET=<Jira key>, CAN_CREATE_JIRA=false) → DOCS_DIR
- IF: CSV path → use it. IF: Jira key → jira-ticket: list attachments, download the newest `*.csv` form export into `DOCS_DIR`
- IF: Jira key without a form CSV (change to an existing agency, no new form: new team, SFTP→HTTPS, new direction, webhook change, key rotation) → CALL cft-agency-onboarding Phases 1–6 → EMIT `cft-checklist.md` path, guide version, gaps → STOP (read-only, no CFT call)
- STORE: `RUN=<DOCS_DIR>/cft-run-<agency code lower>-<env>` (agency code read in Phase 2)
- IF: env not given → ask; never default to production
- The export holds personal data and the webhook password: never print or quote its cells; read it only through the script

## Phase 2 — Check

- `python3 $S/cft_onboard.py check <csv> --env <env> --out $RUN [--team T] [--env-label L] [--gobiz-ssh-pub FILE]`
- Exit 2 → show the problem list → STOP (nothing written). A name over 24 characters → suggest `--env-label stg` or a shorter `--team`
- GoBiz SSH key not given → the plan marks the GoBiz app ⛔; resolved in Phase 5 (Step 2 key, or the existing GoBiz app's ID)

## Phase 3 — Plan mode (no CFT call yet)

- `python3 $S/cft_onboard.py plan $RUN/request.json --out $RUN` → show the **progress view** (`python3 $S/cft_onboard.py status $RUN`, the top of `run-plan.md`):
  - summary: ✅ Done · 👉 Now (the one step to do next and what it needs) · ▶️ Also ready (any order) · ⏳ Waiting (after which rows) · ⛔ Blocked
  - table, one row per step in run order (`run-plan.json` `order`): **Status** (✅ reused / created / recorded / done · ⏭ skipped · 👉 now · ▶️ ready · 🔶 k of n recorded · ⏳ waiting · ⛔ blocked · ⚠️ check the portal · ❌ failed), **Who**, Guide, Action, **Still needed** (the IDs left, `after #3, #4`, the portal check)
  - column **Who**:
  - `👤 check portal → 🤖 create` — application/workflow: you check the portal, the agent creates it only if it is not there
  - `👤 you → 🤖 records the ID` — keys, webhooks: you create or look them up in the portal, the agent records the ID
  - `👤 you` / `🤖 + 👤` — steps outside the API (SSH key, test, job settings merge request: the agent opens it, you merge and deploy; hand-over)
- ASK: "Does <agency> already have applications or workflows in CFT <env>? The Admin API cannot list — give their IDs (portal → Applications / Workflows), or say none." Never assume none. None → next bullet. IDs given → Phase 3a, then come back here
- cft-agency-onboarding Phase 2 (live guide) → if the guide's version or names differ from the plan, report the difference and STOP until the user decides
- EMIT: the plan + "the Admin API cannot list applications or workflows, so I will ask you to check the portal before each create"
- STOP: ask "Start the run on <env>?" → no → end here (the plan stays in `$RUN`); yes → Phase 4

## Phase 3a — Existing setup (agency already in CFT)

- Model (cft-admin-api "How agencies, teams and channels map"): one GoBiz app `gobiz (<agency>)` per agency; one agency app per team `<agency>[-<team>]`; a workflow pairs the two and is the job folder; the jobs group folders under the agency code and copy every file of the agency into every folder. Ask for the IDs of **all** the agency's apps and workflows (every team and channel, e.g. `nea` and `nea-https`), not only the one on the card
- ASK: "May I read these <N> items on <env> now? Read-only, no change in CFT." No → `record` each ID the user gives, continue Phase 3 without a comparison
- CALL: Phase 4 (selftest, health) → LOOP: each ID → `python3 $S/cft_call.py --env <env> --run $RUN read-app <ID>` (application) / `read-workflow <ID>` (workflow); each read saves `$RUN/existing/<kind>-<ID>.json` (no secrets)
- `python3 $S/cft_onboard.py reconcile $RUN [--repo <workspace>/molb-monorepo]` (`--repo`: job settings already in the repo, names only, default `origin/master`)
- EMIT `reconcile.md`: change type (`new-agency` · `new-team` · `update` · `already-onboarded`) and kinds (protocol switch, zone change, second channel, new / dropped direction, encryption change, PGP key rotation, webhook change, inactive workflow), the form-vs-CFT table, warnings, checks for a person
- LOOP: while `reconcile.json` `pending` is not empty
  - `read-app <ID>` / `read-workflow <ID>` in `pending` → read it, re-run `reconcile`
  - each open question → AskUserQuestion: its `ask` text; one option per `options` entry, recommended first with "(Recommended)" (none when no option is recommended), description = its `side_effects` (all of them, plain words) → `python3 $S/cft_onboard.py reconcile $RUN --answer <id>=<key>`; answers are kept, follow-up questions may appear (`agency_app=replace` → `agency_key`, the dropped-direction and workflow questions; `agency_app=parallel` → `agency_key` only)
  - `agency_app` (the agency app in CFT is another protocol or zone than the form) — a business decision of the agency, never guessed:
    - `replace`: the agency moves its whole channel → a person edits the same app in the portal (no update API) at a time agreed with the agency; workflows and job settings stay; new credentials handed over
    - `parallel`: the agency keeps both → new app `<agency>[-<team>]-<protocol>` (e.g. `nea-https`), its own workflows (`gobiz-to-nea-https-stg`) and webhook (`nea-https-<env>-webhook`), GoBiz app and keys reused; the old channel stays; the job settings get the new folder(s) next to the old ones, so the agency gets each file on both channels
    - `keep`: the form is wrong → stop
    - not clear from the card or form → offer a Jira comment asking the agency (replace or keep both, and the switch time for replace); post only after the user's yes; wait for the answer
  - the user wants another name for a new app, workflow or key → `--set agency_app|gobiz_to_agency|agency_to_gobiz|agency_key=NAME`; `no workflow name for <channel> fits` → ask for a name of 8–24 characters → `--set`
  - `decisions.stopped` (e.g. `agency_app=keep`: the form is wrong) → EMIT the reason + `next` → STOP
- EMIT: reused (✅ in CFT, recorded with source `existing`), to create, portal edits / deactivations, the side effects the user accepted, and **Suggested next steps** (`reconcile.json` `next`, in order) → show the rewritten `run-plan.md` → back to Phase 3

## Phase 4 — Reach

- `python3 $S/cft_call.py --env <env> --run $RUN selftest`, then `health` → both OK, else STOP with the message (SSO expired → aws-access Login)

## Phase 5 — Run the plan (rows of `order`, in order)

- Progress view: every reply in this phase **starts** with `python3 $S/cft_onboard.py status $RUN` output — the summary (Done / Now / Also ready / Waiting / Blocked), the table, then **How to do it**: the portal form of each 👉 / ▶️ row (where to click, Field | Value, the steps after Submit) — shown as printed, never shortened to prose — and ends with what you need from the user for 👉 Now (and the ▶️ steps they may do at the same time). `record` and `done` print it too; run `status` after a create, a reconcile or a re-plan. Never describe progress in prose only
- Evidence (cft-admin-api **Evidence**; like testing-task): every verification is logged under `$RUN/evidence/` against its plan row, critical data blurred
  - agent checks (Phase 3a/4 reads, `selftest` / `health`, each create, the Step 8 test) run through `python3 $S/cft_evidence.py capture $RUN --row N --id V<N>-<what> --title "<what is checked>" -- <the same command>` (unsandboxed) → `render $RUN --id … --verdict pass|fail|partial --caption "<what is on screen and what it proves>" [--highlight RE]` → `. $S/evidence.sh $RUN; ev_shot <id>; ev_record <id>` (timed captures) → open the PNG and a frame of the MP4: the claim is visible, nothing critical is readable, else a new capture `-v2`
  - a person's portal step (key, webhook, an existing app, the test file's Logs status) → ask for a screenshot or screen recording of the result (optional; no → caption the row's note with "no screenshot given") → open it → `blur … --box` every critical region (logged-in user's email, key contents, client secret, password fields) → open the blurred file and check
  - a step done without evidence → say so in its `done --note`; never claim evidence that is not in `evidence.json`
- LOOP: the 👉 Now row (then the ▶️ rows the user does at the same time)
  - IF: ✅ / ⏭ → nothing to do, next row
  - IF: `Step 4 (edit)` / `Step 7 (edit)` / `Step 7 (deactivate)` → the user does it in the portal at the time agreed with the agency; the user says it is done → `python3 $S/cft_onboard.py done $RUN --row N`
  - IF: `👤 you → 🤖 records the ID` → show the step's form (KEY 2's Public Key comes from `$RUN/portal/<key name>.asc`); the user fills it in the portal and gives the ID → `python3 $S/cft_onboard.py record $RUN --name "<name>" --id <ID>`
  - IF: `👤 you` / `🤖 + 👤` → show the step; Step 2 → the user gives the public key file → re-run `check … --gobiz-ssh-pub FILE` + `plan` (recorded IDs stay in `ids.json`); other steps (Step 8 test) → the user says done → `done $RUN --row N`; not needed here → `done $RUN --row N --skip --note "<why>"`; a mark set by mistake → `--undo`. Never mark a step done the user has not confirmed
  - IF: Step 8 test and the user asks the agent to run it (staging only) → it decrypts job credentials, which auto mode blocks without the user's explicit permission → first ASK (AskUserQuestion, before any decrypt attempt): "Running the Step 8 test needs your explicit permission to decrypt the <agency> <env> credentials. I will KMS-decrypt <the variables named in the form's 🤖 line> from `<job>` <env> Terragrunt (`origin/master`) into 0600 files under `$TMPDIR/cft-test-<agency>/` (never printed, never in the workspace), <upload / download the test file>, list the folder, then delete the files. It sends a real test file (and webhook) to the agency's <env> system. Do you give explicit permission?" Options: **Yes — I give explicit permission** · **No — I run it myself** (show the form)
    - Yes → unsandboxed: decrypt (`aws kms decrypt --profile <env>` → base64 decode; the private key's `\n` → newlines; the PGP key variable is base64 of a binary key) into the 0600 files → throwaway `GNUPGHOME`, encrypt with KEY 1 (binary, like the job) → the SFTP session through the evidence recorder: `cft_evidence.py capture $RUN --row N --id V<N>-sftp-<upload|download> --title "…" --secret-file <each decrypted file> -- expect <script>` (`sftp` key + password, the password read from its file; `ls`, `cd <workflow>`, `put` / `get`, `ls`) → `render --verdict … --highlight 'Uploading|100%|<test file>'` → `ev_shot` + `ev_record` → `rm -rf` the folder; show only sizes, key IDs and the redacted transcript
    - Verified (upload message + the file in the folder listing) → `done $RUN --row N --note "<what was verified, evidence V<N>-…; portal Logs + agency check open>"`; the file stays in the sender's folder after delivery, so a listing never proves CFT processed it — only the portal Logs and the agency do → ask the user for a screenshot of portal → Logs for the test file (→ `blur`, same row)
    - Still blocked after the permission, or connect / decrypt fails → STOP: report the exact command and error; never retry in smaller steps, with another tool or another source of the same credentials
  - IF: Step 9 (job settings) → the agent opens the merge request; the molb-monorepo rules apply (`AGENTS.md`, `skills/gitlab-branch-stage-push-mr`):
    - `git -C <molb-monorepo> fetch origin master` (network) → agency already in CFT: `python3 $S/cft_onboard.py reconcile $RUN --repo <molb-monorepo>` (names only, on the fresh `origin/master`) → `python3 $S/cft_onboard.py config $RUN --out $RUN/job-config`
    - ASK (AskUserQuestion, once per run): "Which team prefix for the job settings branch `<team>/chore/<card lower>-<agency app>-cft-<env>`? I will then make a worktree off the latest origin/master, commit, push and open the merge request." Options `ws1`–`ws4`, none recommended (never inferred from old branch names) → the answer is the go for the commit, push and merge request
    - `git -C <molb-monorepo> worktree add -b <branch> <workspace>/.worktrees/<CARD>-<agency app>-cft-<env> origin/master` → never the user's own checkout or current branch, never `git stash`; the branch already on origin → ask (reuse or another name)
    - `python3 $S/cft_onboard.py apply $RUN --repo <worktree> --jira <CARD>`:
      - exit 0 "ready to commit" → show `git -C <worktree> diff` (only the agency's block changes)
      - exit 0 "nothing to change" → `done $RUN --row N --note "<base> already has the settings"`; `git worktree remove` the unused worktree; no push, no merge request
      - exit 3 (Terragrunt values missing) → show the variable names; the user runs molb-util `npm run generate-terragrunt-config` and pastes the KMS values into the worktree's `terragrunt.hcl` (the agent never decrypts or encrypts secrets for this) → `apply` again
      - exit 2 → STOP: report the problem as printed (other changes in the worktree, folder not in place, YAML error, KMS placeholder, username not the GoBiz app)
    - commit only the files `apply` lists (explicit paths, never `git add .`), message from `job-config/commit-message.txt` (reviewed) + the commit attribution → `git push -u origin <branch>` (unsandboxed) → from the worktree: `python -m tooling.ci.manage_gitlab_merge_request --target-branch master --title "<subject>" --description-file "$(mktemp)"` with `mr-description.md` (reviewed) + the PR attribution (unsandboxed, `source ~/.zshenv`; never `glab`) → EMIT the merge request link → `python3 $S/cft_onboard.py mr $RUN --url <MR URL> --branch <branch> --commit <sha>`
    - never merge for the user. The user asks to wait for the merge → poll the merge request every minute in the background (`GET /merge_requests/<iid>`: `state`, `detailed_merge_status`, `head_pipeline.status`) until merged or closed; report what blocks it (approval, pipeline)
    - deploy: the service child pipeline of the merge (train) pipeline has a manual `deploy-fargate-to-<env>` job per job. Before asking, check what the env runs now: aws-access `ecs describe-task-definition --task-definition <env>-<job> --query 'taskDefinition.containerDefinitions[0].image'` → `python3 $S/cft_onboard.py deploy-check --repo <molb-monorepo> --image <image> --job send|receive` (SSO expired → aws-access Login, or say the check was skipped)
      - exit 4 (the env runs someone's unmerged branch) → show its commits and say the deploy removes them from the env; ask how to go on (owner rebases onto master and redeploys / deploy anyway / wait) — never deploy over it silently
      - ASK (AskUserQuestion) who plays the job: **you play it** (explicit permission: the job ID, the env, what it replaces) → `POST /jobs/<id>/play`; auto mode may still deny it → stop and ask the user to play it · **I play it** → poll the job every minute
      - after it succeeds: read only the deploy lines of the job log (task definition revision, image, `Apply complete`; never lines with secrets) and say which revision and image now run
    - "deployed" → evidence of the job's next transfer to the new folder (opensearch-logs, read-only: `upload folders=[…]` lists the new folder, then `uploaded to CFT at path <folder>/…`; a transfer needs an agency file, so none may come yet: say so) → `done $RUN --row N --note "<merged …; deployed revision …; evidence V<N>-… or none; anything replaced>"`
  - IF: Step 10 (hand-over) → the agent builds the zip and attaches it; the user sends the password (cft-admin-api Safety, **Hand-over zip**):
    - the Step 10 form names the zip, the file and the fields; a2g encrypted → ask for the agency's PGP public key file (portal → Keys); the row says the secret was made by a person (not in `secrets.enc.json`) → show the form, the user builds it by hand
    - ASK (AskUserQuestion, before any decrypt attempt): "Building the hand-over zip needs your explicit permission to decrypt the one-time `<clientSecret|sftpClientPassword>` of `<agency app>`. I will decrypt it from `$RUN/secrets.enc.json` with this run's key (`~/.cft-onboarding/…`) in memory, write `<cred file>` into a 0700 temp folder, zip it with `zip -e` into `$RUN/handover/<zip>` (password: 10 letters and digits, in a 0600 file next to the key and on your clipboard), check it and delete the temp folder. Nothing is sent. Do you give explicit permission?" Options: **Yes — I give explicit permission** · **No — I build it myself** (show the form)
    - Yes → unsandboxed: `python3 $S/cft_handover.py build $RUN --clipboard [--agency-key-file F]` → show its OK lines (sizes, fields, checks; never the content); exit 2 → show the reason; exit 1 → STOP with the error, no retry in another way
    - show the comment text and the files first: `python3 $S/cft_handover.py preview $RUN` — the zip + each blurred Step 8 test screenshot (`evidence/<id>.png`, verdict pass / partial); open each PNG before asking (the upload is visible, nothing critical is readable); no screenshot → say the comment goes without test evidence; a `Not shown` line → say why
    - ASK (separate, AskUserQuestion): "Attach `<zip>` (<size> B, password-protected) and the Step 8 test screenshot(s) `<files>` to <KEY> and post a comment that links the zip, shows the screenshots and says the password is sent separately? Everyone who can see the card can download them; the password stays off Jira." Options: **Yes — attach it and comment** · **No — I attach it myself**
    - Yes → unsandboxed, `source ~/.zshenv && python3 $S/cft_handover.py attach $RUN --issue <KEY>` → show the attachment and comment IDs (a rerun skips what is already there); exit 2 (other size there, zip changed) → show and ask; never upload twice
    - `comment … already there with other text` (e.g. posted before the test evidence) → show `preview` and ASK (AskUserQuestion): "Edit hand-over comment <id> on <KEY> in place to this text (adds the Step 8 screenshots)? The old text is kept in `handover/`." Options: **Yes — update the comment** (→ the same `attach` with `--update`) · **No — leave it**
    - the password: on the clipboard; in the chat only when the user asks for it (`cft_handover.py password $RUN`); remind: send it over Slack, never in Jira (HTTPS: add the curl guide link)
    - the user says the password was sent → `done $RUN --row N --note "zip attached to <KEY> (attachment <id>, comment <id>); password sent over Slack"`; never before
  - IF: `👤 check portal → 🤖 create` → show the name, body (`run-plan.json`), the quota note (staging 50 apps / 25 workflows) → ask "Is `<name>` already in the CFT portal (<env>, <Applications|Workflows>)? The API cannot list, so please check." Options:
    - **Not there — create it** (= the yes for this one create) → `python3 $S/cft_call.py --env <env> --run $RUN --write create "<name>"`
    - **Already there** → ask its ID → `read-app` / `read-workflow` it + `reconcile` (compares it with the form and records it), or `record` when the user declines the read (no create; its one-time secrets stay with whoever created it — say so)
    - **Skip** → stop the loop, go to Phase 6
  - IF: the row is ⛔ (GoBiz app without SSH key) → offer the Step 2 key (molb-util `npm run generate-gobiz-ssh-key`) or **Already there** → record; never create while ⛔
  - IF: exit ≠ 0 → STOP the loop: report the CFT code/message and what was created so far; `409 CONFLICT` → it exists after all: ask its ID → `record`; never retry a create on your own
- Production: refused in the POC (skill `status: poc`). After the switch: two separate confirmations, then `--confirm-prod "create <name>"`

## Phase 6 — Job settings and report

- Job settings not done in Phase 5 (the run stopped early) → the Step 9 branch of Phase 5 (worktree, `apply`, merge request); `config` alone gives the ready-to-paste blocks when the user wants them
- `python3 $S/cft_onboard.py report $RUN --out $RUN/run-report.md` → EMIT: the progress view (the report starts with it), report path, call results, steps left for a person, the evidence log (`cft_evidence.py list $RUN`), next actions
- IF: `reconcile.json` → EMIT its suggested next steps again with what is done ticked off (the report has them too)
- IF: Jira key → offer a Jira comment with the report summary and, for an update, the change type, decisions and next steps (no secrets, no IDs of one-time secrets) → post only after the user's yes
- IF: Jira key and evidence exists → offer the evidence comment (separate ask): `cft_evidence.py jira $RUN --issue <KEY> --out $RUN/evidence/jira-comment.json` → qa-evidence-comment `audit-init` → open every image and a frame of every recording, fill `shows` + verdict `ok` → `preview` → post only after the user's yes; only the blurred `.png` / `.mp4` are attached → after it is posted, offer `clean-raw` (deletes the unblurred originals)
- Remind: delete the form export from `DOCS_DIR` once the run is done (personal data + webhook password)

## Constraints

- Plan mode first: no CFT call (not even `selftest`) before the user's go on the plan — except read-only reads of IDs the user gave, after their yes for those reads (Phase 3a)
- Names are plain readable text: a second item of an agency adds `-<team>` or `-<channel>` (`nea-https`, `…-via-cft-to-nea-https`), never a key ID, date or version (cft-admin-api naming rule); a `--set` name follows the same rule
- Never answer a reconcile question for the user and never drop a side effect from the options shown; one `--answer` per answer the user gave. `agency_app` (replace or keep both) comes from the agency: never infer it from the form alone
- Never assume an application or workflow is absent: ask for the portal check before each create; one create per explicit "not there — create it"; stop on the first error
- Never print, paste or commit secrets: client secret, tokens, one-time CFT secrets, the form's webhook password
- Hand-over: the zip only through `cft_handover.py build` (after the explicit permission) and `attach` (after a separate yes; `--update` only after its own yes); the comment's screenshots only the blurred Step 8 `evidence/<id>.png` that `attach` picks; the zip password never in Jira, a commit or a file in the workspace, and in the chat only when the user asks for it
- Evidence is blurred before it is kept: terminal checks only through `cft_evidence.py capture` (redacts before writing; pass every decrypted file as `--secret-file`), a person's screenshots only through `blur`; open every PNG / recording frame before claiming what it shows; `raw/`, `.cast`, `.txt`, `.html` are never attached or pasted
- Actions auto mode blocks (credential decryption: KMS-encrypted job variables, private keys, `secrets.enc.json`) → ask the user for explicit permission **before the first attempt**, saying what is decrypted, from where, to where, why, what it sends and how it is cleaned up; the permission covers that action in this run only; a denial → show the same and ask, never work around it
- Never edit `ids.json` by hand to bypass a guard; `record` is the only way to add an ID
- Portal steps come with their form from the script (guide labels); never invent a field or a value, and never put a secret in a form (the webhook password and client secret say where to get them)
- Progress is shown, not told: from the plan on, each reply starts with the `status` view (where we are, next, waiting); `done` marks only person steps without an ID, after the user said so; never edit `progress.json` by hand
- Job settings change the repo only through `apply` in a fresh molb-monorepo worktree on a new branch off the latest `origin/master` (team prefix from the user, never guessed): never the user's checkout or branch, never `git stash`, never a plain secret or a `<KMS ciphertext …>` placeholder; commit, push and merge request by the monorepo skill; merge stays with people; a deploy only after `deploy-check` and the user's explicit permission (or the user plays it)
