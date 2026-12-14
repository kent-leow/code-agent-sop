# Confluence Page

**Input**: a finished `presentation.md` (+ `spike-report.md`, decisions the user recorded) → **Output**: `<DOCS_DIR>/confluence/page.md` → checked → (on approval) a published Confluence page, recorded in `<DOCS_DIR>/confluence/page.json`

The Confluence page is the **front end** of the spike: what a PM, lead, agency owner or new joiner needs to understand the question, the options and the decision, readable in 5 minutes without the repo. Evidence, workings and engineering detail stay in `spike.md`; the page says what was found, never how it was proven.

Tools (jira-ticket skill, `S=.github/skills/jira-ticket/scripts`, `F=<DOCS_DIR>/confluence/figures`):
- `python3 $S/render_diagrams.py page.md --out $F` renders every ```` ```mermaid ```` block to a PNG on this machine (Mermaid CLI and a headless browser; no diagram text leaves the machine) and writes `$F/manifest.json`. Unchanged diagrams are skipped. The browser can't start inside the command sandbox, so run it unsandboxed
- `python3 $S/md_to_confluence.py page.md --figures $F -o page.storage.html` converts the dialect below to Confluence storage format; each Mermaid block becomes an image of its PNG. It refuses (exit 2, with line number) anything Confluence can't render: a diagram not rendered or changed since, PlantUML, raw HTML, local links, malformed tables
- `bash $S/publish-page.sh --file page.md --figures $F --check` asks Confluence to render the page without saving it. It fails on an unknown macro or a render error
- `bash $S/publish-page.sh --file page.md --figures $F --space KEY --parent-id N` creates the page; `--page-id N` updates it in place. Either way it uploads each PNG as a page attachment (a new attachment version on re-runs), then reads the saved page back and fails if any image is missing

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
| What the tools we depend on cannot do yet, and what that means for each option | The raw endpoint list, role names, error codes |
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
<Today's journey: the deck's flowchart as a ```mermaid image (section 5)> · *Figure 1. …*
| <headline number> | <headline number> | <headline number> |   ← big-number row, ≤ 3
> [!NOTE] The problem | Situation → complication → question in 3 short, complete sentences
| Any solution must | Because |   ← 3-5 rows · one line "Not part of this decision: …"
> [!WARNING] What the tools cannot do yet | <one line: the limit that shapes every option>
| Need | Possible today | What it means for each option |   ← the deck's 1.4, plain words; ✅ / ❌ / ⏳ (announced, no date)

## 3. Options
<Options at a glance: the solutions map as a ```mermaid image + card table, one column per option (section 5)>
### 3.1 <Option name>
> [!INFO] <one plain sentence>
<How it works: the deck's flowchart as a ```mermaid image, never a step table> · *Figure N. …*
| 👍 Pros | 👎 Cons |   ← ≤ 4 rows
**Effort:** <total> story points · **Blocked by:** <plain words or "nothing">
#### <Variant or add-on name>   ← only if it exists: one sentence, 👍/👎 ≤ 3 rows, effort delta
### 3.N Ideas we set aside
| Idea | Why not |

## 4. Comparison
<Heatmap by perspective (section 5)> · one line "Same for every option: …"
<Weighted totals: chart> · *Figure N. …*
| Priority | What changes | Top option | Margin |   ← the scenario presets
<Effort versus value: the deck's quadrant chart as a ```mermaid image>
:::expand How we scored   ← optional; every-aspect table; nothing else
:::

## 5. Recommendation
> [!TIP] Recommended | **<option (+ add-on)>**: <one sentence why>
1. <reason → which comparison row or scenario shows it>   ← ≤ 3
> [!WARNING] Watch out | <the biggest caveat>
**We would switch to <option> if** <trigger>.
<Delivery: the deck's Gantt or phases flowchart as a ```mermaid image (section 5); a phase table may sit beside it only for story points>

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

The site renders no Mermaid or PlantUML as code (checked: both show "unknown macro"). Every deck visual is still shown: diagrams as **images** rendered from the deck's own Mermaid source, numbers as **native** charts and coloured tables. Never drop a figure.

**Flows are pictures, never step tables.** A journey, a process, a hand-off chain or a sequence of messages is always a diagram image. Never write the steps of a flow as table rows (`| # | Who | Does | Then |`, `| Step | What happens |`, one row per step): readers can't see branches, loops or who waits on whom. Tables are for numbers, comparisons, decisions, risks and limits.

**Diagram tool.** Mermaid (open source, MIT licence) is the diagram creator; `render_diagrams.py` draws each block in a local headless browser and saves the screenshot as a PNG. Nothing leaves the machine. Online renderers and share links (mermaid.ink, kroki.io, mermaid.live links) send the diagram text to an outside server: never use them for internal content. Pictures drawn by hand in other editors (draw.io, Excalidraw) are not accepted, because they can't be re-rendered when the deck changes.

**Diagrams → images.** Copy the deck's ```` ```mermaid ```` block into `page.md` unchanged (init line and palette classes included), with its caption on the next line. `render_diagrams.py` turns it into `confluence/figures/<name>.png`; the converter shows that PNG as a centred image whose alt text is the caption. The source stays in `page.md`, so any later edit is a re-render, never a hand-made picture.

| Deck visual (visuals.md) | Confluence form | How |
|---|---|---|
| Flowchart, activity, CI/CD, user journey, swimlane | **Image** | ```` ```mermaid ```` block → PNG attachment |
| Solutions map | **Image** + card table | The map as an image; the card table (one column per option: In one sentence · Who runs it · Story points · Add-ons that fit) stays, as it carries the numbers |
| Sequence, state, C4, architecture, cloud, deployment, microservices, network | **Image** | ```` ```mermaid ```` block → PNG attachment |
| Dependency graph, entity relationship, class, data flow | **Image**, if the page needs it | Front end rarely does (section 2); otherwise one plain sentence or cut |
| Gantt, burndown | **Image** | ```` ```mermaid ```` block; a phase table with story points stays beside it when the deck has one |
| Scatter, quadrant (effort versus value) | **Image** | Keep every point between 0.05 and 0.85 on the x axis, or long labels are cut at the right edge |
| Sankey | **Image** | ```` ```mermaid ```` block |
| Git branching, flame graph | Cut | Engineering detail or evidence; keep the plain finding sentence |
| Bar chart (weighted totals) | **Native bar chart** | `chart type=bar max=100` in section 2 order, one colour. Native, so readers can edit it and the numbers stay text |
| Pie chart | **Native pie chart** | `chart type=pie`; ≤ 5 slices |
| Line chart | **Native line chart** | `chart type=line` |
| Heatmap (comparison) | **Coloured table** | Score cells start with 🟩 🟨 🟧 🟥 and are filled with that colour automatically: `🟩 4 · <fact>` |

Rules:
- Caption under every visual: `*Figure N. What it shows.*`, as in the deck. For an image it is also the alt text, so it must say what the picture shows
- Name: the default `diagram-NN` follows page order. Give a stable `name=` (```` ```mermaid name=today-journey ````) when diagrams may be reordered later, so attachment versions stay on the same file
- Width: the image's own width, at most 800 pixels; `width=N` on the fence only when a diagram is too small to read
- **Look at every PNG before showing the page** (open each file): labels whole, nothing cut at an edge, text readable at page width, colours as in the deck. A defect is fixed in the Mermaid source and re-rendered, never by editing the image
- Images are white-background PNGs at 2× density, so they stay sharp and readable in Confluence light and dark mode and in print
- **Show the screenshots on request.** When the user asks to see the pictures, open each PNG and show it. When they want them in the Markdown too, add `![<the caption text>](figures/<name>.png)` on its own line under the caption. A Markdown preview then shows the picture. The converter skips that line, because the block above it is already the image
- No fallback to tables. If rendering is impossible on this machine, STOP and tell the user what is missing: Node.js 22.13 or later, or Chrome, Chromium or Edge. Never publish a flow as a table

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
| ```` ```mermaid [name=x] [width=N] ```` + `*Figure N. …*` below | Image attachment rendered by `render_diagrams.py`, caption as alt text |
| `![Figure N. …](figures/<name>.png)` on its own line | Nothing: the local preview of the ```` ```mermaid ```` block `<name>` on this page |
| `:::expand Title` … `:::` | Collapsible section |
| ```` ```page-metadata ```` | Space's Page Metadata block |
| `- [ ] task` | Confluence task list |
| `<br>` inside a table cell | Line break in the cell |

Not allowed: raw HTML, relative links (Confluence can't reach the repo), PlantUML blocks, any other Markdown image: every picture is a ```` ```mermaid ```` block, so it can be regenerated.

## 7. Self-check

| Check | Pass if |
|---|---|
| Converts | `md_to_confluence.py --figures <figures dir>` exits 0 (every diagram rendered and current) |
| Renders | `publish-page.sh --check` prints `OK: renders on Confluence` |
| Front end only | grep finds no code fences except `chart` / `page-metadata` / `mermaid`, no paths (`/` with a file extension), no hostnames, IPs, account or resource IDs, no internal codes (`\b[OCFHV][0-9]+\b`) |
| Every figure kept | Each deck figure is here as an image or native form (section 5), or is listed as cut by section 2 |
| Figures look right | Every PNG in `confluence/figures/` was opened and checked: labels whole, nothing cut, readable at page width |
| Flows are pictures | The step-table grep below finds nothing, and no other table lists the steps of a flow in order. Today's journey and each option's flow are images |
| Limits stated | Section 2 has the "What the tools cannot do yet" table. Each missing operation names its consequence for every option |
| Plain and clear | Same rules as the deck (SKILL.md No abbreviations and Clear to a newcomer); the page is read cold, so every sentence, cell and label passes the newcomer test; every term in section 1 is used on the page |
| Neutral | Pre-read mode: no recommendation hint before section 5 |
| Short | ≤ 5 minutes to read: ≤ ~150 Markdown lines outside tables |
| Placement | Path and title follow section 3; the user confirmed them |
| Challenged | deep-think CRITIQUE_LOOP on `page.md` exited `PASS` (read cold by the newcomer persona; numbers, names and decisions match `presentation.md`); questions table present in section 6 |

Step-table grep (must print nothing):

```bash
grep -nE '^\| *(#|No\.?|Step) *\| *(Who|Actor|Does|Action|What happens)' page.md
```

## 8. Publish

1. Write `confluence/page.md` → `render_diagrams.py page.md --out confluence/figures` → open every PNG → run the converter and `--check` with `--figures confluence/figures` → fix until all pass
2. Show the user: mode, the full path (`BizSG Home › … › parent`), title, section outline, figure list (which are images), anything cut that they might expect
3. On **yes** → `publish-page.sh --file … --figures confluence/figures --space <SPACE> --parent-id <ID>` (or `--page-id` when `page.json` has one) with `--message "<what changed>"`. It must end with `OK: page shows all N figure(s)`
4. Write `confluence/page.json`:

```json
{ "page_id": "123", "url": "https://…", "space": "BIZSG", "parent_id": "456",
  "path": "BizSG Home › Teams › WS3 › Spikes [WS3]", "title": "…", "mode": "pre-read", "version": 1,
  "published": "YYYY-MM-DD", "figures": ["diagram-01.png", "…"] }
```

5. EMIT the URL, version, and the suggestions from section 3 (hub page link, Jira comment), each needing its own yes

On a network error during create: `POST` is never retried. Search the title first (step 1 of section 3) before re-running, so no duplicate page is made. If the page was created but an image upload failed, re-run with `--page-id <new id>`: uploads are create-or-new-version, so re-running is safe.
