---
name: presentation-deck
description: "Turn work artefacts (plan.md, spike.md, spike-report.md, investigation reports) into a short, public, decision-focused presentation.md for tech AND non-tech audiences: Background, the Solutions (each a major point with its variants and add-ons as sub-points, flowchart, pros and cons, effort), an objective multi-perspective Comparison with adjustable weights and priority scenarios, then the Recommendation, Risks, Decisions Needed and References. Plain, clear words a newcomer can follow (full short sentences that say who, what, which and why it matters, not fragments), no internal codes or abbreviations. Numbered sections with a clickable contents menu and a few evidence-grounded visuals picked from a 25-type catalogue (visuals.md: architecture, C4, cloud, sequence, state, ERD, data flow, CI/CD, Gantt, burndown, line/bar/pie/scatter/heatmap, Sankey, flame graph). Use when asked to present, share, make a deck/slides, prepare a discussion doc, walk the team through a spike/plan, brief PM/devs/stakeholders, or after a spike to present results. Before it is final, Phase 5 red-teams the deck with the deep-think critique loop (senior-reviewer panel on architecture, security, effort and comparison fairness, number audit script, steelman of the runner-up, pre-mortem, regression check against the last version) until no Critical or Major finding is left, and adds the hardest expected questions with short answers. Optional Phase 6 turns the deck into a front-end-only Confluence spike page (confluence.md: native panels, status lozenges, coloured-table heatmaps and charts; the deck's diagrams rendered locally from their Mermaid source to PNG images and uploaded as page attachments; placed under the team's Spikes page) and publishes it after approval. Also use when asked to publish a spike, post to Confluence, or make a Confluence spike page."
metadata:
  category: communication
  tier: standard
  status: active
  invocation: explicit
---

# Presentation Deck

**Input**: `DOCS_DIR` artefacts (+ audience, meeting goal) → **Output**: `<DOCS_DIR>/presentation.md` (+ optional `<DOCS_DIR>/presentation-assets/`) (+ optional Confluence page via Phase 6: `<DOCS_DIR>/confluence/`)

Load **docs-folder**, **feature-flow** and **deep-think** (CRITIQUE_LOOP and its `critique.md`) skills, and read [visuals.md](./visuals.md) (visual catalogue: rules, palette, init lines, templates). Never invent facts: every number, claim, estimate and risk traces to an artefact in `DOCS_DIR` or a source read this session (listed in References).

## What this document is

**A decision point.** One question ("which way do we go?"), the real solutions, a fair comparison, then a recommendation. Shown as-is on a big screen and sent to anyone afterwards; readers range from engineers to business owners. It must be:
- **Short**: read in ≤ 10 minutes, aim ≤ 250 lines of Markdown. Evidence, research, hypotheses, scoring workings and source lists stay in `spike.md` / `spike-report.md` and are linked, not copied. Cut anything nobody needs in order to decide
- **Solution-led**: solutions are the major points; variants and add-ons are sub-points under the solution they belong to
- **Neutral until section 4**: solutions are explained and compared before any recommendation. Nothing before section 4 (title, description, contents, diagrams, table order, colours, icons) hints at the preferred solution
- **Plain and clear**: see [No abbreviations](#no-abbreviations) and [Clear to a newcomer](#clear-to-a-newcomer)
- **Visual**: a few decisive visuals, not every possible one (budget in [Visuals](#visuals))
- **Public-safe**: no secrets, tokens, IPs, hostnames, account IDs, personal data, internal jokes
- **One scrolling document**: never slide syntax (`marp: true`, front matter, `---` between slides)
- **Challenged before shown**: senior engineers and leaders will attack the architecture, security, effort, fairness and every number. The deck is not finished until the critique loop (Phase 5) leaves no Critical or Major finding. It wins by answering honestly, never by hiding a weakness

Never in the file: speaker notes, HTML comments (`<!-- -->`), "Say:", "Likely Q" speaker notes (the one allowed form is the "Question we expect" table in section 5), agenda/timing, presenter opinions ("my lean is…"), placeholders (`TBD at meeting`), hypotheses/verdict tables, research-finding tables, source-coverage or visual-index appendices, estimation workings.

## No abbreviations

The reader must never decode anything.
- No internal codes anywhere, including diagrams and tables: no option/component/finding/hypothesis/visual IDs (`O1`, `C3`, `F5`, `H1`, `V12`), no variant tags (`2A`). Always the full name: "Pipeline solution", "Self-service form add-on"
- Translate every ID from `spike.md` into its full name before writing; never copy an ID across
- No shorthand: "production" not "prod", "environment" not "env", "configuration" not "config", "story points" not "SP", "for example" not "e.g.", "versus" not "vs"
- Acronyms only when they are the everyday name of the thing (API) — spell out on first use and list in the Glossary. Otherwise use words
- Name each solution and variant by what it does, 1-3 plain words, and reuse that exact name everywhere

## Clear to a newcomer

Short helps only while it stays clear. Write for someone who joined today, never saw the ticket and reads the page without the presenter. A full short sentence beats a cryptic fragment.

Every sentence, table cell, `In short` line and diagram label:
- **Says who, what and which**: name the person or team, the action and the thing it acts on. Never leave a bare "another team", "it", "the system", "changes" or "the runtime". Name the team and what it owns on first use, and name the kind of change
- **Says why it matters**: when a fact has a consequence for the reader, add it with "so" or "because". For example: "The API can only create, so changes to an existing setup are still done by hand"
- **Uses everyday words**: "where their bot runs", not "runtime". "The agency's daily file transfers", not "transfers". If a technical term must stay, explain it in the same sentence on first use and list it in the Glossary
- **Holds one idea**: no `;` chains and no stacked clauses. Split them into two sentences or two rows
- **Keeps the small words** (the, a, is, to, of): no telegram style. Drop a word only when the meaning survives without it
- **Lets meaning set the length**: a cell is one complete idea, usually 8 to 15 words; a sentence is at most 20 words. If a cell needs more, split the row or move the detail to `spike.md`; never cut words until the meaning is lost
- **Gives every number its unit and what it counts**: "10 of the 16 requests in 2026 were changes to existing setups", not "10 of 16"

| Too short to follow | Clear |
|---|---|
| Another team's runtime to change | The team that runs the bot must change its cloud setup before it can do this |
| Live agency transfers depend on it | A wrong change in production can stop an agency's daily file transfers |
| It waits on an engineer; the API creates only, so changes stay manual | Every request waits until an engineer is free. The API can only create new setups, so changes are still done by hand |

**Newcomer test**: read each line as that newcomer. Would they ask "which one?", "what is that?" or "so what?" If yes, rewrite it. Diagram labels may be short noun phrases, but they still name the thing: "Slack bot", not "Bot".

## First-principles thinking (private)

Run before writing; only its outcome appears (section 1.3 and section 2.5):

| Step | Question | Output |
|---|---|---|
| 1. Strip assumptions | What do we believe only because "that's how it's done"? | Assumptions marked verified / unverified |
| 2. Fundamentals | What is undeniably true? (user need, hard limits, policy, data volume, latency, cost, ownership) | 3-5 "any solution must…" statements → 1.3 |
| 3. Rebuild | Simplest solution that satisfies only the fundamentals? | Seeds the long-list |
| 4. Challenge | Does each idea break a fundamental? | Set-aside ideas with the plain reason → 2.5 |

## Phase 1: Frame (private)
- DO: read every artefact in `DOCS_DIR` (plan → spike → spike-report → investigations → fixes) and the sources behind them: the ticket (description + every comment, via jira-ticket), linked spike docs and Confluence pages
- DO: harvest every option, variant, add-on, pro, con, suggestion, reviewer ask and question into a private list `Source · Kind · Item`. Each item is either used in the document or set aside with a reason; coverage is reported in EMIT, not written into the file
- DO: fix 4 things; ask only if missing and not inferable: **Audience** · **Meeting goal** (decide / align / inform) · **Ask** (exact decisions wanted) · **Key message** (one neutral sentence: the question being decided)
- IF: the material conflicts so the question can't be stated in one sentence → list the conflict to the user and STOP until resolved

## Phase 2: Shape the solutions
- DO: long-list every idea from the harvest + first principles; set aside ideas that break a fundamental or are clearly worse on every aspect (plain reason, → 2.5)
- DO: keep **2-3 solutions**. Never one alone; if only one survives, compare it with "Keep today's way"
- DO: classify everything else as a **variant** (pick one, sits under one solution) or an **add-on** (optional, layers on top of one or more solutions). Variants and add-ons never count toward the 2-3 limit and are written as sub-points of their solution
- DO: order solutions neutrally — smallest change first — never by score or preference
- DO: per solution and variant gather from artefacts: end-to-end flow, what changes, story points (feature-flow scale; not from an artefact → "Estimate for discussion"), blockers, pros, cons
- DO: every capability limit in the sources (an API that can create but not change or delete, a quota, a network rule, a policy) appears **with its consequence for every solution** (which requests stay manual, what share of demand that is, until when) — in 1.4, and in the comparison cells it affects. Never only in passing or only in the appendix
- DO: build 1.4 from `spike.md` "Capabilities and Limitations" (no spike → from the outside system's own documentation, read this session). Check every lifecycle need against what the system really offers: create, read one, list or search, change, delete, and related setup (keys, webhooks, access). A need with no documented or verified operation is a limit. An operation that is only announced, or that a role name hints at, is ⏳ or ❌, never ✅. For example: "The CFT Admin API has 5 operations (health, create application, create workflow, read one application, read one workflow), so listing, changing or deleting a setup, keys and webhooks stay manual in every solution"
- DO: story points on **one stated basis** for every solution (for example agent-assisted or hand-built), each line item new or reusing a named existing thing; the basis is written once under the 2.1 table. A deck estimate that differs from `spike.md` / `spike-report.md` → list the conflict in EMIT

## Phase 3: Compare objectively (before choosing)
The comparison is built and scored **before** the recommendation is chosen, and it must be wide enough that changing priorities can change the answer.

- DO: pick **≥ 14 aspects across ≥ 6 perspectives** from the catalogue (reuse spike criteria; add domain aspects). Drop an aspect only when every solution is identical on it — then list it in one line "Same for every solution: …"
- DO: for each aspect write "Best looks like" (≤ 8 words, names what is measured), the same yardstick for every column
- DO: set weights **before scoring**: perspective weights sum to 100, split across their aspects; one plain reason per perspective, grounded in plan/ticket priorities
- DO: score **row by row** (one aspect across all columns, then the next), 1-5 against the yardstick, with a short fact per cell (≤ 10 words) that names the thing it measures and reads clearly without the column header. No fact → `≈` and the cell is an estimate. Ties allowed. "Keep today's way" is always a column
- DO: include aspects where every solution is weak; no adjectives ("elegant", "simple"), only facts; no ⭐ or highlight in comparison tables
- DO: total = Σ(score × weight) / 5 → out of 100. Hard limits (security rule, external blocker with no date) are a separate "Must pass" row: ❌ means the solution can't be chosen regardless of total
- DO: run the **priority scenarios** (fixed presets below, plus any the audience cares about): recompute totals per scenario, record the top solution and its margin. A winner that changes across scenarios is a decision for the group, not hidden
- DO: only now choose the recommendation: the top total that passes every must-pass row, or a sequence ("Pipeline now, add the form when volume doubles") with the trigger to switch

| Perspective | Aspects (pick, add, or merge) |
|---|---|
| People (requesters, operators) | Ease of use · steps and hand-offs · wait time · training needed |
| Business | Time to first benefit · running cost · build cost (story points) · fit with goals |
| Engineering | Fit with today's stack · complexity added · maintainability · team skills |
| Operations | Reliability · monitoring and alerts · support load · recovery from failure |
| Security and compliance | Secret handling · least access · audit trail · data protection |
| Delivery risk | Outside dependencies · reversibility · migration effort · unknowns left |
| Future | Grows with volume · handles change and removal, not only create · flexibility for new needs |

| Scenario preset | Weight shift |
|---|---|
| Balanced | The weights as set |
| Security first | Security and compliance ×2, others scaled down to 100 |
| Fastest delivery | Business (time to first benefit) and Delivery risk ×2 |
| Lowest cost | Business (costs) and Operations (support load) ×2 |
| Easiest to run | Operations and Engineering (maintainability) ×2 |

## Phase 4: Write `presentation.md` (fixed structure)

Sections always in this order. Drop a sub-section only when it has nothing to say and renumber; never leave an empty heading.

```md
# <Title: the decision in plain words, ≤ 10 words>

> **<Card key>** · <Team> · <Date YYYY-MM-DD> · Status: For discussion

<Description: 2 plain sentences — what needs deciding and why now. No hint of the preferred solution>

## Contents
- [1. Background](#1-background)
  - [1.1 How it works today](#11-how-it-works-today)
  - … every numbered heading down to level 4 …
- [7. References](#7-references)
- [Appendix](#appendix)

---

## 1. Background
> 💡 **In short:** <one sentence: the problem and who feels it>

### 1.1 How it works today
One flowchart of today's journey (+ one system picture only if the problem lives in the architecture). One-line caption
### 1.2 The problem
Situation → Complication → Question in 3 short, complete sentences (see [Clear to a newcomer](#clear-to-a-newcomer)). Up to 3 headline numbers (big-number table) and at most one chart, only if it makes the problem obvious
### 1.3 What any solution must do
3-5 rows: | Any solution must | Because | — plain words. One line for scope: "Not part of this decision: …"
### 1.4 What the tools cannot do yet
One line: the limit that shapes every solution. Then | Need | Possible today | What it means for each solution | — one row per lifecycle need (create, read, list, change, delete, keys, webhooks, access…); ✅ yes · ❌ no · ⏳ announced, no date; plain words, no endpoint paths (those go in Appendix B)

[↑ Back to contents](#contents)

## 2. Solutions
> 💡 **In short:** <N> ways to solve it; <one neutral sentence on how they differ>

### 2.1 Solutions at a glance
Map flowchart: one node per solution, its variants and add-ons as sub-nodes, story points in labels. Every solution node the same class (`neutral`), variants `neutral`, add-ons `human` blue — no colour implies preference. Then a 3-column table: | Solution | In one sentence | Story points |
### 2.2 <Solution name>
> 💡 **In short:** <one plain sentence>
#### 2.2.1 How it works
End-to-end flowchart (trigger → every actor and system → outcome) + caption. At most one more visual, only for what is unique to this solution (for example a sequence, state or architecture view)
#### 2.2.2 Pros and cons
| 👍 Pros | 👎 Cons | — ≤ 4 rows; each cell one complete fact that says who or what is affected and why it matters
#### 2.2.3 Effort and blockers
| Work | Story points | — ≤ 5 rows + **Total**. Then one line: "Blocked by: …" or "No blockers"
#### 2.2.4 Variant <name>
Only when the solution has variants (pick one). One sentence on what differs from the main path, a flowchart only if the flow differs, | 👍 Pros | 👎 Cons | ≤ 3 rows, and "Effort: +N or −N story points versus the main path"
#### 2.2.5 Add on <name>
Only when an add-on exists. Same shape as a variant; first line names which solutions it fits
### 2.3 <Solution name>
(same shape)
### 2.4 <Solution name>
Only when 3 solutions are shortlisted
### 2.5 Ideas we set aside
| Idea | Why not | — one row each, plain reason (names the "must do" from 1.3 it breaks)

[↑ Back to contents](#contents)

## 3. Comparison
> 💡 **In short:** <neutral sentence: where the solutions differ most>

### 3.1 Side by side
| Perspective | Aspect | Best looks like | Weight | Keep today's way | <Solution> | <Solution> | <Solution> |
Cells: `🟩 5 · <fact>` (scale 🟥 1 · 🟧 2 · 🟨 3 · 🟩 4-5, `≈` = estimate). Rows grouped by perspective, ≥ 14 aspects. Then a **Must pass** row (✅ / ❌ + reason), then **Weighted total out of 100**. One line: "Same for every solution: …". One line: "Total = sum of score × weight ÷ 5. Change any weight and recompute"
### 3.2 Weighted result
Bar chart of weighted totals (today included), bars in section 2 order, one colour. Caption
### 3.3 If priorities change
| Priority scenario | What changes in the weights | Top solution | Margin | — the presets + any audience-specific one. One sentence: stable winner, or which priority flips it
### 3.4 Effort versus value
Scatter (quadrant chart) placing each solution and variant; caption says positions are relative

[↑ Back to contents](#contents)

## 4. Recommendation
> ⭐ **Recommended:** <solution name (+ variant / add-on)> — <one sentence why>

### 4.1 Why this one
≤ 3 reasons, each linking to the comparison row or scenario that shows it. One `> ⚠️ **Watch out:**` for the biggest caveat. One line: "We would switch to <solution> if <trigger>"
### 4.2 How we would deliver it
| Phase | What | Story points | — ≤ 5 rows. Gantt only when an artefact gives dates, else a phases flowchart

[↑ Back to contents](#contents)

## 5. Risks and Open Questions
| Risk | Likelihood | Impact | Mitigation | — ≤ 5, for the recommendation
| Open question | Who can answer | — ≤ 5
| Question we expect | Short answer | See | — ≤ 6, from Phase 5: the hardest questions a leader will ask, plain words, `See` = section link

## 6. Decisions Needed
| # | Decision | Choices | Recommended |

## 7. References
Numbered list: artefacts as relative links (`[spike.md](./spike.md)` — "full evidence and scoring", `[critique.md](./critique.md)` — "reviewer questions, answers and challenges"), official docs with URL, related tickets (key only)

## Appendix
### A. Glossary
| Term | Plain meaning | — every acronym or technical term used above
### B. Technical detail
Only if engineers need something to verify the decision (limits, endpoints, field names). Otherwise drop
```

### Writing rules
- **Headings**: `## N. Title`, `### N.M Title`, `#### N.M.K Title`. Only letters, digits, single spaces, commas and the leading number's dots — no emoji, `-`, `/`, `&`, `:`, `(`, `)`, `—` (they break anchors across GitLab/GitHub/VS Code). Every heading unique
- **Anchors**: slug = heading text → lowercase → delete every char except letters, digits, spaces, `-` → spaces to `-`. `#### 2.2.1 How it works` → `#221-how-it-works`. Contents lists every heading to level 4 except `Contents`; each top-level section ends with `[↑ Back to contents](#contents)`
- **Cross-references**: section links only (`see [3.3](#33-if-priorities-change)`). No forward link to section 4 from sections 1-3
- **Length**: paragraphs ≤ 2 sentences of ≤ 20 words each; a table cell is one complete idea (usually 8 to 15 words; score cells in 3.1 ≤ 10 words), per [Clear to a newcomer](#clear-to-a-newcomer); prefer table > bullets > prose; every `##` opens with one `> 💡 **In short:**` line (section 4 opens with the ⭐ line instead)
- **Icons** carry meaning, one per cell max: ✅ ❌ ⛔ 🔗 👤 ⚙️ 🗄️ 🌐 ⏳ and the 🟥🟧🟨🟩 score scale. ⭐ appears only in section 4 and the Decisions table
- **Callouts**: `> 💡 **In short:**` · `> ⭐ **Recommended:**` (section 4 only) · `> ⚠️ **Watch out:**` (max one per section)
- **Tone**: neutral and factual everywhere; even the recommendation states evidence, never persuasion
- **Flows are pictures**: a journey, process, hand-off chain or message sequence is always a Mermaid diagram, never table rows (`| # | Who | Does | Then |`, `| Step | What happens |`). Tables hold numbers, comparisons, decisions, risks and limits

### Visuals
[visuals.md](./visuals.md) is the single source for palette, init lines and render-tested templates; use its selection guide to pick the **one visual that answers each question**. Budget for this document (everything else stays in `spike.md`):

| Section | Visuals |
|---|---|
| 1.1 | Today's flowchart · + 1 system picture (C4 context, cloud, deployment or network) if the problem lives there |
| 1.2 | ≤ 1 chart (line, bar, pie, Sankey, heatmap or flame graph) |
| 2.1 | Solutions map |
| 2.x | End-to-end flowchart · + ≤ 1 view unique to that solution (sequence, activity, state, C4 container, microservices, cloud, deployment, ERD, data flow, CI/CD, git branching, dependency graph, class) |
| 2.x.4 / 2.x.5 | Flowchart only if the flow differs |
| 3 | The side-by-side table is the heatmap · bar chart of totals · effort versus value scatter |
| 4.2 | Gantt (real dates) or phases flowchart · burndown only if sprints are given |

- Plain labels in every visual that name the thing ("Slack bot", not "Bot") — no codes (see No abbreviations); visual codes from visuals.md are for authoring, never written into the file
- Caption: `*Figure N. What it shows.*` — add "Details in [spike.md](./spike.md)" when it comes from there; no finding codes
- Comparison visuals use one colour for every solution; no highlight before section 4
- **Render and look**: render every block with jira-ticket `render_diagrams.py presentation.md --out <DOCS_DIR>/presentation-assets/figures`. It uses Mermaid (open source), run locally in a headless browser, unsandboxed; each PNG is the diagram's screenshot. Open every PNG and fix the source until labels are whole. Never use online renderers or share links (mermaid.ink, kroki.io, mermaid.live): they send the diagram text to an outside server. Can't render (no Node.js 22.13 or later, no Chrome, Chromium or Edge) → STOP and say what is missing; never swap a diagram for a table
- **Screenshots in the Markdown, on request**: when the user asks, add `![<caption text>](./presentation-assets/figures/<name>.png)` on its own line under each caption, and show the PNGs. The Mermaid block stays as the source; re-render after every change to it

## Phase 5: Challenge and self-check (all must pass before EMIT)

**5.1 Challenge.** CALL: CRITIQUE_LOOP(ARTIFACT=presentation.md, KIND=deck, SOURCES=every artefact in `DOCS_DIR` + sources read in Phase 1, PREVIOUS=the last `presentation.md` (backup or `git show HEAD:`) when re-running) and follow deep-think `critique.md` end to end. On top of its panel and sweep, a deck must also survive:
- **Neutrality attack**: could a reader guess the recommendation before section 4 from order, wording, colours, icons, cell lengths or which cons are listed?
- **Fairness attack**: blind test of 3.1 (hide the column names: do the cells still read fairly?); every must-pass rule applied to every column; scenario margins under 3 points called a tie in 3.3
- **Number attack**: `check_numbers.py` passes; every number in an `In short` line, the ⭐ line, 4.1, 4.2 and the Decisions table equals the number in the section it summarises; phases in 4.2 add up to the solution totals
- **Omission attack**: diff against PREVIOUS: every removed risk, row, constraint or caveat is intentional; every harvested item used or set aside
- **Newcomer attack**: apply the [newcomer test](#clear-to-a-newcomer) to every `In short` line, table cell and label. Flag every fragment that leaves out who, which or so-what, and every term used before it is explained
- **Leader attack**: the 6 questions the panel found hardest are answered in the body, and listed with short answers in the section 5 "Question we expect" table
- Fix → recompute everything downstream (totals, scenarios, charts, quadrant, recommendation, Decisions) → repeat until the loop exits `PASS`. `BLOCKED` → STOP and ask the user

**5.2 Self-check.**

| Check | Pass if |
|---|---|
| Challenged | CRITIQUE_LOOP exited `PASS`: no open Critical or Major; `critique.md` written; questions table present in section 5 |
| Numbers | `python3 .github/skills/deep-think/scripts/check_numbers.py presentation.md` passes; summary lines match their sections |
| Consequences | 1.4 exists; every lifecycle need is a row; every capability limit states its consequence for every solution; nothing marked ✅ without a documented or verified operation |
| Flows are pictures | No table lists the steps of a flow (grep in confluence.md Self-check finds nothing); every PNG in `presentation-assets/figures/` rendered and opened |
| Order | Sections 1-7 + Appendix in order; recommendation appears nowhere before section 4 (title, description, map colours, table order, ⭐) |
| Solutions | 2-3 solutions, each with flow, pros and cons, effort total; variants and add-ons are sub-sections of their solution |
| Comparison | ≥ 14 aspects across ≥ 6 perspectives; yardstick per aspect; weights sum to 100; "Keep today's way" column; must-pass row; scenarios table present; no adjectives or ⭐ in 3.1 |
| Plain words | grep finds no ID patterns (`\b[OCFHV][0-9]+\b`, `\b[0-9][A-Z]\b`), no `SP`, `e.g.`, `vs`, `prod`, `env`, `config`; every acronym is in the Glossary |
| Clear | Every sentence, cell and label passes the newcomer test: it says who, what and which, and why it matters where there is a consequence; no `;` chains in cells; no undefined term |
| Short | ≤ ~250 lines; no hypotheses, research, source-coverage, visual-index or estimation sections; pros/cons ≤ 4 rows |
| Format | No `marp:`, no YAML front matter, exactly one `---` (after Contents) |
| Links | Every `](#...)` matches a heading slug; Contents covers `##`-`####`; every relative link or image exists |
| Headings | No emoji, `-`, `/`, `&`, `:`, `(`, `)`, `—`; all unique |
| Visuals | Within the budget; every Mermaid block starts with its init line from visuals.md; every flowchart node has a palette class; every visual captioned |
| Traceable | Every number traces to an artefact or is labelled "Estimate for discussion" |
| Public-safe | grep: zero `<!--`, `Say:`, `Likely Q`, `my lean`, `meeting goal`, `TBD at meeting`; no secrets, IPs, hostnames, personal data |
| Squint test | The `In short` lines alone tell the story: problem → solutions → how they compare → recommendation |

EMIT: path · line count · solutions (+ variants and add-ons) with story-point totals · weighted totals and scenario winners · recommendation · Decisions table (for pre-read) · harvested source items vs used / set aside (with any dropped item named) · visuals used · viewer note (needs a Mermaid-capable viewer: GitLab, GitHub, or VS Code Markdown preview with Mermaid) · artefact conflicts found · critique summary (passes, findings by severity and verdict, steelman verdict, what changed because of it) · offer: "Publish a front-end-only Confluence spike page from this deck? I'll show the page path and title first" (skip if Phase 6 already ran).

## Phase 6: Confluence page (optional)
Only when the user asks for it ("publish", "post to Confluence", "spike page") or says yes to the offer in EMIT. Follow [confluence.md](./confluence.md) end to end:
- DO: pick the mode (pre-read before the decision, record after it) and build `<DOCS_DIR>/confluence/page.md` from `presentation.md` (+ `spike-report.md`, decisions the user recorded). **Front end only**: keep the story, cut evidence and engineering detail (its Keep versus cut table)
- DO: carry every deck visual over (its Visuals table): diagrams as ```` ```mermaid ```` blocks copied from the deck with their captions, charts as native charts, the comparison as a coloured table. Never drop a figure
- DO: render the diagrams (jira-ticket `render_diagrams.py page.md --out <DOCS_DIR>/confluence/figures`, unsandboxed: it starts a local headless browser) → open every PNG and fix the Mermaid source until labels are whole and readable
- DO: find the parent page by its placement steps (existing page → team `Spikes [<Team>]` page → topic page) and the title `<KEY> - [SPIKE] <decision in plain words>`
- DO: convert and render-check (jira-ticket `md_to_confluence.py --figures`, `publish-page.sh --figures … --check`) → fix until both pass, then run its Self-check
- CALL: CRITIQUE_LOOP(ARTIFACT=confluence/page.md, KIND=page, SOURCES=presentation.md + critique.md, PREVIOUS=the published version when updating) → weight the newcomer and requester personas (the page is read cold, without the presenter); every number, name and decision matches the deck; nothing cut that a leader needs; the questions table is in section 6 → append to `critique.md`
- DO: show the user mode, full page path, title, outline and figures → publish only on yes (`publish-page.sh --figures …` uploads each PNG as an attachment and checks the saved page shows them all) → record `confluence/page.json`; re-runs update the same page

## Constraints
- Documents only; no Jira/Confluence/Slack writes unless asked. The Phase 6 publish is the one exception, and it needs the user's yes for that publish
- Never edit other artefacts unless asked — list conflicts instead
- Update `presentation.md` in place on re-run; don't create variants
- After EMIT → CALL: SUGGEST_NEXT(Present, decisions made) — decisions flow back through generate-plan Refine
- Never EMIT or publish with an open Critical or Major critique finding, and re-run the challenge after every change the user asks for (a re-estimate or a new fact can break numbers elsewhere)
- Never make the deck look stronger by hiding, softening or dropping a real weakness: fix it, answer it, or state it as an open question or accepted risk
