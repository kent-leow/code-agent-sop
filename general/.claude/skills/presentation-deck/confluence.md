# Confluence Page

**Input**: a finished `presentation.md` (+ `spike-report.md`, decisions the user recorded) → **Output**: `<DOCS_DIR>/confluence/page.md` → checked → (on approval) a published Confluence page, recorded in `<DOCS_DIR>/confluence/page.json`

The Confluence page is the **front end** of the spike: what a PM, lead, agency owner or new joiner needs to understand the question, the options and the decision, readable in 5 minutes without the repo. Evidence, workings and engineering detail stay in `spike.md`; the page says what was found, never how it was proven.

Tools (jira-ticket skill, `S=.github/skills/jira-ticket/scripts`):
- `python3 $S/md_to_confluence.py page.md -o page.storage.html` converts the dialect below to Confluence storage format. It refuses (exit 2, with line number) anything Confluence can't render: Mermaid or PlantUML blocks, raw HTML, local links, malformed tables
- `bash $S/publish-page.sh --file page.md --check` asks Confluence to render the page without saving it. It fails on an unknown macro or a render error
- `bash $S/publish-page.sh --file page.md --space KEY --parent-id N` creates the page; `--page-id N` updates it in place

## Contents
- [1. Mode](#1-mode)
- [2. Keep versus cut](#2-keep-versus-cut)
- [3. Where the page goes](#3-where-the-page-goes)
- [4. Page structure](#4-page-structure)
- [5. Visuals on Confluence](#5-visuals-on-confluence)
- [6. Dialect](#6-dialect)
- [7. Self-check](#7-self-check)
- [8. Publish](#8-publish)

## 1. Mode

| Mode | When | Summary panel says | Status lozenge |
|---|---|---|---|
| Pre-read | Before the decision meeting (no decisions recorded) | Question, options, what we ask of readers. Neutral: the recommendation stays in its own section, as in the deck | `[[status:yellow:FOR DISCUSSION]]` |
| Record | After the user reports the decisions | Question, **the decision**, what happens next | `[[status:green:DECIDED]]` |

Re-running after the meeting switches pre-read → record on the **same page** (update, never a second page). Decisions taken flow back to `plan.md` through generate-plan Refine as usual.

## 2. Keep versus cut

| Keep (front end) | Cut (stays in `spike.md` / `presentation.md`) |
|---|---|
| The question, why now, who feels it | Research logs, hypotheses, findings tables, source lists |
| Today's journey and up to 3 headline numbers | How numbers were measured (queries, scripts, log searches) |
| What any solution must do | Code, commands, file paths, repositories, branches, field names |
| Each option: one sentence, its flow, pros and cons, effort, blocker | Endpoints, hostnames, IPs, account / VPC / project IDs, ARNs |
| Comparison by perspective (heatmap), totals chart, priority scenarios | Every-aspect scoring, sensitivity maths, estimation workings: one optional expand at most (by perspective is the default) |
| Recommendation, why, watch-out, switch trigger, delivery phases | Story-point breakdown below phase level |
| Risks, open questions, questions we expect (with short answers), decisions needed, next steps | Internal codes (`O1`, `C3`, `F5`), finding references |
| Plain-words glossary | Technical appendix (section B of the deck): drop entirely |

Test for every sentence: *would the reader act differently without it?* No → cut. A technical fact that changes a decision is kept, in plain words ("the CFT API can't change or delete a setup yet"), never as the raw detail.

## 3. Where the page goes

Find the parent; never guess an ID. Read with jira-ticket `search-pages.sh` / `get-page.sh` (both read-only).

| Step | How | Result |
|---|---|---|
| 1. Already published? | `<DOCS_DIR>/confluence/page.json` → `page_id`; else CQL `space = "<SPACE>" AND type = page AND title ~ "<KEY>"` | Found → **update that page**, skip to step 5. Found but not in `page.json` → ask before touching it |
| 2. Team | Card's project/team, then where that project's spikes already live: CQL `type = page AND title ~ "<PROJECT>" AND title ~ "spike" ORDER BY lastmodified DESC`, read the hits' ancestors (`/wiki/rest/api/content/<id>?expand=ancestors`) → the most common `Spikes [<Team>]` ancestor | `Spikes [<Team>]` page |
| 3. Topic | Children of `Spikes [<Team>]` (`/child/page?limit=200`): a **topic page** whose title names the card's subject (for example `Status Push`) and already holds ≥ 2 spikes → use it as the parent | Parent = topic page, else `Spikes [<Team>]` |
| 4. Suggest, don't create | ≥ 3 sibling spikes share the subject but there is no topic page → suggest one to the user; create it only on a yes | Optional new topic page |
| 5. Confirm | Show the user the full path, title and mode before writing | One "yes" covers this publish only |

Observed tree (BizSG space, verify each run because pages move): `BizSG Home › Teams › <Team> › Spikes [<Team>] › [topic page] › <spike page>`. Project → team seen so far: `MOLBLT` → WS3, `CMS` → WS1, `BIZSG` → Discovery Team.

**Title:** `<KEY> - [SPIKE] <the decision in plain words>`, for example `MOLBLT-7838 - [SPIKE] How should we automate CFT agency onboarding`. Prefix keeps the card searchable; `[SPIKE]` matches the space's existing pages.

**Page Metadata:** keep the space's first-block convention (`page-metadata` fence, read by the knowledge-base pipeline): `page-type: spike`, `status: draft` (pre-read) or `live` (record), `owner-team`, `systems`, `topics`, `audience: [eng, pm]`, `last-validated: <today>`.

**After publishing:** suggest (never do unasked) a link from the subject's hub page (for example `CFT: Guide for Devs`) and a comment on the Jira card with the page URL.

## 4. Page structure

Section order is fixed; numbers are plain text in headings (Confluence builds its own anchors, so no Contents list or back links: `[[toc]]` replaces them).

````md
# <KEY> - [SPIKE] <the decision in plain words>

```page-metadata
---
page-type: spike
status: draft
owner-team: <team>
systems: [<plain system names>]
topics: [<3-6 tags>]
audience: [eng, pm]
last-validated: <YYYY-MM-DD>
---
```

| Card | Team | Updated | Status | Confidence |
|---|---|---|---|---|
| [[jira:<KEY>]] | <team> | <YYYY-MM-DD> | [[status:yellow:FOR DISCUSSION]] | <🟢 / 🟡 / 🔴 plain word> |

> [!INFO] Summary | **Question:** <one sentence>
> **Options:** <N options by name, one line>
> **We ask you to:** <the decisions, one line> (record mode: **Decision:** … · **Next:** …)

[[toc]]

## 1. In plain words
| Term | Meaning |   ← ≤ 8 terms a non-engineer meets on this page; nothing else

## 2. Today and the problem
<Today's journey: process table (section 5)> · *Figure 1. …*
| <headline number> | <headline number> | <headline number> |   ← big-number row, ≤ 3
> [!NOTE] The problem | Situation → complication → question in 3 short lines
| Any solution must | Because |   ← 3-5 rows · one line "Not part of this decision: …"

## 3. Options
<Options at a glance: card table, one column per option (section 5)>
### 3.1 <Option name>
> [!INFO] <one plain sentence>
<How it works: process table> · *Figure N. …*
| 👍 Pros | 👎 Cons |   ← ≤ 4 rows
**Effort:** <total> story points · **Blocked by:** <plain words or "nothing">
#### <Variant or add-on name>   ← only if it exists: one sentence, 👍/👎 ≤ 3 rows, effort delta
### 3.N Ideas we set aside
| Idea | Why not |

## 4. Comparison
<Heatmap by perspective (section 5)> · one line "Same for every option: …"
<Weighted totals: chart> · *Figure N. …*
| Priority | What changes | Top option | Margin |   ← the scenario presets
<Effort versus value: 2 × 2 table>
:::expand How we scored   ← optional; every-aspect table; nothing else
:::

## 5. Recommendation
> [!TIP] Recommended | **<option (+ add-on)>**: <one sentence why>
1. <reason → which comparison row or scenario shows it>   ← ≤ 3
> [!WARNING] Watch out | <the biggest caveat>
**We would switch to <option> if** <trigger>.
<Delivery: Gantt table or phase table (section 5)>

## 6. Risks and open questions
| Risk | Likelihood | Impact | What we do |   ← ≤ 5
| Open question | Who can answer |   ← ≤ 5
| Question we expect | Short answer | See |   ← ≤ 6, from the deck's section 5 table; See = section number

## 7. Decisions needed
| # | Decision | Choices | Recommended | Status |   ← Status = [[status:yellow:OPEN]] / [[status:green:DECIDED]]

## 8. Next steps
- [ ] <Owner role>: <action>   ← Confluence task list; ticked when done

## 9. Links
- [[jira:<KEY>]] and related cards · related Confluence pages (absolute URLs) · official docs
- One line: "Evidence, scoring workings and technical detail are in the spike document kept with the card's work folder."
````

Pre-read mode keeps the deck's neutrality: nothing before section 5 hints at the preferred option (order = smallest change first, same colours, no ⭐). Record mode may name the decision in the Summary panel.

## 5. Visuals on Confluence

The site renders no Mermaid or PlantUML (checked: both show "unknown macro"). Every visual the deck has is still shown, **translated** to a native form that renders on every Confluence page, in light and dark mode, prints, and can be edited by anyone in the editor. Never drop a figure; never paste an image of a diagram you can't regenerate.

| Deck visual (visuals.md) | Confluence form | How |
|---|---|---|
| Flowchart, activity, CI/CD, user journey | **Process table** | One row per step: `\| # \| Who \| Does \| Then \|`. Who = `👤 <role>` or `⚙️ <system>`; Then = next step number, or `→ 4 if yes · → 6 if no` for a branch. Waits get `⏳`, failure exits `⛔`. ≤ 10 rows; more → split by stage |
| Flowchart with parallel paths, swimlane | **Lane table** | Columns = lanes (actors or systems), rows = stages; each cell = what that lane does at that stage, empty if nothing |
| Solutions map | **Card table** | One column per option: header = name; rows = In one sentence · Who runs it · Story points · Add-ons that fit (`+ <add-on>`). No colour difference between options |
| Sequence diagram | **Message table** | `\| # \| From \| To \| Message \| Result \|`; returns as their own rows |
| State machine | **Transition table** | `\| From state \| Event \| To state \| Who triggers \|`; one row per transition |
| System architecture, C4, cloud, deployment, microservices, network | **Layer table** | Rows = layers (`👤 People` · `🌐 Front end` · `⚙️ Our services` · `🗄️ Data` · `🔗 Outside services`), cells = components in plain words; then `\| From \| To \| What flows \|` for the connections that matter to the decision (≤ 6) |
| Dependency graph, network graph | **Depends-on table** | `\| Item \| Needs \| Blocks \|` |
| Entity relationship, class, data flow | **Plain list or table** | Front end rarely needs these: one sentence per entity or flow, or cut (section 2) |
| Git branching | Cut | Engineering detail |
| Gantt | **Gantt table** | Rows = phases; columns = sprints or weeks; cells in the phase's span `[[bg:blue]] <story points>`, others empty; last column = done-when |
| Burndown | **Line chart** | `chart type=line` with planned and actual columns |
| Bar chart (weighted totals) | **Bar chart** | `chart type=bar max=100` in section 2 order, one colour |
| Pie chart | **Pie chart** | `chart type=pie`; ≤ 5 slices |
| Line chart | **Line chart** | `chart type=line` |
| Heatmap (comparison) | **Coloured table** | Score cells start with 🟩 🟨 🟧 🟥 and are filled with that colour automatically: `🟩 4 · <fact>` |
| Scatter, quadrant (effort versus value) | **2 × 2 table** | Header `\| \| Lower effort \| Higher effort \|`; rows `Higher value` / `Lower value`; options in cells; quadrant cells tinted (`[[bg:green]]` best quadrant only in record mode, else all `[[bg:grey]]`) |
| Sankey | **From-to table** | `\| From \| To \| Amount \|` sorted by amount, plus a bar chart of the largest flows if it helps |
| Flame graph | Cut | Evidence; keep the plain finding sentence |

Rules:
- Caption under every visual: `*Figure N. What it shows.*`, as in the deck
- Icons carry meaning only: 👤 person · ⚙️ automated · 🗄️ data · 🌐 front end · 🔗 outside · ⏳ wait · ⛔ stop or blocked · ✅ ❌ pass or fail
- Optional drawn diagram: if the team wants a picture for a flow, keep its Mermaid source in `<DOCS_DIR>/confluence/diagrams/figure-<N>.mmd`. A person can paste it into a draw.io diagram on the page (draw.io editor: Arrange › Insert › Advanced › Mermaid). The process table stays, so the page still works without it

## 6. Dialect

`page.md` is Markdown plus these tokens (full reference: `md_to_confluence.py` header):

| Write | Renders as |
|---|---|
| `# Title` | Page title (not in the body) |
| `[[toc]]` | Table of contents (levels 2-3) |
| `> [!INFO] Title \| body` · `[!TIP]` · `[!NOTE]` · `[!WARNING]` | Blue · green · yellow · red panel, optional title |
| `[[status:green:DECIDED]]` | Status lozenge (grey, green, yellow, red, blue, purple) |
| `[[jira:KEY-1]]` | Jira smart link (shows the card's title) |
| Cell starting with `🟩 🟨 🟧 🟥 ⬜` or `[[bg:blue]]` | Coloured table cell |
| ```` ```chart type=bar title="…" max=100 ```` + `Label \| Value` rows | Native chart (bar, pie, line) |
| `:::expand Title` … `:::` | Collapsible section |
| ```` ```page-metadata ```` | Space's Page Metadata block |
| `- [ ] task` | Confluence task list |
| `<br>` inside a table cell | Line break in the cell |

Not allowed: raw HTML, relative links (Confluence can't reach the repo), Mermaid or PlantUML blocks, images.

## 7. Self-check

| Check | Pass if |
|---|---|
| Converts | `md_to_confluence.py` exits 0 |
| Renders | `publish-page.sh --check` prints `OK: renders on Confluence` |
| Front end only | grep finds no code fences except `chart` / `page-metadata`, no paths (`/` with a file extension), no hostnames, IPs, account or resource IDs, no internal codes (`\b[OCFHV][0-9]+\b`) |
| Every figure kept | Each deck figure has its native form here (section 5), or is listed as cut by section 2 |
| Plain words | Same rules as the deck; every term in section 1 is used on the page |
| Neutral | Pre-read mode: no recommendation hint before section 5 |
| Short | ≤ 5 minutes to read: ≤ ~150 Markdown lines outside tables |
| Placement | Path and title follow section 3; the user confirmed them |
| Challenged | deep-think CRITIQUE_LOOP on `page.md` exited `PASS` (read cold by the newcomer persona; numbers, names and decisions match `presentation.md`); questions table present in section 6 |

## 8. Publish

1. Write `confluence/page.md` → run the converter and `--check` → fix until both pass
2. Show the user: mode, the full path (`BizSG Home › … › parent`), title, section outline, figure list, anything cut that they might expect
3. On **yes** → `publish-page.sh --file … --space <SPACE> --parent-id <ID>` (or `--page-id` when `page.json` has one) with `--message "<what changed>"`
4. Write `confluence/page.json`:

```json
{ "page_id": "123", "url": "https://…", "space": "BIZSG", "parent_id": "456",
  "path": "BizSG Home › Teams › WS3 › Spikes [WS3]", "title": "…", "mode": "pre-read", "version": 1,
  "published": "YYYY-MM-DD" }
```

5. EMIT the URL, version, and the suggestions from section 3 (hub page link, Jira comment), each needing its own yes

On a network error during create: `POST` is never retried. Search the title first (step 1 of section 3) before re-running, so no duplicate page is made.
