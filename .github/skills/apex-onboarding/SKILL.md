---
name: apex-onboarding
description: "The one APEX onboarding command for an agency licence card (MOLBLT \"[APEX][STG/PROD]\" cards, label apex-onboarding). Reads the card and checks it, then ALWAYS reads the Onboarding Portal (OP) DB first (PROD read-only, explicitly authorised for this task) to tell whether this is a new licence, new endpoints, an update or already configured. Asks the open questions in one go with their side effects (change a live path or base path) and defaults the rest without asking (a new interceptor per licence, standard headers, re-checks), then enters plan mode: one ordered plan mapped to the card's Tech Notes steps that says which steps you do in the APEX portal / OP admin and which the agent does. After your go it runs the plan one step at a time with a progress view: create the APEX API, subscribe, bridge, record the gateway path, licence base path, Secrets Manager key + interceptor, OP common-API rows (JSON), OP re-check, then the connectivity-test verdict from the OP call log (investigate-apex on unclear results; routed agency errors become the ask in the hand-back). The other way round (APIs exposed by GoBiz, agency → GoBiz: Status Push, Licence Create Push, Licence Auto Renewal) reads the agency's calling zone, APEX org and app from the card and plans the grant in the right zone's portal, the x-gobiz-apikey read and share, the agency's subscribe + test with the View by Organizations / Applications checks, and the Status Update / Poll removal after go-live. The golden-transaction hand-back comment comes on request. Use when asked to onboard or update APEX for an agency, set up an APEX API, bridge APEX zones, subscribe to an agency API, grant an agency access, onboard an agency to Status Push, check an OP connectivity test, or work a card like MOLBLT-7824 / MOLBLT-7959."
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
| 🤖 agent | card fetch + `check`, the OP DB read (mandatory, every run), `reconcile` (change type, create / update / done per endpoint), plan, `record` of values you read in the APEX portal, the OP re-check and the connectivity-test verdict (`verify`, with investigate-apex on every unclear result), the Secrets Manager key when the secret is managed as code and you ask for it, the Status Push key read after your yes, the hand-back comment after your yes |
| 👤 you | answers to the questions, every APEX portal step (create API, subscribe, bridge, grant), every OP admin edit (licence base path, interceptor, API rows), the Secrets Manager key (or its value, once, when the agent does it), running the OP connectivity test, the key ZIP + password for Status Push, who to tag |

## Ask less: batching, defaults, standing permissions

- **Batch**: collect the questions open at a point (missing card values, reconcile questions, "start the run?") into **one** AskUserQuestion call (up to 4 questions per call); never one question per turn when they do not depend on each other
- **Given once = given**: a value in the user's messages counts as the answer: pasted FormSG fields, a pasted APEX details page (gateway URL, backend URL), "done #2 #3", "do it for me". Never ask again for something already given; read the paste before asking
- **Pasted secret** (a header value, a key): used once for the step that needs it (piped from a 0600 file under `$TMPDIR`, deleted after), never echoed, quoted, logged, put in the workspace, or asked for again. Say only "received, used, deleted"
- **Defaults without a question** (shown as a one-line note; the user may override):
  - a new interceptor + Secrets Manager key per licence (reconcile `default`): nothing shared, so no side effect; reuse an agency interceptor only when the user or agency says the value is the same
  - the interceptor **name** is an OP label (`<AGENCY>_<LIC>-<HEADER>`); the header the agency expects is set by `arguments` (`"<Header>, ${MOLB_...}"`, exactly as on the form). Show both: "OP label `X` · sends header `<Header>`"
  - Host / Accept / Content-Type listed as properties: not static headers (`check` WARNING)
  - STG: re-fetch the OP state / call log whenever the user says they changed OP or ran a test ("check", "updated", "done"); PROD: one fetch per consent
  - a verdict `UNCLEAR` → run investigate-apex on its correlation ID at once (read-only), then report
  - Jira user search with exactly one match → use it (it still appears in the approval preview)
- **Standing permission**: an instruction for later ("watch the MR and apply once merged", "post it after the test") is the permission for that action when its condition is met: no new ask, unless a check finds something new (extra diff in a plan, someone else's change, a failed check) → stop, show it, offer options
- **Always ask** (never defaulted): PROD consent; a change to a live base path or path (moves live calls); reusing an agency interceptor; the first commit / push / MR / apply / Jira post of the run unless the user already asked for it
- **Short replies**: in Phase 5 start with `$A status $RUN --brief` (summary + the forms to do now); the full plan table only on `plan`, when the user asks, and in the Phase 7 report

## Phase 1 — Intake

- CALL: DOCS_FOLDER(REQUEST, TICKET=<Jira key>) → DOCS_DIR; `RUN=<DOCS_DIR>/apex-run-<env>`
- `bash .github/skills/jira-ticket/scripts/get-issue.sh --issue-key <KEY> --no-comments > $RUN/card.txt` (unsandboxed: in the sandbox the proxy breaks TLS, `curl: (60)` / HTTP 000 is a sandbox block, not a Jira failure; real error → STOP with it). The card holds contact emails: never quote them
- `$A check $RUN/card.txt --env <stg|prod> --out $RUN` (env from the card title `[STG]` / `[PROD]`; never default to prod)
  - exit 2 → show the problems. Values the card does not have (free-text update cards such as MOLBLT-7979, licence ID TBC, scenario "Check with PMs") come from the user or the PM, never guessed → ask for all of them in one AskUserQuestion → re-run with `--endpoint TYPE=URL`, `--licence-id N`, `--scenario 1-4`, `--header NAME` / `--no-headers`
  - exit 0 → EMIT the summary (licence, agency, env, scenario + where it came from, endpoints, headers, Status Push), every `OPEN` line (needs someone) and the `WARNING` lines as notes (no question)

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
  - **change type**: `new-licence` (not in OP: the plan is "create the licence in OP", then Phase 2 again) · `new-endpoints` (licence there, zero API rows) · `update` (some rows missing or different) · `already-configured` (go to the test) · `status-push-only` · `gobiz-apis-only` (the last two: no endpoints on the card, Phase 6 only)
  - per endpoint: `create` · `update` (what differs: path, enabled, interceptor) · `done` · `unvalidated` (no path pattern in OP: excluded from the JSON); rows in OP but not on the card are left as they are (never delete without the PM)
  - licence base path: `done` · `required` · `update` · `needs-input` (backend URLs: the value is the gateway path of the APEX API the user creates; `record` it in Phase 5) · `done-unverified`
  - interceptor per static header: `done` (linked) · `reuse` · `new` (OP label, `AddFixedValue` arguments, Secrets Manager key; `(default)` when the agency has others for the same header) · `unvalidated` (no fetched `${MOLB_...}` row to copy the shape from)
  - the expected called URL per endpoint: any licence base path / API path split that gives it is right; OP's current base path is kept when it already gives every URL (no live call moves)
  - the evidence of each value (db · env · query · sibling row) and the warnings (e.g. an invisible character in the OP licence name)
- IF: `reconcile.json` `questions` not empty → **all of them in one AskUserQuestion** (up to 4 per call): each its `ask`; one option per `options` entry with **all** its `side_effects` as the description; recommended first only when marked → one `$A reconcile $RUN <csv> --answer <id>=<key> [--answer …]` with every answer (answers are kept); repeat only for follow-up questions
  - `header:<H>`: not asked (default new); `--answer header:<H>=reuse:NAME` only when the user / agency says the value is the same; another label → `--set interceptor:<H>=NAME`
  - `base_path` / `path:<TYPE>`: change OP to the card value or keep OP; a change moves live calls at once. Backend card URLs: if the APEX backend base URL was set without part of the backend path (so OP holds it), `record --backend-base-url` first — the question may then go away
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
- STOP: ask "Start the run on <env>?" (in the same AskUserQuestion as any question still open) → no → end here (the plan stays in `$RUN`); yes → Phase 5. The user already said to go ahead ("onboard it", "do it") → no ask, Phase 5

## Phase 5 — Run the plan (one 👉 row at a time)

- Every reply in this phase **starts** with `$A status $RUN --brief` output (summary + How to do it for the rows to do now), shown as printed, and ends with what you need from the user for 👉 Now (and the ▶️ rows they may do at the same time). The full table (`$A status $RUN`) only when the user asks. Never describe progress in prose only
- LOOP: the 👉 Now row
  - 👤 APEX portal / OP admin row → the user does it with the form shown → the user says done → `$A done $RUN --row N [N…] [--note "<what>"]` (several rows in one call; a row done before the rows it waits for is accepted and noted — say so once, no refusal); not needed → `--skip --note "<why>"`; set by mistake → `--undo`. Never mark a row the user has not confirmed. "I've updated / created it" → fetch and check (`verify`) in the same reply, no ask
  - `Secrets Manager key` → the user adds it, or asks the agent ("do it for me"): the secret managed as code (grep its name in the workspace's infra repos; none → the user adds it in the console) → the user pastes the value once (Ask less: pasted secret) → encrypt it the way the neighbouring keys are (same KMS alias, account, region; check by a decrypt round-trip hash, never the value) → add the key next to its neighbours, format check → branch + commit + push + MR (that ask counts for all three; the repo's hooks and MR skill apply) → MR link → after merge, the repo's apply path (CI job): **read the plan first** — only this key changes → apply (the user's earlier "apply once merged" is the permission); anything else changes (drift) → stop, show the extra diff and who made it (the git log / open MRs of the lines), and ask: apply anyway / wait for the owner / stop
  - `Record the gateway path` (👤 → 🤖) → the user reads (or pastes) the APEX API page → one `$A record $RUN --gateway-path /… [--backend-base-url https://…]` (the second when the backend base URL APEX calls, incl. the path of `servers[0].url`, is not the one in the create step) → re-reconciles and rewrites the plan (the licence base path row gets the value). A missing agency gateway URL (⛔) → `$A record $RUN --agency-base-url https://…`
  - `Re-check the OP config` (🤖) → `$A sql $RUN --kind verify --out $RUN/db-cache/op-<env>-<id>-verify-<n>.sql` → one session (covered by the PROD consent) → CSV next to it → `$A verify $RUN <csv>` → config ✅ closes the row (judged by the URL OP calls, so another valid split is ✅); ❌ → show what differs, the user fixes it in OP, then check again
  - `OP connectivity test` (🤖 + 👤) → the user runs the test per row (OP admin → Common APIs → the row → Connectivity Test) and says "check" → the same verify fetch → `$A verify` → EMIT its table per endpoint (config, URL called, status, UTC time, masked body excerpt, verdict + action). Every endpoint PASS or ROUTED closes the row
    - PASS = called URL equals the expected URL and 2xx or an agency business / validation error (expected on a test payload)
    - URL ≠ expected + 404 → OP config (usually the licence base path) → fix → re-test · 401/403 → subscription / access (B, E, F) · 526 → certificate (H)
    - UNCLEAR (5xx / timeout / 404 on the right URL) → investigate-apex on the correlation ID **at once** (no ask; read-only), compare the outbound (leg1) URL with the card URL:
      - leg1 URL has a doubled or missing backend path prefix → the APEX backend base URL and the OP paths both hold (or both lack) it: fix one side (APEX backend URL / `servers[0].url`, or the OP base path) → `record --backend-base-url` if APEX changed → re-test
      - the agency backend answered (leg1 status from the backend) → `$A verify $RUN <csv> --routed <TYPE>="<corr id>: agency <status>"` → ROUTED: routing proven, the agency's error is an open item for them (kept for that call; a new test is judged again)
      - not reached → the trace says why (Step 5 table of investigate-apex)
    - optional: Postman with the L1T API key + JWT, then APEX Monitoring (Kibana) by correlation ID, inbound + outbound
  - row ⛔ → show what value it needs and who has it (usually the agency: open item)
- A step fails or the user stops → Phase 7 with what is done so far

## Phase 6 — APIs exposed by GoBiz (the other way round: agency → GoBiz, task I) and hand-back (J)

The agency calls **our** APEX API, so nothing is created in APEX and there are **no OP API rows**: we grant the agency's org access to an existing GoBiz API, and the agency subscribes its own app. Guides: Confluence BIZSG "Status push onboarding guide for Devs" (id 2700351244) with its included page "Granting Agencies access to Gobiz exposed APIs" (id 2173831326), KT "Status Push KT" (2864383493), example MOLBLT-7558. A card can be both ways (APIs exposed to GoBiz + Status Push, often two cards for one licence): the two setups are separate (another APEX API, another subscriber, another key), only the licence in OP is shared; neither waits for the other.

- `check` reads from the card: the APIs exposed by GoBiz (`gobiz_apis`), the **calling zone**, and the agency's APEX org + app for that zone ("APEX Organization ID (Internet Zone)", "APEX Application ID (Internet Zone)", "APEX Intranet Org / App ID", older "APEX Org ID" / "APEX App ID") → the inbound setup:

| Calling zone | Inbound setup | APEX portal to log in to | Org to grant |
|---|---|---|---|
| Internet | AgencyInternet-GobizInternet | Internet | the agency's APEX **internet** org only |
| Intranet | AgencyIntranet-GobizIntranet-GobizInternet | Intranet | the agency's APEX **intranet** org only |

  - no calling zone or no org for it → open item for the agency (the grant row is ⛔ until then); an org for the other zone only → open item (a grant to another zone's org breaks, MOLBLT-5541)
- Change type with no endpoints on the card: `status-push-only` · `gobiz-apis-only` (Licence Create Push / Auto Renewal / SFA proxy without Status Push)
- The plan rows (in this order; the guide: look through every step before asking the agency to subscribe, in case a key must go with it):
  1. **grant access (F)**, every selected API in one row: banner = env · calling zone → Publish > Manage APIs > search the API (`molb-l1t-status-push`, `molb-l1t-licence-create-push`, `molb-l1t-licence-auto-renewal`, `molb-sfa-proxy`) > Access > Grant access to organization → the org for the calling zone → Grant Access → check: the org appears under **View by Organizations**. For the APIs other than Status Push only the grant is in the plan; the rest of their onboarding is an open item (follow the card's guide link)
  2. Status Push only — **`x-gobiz-apikey`**: needs licence + operation type in OP, form in Form Builder, ~5 min sync → ASK before the read (licence DB, its own consent; PROD: one session) → `SELECT gobiz_l1t_api_key FROM licence_metadata WHERE licence_id = '<id>';` → no row: check the licence, operation type and Form Builder form, wait for the next sync. **Never print the key**; say only whether a row exists
  3. Status Push only — **share**: the key in a password-protected ZIP to the manager or authorised person the user names, for onward sharing with the agency; the password over a separate approved channel; never the key in Jira, email, Teams, Slack or documentation
  4. **the agency subscribes and tests** (after 1 and 3): the agency subscribes its APEX app (the app ID from the card) to the API; Status Push: dev portal "Step 3: Test APEX Connection" (`https://developer.gobusiness.io/docs/guides/apis-exposed-by-gobiz/status-push/getting-started#step-3-test-apex-connection`) → check: the agency app name + ID appear under **View by Applications** (the API's Access tab)
  5. only for agencies moving off Status Update / Poll (the row appears when OP has those rows), **after the agency's Status Push go-live date, never before**: remove the Status Update / Poll rows from OP; Status Update may also need removing from the status-update **DynamoDB** table, but not when the endpoint is shared with other licences the agency keeps on Status Update / Poll; MOLBLT-7645 must be in PROD first
- a form can tick Status Update **and** Status Push: the agency says which; Status Update URLs then stay unconfigured (open item, MOLBLT-7845)
- APEX portal grants and subscriptions cannot be read from here: the user confirms rows 1 and 4 (View by Organizations / View by Applications)
- Hand-back (J), only when the user asks and only after every endpoint is PASS or ROUTED:
  1. the person to tag: `jira_request GET 200 "/rest/api/3/user/search?query=<url-encoded name>&maxResults=10"`; exactly one active match → use it; more than one → put the choice (display names + accountIds) in the same AskUserQuestion as the draft approval, never pick one yourself
  2. draft (short): APEX enabled; licence base path set; N endpoints (names); the test result per endpoint (status, UTC time, "routing confirmed"); the ask: the ROUTED endpoints' agency errors (status, UTC time, correlation ID) and a golden transaction in <env>. No keys, secrets or personal data. Approval of the exact text and the person in one AskUserQuestion with the draft as the preview
  3. post as ADF (mention `{"type":"mention","attrs":{"id":"<accountId>","text":"@<Display Name>"}}`, ADF `table`) built by a small Python script into `$RUN/jira-comment-handback.json` (in the workspace, not `$TMPDIR`: the unsandboxed shell has another `$TMPDIR`) → unsandboxed `bash -c 'source ~/.zshenv 2>/dev/null; source .github/skills/jira-ticket/scripts/_http.sh && jira_request POST 201 "/rest/api/3/issue/<KEY>/comment" -H "Content-Type: application/json" --data-binary @<file>'` (under `bash -c`: sourcing `_http.sh` in zsh breaks `PATH`). Not retried: HTTP 000 from a local read error sent nothing (fix, retry once); any other error → read the card's comments before posting again
  4. report the comment id, time and the posting account → `$A done $RUN --row N --note "comment <id>"`

## Phase 7 — Report

- `$A status $RUN` → EMIT: the progress view, `run-plan.md` path, change type, the OP rows JSON **with the licence base path line next to it every time it is handed over** (`Set licence <id> APEX base path = <path>`: the JSON 404s without it), the open items for the agency, the evidence to attach (correlation ID, inbound/outbound log, the verify call-log row)
- No Jira / Confluence write unless the user asks (J only after its approval)

## Reference — APEX portal tasks

- **A. Create API** — banner "You are currently on" = right env + zone → Publish > Manage APIs > Create API > REST → name `molb-l1t-<agency>-<optional-ref>`, version `1.0.0` → OpenAPI 3.0.2 from the generic template: one `servers[0].url` = the agency's common base URL (another domain = another API); `paths` = the exact backend remainder per endpoint (the same as the OP API path), or one catch-all `/{path:.+|}` that forwards any path, unused samples removed → Load, Lint (warnings OK), Backend base URL, submit → Draft with REST + JWT badges
  - outbound URL = the backend base URL APEX uses (the Backend base URL, with the path of `servers[0].url` added) + the request path after the gateway path. The backend path prefix belongs in **one** place: in that backend base URL (OP paths without it, the default plan) or in the OP paths (backend base URL without it → `record --backend-base-url`). In both → doubled (`/v1/v1/…`, 404); in neither → missing
- **B. Subscribe (L1T)** — API > Subscriptions > `l1t` > Subscribe (or from the application page), per API
- **C. Bridge (1)** — API > Relevant actions > Bridge to other zone → `[Bridge] <name>`, same spec → subscribe L1T in that zone; direction per the guide
- **D. Test** — OP connectivity test per API (writes `onboarding_portal_apicalllog`, read by `verify`) or Postman (L1T API key + JWT); then APEX Monitoring (Kibana) by correlation ID. A backend error still proves routing
- **E. Subscribe to the agency API (3, 4)** — the agency publishes and grants the Gobiz org first → Consume > Approved APIs > find by name > Subscriptions > `l1t` > Subscribe, every API. Empty list = access not granted
- **F. Grant agency access (agency → Gobiz)** — log in to the APEX portal of the calling zone (Internet for AgencyInternet-GobizInternet, Intranet for AgencyIntranet-GobizIntranet-GobizInternet) → Publish > Manage APIs > search the GoBiz API > Access > Grant access to organization → the agency's org **of that zone only** → Grant Access → the org appears under View by Organizations; after the agency subscribes, its app name + ID appear under View by Applications (Phase 6)
- **G. Update an existing API** — the spec cannot change: Clone → change → subscribe → update the URL in OP → delete the old one. Backend URL only: edit in place, no downtime. Live API: Edit makes a draft copy; a spec change = new API, downtime, grant again. Confirm with the PM before the OP refresh
- **H. Certificates** — fetched at creation; backend URL change → install by hand (Manage trusted certs). Ask the agency for the ROOT cert (leaf ~1 yr). HTTP 526 = install the root. Published API: Edit to upload
- **Limits** — path forwarding only with a catch-all path (else list every endpoint) · static headers only (no dynamic / timestamp) · Draft works for the own org; Published is needed to share

## Reference — OP rules (from the OP code, onboarding-portal-service)

- Called URL = `agency.apex_cloud_base_url` + `licence.apex_cloud_licence_base_path` + `api.apex_cloud_api_url_path`. OP stores the **APEX gateway**, never the agency backend: the agency base URL host must be `public-stg.api.gov.sg` (non-prod) / `public.api.gov.sg` (prod), no trailing `/`; paths match `^(/[A-Za-z0-9_-]+)+$`
  - card URL on the APEX gateway (scenario 4) → it must equal the called URL exactly; base path = card URL − agency gateway URL − API path, the same for every endpoint (else open item)
  - card URL on another host (backend, `gw.int.api.gov.sg`; scenarios 1–3) → Gobiz's APEX API sits in front: base path = that API's gateway path (`record`), API path = the backend remainder (card URL − the backend base URL APEX uses)
  - only the sum counts: licence base path + API path = the expected route. Any split works the same; reconcile keeps OP's current base path when it already gives every route (moves fewer live rows) and `verify` judges the composed URL
  - API path pattern from the licence's own rows, else the sibling whose pattern fits the card URLs (`/<action>`, `/<licence id>/<action>`); none → unvalidated, excluded (unless OP's base path already fits the route)
- One row per `(licence, common_api_type)`; `http_method` POST; `host_endpoint` APEX needs a path; `is_apex_enabled` true. Card label → type: CreateApplication `CREATE_APPLICATION` · Validate `VALIDATION` · StatusUpdate `STATUS_UPDATE` (`STATUS_POLL` separate) · Pre-populate `PRE_POPULATE` · CalculateFee `CALCULATE_FEE` · Payment `PAYMENT` · Withdraw `WITHDRAW` · Clarification `CREATE_APPLICATION_RFA`; other labels → `--endpoint` with a type from `Api.CommonApiType`, never guessed
- Interceptor `AddFixedValue`, arguments `"<Header>, ${MOLB_...}"`: the value is read from Secrets Manager `/staging/staging_common_l1t_apex_interceptors_sensitive` (dev/qa/stg) or `/production/prod_common_l1t_apex_interceptors_sensitive` (prod) by key name; the name must start with `MOLB_`. Print `arguments` only when `is_sensitive = false`
- Additional APIs (beyond the common ones) are OP `AdditionalApi` rows per agency (identifier `<AGENCY>_...`, request/response schema): not in the common-API JSON; open item

## Constraints

- OP state first: no plan, JSON or proposal before the Phase 2 fetch of this run; DB unreadable → stop with the SQL
- PROD: read-only, one session per fetch, after the chat consent; writes in OP / APEX are the user's, never the agent's
- Never guess a value the card does not give (licence ID, scenario, type, header, org): ask, or it is an open item for the agency
- Never answer a reconcile question for the user; one `--answer` per answer given. The defaults in "Ask less" are not answers: they are choices with no side effect, shown as notes
- Ask once, batched; never ask again for a value or permission already given in this run
- Progress is shown, not told: from the plan on, each reply starts with `status --brief`; `done` only after the user said so; never edit `progress.json`, `inputs.json` or `reconcile.json` by hand; `--routed` only with the correlation ID whose APEX trace shows the backend's answer
- Never print or paste secrets: header values from FormSG, the Status Push key, tokens; mask personal data in call-log bodies (the script does)
- No agency-specific values in this skill
