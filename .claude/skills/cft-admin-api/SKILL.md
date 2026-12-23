---
name: cft-admin-api
description: "Onboard an agency to CFT (Cloud File Transfer) from a FormSG onboarding export (CSV): check the form, plan the CFT Admin API calls with names from the CFT Guide for Devs, create applications, PGP keys and workflows one approved call at a time from inside our network, record IDs, keep one-time secrets encrypted, put the job settings into molb-monorepo (fresh worktree off the latest origin/master, only what is missing, checked) for the merge request, build the Step 10 hand-over zip and attach it to the Jira card, and write a run report. When the agency is already in CFT, compares what is there with the form (update: SFTP→HTTPS or zone change as a replaced channel or a second parallel channel such as nea-https, direction, key rotation, webhooks), asks a question with side effects per difference and suggests the next steps. Proof of concept on staging; production is refused until switched on. Use when: cft onboarding from form, cft admin api, create cft application, create cft workflow, cft csv, automate cft onboarding, cft update existing agency, cft sftp to https, cft second channel, keep sftp and https, cft job settings merge request, cft hand-over zip."
argument-hint: "form export CSV path + env (staging) [+ --team, --env-label, --gobiz-ssh-pub, --gobiz-pgp-pub]"
metadata:
  category: operations
  tier: advanced
  status: poc
  invocation: explicit
---

# CFT Admin API

**Input**: FormSG export CSV (`Response ID` header row, one response) + env [+ IDs of what the agency already has in CFT] → **Output**: run folder with `request.json`, `run-plan.json` / `run-plan.md` (progress view on top), `ids.json`, `progress.json`, `calls.jsonl`, `secrets.enc.json`, `existing/` + `reconcile.json` / `reconcile.md` (agency already in CFT), `job-config/` (+ `apply.json` and the draft commit / MR text), `evidence/` (verification log: blurred screenshots + recordings), `run-report.md`.

Driven by the `cft-auto-onboarding` command.

Naming and settings follow the Confluence "CFT: Guide for Devs" (page `283475666`). The **cft-agency-onboarding** skill reads the live guide; when the guide and this skill disagree, the live guide wins and this skill is updated.

| Constant | Value |
|---|---|
| API | `https://admin-api.cft.stack.gov.sg` — private only (PrivateLink); a laptop, even on VPN, cannot reach it |
| Spec | "CFT Admin API (Beta)" 1.0.0, OpenAPI 3.1 — [references/cft-admin-apis.yaml](references/cft-admin-apis.yaml). When the spec and this skill disagree, the spec wins and this skill is updated |
| Path prefix | `/admin/v1` (spec). The 14–16 Dec 2026 staging calls used `/admin/...`; `CFT_<ENV>_API_PREFIX=/admin` switches back. Run `health` first: a 404 there means the prefix is wrong |
| Operations | `GET /health` (no token) · `POST` + `GET /{id}` for `applications`, `keys`, `workflows`, `webhooks` — no list, change or delete for any of them |
| Used by this skill | creates: applications, keys, workflows; reads: all four. **Webhook creates stay with a person** (portal): the runner puts the request in the ECS Exec command, which CloudTrail records, and the webhook password is long-lived (unlike the 10-minute token) |
| IDs | 26-character ULID. Workflow read: upper case only, and the vanity ID is not accepted; the scripts upper-case every ID |
| Token | Entra ID client credentials, scope `api://1d52a527-ce0f-4fc2-9bbe-b6647009a67a/.default` (staging), about 10 minutes, minted per call (not for `health`) |
| Limits | 100 applications / 50 workflows per project (`429 QUOTA_EXCEEDED`), 50 calls per 2 minutes per source IP, all endpoints (`429 RATE_LIMITED` + `Retry-After`), names unique (`409 CONFLICT`), workflow name = vanity ID 8–24 characters, key name ≤ 100, webhook URL ≤ 200 (`https://`), webhook password 8–50 |
| Keys | `SENDER` (KEY 1, KEY 3): CFT makes the key pair; no `publicKey` / `rotateBy` (CFT sets 1 year); the create returns the public key → `keys/<name>.asc`. `RECEIVER` (KEY 2, KEY 4): `publicKey` (armored PGP) + `rotateBy` (future date) required. `rotationReminder` 1 month: it must fall after today and before Rotate By. The API cannot change a key (no tag added later) |
| Staging project | `01HKNY9FQR83XA52QTV0ZTKT3E` |
| Call runner (POC) | ECS Exec into `staging-ecs` / `staging-castle-mock` (container `staging-castle-mock`), AWS profile `staging` |

## How agencies, teams and channels map to CFT and our jobs

CFT has no "agency" or "team" object. An application is only a login; the links below are what make `mom-eais` "MOM".

| Piece | Rule | Where it lives |
|---|---|---|
| GoBiz app `gobiz (<agency>)` | One per agency, SFTP Client, Internet, even with many teams or channels (guide Step 3). Its clientId is the SFTP username of both jobs (`MOLB_INTERNET_CFT_<CODE>_USER_NAME`) | CFT |
| Agency app `<agency>[-<team>]` | One per team (guide Step 4): its own login, zone, type (SFTP or HTTPS Client), credentials | CFT |
| Workflow `gobiz-to-<slug>-<env>` / `<slug>-to-gobiz-<env>` | Pairs the GoBiz app with one agency app (sender / receiver). Metadata Sender / Receiver Agency = `<agency>` is the only place CFT records the agency. Its name (vanity ID, 8–24 characters) is the SFTP folder | CFT |
| Keys | KEY 1, 3, 4 one per agency; KEY 2 holds the agency's own public key, `…-to-<slug>`: reuse it when the team or channel sends the same key. A key is created only for a workflow the plan still creates | CFT |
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
| `CFT_<ENV>_API_PREFIX` | no | `/admin/v1` (spec); `/admin` = the path of the December staging calls |
| `CFT_<ENV>_RUNNER_CLUSTER` / `_SERVICE` / `_CONTAINER` | no (staging) | POC runner above |
| `CFT_ONBOARDING_KEY_DIR` | no | `~/.cft-onboarding` |

## Safety

| Class | Operations | Staging | Production |
|---|---|---|---|
| offline | `check`, `plan`, `record`, `reconcile`, `config`, `apply`, `mr`, `deploy-check`, `report` | run | run |
| read | `selftest`, `health`, `read-app`, `read-key`, `read-workflow`, `read-webhook` | run | refused in POC |
| write | `create <step>` (application, key, workflow; a webhook step is refused) | show the step, get the developer's yes, then `--write`; one create per yes | refused in POC; after the switch: `--write --confirm-prod "create <step>"` only after the user confirms twice |

- Every guard runs before any network call: no `--write`, blocked step, missing IDs (a person's webhook IDs, or an earlier create of this plan), a webhook create, a read ID that is not a ULID, a bad `API_PREFIX`, a name already recorded (including `unknown` and `exists_in_cft`), production off → refused with the reason, exit 1.
- CFT creates cannot be undone by the API and use quota. Never retry a create on your own; an `unknown` outcome is checked in the portal first.
- Stop on the first error and report what was created so far (`ids.json`).
- Secrets: the client secret goes only in the token request body from this machine. One-time secrets in create responses (`clientSecret`, `sftpClientPassword`; only when the CFT engine issued them — a create without the expected one warns) are encrypted inside the runner (RSA-OAEP, this run's key under `~/.cft-onboarding/<run>/key.pem`, 0600) and saved to `secrets.enc.json`. Never print, paste or commit plain secrets. The form's webhook password is never read into any output; the person creating the webhook types it into the portal.
- **Explicit permission before decrypting credentials**: an agent that runs a step needing job credentials (Step 8 test: the agency's CFT SFTP private key, password and PGP key from the job's KMS-encrypted Terragrunt variables) asks the developer for explicit permission before the first attempt — what is decrypted, from where, to where (0600 files under `$TMPDIR`, never the workspace), why, what it sends, how it is cleaned up. Auto mode blocks the decrypt without it. The permission covers that one action in that run; a denial is reported and asked about, never worked around. Staging only.
- **Hand-over zip** (Step 10): `cft_handover.py build` decrypts the agency app's one-time secret from `secrets.enc.json` (Auto mode blocks it, so: the explicit-permission ask above, before the first attempt — what (the `clientSecret` / `sftpClientPassword` of `<app>`), from where (`secrets.enc.json` + this run's key under `~/.cft-onboarding/`), to where (memory → a 0700 temp folder, deleted after zipping; only the encrypted zip stays in `<run>/handover/`), the password (10 letters and digits, a 0600 file next to the key, clipboard) and where the zip goes). Attaching the zip to Jira (with its comment: the attachment link, the file and field names, "password sent separately", and the blurred Step 8 test screenshot(s) from `evidence/`) is a second, separate yes (it publishes the file to everyone on the card). The password never goes to Jira or a commit: the developer sends it over Slack; the agent prints it (`password`) only when the developer asks for it in the chat. A secret a person created (not in `secrets.enc.json`) → the developer builds the zip by hand. Step 10 is `done` only after the developer says the password was sent.
- **POC runner limit**: the short-lived CFT token is part of the ECS Exec command, so CloudTrail records it (valid about 10 minutes). Accepted for staging only. Production needs a proper runner (its own role, no token in the audit log) before `CFT_PROD_RUNNER_READY=1`.
- The form export holds personal data (email) and the webhook password: keep it in the ticket folder only and delete it after the run.
- **Job settings merge request** (Step 9): `apply` edits only a molb-monorepo **worktree on a new branch** off the latest `origin/master` (refused on `master` / `main` or with other changes), never the developer's own checkout or branch. It adds only what is missing, never a value: secrets stay KMS ciphertext made by molb-util (`<KMS ciphertext …>` placeholders and a username that is not the GoBiz app are refused). The branch prefix (team) comes from the developer; commit, push and merge request follow the monorepo `skills/gitlab-branch-stage-push-mr` (repo helper, never `glab`). Merge stays with people.
- **Deploy over someone's branch**: a shared env may run an image built from another developer's unmerged branch (staging does: deploys are manual per branch). Deploying master then silently removes their change from the env (18 Dec 2026: the MOLBLT-7977 deploy removed HSA's `gobiz-to-hsa-prism2-stg` folder from staging). Before any deploy, read the running image (aws-access) and run `deploy-check`; exit 4 → show what would be removed and ask. Playing the manual deploy job needs the developer's explicit permission each time: given at the time, or in advance for that deploy ("deploy once merged"), which holds only while `deploy-check` exits 0.

## Scripts

`S=.github/skills/cft-admin-api/scripts` — Python 3.9+ stdlib; `openssl` on this machine and in the runner; AWS CLI v2 + Session Manager plugin for calls; evidence screenshots, recordings and blur: agent-browser + ffmpeg from qa-evidence-testing `install.sh` (`~/.agent-browser/tools`).

| Command | Does | Network |
|---|---|---|
| `python3 $S/cft_onboard.py check <csv> --env staging --out <run> [--response-id ID] [--team T] [--env-label L] [--gobiz-ssh-pub FILE] [--gobiz-pgp-pub FILE] [--allow-test]` | Checks the form (agency, environment, protocol, zone, directions, SSH and PGP keys, PGP key expiry, webhook URL ≤ 200 and password 8–50 (length only), IP list, name lengths); `--gobiz-pgp-pub`: the GoBiz PGP public key for KEY 4 (agency → GoBiz encrypted; checked, expiry too); lists every problem at once; writes `request.json` (no secrets) | none |
| `python3 $S/cft_onboard.py plan <run>/request.json --out <run>` | Exact CFT calls (GoBiz app, agency app, KEY 1–4, workflows) with guide names and bodies (KEY 2 Rotate By = the agency key's expiry, else 1 year; KEY 4 ⛔ until `--gobiz-pgp-pub`), plus the steps for a person, each with its **portal forms** (page, Field \| Value with the guide's labels, then the steps after Submit) → `run-plan.json`, `run-plan.md`; writes the agency's PGP public key to `portal/<KEY 2 name>.asc` for pasting | none |
| `python3 $S/cft_call.py --env staging --run <run> selftest` | Runner reachable; in-runner encryption round trip | ECS Exec |
| `python3 $S/cft_call.py --env staging --run <run> health` | `GET {prefix}/health` through the runner, no token | ECS Exec |
| `python3 $S/cft_call.py --env staging --run <run> read-app \| read-key \| read-workflow \| read-webhook ID` | One read (ULID only); prints status and non-secret fields at every depth (workflow keys, webhooks, apps; never a webhook password); saves them to `<run>/existing/<kind>-<ID>.json` (`reconcile` uses the app and workflow files); shows `X-RateLimit-Remaining` | ECS Exec + token |
| `python3 $S/cft_call.py --env staging --run <run> --write create "<step name>"` | One create (application, key, workflow); records the result in `ids.json`, `calls.jsonl`, `secrets.enc.json`. A key create saves the returned public key to `keys/<name>.asc` (+ its PGP key ID); a Sender key prints the person's follow-up (add the PGP key ID as a second Key Tag in the portal, guide convention) | ECS Exec + token |
| `python3 $S/cft_onboard.py record <run> --name NAME --id ID [--kind app\|workflow\|key\|webhook]` | Records an ID made by a person in the portal (webhooks; an app, key or workflow already there); refuses a bad ID or a different ID for a recorded name; prints the progress view and refreshes `run-plan.md` | none |
| `python3 $S/cft_onboard.py status <run> [--brief]` | **Progress view**: summary (✅ Done · 👉 Now and what it needs · ▶️ Also ready · ⏳ Waiting, after which rows · ⛔ Blocked) and the plan table with **Status** and **Still needed** per row (not with `--brief`, the default for replies during a run), then **How to do it**: the portal forms of the rows to do now (👉 + ▶️; `run-plan.md` has them for every row not done) → stdout and `run-plan.md` | none |
| `python3 $S/cft_onboard.py done <run> --row N [--skip --note TEXT] [--undo]` | Marks a person's step without an ID (Step 8 test, Step 9 after the deploy, Step 10 hand-over, portal edits) done, or skipped with a reason → `progress.json`; refuses CFT calls and steps with IDs (`record` / create only) and a step still waiting for others (unless `--skip`) | none |
| `python3 $S/cft_onboard.py reconcile <run> [--answer QUESTION=OPTION]... [--set agency_app\|gobiz_to_agency\|agency_to_gobiz\|agency_key=NAME]... [--repo <monorepo> [--repo-ref REF]]` | The agency is already in CFT: compares `existing/` with the form → change type (`new-agency`, `new-team`, `update`, `already-onboarded`) and kind (protocol switch, zone change, second channel, new or dropped direction, encryption change, PGP key rotation, webhook change, inactive workflow); one question per difference (`agency_app`: `replace` / `parallel` / `keep`, see the section above) with options and side effects (follow-ups appear as answers come in; answers are kept); records what is reused into `ids.json` (source `existing`); optional repo check of the job settings (names only, never values); suggested next steps → `reconcile.json`, `reconcile.md`; rewrites the plan (reused items ✅, creates held while a question is open, portal edits of applications and workflows and deactivations as steps for a person) | none (git read for `--repo`) |
| `python3 $S/cft_onboard.py config <run> --out <run>/job-config` | Ready-to-paste `application-<env>.yml` blocks for `molb-sftp-send-to-agency-job` / `molb-sftp-receive-from-agency-job` and the Terragrunt variable names (username = GoBiz app clientId; sensitive values from molb-util `npm run generate-terragrunt-config`) | none |
| `python3 $S/cft_onboard.py apply <run> --repo <worktree> [--base origin/master] [--jira KEY]` | Puts the job settings into a molb-monorepo worktree on a new branch: adds only what is missing per enabled direction (the folder under the agency's `upload-folders` / `download-folders` next to the existing ones, or the whole `<CODE>:` block after the last agency), everything else byte for byte; re-reads the folder, parses the YAML (PyYAML, else Ruby), checks the Terragrunt variables are set → `job-config/apply.json`, draft `commit-message.txt` + `mr-description.md` (changes described against `--base`; the Jira key is kept for re-runs). Idempotent | 0 ready / nothing to change · 2 refused or a problem · 3 Terragrunt values missing (not ready to commit) |
| `python3 $S/cft_onboard.py deploy-check --repo <monorepo> --image <image now in the env> [--job send\|receive] [--base origin/master]` | Before a deploy: is the running image (its tag ends with the commit) on the base branch? A merged-result commit that no longer exists is traced to the branch named in the tag. Lists the job's commits the deploy would remove | 0 safe · 2 commit or branch not found (fetch) · 4 someone's unmerged changes would be removed |
| `python3 $S/cft_onboard.py mr <run> --url <MR URL> [--branch B] [--commit SHA]` | Records the job settings merge request on the Step 9 row: `🔀 merge request open` (still 👉 now) until `done`; `done` keeps the link, branch and commit | none |
| `python3 $S/cft_handover.py build <run> [--agency-key-file FILE] [--clipboard] [--force]` | Step 10 zip (KEY 3's public key: `keys/<KEY 3>.asc` from its create, else `--agency-key-file`): decrypts the one-time secret in memory, writes the form's credentials file (+ the agency's PGP public key when the form has one) into a 0700 temp folder, `zip -e` through expect (password from an env var, never on a command line), checks it (every field, opens with the password, a wrong one refused), deletes the temp folder → `<run>/handover/<zip>` (0600) + `handover.json` (no secrets); password → `<key folder>/zip-password.<zip>.txt` (0600). Exit 2: secret made by a person, key not on this machine, zip already there (`--force`) or already attached | none (unsandboxed: key under ~, pty) |
| `python3 $S/cft_handover.py preview <run> [--accept-open REASON]` · `attach <run> --issue KEY [--update] [--accept-open REASON]` · `password <run> [--clipboard]` | `preview`: the Step 8 checks (as `cft_evidence.py checks`), `Ready to post: yes / NO`, the files and the comment text · `attach`: **gate first** (no network) — every Step 8 check that can be done before the hand-over (`g2a-upload`, `g2a-cft-logs`) must be ✅ verified; one open or failed → refused, exit 2, with how to close it; `--accept-open REASON` only on the developer's explicit decision (the comment then lists those checks as not verified, with the reason). Then one upload of the zip to the Jira card, then of the blurred `.png` of each verified check (never `raw/`, `.mp4`, `.cast`, `.txt`, `.html`), each checked as listed (same name + size there → skipped; other size → refused before any upload; zip changed since `build` → refused), then one comment that links the zip, names the file and fields (no values), says the password is sent separately, shows each verified check (`# *Verified* — <check>` + `!<id>.png\|width=720!` + caption) and asks the agency to confirm the checks that need these account details (webhook, download / upload) (marker line `cft hand-over <zip>`: there with the same text → not posted again; with other text, e.g. the test evidence came later → left as it is unless `--update`, which edits it in place and keeps the old text in `handover/comment-<id>.<UTC>.bak.json`) → `handover.json` (`evidence`: file + attachment ID; `test`: each check's state; `accepted_open`) · prints the password (only on the developer's ask) or copies it | none · Jira (`JIRA_*`) · none |
| `python3 $S/cft_onboard.py report <run> --out <run>/run-report.md` | Request summary, call results and IDs, steps left for a person, the **evidence log**, where the encrypted secrets are, next actions | none |
| `python3 $S/cft_evidence.py capture <run> --row N --id ID --title T [--secret-file F]... [--mask RE]... -- CMD...` | Runs a verification command in a pseudo-terminal (unsandboxed) and keeps only its **redacted** output with real timing → `evidence/<id>.cast` + `.txt`; refuses and keeps nothing when a `--secret-file` value is still in the transcript; exit = the command's | the command's |
| `python3 $S/cft_evidence.py import <run> --row N --id ID --title T --from FILE [--at UTC]` | Same for output captured earlier (no timing: screenshot only) | none |
| `python3 $S/cft_evidence.py render <run> --id ID --verdict pass\|fail\|partial --caption TEXT [--highlight RE] [--covers K,..] [--from OLD]` | Evidence card `evidence/html/<id>.html` (banner, plan row, when, exit, command, **Proves** line per covered check, output with result lines highlighted, redacted spans as blurred chips that hold no data) + `<id>-replay.html` for a timed capture. `--covers`: the Step 8 checks it proves (verdict `pass` or `fail`; with `partial` refused). `--from OLD`: the capture OLD shown again under the new `--id` (new verdict / covers; OLD stays) | none |
| `. $S/evidence.sh <run>` → `ev_shot ID`, `ev_record ID`, `ev_close` | agent-browser (own headless session) → `evidence/<id>.png` (card) and `evidence/<id>.mp4` (replay, trimmed by qa-evidence-testing `trim_recording.py`) | none (local files) |
| `python3 $S/cft_evidence.py blur <run> --row N --id ID --title T --caption TEXT --verdict V --src FILE (--box X,Y,W,H[,T0-T1]... \| --none WHY) [--covers K,..]` | A person's portal screenshot / screen recording: strong box blur over each box (ffmpeg) → `evidence/<id>.png\|.mp4`; the original moves to `evidence/raw/`; `--covers` as for `render` | none |
| `python3 $S/cft_evidence.py checks <run>` | The Step 8 checks (what **fully verified** means, from the request: per enabled direction, the webhook, the protocol): ✅ verified (by which evidence) · ❌ failed · 👉 open — do it before the hand-over · ⏳ after the hand-over (agency); then **how to close** each open one, and Step 8 evidence that names no check yet with the command to show it again with `--covers`. Also in `run-report.md` | none |
| `python3 $S/cft_evidence.py list <run>` · `jira <run> --issue KEY --out <run>/evidence/jira-comment.json` · `clean-raw <run>` | The log as a table · a qa-evidence-comment manifest (one section per plan row, `CHECK` panels) for its audit gate and publish · deletes the unblurred originals | none |

Exit codes: 0 ok · 1 refused, usage or runner error · 2 form problems (`check`) · 3 CFT answered with an error (recorded).

Calls need **unsandboxed** execution (AWS SSO cache, network). AWS SSO expired → `aws sso login --profile staging` (aws-access skill, Login).

## Procedure

1. **Check**: `cft_onboard.py check`. Exit 2 → show the problem list, stop; nothing was written.
2. **Plan**: `cft_onboard.py plan` → show the progress view (`status`): where the run is (✅ Done · 👉 Now · ▶️ Also ready · ⏳ Waiting · ⛔ Blocked), then one table in run order (`run-plan.json` `order`) with **Status**, **Who** (🤖 agent / 👤 person) and **Still needed** per row. Plan mode: no call before the developer's go.
   Portal forms (per step, labels as in the guide): where (CFT portal → menu → Project Selection → button), a Field | Value table (Key Name, Key Type, Encryption Standard, Key Tags, Public Key; Webhook Name, URL, Password, Zone; for a create: the portal check and what the create sends), then the steps (Submit, copy the ID, test commands, zip). A form for an ID already recorded is dropped; recorded IDs fill the values that need them (Client Id, SFTP username). Secrets are never values: the webhook password and client secret say where to get them.
   Status rules: a create waits for the rows that record the IDs it needs; Step 8 (test), Step 9 (job settings) and Step 10 (hand-over) wait for every create; 👉 Now is the first row in plan order that can start. Show the view again after every step (`record` and `done` print it; `status` after a create or a reconcile).
3. **Reach**: `cft_call.py selftest`, then `health` (no token; 404 → set `CFT_<ENV>_API_PREFIX`, see Constants).
3a. **Already in CFT?** Ask the developer whether the agency already has applications or workflows in CFT on this env (the API cannot list). Yes → `read-app` / `read-workflow` each ID they give → `reconcile` → ask each open question with its options and side effects → `reconcile --answer QUESTION=OPTION` until none is open → show the suggested next steps; the rewritten plan reuses what exists and holds every create until then. A protocol or zone change asks `agency_app`: `replace` (a person edits the same app in the portal), `parallel` (second channel named like a team, its own workflows, extra job folders) or `keep` (form wrong: stops the run). Never answer it for the developer; the agency decides.
4. **Approve and create**, in plan order (apps, keys, then workflows): show the step's body (a key's `publicKey` as its file, never pasted), then ask whether it is already in the portal (the API has no list operation). Not there → that answer is the yes → `create "<step>" --write`; already there → `record` its ID instead. Webhooks and steps marked ⛔ are done by a person first (portal), then `record`ed before the dependent create. After a Sender key create, tell the developer its NEXT line (the PGP key ID tag in the portal). Pace calls: 50 per 2 minutes per source IP.
5. Stop on the first error; never retry a create on your own.
6. **Job settings** (the agent opens the merge request): `git fetch origin master` → `reconcile --repo` (agency already in CFT) + `config` → the developer gives the team prefix → `git worktree add -b <team>/chore/<card>-<agency app>-cft-<env> <workspace>/.worktrees/<CARD>-<agency app>-cft-<env> origin/master` → `apply` (exit 3: the developer pastes the molb-util KMS values into the worktree's `terragrunt.hcl`, then `apply` again) → commit the listed files, push, merge request (monorepo `skills/gitlab-branch-stage-push-mr`) → share the link → `mr` → merge (people) → `deploy-check` against the running image → deploy (the developer, or the agent after explicit permission) → `done` (optional OpenSearch evidence of the job's next transfer).
7. **Person steps**: the developer says a step without an ID is done → `done --row N` (`--skip --note WHY` when not needed). The Step 8 form's 🤖 line offers the test to the agent; it runs only after the developer's explicit permission to decrypt the credentials (Safety), and `done --row N --note` says what was verified (upload + listing) and what stays open (portal Logs, the agency's check). After the test: `cft_evidence.py checks <run>` → for each 👉 open check show its **how** and ask the developer for it (the portal Logs screenshot of the test file → `blur … --covers g2a-cft-logs`), until every check that can be done before the hand-over is ✅.
7a. **Hand-over** (Step 10, the agent builds it after the explicit permission): `cft_handover.py build <run> --clipboard` → `preview <run>` (checks, ready or not, comment text + files; `Ready to post: NO` → guide the developer through the open checks first, never post `partly verified`) → the developer's yes for Jira → `attach <run> --issue KEY` (zip + Step 8 test screenshots + comment; `--update` after its own yes when the comment is already there with older text) → the password to the developer (clipboard; in the chat only if asked) → they send it over Slack (and the curl guide link for HTTPS) → `done --row N --note "zip attached to KEY (attachment <id>); password sent over Slack by <who>"`.
8. **Report**: `report` → `run-report.md` in the ticket folder is the run's record (starts with the progress view; **Evidence** lists every verification).

## Evidence (verification log)

Like qa-evidence-testing: every verification of a run is kept as a screenshot (+ a recording when it has timing), tied to its plan row, with critical data blurred. Evidence id `V<row>-<what>` (`V7-sftp-upload`, `V2-read-app`); never overwritten — a redo gets `-v2`.

| Verification | Who | Evidence |
|---|---|---|
| CFT Admin API reads and creates (`read-app`, `read-workflow`, `create`, `health`) | agent | `capture … -- python3 $S/cft_call.py …` → `render` → `ev_shot` (+ `ev_record`) |
| Step 8 test (SFTP connect, upload / download, listing) | agent, after the explicit permission | `capture --secret-file <each decrypted file> -- expect …` → `render --highlight 'Uploading\|100%\|<test file>'` → `ev_shot` + `ev_record` |
| A person's portal work (keys, webhooks, Logs status of the test file, an existing app) | person: screenshot or screen recording | `blur --box …` over every critical region → view the result; the Logs of the test file: `--covers g2a-cft-logs` (File Status `FileClean`; encrypted: Decrypt and Encrypt Status `Success`) |
| Job settings merge request | agent | `apply` output + `git diff` in the reply; the MR link on the row (`mr`) |
| Job settings deploy (the job's next transfer to the new folder) | agent (OpenSearch, read-only) or person | `capture … -- <opensearch-logs query>` → `render` → `ev_shot`; a person's screenshot → `blur`; or `⏭` with the reason |
| Hand-over zip | agent | `build` checks (in `handover.json`: fields, password, wrong password refused) + the attachment and comment IDs from `attach`; the hand-over comment also shows the blurred Step 8 test screenshot(s), so the agency sees the GoBiz side works; never a screenshot of the zip's content |
| Agency confirmation | agency | screenshot → `blur`, or `⏭` with the reason in the caption |

- **Critical data, always blurred / redacted**: private keys and key blocks, passwords and one-time secrets, client secrets, tokens (`Bearer`, JWT), AWS keys, KMS ciphertexts, PGP / SSH public key blobs, long base64, emails, NRIC, every value of a `--secret-file`. IDs, names, folder names, hostnames and timestamps stay readable (they are what the evidence proves)
- Terminal output is redacted **before** anything is written: the raw output exists only in memory; the cards show a blurred chip with the kind (`password`, `private-key`), never the value under a blur
- A person's screenshot: open it, find every critical region (email of the logged-in user, key contents, client secret, password fields, other agencies' items), `blur` each, then open the blurred file and check none is readable; `--none WHY` only when nothing on it is critical. The original stays in `evidence/raw/` until `clean-raw`, never attached
- Recordings of terminal checks are replays of the captured output at its own timing (pauses over 0.8 s shortened), not screen captures: the caption says so; nothing is added
- Verdict per evidence: `pass` (shows what it claims), `partial` (shows part; the caption says what is still open), `fail`. For Step 8 a `partial` is not an end state: the test is a set of **checks** (`checks`), each proved by evidence that `--covers` it with `pass` — one fact per check, so an upload capture proves `g2a-upload` fully and the Logs screenshot proves `g2a-cft-logs`. **Fully verified** = every check ✅. The checks that need the agency's account details (its webhook, its download / upload) are ⏳ after the hand-over: the hand-over comment asks the agency for them; their confirmation → `blur --covers …`
- Never post a comment (hand-over or evidence) that says `partly verified` without first showing the open checks with their **how** and asking the developer to close them; post with open checks only on the developer's explicit decision with the reason (`--accept-open`)
- Jira: `jira` → qa-evidence-comment `audit-init` → open every image and a frame of every recording, fill `shows` + `ok` → `preview` → post only after the developer's yes. Only blurred `.png` / `.mp4` files are attached; `.cast`, `.txt`, `.html` and `raw/` never are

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
| `refused: CFT_<ENV>_API_PREFIX must look like /admin/v1` | the override has another form; nothing sent |
| `health` → `CFT 404` | wrong path prefix: try `CFT_<ENV>_API_PREFIX=/admin` (the December staging path) |
| `CFT 400 VALIDATION_ERROR` + field list | fix the form or the plan; nothing created |
| `CFT 422` + field list | CFT checked the values and refused them (for example a zone, missing SFTP credentials, a Rotate By or reminder date); nothing created |
| `CFT 404 NOT_FOUND` on a read | no item with that ID in this project (check the env and the ID) |
| `warning: CFT returned no clientSecret / sftpClientPassword` | the CFT engine issued none: get it from the portal (person) for Step 10 |
| `CFT 401` | token rejected: check `CFT_<ENV>_*` client settings |
| `CFT 403 PROJECT_ACCESS_DENIED` / `FORBIDDEN` | our client lacks the project or the Create role: ask the CFT team |
| `CFT 409 CONFLICT` | name exists in CFT: look up its ID in the portal and record it (or read it and run `reconcile`) |
| `reconcile`: `nothing in <run>/existing` | read each existing item first (`read-app` / `read-workflow`) |
| `reconcile`: `--answer X=Y: options are …` / `--set …: workflow names are 8-24 characters` | wrong option or name; nothing written |
| `reconcile`: `no workflow name for <channel> fits 8-24 characters` | `parallel` with a long team name: give one with `--set gobiz_to_agency=NAME` (and `agency_to_gobiz`); nothing written |
| `reconcile`: `note: answer X no longer applies` | an earlier answer removed that question; the answer is kept but unused |
| `CFT 429 QUOTA_EXCEEDED` / `RATE_LIMITED` | quota full (100 applications / 50 workflows per project: ask the CFT team to raise it) or rate limited (50 calls per 2 minutes per source IP): wait `Retry-After`; never retried automatically |
