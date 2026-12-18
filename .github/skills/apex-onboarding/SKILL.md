---
name: apex-onboarding
description: "The one APEX onboarding command for an agency licence card (MOLBLT \"[APEX][STG/PROD]\" cards, label apex-onboarding). Reads the card and checks it, then ALWAYS reads the Onboarding Portal (OP) DB first (PROD read-only, explicitly authorised for this task) to tell whether this is a new licence, new endpoints, an update or already configured. Asks each open question with its side effects (reuse an interceptor, change a path or base path), then enters plan mode: one ordered plan mapped to the card's Tech Notes steps that says which steps you do in the APEX portal / OP admin and which the agent does. After your go it runs the plan one step at a time with a progress view: create the APEX API, subscribe, bridge, record the gateway path, licence base path, Secrets Manager key + interceptor, OP common-API rows (JSON), OP re-check, then the connectivity-test verdict from the OP call log. Status Push (APIs exposed by GoBiz) steps and the golden-transaction hand-back comment come on request. Use when asked to onboard or update APEX for an agency, set up an APEX API, bridge APEX zones, subscribe to an agency API, grant an agency access, onboard an agency to Status Push, check an OP connectivity test, or work a card like MOLBLT-7824 / MOLBLT-7959."
argument-hint: "Jira key (or card URL) [+ env if the card does not say it]"
metadata:
  category: operations
  tier: advanced
  status: active
  invocation: explicit
---

# APEX Onboarding

**Input**: Jira key → **Output**: `<DOCS_DIR>/apex-run-<env>/`: `card.txt`, `request.json`, `db-cache/` (SQL, CSV, meta), `reconcile.md`, `op-rows.json`, `run-plan.md` (progress view, the live checklist), `progress.json`, `inputs.json`, `verify/verify-<n>.json`.

Load **docs-folder**, **jira-ticket** (card, comment), **postgres-query** (OP + licence DB reads), **investigate-apex** (failures). `S=.github/skills/apex-onboarding/scripts`, `A="python3 $S/apex_onboard.py"`. The script is offline: the agent fetches the card and the DB, the script checks, compares and plans. Full guide: Confluence BIZSG "APEX: Onboarding(Text)" (id 2849867662, `get-page.sh`); canonical: MOLB/L1T "APEX Portal Common guides".

| Who | Does |
|---|---|
| 🤖 agent | card fetch + `check`, the OP DB read (mandatory, every run), `reconcile` (change type, create / update / done per endpoint), plan, `record` of values you read in the APEX portal, the OP re-check and the connectivity-test verdict (`verify`), the Status Push key read after your yes, the hand-back comment after your yes |
| 👤 you | answers to the questions, every APEX portal step (create API, subscribe, bridge, grant), every OP admin edit (licence base path, interceptor, API rows), the Secrets Manager key, running the OP connectivity test, the key ZIP + password for Status Push, who to tag |

## Phase 1 — Intake

- CALL: DOCS_FOLDER(REQUEST, TICKET=<Jira key>) → DOCS_DIR; `RUN=<DOCS_DIR>/apex-run-<env>`
- `bash .github/skills/jira-ticket/scripts/get-issue.sh --issue-key <KEY> --no-comments > $RUN/card.txt` (unsandboxed: in the sandbox the proxy breaks TLS, `curl: (60)` / HTTP 000 is a sandbox block, not a Jira failure; real error → STOP with it). The card holds contact emails: never quote them
- `$A check $RUN/card.txt --env <stg|prod> --out $RUN` (env from the card title `[STG]` / `[PROD]`; never default to prod)
  - exit 2 → show the problems. Values the card does not have (free-text update cards such as MOLBLT-7979, licence ID TBC, scenario "Check with PMs") come from the user or the PM, never guessed → re-run with `--endpoint TYPE=URL`, `--licence-id N`, `--scenario 1-4`, `--header NAME` / `--no-headers`
  - exit 0 → EMIT the summary (licence, agency, env, scenario + where it came from, endpoints, headers, Status Push) and every `WARNING` / `OPEN` line

## Phase 2 — OP state (mandatory, every run)

No plan, no JSON, no step without OP rows fetched **this run**: the DB tells whether each endpoint is created, updated or already done, and what the path pattern and interceptor shape are. Never from the card alone.

- **PROD consent** (PROD cards only): Claude Code's auto-mode classifier blocks PROD reads ("Production Reads") until the user consents in the chat; skill invocation and `allowed-tools` do not count, and even a local `grep`/`cat` of an `op-prod-*` cache can be blocked. Before the first PROD call (and before reading any `op-prod-*` cache) ask once with AskUserQuestion: "Read PROD onboarding-portal for licence `<id>` (read-only, one session now + one per re-check you ask for)?" Yes → covers this card's PROD `op` reads for the session (quote it if the classifier asks). It never covers writes, other DBs (the licence DB read for Status Push asks again) or other licences. No / still denied → DB unreadable below
- `$A sql $RUN --kind state --out $RUN/db-cache/op-<env>-<licence id or name slug>.sql` → one session, one statement (PROD access alerts the team's Slack; no `check --connect` / `tables` / `describe` probes), unsandboxed (reads `~/.zshenv`):
  `source ~/.zshenv && export PATH=/opt/homebrew/bin:$PATH && python3 .github/skills/postgres-query/scripts/pg_query.py query --db op --env <env> --file <sql> --csv > <same name>.csv`
  then write `<same name>.meta` (db, env, query file, row count vs LIMIT 200, `fetched_at` UTC)
- Cache: reuse the CSV if <1 h old or from this session (say so). Fetch again only when the state may have changed (the user edited rows, "recheck"): say why, once
- 200 rows (= LIMIT) → cut off: narrow the agency rows (`l.l1t_licence_id >= <nearby id>` in the SQL) and say so. New agency (no `agency` rows, no own rows): the one extra fetch allowed is other agencies' rows of the same `common_api_type`, in one statement
- **DB unreadable** (denied, no VPN, no credentials) → STOP: "Not proposed: OP state not fetched" + the reason + the SQL file for the user to run; no plan, no JSON

## Phase 3 — Reconcile (what exists vs the card)

- `$A reconcile $RUN <csv>` → EMIT `reconcile.md`:
  - **change type**: `new-licence` (not in OP: the plan is "create the licence in OP", then Phase 2 again) · `new-endpoints` (licence there, zero API rows) · `update` (some rows missing or different) · `already-configured` (go to the test) · `status-push-only`
  - per endpoint: `create` · `update` (what differs: path, enabled, interceptor) · `done` · `unvalidated` (no path pattern in OP: excluded from the JSON); rows in OP but not on the card are left as they are (never delete without the PM)
  - licence base path: `done` · `required` · `update` · `needs-input` (backend URLs: the value is the gateway path of the APEX API the user creates; `record` it in Phase 5) · `done-unverified`
  - interceptor per static header: `done` (linked) · `reuse` · `new` (name, `AddFixedValue` arguments, Secrets Manager key) · `unvalidated` (no fetched `${MOLB_...}` row to copy the shape from)
  - the evidence of each value (db · env · query · sibling row) and the warnings (e.g. an invisible character in the OP licence name)
- LOOP: while `reconcile.json` `questions` is not empty → one AskUserQuestion per question: its `ask`; one option per `options` entry with **all** its `side_effects` as the description; recommended first only when marked → `$A reconcile $RUN <csv> --answer <id>=<key>` (answers are kept)
  - `header:<H>`: reuse the agency's interceptor (only when the agency confirms the value is the same) or a new one; another name → `--set interceptor:<H>=NAME`
  - `base_path` / `path:<TYPE>`: change OP to the card value or keep OP; a change moves live calls at once
- Never answer a question for the user; never drop a side effect

## Phase 4 — Plan mode (nothing changed yet)

- `$A plan $RUN` → show the **progress view** exactly as printed (summary ✅ Done · 👉 Now · ▶️ Also ready · ⏳ Waiting · ⛔ Blocked, the plan table, **How to do it** with the Field | Value forms of the rows to do now)
- The plan, by scenario (Tech Notes Step 1; the scenario **name** wins over its number):

| # | Scenario | When | APEX rows (Step 1) |
|---|---|---|---|
| 1 | GobizInternet-GobizIntranet | agency intranet, no own APEX | A create API (Intranet) → C bridge to Internet → B subscribe L1T → record the gateway path |
| 2 | GobizInternet | agency internet, no own APEX | A create API (Internet) → B subscribe L1T → record the gateway path |
| 3 | GobizInternet-AgencyIntranet | agency APEX on intranet | E subscribe to the agency API → Gobiz Internet API for the hop → record the gateway path |
| 4 | AgencyInternet | agency APEX on internet | E subscribe to the agency API (the card URL is already the gateway URL) |

  then the OP rows (Step 2 agency gateway URL if missing → **licence base path before the API rows** · Step 3 Secrets Manager key → interceptor · Step 2 API rows) → 🤖 OP re-check → Step 5 connectivity test → Status Push rows (Step 4, task I) when selected → hand-back (J)
- EMIT: change type, the plan, the open items for the agency (`run-plan.md` lists them), and: "APEX portal state (subscriptions, grants) cannot be read from here: you confirm each APEX step"
- STOP: ask "Start the run on <env>?" → no → end here (the plan stays in `$RUN`); yes → Phase 5

## Phase 5 — Run the plan (one 👉 row at a time)

- Every reply in this phase **starts** with `$A status $RUN` output (summary, table, How to do it), shown as printed, and ends with what you need from the user for 👉 Now (and the ▶️ rows they may do at the same time). Never describe progress in prose only
- LOOP: the 👉 Now row
  - 👤 APEX portal / OP admin / Secrets Manager row → the user does it with the form shown → the user says done → `$A done $RUN --row N [--note "<what>"]`; not needed → `--skip --note "<why>"`; set by mistake → `--undo`. Never mark a row the user has not confirmed
  - `Record the gateway path` (👤 → 🤖) → the user reads the APEX API's gateway path (after the agency's OP gateway URL) → `$A record $RUN --gateway-path /…` → re-reconciles and rewrites the plan (the licence base path row gets the value). A missing agency gateway URL (⛔) → `$A record $RUN --agency-base-url https://…`
  - `Re-check the OP config` (🤖) → `$A sql $RUN --kind verify --out $RUN/db-cache/op-<env>-<id>-verify-<n>.sql` → one session (covered by the PROD consent) → CSV next to it → `$A verify $RUN <csv>` → config ✅ closes the row; ❌ → show what differs, the user fixes it in OP, then check again
  - `OP connectivity test` (🤖 + 👤) → the user runs the test per row (OP admin → Common APIs → the row → Connectivity Test) and says "check" → the same verify fetch → `$A verify` → EMIT its table per endpoint (config, URL called, status, UTC time, masked body excerpt, verdict + action). All PASS closes the row
    - PASS = called URL equals the expected URL and 2xx or an agency business / validation error (expected on a test payload)
    - URL ≠ expected + 404 → OP config (usually the licence base path) → fix → re-test · 401/403 → subscription / access (B, E, F) · 526 → certificate (H) · other 5xx / timeout / 404 on the right URL → `investigate-apex`
    - optional: Postman with the L1T API key + JWT, then APEX Monitoring (Kibana) by correlation ID, inbound + outbound
  - row ⛔ → show what value it needs and who has it (usually the agency: open item)
- A step fails or the user stops → Phase 7 with what is done so far

## Phase 6 — Status Push (APIs exposed by GoBiz, task I) and hand-back (J)

- Status Push (`molb-l1t-status-push`; agency calls Gobiz on status change; replaces Status Update / Poll; **no OP API rows**). Guide: Confluence BIZSG "Status push onboarding guide for Devs" (id 2700351244), KT "Status Push KT" (2864383493), example MOLBLT-7558. The plan rows:
  - grant access (F): Publish > Manage APIs > `molb-l1t-status-push` > Access → the agency org from the card, **same zone only** (cross-zone breaks, MOLBLT-5541)
  - `x-gobiz-apikey`: needs licence + operation type in OP, form in Form Builder, ~5 min sync → ASK before the read (licence DB, its own consent; PROD: one session) → `SELECT gobiz_l1t_api_key FROM licence_metadata WHERE licence_id = '<id>';` → no row: check the config, wait for the next sync. **Never print the key**
  - share: password-protected ZIP attached to the card, password over a separate approved channel; never the key in Jira, email, Teams, Slack or Confluence
  - the agency subscribes its APEX app and runs the dev portal "Step 3: Test APEX Connection"
  - only for agencies moving off Status Update / Poll (the row appears when OP has those rows), after the agency's go-live: remove them from OP (keep a status-update table other licences share); MOLBLT-7645 must be in PROD first
  - a form can tick Status Update **and** Status Push: the agency says which; Status Update URLs then stay unconfigured (open item, MOLBLT-7845)
- Hand-back (J), only when the user asks and only after the connectivity test passed:
  1. the person to tag: `jira_request GET 200 "/rest/api/3/user/search?query=<url-encoded name>&maxResults=10"`; more than one match → AskUserQuestion with display names + accountIds, never pick one yourself
  2. draft: APEX enabled; licence base path set; N endpoints (names); the test result per endpoint (status, UTC time, "routing confirmed"); the ask: a golden transaction in <env>. No keys, secrets or personal data. Approval of the exact text and the person in one AskUserQuestion with the draft as the preview
  3. post as ADF (mention `{"type":"mention","attrs":{"id":"<accountId>","text":"@<Display Name>"}}`, ADF `table`) built by a small Python script into `$RUN/jira-comment-handback.json` (in the workspace, not `$TMPDIR`: the unsandboxed shell has another `$TMPDIR`) → unsandboxed `bash -c 'source ~/.zshenv 2>/dev/null; source .github/skills/jira-ticket/scripts/_http.sh && jira_request POST 201 "/rest/api/3/issue/<KEY>/comment" -H "Content-Type: application/json" --data-binary @<file>'` (under `bash -c`: sourcing `_http.sh` in zsh breaks `PATH`). Not retried: HTTP 000 from a local read error sent nothing (fix, retry once); any other error → read the card's comments before posting again
  4. report the comment id, time and the posting account → `$A done $RUN --row N --note "comment <id>"`

## Phase 7 — Report

- `$A status $RUN` → EMIT: the progress view, `run-plan.md` path, change type, the OP rows JSON **with the licence base path line next to it every time it is handed over** (`Set licence <id> APEX base path = <path>`: the JSON 404s without it), the open items for the agency, the evidence to attach (correlation ID, inbound/outbound log, the verify call-log row)
- No Jira / Confluence write unless the user asks (J only after its approval)

## Reference — APEX portal tasks

- **A. Create API** — banner "You are currently on" = right env + zone → Publish > Manage APIs > Create API > REST → name `molb-l1t-<agency>-<optional-ref>`, version `1.0.0` → OpenAPI 3.0.2 from the generic template: one `servers[0].url` = the agency's common base URL (another domain = another API); `paths` = the exact backend remainder per endpoint (the same as the OP API path), unused samples removed → Load, Lint (warnings OK), Backend base URL, submit → Draft with REST + JWT badges
- **B. Subscribe (L1T)** — API > Subscriptions > `l1t` > Subscribe (or from the application page), per API
- **C. Bridge (1)** — API > Relevant actions > Bridge to other zone → `[Bridge] <name>`, same spec → subscribe L1T in that zone; direction per the guide
- **D. Test** — OP connectivity test per API (writes `onboarding_portal_apicalllog`, read by `verify`) or Postman (L1T API key + JWT); then APEX Monitoring (Kibana) by correlation ID. A backend error still proves routing
- **E. Subscribe to the agency API (3, 4)** — the agency publishes and grants the Gobiz org first → Consume > Approved APIs > find by name > Subscriptions > `l1t` > Subscribe, every API. Empty list = access not granted
- **F. Grant agency access (agency → Gobiz)** — the agency's APEX Org ID/name; grant at org level, **matching zone only**; confirm via View application / View by Applications
- **G. Update an existing API** — the spec cannot change: Clone → change → subscribe → update the URL in OP → delete the old one. Backend URL only: edit in place, no downtime. Live API: Edit makes a draft copy; a spec change = new API, downtime, grant again. Confirm with the PM before the OP refresh
- **H. Certificates** — fetched at creation; backend URL change → install by hand (Manage trusted certs). Ask the agency for the ROOT cert (leaf ~1 yr). HTTP 526 = install the root. Published API: Edit to upload
- **Limits** — no path forwarding (list every endpoint) · static headers only (no dynamic / timestamp) · Draft works for the own org; Published is needed to share

## Reference — OP rules (from the OP code, onboarding-portal-service)

- Called URL = `agency.apex_cloud_base_url` + `licence.apex_cloud_licence_base_path` + `api.apex_cloud_api_url_path`. OP stores the **APEX gateway**, never the agency backend: the agency base URL host must be `public-stg.api.gov.sg` (non-prod) / `public.api.gov.sg` (prod), no trailing `/`; paths match `^(/[A-Za-z0-9_-]+)+$`
  - card URL on the APEX gateway (scenario 4) → it must equal the called URL exactly; base path = card URL − agency gateway URL − API path, the same for every endpoint (else open item)
  - card URL on another host (backend, `gw.int.api.gov.sg`; scenarios 1–3) → Gobiz's APEX API sits in front: base path = that API's gateway path (`record`), API path = the backend remainder
  - API path pattern from the licence's own rows, else the sibling whose pattern fits the card URLs (`/<action>`, `/<licence id>/<action>`); none → unvalidated, excluded
- One row per `(licence, common_api_type)`; `http_method` POST; `host_endpoint` APEX needs a path; `is_apex_enabled` true. Card label → type: CreateApplication `CREATE_APPLICATION` · Validate `VALIDATION` · StatusUpdate `STATUS_UPDATE` (`STATUS_POLL` separate) · Pre-populate `PRE_POPULATE` · CalculateFee `CALCULATE_FEE` · Payment `PAYMENT` · Withdraw `WITHDRAW` · Clarification `CREATE_APPLICATION_RFA`; other labels → `--endpoint` with a type from `Api.CommonApiType`, never guessed
- Interceptor `AddFixedValue`, arguments `"<Header>, ${MOLB_...}"`: the value is read from Secrets Manager `/staging/staging_common_l1t_apex_interceptors_sensitive` (dev/qa/stg) or `/production/prod_common_l1t_apex_interceptors_sensitive` (prod) by key name; the name must start with `MOLB_`. Print `arguments` only when `is_sensitive = false`
- Additional APIs (beyond the common ones) are OP `AdditionalApi` rows per agency (identifier `<AGENCY>_...`, request/response schema): not in the common-API JSON; open item

## Constraints

- OP state first: no plan, JSON or proposal before the Phase 2 fetch of this run; DB unreadable → stop with the SQL
- PROD: read-only, one session per fetch, after the chat consent; writes in OP / APEX are the user's, never the agent's
- Never guess a value the card does not give (licence ID, scenario, type, header, org): ask, or it is an open item for the agency
- Never answer a reconcile question for the user; one `--answer` per answer given
- Progress is shown, not told: from the plan on, each reply starts with `status`; `done` only after the user said so; never edit `progress.json`, `inputs.json` or `reconcile.json` by hand
- Never print or paste secrets: header values from FormSG, the Status Push key, tokens; mask personal data in call-log bodies (the script does)
- No agency-specific values in this skill
