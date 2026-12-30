# Confluence Page

**Input**: a finished `presentation.md` (+ `spike-report.md`, decisions the user recorded) → **Output**: `<DOCS_DIR>/confluence/page.md` → checked → (on approval) a published page, recorded in `<DOCS_DIR>/confluence/page.json`

The page is the **front end** of the spike: what a PM, lead or new joiner needs to understand the question, the options and the decision in 5 minutes. It says what was found, never how it was proven.

Tools (jira-ticket skill, `S=.github/skills/jira-ticket/scripts`, `F=<DOCS_DIR>/confluence/figures`):
- `python3 $S/render_diagrams.py page.md --out $F` — renders every ```` ```mermaid ```` block to PNG locally (headless browser, run unsandboxed); writes `$F/manifest.json`, skips unchanged diagrams
- `python3 $S/md_to_confluence.py page.md --figures $F -o page.storage.html` — converts the dialect below; refuses (exit 2, with line) anything Confluence can't render
- `bash $S/publish-page.sh --file page.md --figures $F --check` — server-side render check without saving
- `bash $S/publish-page.sh --file page.md --figures $F --space KEY --parent-id N` (create) or `--page-id N` (update) — uploads each PNG as an attachment and verifies the saved page shows them all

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

| Mode | When | Summary panel | Status |
|---|---|---|---|
| Pre-read | Before the decision (none recorded) | Question, options, what we ask. Neutral, as in the deck | `[[status:yellow:FOR DISCUSSION]]` |
| Record | After the user reports the decisions | Question, **the decision**, next steps | `[[status:green:DECIDED]]` |

Re-running after the meeting updates the **same page** to record mode.

## 2. Keep versus cut

| Keep | Cut |
|---|---|
| The question, why now, who feels it, ≤ 3 headline numbers | How numbers were measured, research logs, source lists |
| What any solution must do; what the tools cannot do yet and its impact | Code, commands, paths, endpoints, field names, role names, error codes |
| Each option: one sentence, flow, pros and cons, effort, blocker | Hostnames, IPs, account / resource IDs |
| Comparison table, totals chart, effort versus value | Estimation workings, story-point breakdown below phase level |
| Recommendation, watch-out, switch trigger, delivery phases | Internal codes (`O1`, `C3`, `F5`) |
| Risks, open questions, decisions, next steps, ≤ 8 glossary terms | Technical appendix |

Test for every sentence: would the reader act differently without it? No → cut.

## 3. Where the page goes

Never guess a parent ID; read with jira-ticket `search-pages.sh` / `get-page.sh`.

1. **Already published?** `confluence/page.json` → `page_id`; else CQL `space = "<SPACE>" AND type = page AND title ~ "<KEY>"`. Found → update it (found but not in `page.json` → ask first)
2. **Team**: CQL `type = page AND title ~ "<PROJECT>" AND title ~ "spike" ORDER BY lastmodified DESC`, read the hits' ancestors (`/wiki/rest/api/content/<id>?expand=ancestors`) → the most common `Spikes [<Team>]` page
3. **Topic**: a child of `Spikes [<Team>]` named for the card's subject that already holds ≥ 2 spikes → parent. Else `Spikes [<Team>]`. ≥ 3 sibling spikes on one subject with no topic page → suggest one; create only on yes
4. **Confirm** path, title and mode with the user before writing

Observed tree (verify each run): `BizSG Home › Teams › <Team> › Spikes [<Team>] › [topic] › <spike page>`. Seen: `MOLBLT` → WS3, `CMS` → WS1, `BIZSG` → Discovery Team.

**Title:** `<KEY> - [SPIKE] <the decision in plain words>`.

**Page Metadata** (first block, space convention): `page-type: spike`, `status: draft` (pre-read) or `live` (record), `owner-team`, `systems`, `topics`, `audience: [eng, pm]`, `last-validated: <today>`.

## 4. Page structure

Numbers are plain text in headings; `[[toc]]` replaces Contents and back links.

````md
# <KEY> - [SPIKE] <the decision in plain words>

```page-metadata
---
page-type: spike
status: draft
owner-team: <team>
systems: [<plain names>]
topics: [<3-6 tags>]
audience: [eng, pm]
last-validated: <YYYY-MM-DD>
---
```

| Card | Team | Updated | Status | Confidence |
|---|---|---|---|---|
| [[jira:<KEY>]] | <team> | <YYYY-MM-DD> | [[status:yellow:FOR DISCUSSION]] | <🟢 / 🟡 / 🔴> |

> [!INFO] Summary | **Question:** <one sentence>
> **Options:** <names, one line>
> **We ask you to:** <decisions> (record mode: **Decision:** … · **Next:** …)

[[toc]]

## 1. In plain words
| Term | Meaning |   ← ≤ 8 terms

## 2. Today and the problem
<today's flowchart as ```mermaid> · *Figure 1. …*
| <number> | <number> | <number> |   ← ≤ 3
> [!NOTE] The problem | 3 short sentences
| Any solution must | Because |
> [!WARNING] What the tools cannot do yet | <one line>   ← only when a limit exists
| Need | Possible today | What it means for each option |

## 3. Options
<solutions map as ```mermaid> + | Option | In one sentence | Story points |
### 3.1 <Option name>
> [!INFO] <one sentence>
<flowchart as ```mermaid> · *Figure N. …*
| 👍 Pros | 👎 Cons |
**Effort:** <N> story points · **Blocked by:** <… / nothing>
### 3.N Ideas we set aside
| Idea | Why not |

## 4. Comparison
<comparison as coloured table>
<totals as native bar chart> · *Figure N. …*
<effort versus value quadrant as ```mermaid>

## 5. Recommendation
> [!TIP] Recommended | **<option>**: <why>
1. <reason>   ← ≤ 3
> [!WARNING] Watch out | <caveat>
**We would switch to <option> if** <trigger>.
<delivery Gantt or phases flowchart as ```mermaid>

## 6. Risks and open questions
| Risk | Likelihood | Impact | What we do |
| Open question | Who can answer |

## 7. Decisions needed
| # | Decision | Choices | Recommended | Status |

## 8. Next steps
- [ ] <Owner role>: <action>

## 9. Links
- [[jira:<KEY>]], related pages (absolute URLs), official docs
- "Evidence and technical detail are in the spike document in the card's work folder."
````

Pre-read mode stays neutral before section 5 (same order and colours as the deck, no ⭐).

## 5. Visuals on Confluence

Confluence here renders no Mermaid code, so diagrams become **images** rendered from the deck's own Mermaid source; numbers become **native charts** and coloured tables. Never drop a figure; never turn a flow into a step table; never use online renderers or hand-drawn editors.

| Deck visual | Confluence form |
|---|---|
| Flowchart, activity, sequence, state, C4, architecture, cloud, deployment, Gantt, Sankey, quadrant | **Image**: copy the ```` ```mermaid ```` block unchanged + caption → PNG attachment (quadrant: keep points between 0.05 and 0.85 on x) |
| Solutions map | **Image** + option table (it carries the numbers) |
| ERD, class, data flow, dependency graph | Image only if the page needs it; else one plain sentence |
| Git branching, flame graph | Cut (keep the plain finding) |
| Bar / pie / line chart | **Native** `chart type=bar\|pie\|line` (bar `max=100`, one colour; pie ≤ 5 slices) |
| Comparison heatmap | **Coloured table**: cells start with 🟩 🟨 🟧 🟥 |

- Caption under every visual `*Figure N. What it shows.*` (also the image alt text)
- Stable `name=` on a fence when diagrams may be reordered; `width=N` only when too small to read (max 800 px)
- **Open every PNG** before showing the page: labels whole, nothing cut, readable. Fix the Mermaid source and re-render, never the image
- On request, show the PNGs or add `![<caption>](figures/<name>.png)` under the caption (the converter skips that line)
- Can't render (needs Node.js ≥ 22.13 and Chrome, Chromium or Edge) → STOP and tell the user

## 6. Dialect

`page.md` is Markdown plus (full reference: `md_to_confluence.py` header):

| Write | Renders as |
|---|---|
| `# Title` | Page title |
| `[[toc]]` | Table of contents (levels 2-3) |
| `> [!INFO] Title \| body` · `[!TIP]` · `[!NOTE]` · `[!WARNING]` | Blue · green · yellow · red panel |
| `[[status:green:DECIDED]]` | Status lozenge |
| `[[jira:KEY-1]]` | Jira smart link |
| Cell starting with `🟩 🟨 🟧 🟥 ⬜` or `[[bg:blue]]` | Coloured cell |
| ```` ```chart type=bar title="…" max=100 ```` + `Label \| Value` rows | Native chart |
| ```` ```mermaid [name=x] [width=N] ```` + `*Figure N. …*` | Image attachment |
| `![Figure N. …](figures/<name>.png)` on its own line | Nothing (local preview only) |
| `:::expand Title` … `:::` | Collapsible section |
| ```` ```page-metadata ```` | Page Metadata block |
| `- [ ] task` | Task list |
| `<br>` in a cell | Line break |

Not allowed: raw HTML, relative links, PlantUML, other Markdown images.

## 7. Self-check

| Check | Pass if |
|---|---|
| Converts / renders | `md_to_confluence.py --figures` exits 0; `publish-page.sh --check` prints `OK: renders on Confluence` |
| Front end only | No code fences except `chart` / `page-metadata` / `mermaid`; no paths, hostnames, IPs, resource IDs, internal codes (`\b[OCFHV][0-9]+\b`) |
| Figures | Every deck figure kept (or cut per section 2); every PNG opened and readable; no flow written as a step table (grep below prints nothing) |
| Plain and neutral | Deck's Plain words rules; pre-read mode gives no hint before section 5 |
| Short | ≤ ~150 Markdown lines outside tables |
| Placement | Path and title follow section 3 and the user confirmed them |
| Challenged | CRITIQUE_LOOP on `page.md` exited `PASS` (read cold; numbers, names and decisions match the deck) |

```bash
grep -nE '^\| *(#|No\.?|Step) *\| *(Who|Actor|Does|Action|What happens)' page.md
```

## 8. Publish

1. Write `page.md` → render → open every PNG → convert + `--check` → fix until all pass
2. Show the user: mode, full path, title, outline, figures, anything cut they might expect
3. On **yes** → `publish-page.sh --file … --figures … --space <SPACE> --parent-id <ID>` (or `--page-id`) `--message "<what changed>"`; must end with `OK: page shows all N figure(s)`
4. Write `confluence/page.json`:

```json
{ "page_id": "123", "url": "https://…", "space": "BIZSG", "parent_id": "456",
  "path": "BizSG Home › Teams › WS3 › Spikes [WS3]", "title": "…", "mode": "pre-read", "version": 1,
  "published": "YYYY-MM-DD", "figures": ["diagram-01.png", "…"] }
```

5. EMIT the URL and version; suggest (each needing its own yes) a link from the subject's hub page and a Jira comment

Network error on create: never retry the `POST` blindly; search the title first so no duplicate is made. Page created but an upload failed → re-run with `--page-id` (uploads are create-or-new-version).
