---
name: apex-onboarding
description: Configure or update APEX (API Portal v2) for an agency licence onboarding card (MOLBLT "[APEX][STG/PROD]" cards, label apex-onboarding). Reads the card, picks the scenario, validates against Onboarding Portal (OP) DB state (PROD read-only, explicitly authorised for this task), and produces a step-by-step APEX checklist (create API, subscribe, bridge, test, grant access, update), OP common-API row JSON, connectivity-test verification from the OP call log, and the hand-back comment asking the agency for a golden transaction. Use when asked to onboard/update APEX for an agency, set up an APEX API, bridge APEX zones, subscribe to an agency API, grant an agency access, onboard an agency to Status Push (APIs exposed by GoBiz), check an OP connectivity test, or work a card like MOLBLT-7824.
metadata:
  category: operations
  tier: advanced
  status: active
  invocation: explicit
---

# APEX Onboarding

Card → concrete APEX task list. Guidance only: the user does portal clicks unless they say otherwise. Full guide: Confluence BIZSG "APEX: Onboarding(Text)" (id 2849867662; read via `jira-ticket` `get-page.sh`). Canonical: MOLB/L1T "APEX Portal Common guides".

## 1. Read the card

`bash .github/skills/jira-ticket/scripts/get-issue.sh --issue-key <KEY>` (IF fails → STOP with its error). Run it unsandboxed: in the sandbox the proxy breaks TLS (`curl: (60) self signed certificate in certificate chain`, HTTP 000), which is a sandbox block, not a Jira failure. Extract:

| Card field | Use |
|---|---|
| Environment | Staging / Production portal |
| APIs onboarding to / exposed to GoBiz | Gobiz → agency |
| APIs exposed by GoBiz (Status Push / LCP / Auto Renewal) | agency → Gobiz; Status Push → task **I** (not OP common API rows) |
| Server Zone · APEX setup | agency on Internet/Intranet; own APEX + zone? |
| APEX API name(s) | agency API to subscribe to |
| Endpoints (name + URL) | paths + base URL for spec |
| Static HTTP headers | Overrides tab / OP interceptors |
| API authentication / properties | outbound auth |
| Agency APEX Org / App ID | grant access |
| Tech Notes steps 1-5 | status tracker; scenario guide link |

Missing/contradictory values (auth fields disagree, no licence ID) → **open items for the agency**; never guess.

## 2. Pick the scenario

Gobiz → agency:

| # | Scenario | When | Gobiz does |
|---|---|---|---|
| 1 | GobizInternet-GobizIntranet | agency intranet, no own APEX | Create API (Intranet), bridge to Internet, subscribe L1T |
| 2 | GobizInternet | agency internet, no own APEX | Create API (Internet), subscribe L1T |
| 3 | GobizInternet-AgencyIntranet | agency APEX on intranet | subscribe to agency API; Gobiz Internet API for the hop |
| 4 | AgencyInternet | agency APEX on internet | subscribe to agency API only |

Agency → Gobiz (Status Push/LCP/LAR): publish Gobiz API in the agency's zone, grant access to the agency's APEX org in the **same zone**. Status Push → task **I**. Card's scenario guide link (Tech Notes) wins.

A card can need both directions (agency API for Validate/Pre-populate etc. **and** Status Push) → run 2b/A–H for the first and **I** for the second; the two are independent.

## 2b. Check current state (read-only, mandatory before proposing)

Every OP API row value (`apex_cloud_api_url_path`, base/path split, `interceptors` shape) must be validated against OP DB records fetched **this run**. Never derive from the card alone; never invent the `interceptors` format.

**PROD authorisation (this task only).** A PROD card needs read-only PROD `op` reads: the 2b fetch plus the 2c re-checks. Those reads are in scope for this skill and need no other justification. Claude Code's auto-mode classifier still blocks them ("Production Reads") until the user consents in the chat. Skill invocation alone is not enough, and frontmatter `allowed-tools` does not override the classifier. Even a local `grep`/`cat` of cached PROD results under `.docs/` can be blocked before consent.
- DO: before the first PROD call (and before reading any `op-prod-*` cache), ask once with AskUserQuestion: "Read PROD onboarding-portal for licence `<id>` (read-only, one session now + one per re-check you ask for)?"
- Yes → that consent covers this card's PROD `op` reads for the rest of the session. Don't ask again per query; quote it if the classifier asks.
- No, or still denied after consent → **DB unreadable** path below. Never retry in a loop, and never work around the denial.
- The consent is limited to read-only `op` access for this licence and its agency. It never covers writes, other DBs (the Status Push `licence` DB read in **I** needs its own ask) or other licences.

**Access** (`postgres-query` skill, db `op`, card's env; needs VPN; run unsandboxed because it reads `~/.zshenv`):
- **One PROD session, one statement** (PROD access alerts team Slack). No `check --connect`/`tables`/`describe` probes. Write the combined SQL below to `<DOCS_DIR>/db-cache/op-<env>-<licence id>.sql`, then run:
  `source ~/.zshenv && export PATH=/opt/homebrew/bin:$PATH && python3 .github/skills/postgres-query/scripts/pg_query.py query --db op --env <env> --file <sql> --csv > <DOCS_DIR>/db-cache/op-<env>-<licence id>.csv`
  Then write `op-<env>-<licence id>.meta` (db, env, query file, row count vs `LIMIT`, `fetched_at` UTC) and work from the CSV. Summarise it with a short `python3 -c` csv script, not by re-querying.
- **Cache first**: reuse that file if <1 h old or from this session (say so); agency/sibling patterns reusable ≤7 days.
- **Refetch** only if state may have changed (user created/edited rows, verifying a fix/test call log, "recheck") — state why, refetch once.
- **DB unreadable** (denied, no VPN, missing creds) → write "Not proposed: OP state not fetched" + reason + the SQL for the user to run; emit **no JSON**; never fall back to a card-derived guess.

Columns (no `describe` needed): `onboarding_portal_licence(id, l1t_licence_id, name, agency_id, apex_cloud_licence_base_path)` · `onboarding_portal_agency(id, short_name, apex_cloud_base_url, apex_cloud_enabled)` · `onboarding_portal_api(id, licence_id, common_api_type, http_method, host_endpoint, is_apex_enabled, apex_cloud_api_url_path)` · `onboarding_portal_api_interceptors(api_id, interceptor_id)` · `onboarding_portal_interceptor(id, name, header_type, arguments, is_sensitive)` · `onboarding_portal_apicalllog(api_id, url, status_code, response_body, created_at, common_api_type)`.

Combined statement — `src`: `own` = licence's rows, `agency` = same agency's licences (path patterns, siblings), `ic` = their interceptors. Narrow `agency` with `l.l1t_licence_id >= <nearby id>` if large. New agency (no `agency`, empty `own`): the one extra allowed fetch is other agencies' rows of the same `common_api_type`, planned into the next single statement, never a loop.

```sql
with target as (
  select l.id, l.agency_id from onboarding_portal_licence l
  where l.l1t_licence_id = <licence id>   -- or: l.name ilike '%<licence name>%'
), rows_ as (
  select case when l.id = (select id from target) then 'own' else 'agency' end as src,
         a.short_name, a.apex_cloud_base_url, a.apex_cloud_enabled,
         l.l1t_licence_id, l.name, l.apex_cloud_licence_base_path,
         api.id as api_id, api.common_api_type, api.http_method,
         api.host_endpoint, api.is_apex_enabled, api.apex_cloud_api_url_path
  from onboarding_portal_licence l
  join onboarding_portal_agency a on a.id = l.agency_id
  left join onboarding_portal_api api on api.licence_id = l.id
  where l.agency_id = (select agency_id from target)
    and (l.apex_cloud_licence_base_path is not null or l.id = (select id from target))  -- keep own row even when its base path is NULL
)
select src, short_name, apex_cloud_base_url, apex_cloud_enabled, l1t_licence_id,
       name, apex_cloud_licence_base_path, common_api_type, http_method,
       host_endpoint, is_apex_enabled, apex_cloud_api_url_path,
       null::text as ic_name, null::text as ic_header_type, null::text as ic_arguments
from rows_
union all
select 'ic', r.short_name, null, null, r.l1t_licence_id, null, null, r.common_api_type,
       null, null, null, null, i.name, i.header_type,
       case when i.is_sensitive then '<redacted>' else i.arguments::text end
from rows_ r
join onboarding_portal_api_interceptors ai on ai.api_id = r.api_id
join onboarding_portal_interceptor i on i.id = ai.interceptor_id
order by 1, l1t_licence_id, common_api_type
limit 200
```

Reading the result:

| Result | Meaning |
|---|---|
| no rows | licence not in OP → create the licence first |
| `own` row, empty `common_api_type` | licence exists, **zero API rows** → all endpoints Required |
| `own` row, empty `apex_cloud_licence_base_path` | licence base path **Required** (every call 404s without it) |
| row count = `LIMIT` | truncated → narrow `agency` and say so |

**Rules**
- OP stores the **APEX gateway** URL/path (`agency.apex_cloud_base_url`, `licence.apex_cloud_licence_base_path`), not the agency backend URL → never strip them from the card URL.
- **URL composition**: called URL = `agency.apex_cloud_base_url` + `licence.apex_cloud_licence_base_path` + `api.apex_cloud_api_url_path`, and it must **equal the card endpoint URL exactly**.
  - Licence base path = card URL minus the gateway URL minus the action suffix. It must be the same for every card endpoint; if the endpoints disagree → Mismatch → open item.
  - Validate its shape against siblings' `apex_cloud_licence_base_path`.
  - `apex_cloud_api_url_path`: take it from the licence's own rows' pattern, else from siblings'. Patterns vary by agency (e.g. `/<action>`, `/<licence id>/<action>`).
  - No sibling pattern → Unvalidated, excluded from JSON.
- Interceptors: reuse an existing one by name when its header matches the card; propose new only if none, copying `header_type`/`arguments` shape from a fetched row. Print `arguments` only when `is_sensitive = false`; never print card secrets.
- No licence row → licence must be created first (look up by name; "Licence ID: Not provided" ≠ absent). Zero API rows → all endpoints Required.
- Each proposed row cites evidence (db · env · query · excerpt); unsupported value → "Unvalidated", excluded from JSON.
- Card has no value for a check → skip and say so. APEX portal state (subscription, grants) can't be read here → user-verified items.

Compare to card → Required / Done / Mismatch:

| Item | Expected | OP column |
|---|---|---|
| Agency APEX gateway URL | exists, enabled (not card backend URL) | `agency.apex_cloud_base_url`, `apex_cloud_enabled = t` |
| Licence base path | exists (gateway path) | `licence.apex_cloud_licence_base_path` |
| API row per card endpoint | exists, path fits pattern | `api.apex_cloud_api_url_path`, `is_apex_enabled = t` |
| Static header interceptors | linked where needed | `api_interceptors` → `interceptor` |

Card endpoint → `common_api_type` (verified on PROD; unlisted → query distinct values, never guess):

| Card | Type |
|---|---|
| CreateApplication | `CREATE_APPLICATION` |
| Validate / Validation | `VALIDATION` |
| StatusUpdate | `STATUS_UPDATE` (`STATUS_POLL` separate) |
| Pre-populate | `PRE_POPULATE` |
| CalculateFee | `CALCULATE_FEE` |
| Payment | `PAYMENT` |
| Withdraw / WithdrawApplication | `WITHDRAW` |
| Clarification | `CREATE_APPLICATION_RFA` |

Required rows → JSON array (only after a successful fetch), one object per endpoint: `l1t_licence_id`, `interceptors` (names; `[]` unless static headers), `common_api_type`, `http_method` = `POST`, `host_endpoint` = `APEX`, `is_apex_enabled` = `true`, `apex_cloud_api_url_path` (leading `/`). Confirm `http_method`/`host_endpoint` from the siblings' rows, not from this default.

The licence base path is a licence field, not part of the API-row JSON. When it's Required, state it **next to the JSON every time it's handed over** (`Set licence <id> APEX base path = <path>`) and say that the JSON doesn't work without it. A user who pastes only the JSON will get a 404 on the test.

## 2c. Verify after the user configures or runs an OP connectivity test

Trigger: the user says they added/edited rows or ran a connectivity test ("check", "check again"). This is a refetch with a reason; one PROD session per check, covered by the 2b consent. Save as `op-<env>-<licence id>-verify[-n].csv`, keeping earlier runs as the before/after record.

```sql
with lic as (
  select l.id, l.apex_cloud_licence_base_path, a.apex_cloud_base_url, a.apex_cloud_enabled
  from onboarding_portal_licence l join onboarding_portal_agency a on a.id = l.agency_id
  where l.l1t_licence_id = <licence id>
), apis as (
  select api.id, api.common_api_type, api.http_method, api.host_endpoint, api.is_apex_enabled, api.apex_cloud_api_url_path
  from onboarding_portal_api api where api.licence_id = (select id from lic)
)
select 'lic' as src, null::text as common_api_type, apex_cloud_base_url as a, apex_cloud_licence_base_path as b,
       apex_cloud_enabled::text as c, null::text as d, null::text as e
from lic
union all
select 'api', common_api_type, http_method, host_endpoint, is_apex_enabled::text, apex_cloud_api_url_path,
       (select string_agg(i.name, '|') from onboarding_portal_api_interceptors ai
          join onboarding_portal_interceptor i on i.id = ai.interceptor_id where ai.api_id = apis.id)
from apis
union all
select * from (
  select 'log', c.common_api_type, c.url, c.status_code::text,
         to_char(c.created_at at time zone 'UTC','YYYY-MM-DD"T"HH24:MI:SS"Z"'), left(c.response_body::text, 600), null
  from onboarding_portal_apicalllog c
  where c.api_id in (select id from apis)
  order by c.created_at desc limit 10
) logs
order by 1, 2
```

Read the newest `log` row; compare its `url` with the card URL first:

| Log | Verdict | Action |
|---|---|---|
| `url` ≠ card URL (e.g. gateway + action with no licence path) + 404, empty body | OP config wrong: usually licence base path NULL | set the base path → re-test |
| `url` = card URL, 2xx, or an agency business/validation error body | **PASS**: routing works (a business error on an empty test payload is expected) | next endpoint or hand-back (**J**) |
| 401 / 403 from APEX | subscription or access not in place | **E** / **F** |
| 526 | certificate | **H** |
| other 5xx / timeout | unclear | `investigate-apex` |

Report per tested endpoint: config ✅/❌, URL called, status, `created_at`, a short body excerpt (mask personal data), verdict. Endpoints not tested yet → say so.

## 3. Steps per task

**A. Create API (1, 2)** — portal banner "You are currently on" = right env + zone → Publish > Manage APIs > Create API > REST → name `molb-l1t-<agency>-<optional-ref>`, version `1.0.0` → OpenAPI 3.0.2 from generic template: one `servers[0].url` = agency common base URL (different domain = separate API); `paths` = non-common remainder per card endpoint, kebab-case, unused samples removed → Load, Lint (warnings OK), Backend base URL, submit → Draft with REST + JWT badges.

**B. Subscribe (L1T)** — API > Subscriptions > `l1t` > Subscribe (or from the application page); per API.

**C. Bridge (1)** — API > Relevant actions > Bridge to other zone → `[Bridge] <name>`, same spec → subscribe to L1T in that zone; direction per guide.

**D. Test** — Either run the OP connectivity test per API (it writes `onboarding_portal_apicalllog` → verify with **2c**), or call it with Postman using the L1T API key + JWT. Then check APEX Monitoring (Kibana) by correlation ID, inbound + outbound logs. A backend error still proves routing. Failures → `investigate-apex` skill.

**E. Subscribe to agency API (3, 4)** — agency must publish + grant Gobiz org first → Consume > Approved APIs > find by name > Subscriptions > `l1t` > Subscribe, every API. Empty list = access not granted.

**F. Grant agency access (agency → Gobiz)** — needs agency APEX Org ID/name; grant at org level, **matching zone only** (cross-zone breaks, MOLBLT-5541); confirm via View application / View by Applications.

**G. Update existing API** — spec immutable: Clone → change → subscribe → update URL in Onboarding Portal → delete old. Backend URL only: edit in place, no downtime. Live API: Edit creates draft copy; spec change = new API, downtime, re-grant. Confirm with PM before Onboarding Portal refresh.

**H. Certificates** — auto-fetched at creation; backend URL change → install manually (Manage trusted certs). Ask agency for ROOT cert (leaf ~1 yr). HTTP 526 = install root. Published API: use Edit to upload.

**I. Status Push (agency → Gobiz, API `molb-l1t-status-push`)** — agency calls Gobiz when status changes; replaces Status Update / Status Poll (Gobiz polling the agency). Not a common API: **no OP API rows** for it. Guide: Confluence BIZSG "Status push onboarding guide for Devs" (id 2700351244), KT: "Status Push KT" (id 2864383493); example card MOLBLT-7558. Read the guide via `jira-ticket` `get-page.sh` if steps may have changed.

1. Grant access (see **F**): Publish > Manage APIs > `molb-l1t-status-push` > Access → agency org from the card, same zone.
2. Get `x-gobiz-apikey`: licence + operation type configured in OP, form exists in Form Builder, wait ~5 min for sync, then `SELECT gobiz_l1t_api_key FROM licence_metadata WHERE licence_id = '<LICENCE_ID>';` (licence DB, `postgres-query`; staging read OK, **PROD: one session, 1/task**). No row → recheck config, wait for next sync. Never print the key.
3. Share securely: password-protected ZIP attached to the card; password via a separate approved channel. Never paste the key into Jira/email/Teams/Slack/Confluence.
4. Tell the agency: subscribe its APEX app to `molb-l1t-status-push`, then connectivity test per the dev portal getting-started "Step 3: Test APEX Connection".
5. **Only for agencies migrating from Status Update/Poll**, after the agency's go-live date: remove the Status Update/Poll endpoint from OP (and the status-update DynamoDB table if needed; keep it if other licences share the endpoint). Do not decom before go-live. Confirm MOLBLT-7645 is deployed to PROD first (Status Push depended on a registered Status Update endpoint before it).

- Card wording can mislead (form may tick both Status Update **and** Status Push): if the agency says "Status Push", treat Status Update endpoint URLs on the card as ignored → open item for the agency to confirm, don't configure them (MOLBLT-7845).

**J. Hand back to the agency (golden transaction)** — only when the user asks, and only after a 2c PASS. Post a card comment tagging the person the user names (usually the PM), asking them to get the agency to run a golden transaction in the card's env.
1. Find the person: `jira_request GET 200 "/rest/api/3/user/search?query=<url-encoded name>&maxResults=10"`. More than one plausible match → AskUserQuestion with the display names + accountIds. Never pick one yourself.
2. Draft: APEX enabled; licence base path set; N endpoints configured (names); connectivity result per tested endpoint (status, UTC time, "routing confirmed"); the ask (golden transaction in <env>). Leave out keys, secrets and personal data. Get the user's approval of the exact text and the person to tag in one AskUserQuestion, with the draft as the preview.
3. Post: the body is ADF. The mention is `{"type":"mention","attrs":{"id":"<accountId>","text":"@<Display Name>"}}` and the table is ADF `table`/`tableRow`/`tableHeader`/`tableCell`. Build it with a small Python script, write it to `<DOCS_DIR>/jira-comment-<topic>.json`, then:
   `bash -c 'source ~/.zshenv 2>/dev/null; source .github/skills/jira-ticket/scripts/_http.sh && jira_request POST 201 "/rest/api/3/issue/<KEY>/comment" -H "Content-Type: application/json" --data-binary @<DOCS_DIR>/jira-comment-<topic>.json'` (unsandboxed)
   - The payload must be under the workspace, not `$TMPDIR`: the unsandboxed shell has a different `$TMPDIR`, so curl can't read the file and fails with HTTP 000 before sending.
   - Run under `bash -c`, never by sourcing `_http.sh` from zsh: its `local path` overwrites zsh's `$path`/`PATH`, and you get `command not found: curl`.
   - POST is not retried. An HTTP 000 from a local read error sent nothing, so retry once after fixing the cause; any other error → check the card's comments before re-posting.
4. Report the comment id, the time and the account that posted it.

**Limits**: no path forwarding (list every endpoint) · static headers only (no dynamic/timestamp) · Draft works for own org; Published needed to share.

## 4. Output

`<DOCS_DIR>/apex-checklist.md` (docs-folder skill, `.docs/<JIRA-KEY>-<kebab-title>/`; overwrite on re-run). Chat: path + 3-line summary of Required items.

1. Scenario + why (one line)
2. Current state table (2b), Required / Done / Mismatch + evidence
3. OP rows: the licence-level items first (base path when Required), then the API rows `json` block with per-row evidence. Or "Not proposed: OP state not fetched" + SQL, no JSON
4. Checklist mapped to Tech Notes steps, exact card values, `- [ ]` only for Required. In Step 2, the licence base path comes **before** the API rows, followed by a 2c re-check. Tech Notes Step 4 (Status Push / LCP) → task **I** steps
5. Open items for the agency
6. Test evidence to attach (correlation ID, inbound/outbound log, 2c call-log row)

After a 2c check, answer in chat; don't rewrite the checklist unless asked.

No writes to Jira/Confluence unless asked (**J** only on request, after the text is approved). No agency-specific values in this skill.
