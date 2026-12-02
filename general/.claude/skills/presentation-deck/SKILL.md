---
name: presentation-deck
description: "Turn work artefacts (plan.md, spike.md, spike-report.md, investigation reports) into a public, audience-ready presentation.md for tech AND non-tech audiences, built with first-principles thinking: Title, Description, Problem Statement, Hypotheses + Evidence + Research, 2-3 shortlisted solutions each with an end-to-end flowchart, story points, blockers and trade-offs (options may carry variants and add-ons, each with its own pros/cons), Recommendation, Decisions, References. Numbered sections (1, 4.2, 5.2.1) with a clickable contents menu, colour-coded Mermaid diagrams (option map, pie, quadrant) and a source-coverage appendix so nothing from the ticket or linked spike docs is lost. Use when asked to present, share, make a deck/slides, prepare a discussion doc, walk the team through a spike/plan, brief PM/devs/stakeholders, or after a spike to present results."
metadata:
  category: communication
  tier: standard
  status: active
  invocation: explicit
---

# Presentation Deck

**Input**: `DOCS_DIR` artefacts (+ audience, meeting goal) → **Output**: `<DOCS_DIR>/presentation.md` (+ optional `<DOCS_DIR>/presentation-assets/`)

Load **docs-folder** and **feature-flow** skills. Never invent facts: every number, claim, estimate and risk traces to an artefact in `DOCS_DIR` or a source read this session (cited in section 10 References).

## What this document is

A **discussion and sharing document**, shown as-is on a big screen and sent to anyone afterwards. Readers range from engineers to PMs, ops and business owners. It must:
- Be **public-safe**: no secrets, tokens, IPs, hostnames, personal data, internal-only jokes, presenter notes or tactics
- Be **readable by non-tech** people: every major section opens with a plain-language `> 💡 **In short:**` line; jargon is explained once in the Glossary (Appendix A)
- Be **navigable**: numbered sections + clickable contents menu, so anyone can jump to `4.2` or `5.2.3` during discussion
- Be **visual**: a diagram, table or image wherever it explains faster than words
- Be **decision-oriented**: end with concrete decisions/questions for the group
- Be **complete**: every option, pro/con, suggestion and question in the ticket and its linked spike docs is either used or visibly dropped (Appendix D)
- Be **one scrolling document**: never slide syntax (`marp: true`, front matter, `---` between slides). GitLab/GitHub/VS Code render slide decks as a confusing stream of rules and headings

What is **never** in the file: speaker notes, HTML comments (`<!-- -->`), "Say:", "Likely Q", meeting logistics (agenda, timing, "ask today"), presenter opinions ("my lean is…"), "who might object" commentary, placeholders like `TBD at meeting`.

## First-principles thinking (mandatory)

Applied before writing and visible in the document (section 3.3):

| Step | Question | Output |
|---|---|---|
| 1. Strip assumptions | What do we believe only because "that's how it's done"? | List of assumptions, each marked verified / unverified |
| 2. Fundamentals | What is undeniably true? (user need, hard limits, laws/policy, physics of the system: data volume, latency, cost, ownership) | 3-6 "must be true" statements, each with evidence |
| 3. Rebuild | What is the simplest solution that satisfies only the fundamentals? | Seeds the solution long-list (section 5.1) |
| 4. Challenge | Does each option violate any fundamental? | Eliminated options with the violated fundamental named |

Never pattern-match to "the usual fix". If the obvious approach breaks a fundamental, say so and show why.

## Phase 1: Frame (private — never written into the file)
- DO: read every artefact in `DOCS_DIR` (plan → spike → spike-report → investigations → fixes). Read sources, not summaries of them
- DO: **harvest the sources** behind them: the ticket (description + every comment, via jira-ticket), every attached or linked spike doc, and linked Confluence pages (team spike pages are a format reference too). List each item as `Source · Kind (option / variant / pro / con / suggestion / reviewer ask / question / rejected alternative) · Item`. Keep the list private; its coverage goes to Appendix D
- DO: borrow the good structure you find in those sources rather than their prose: options split into **alternatives (pick one)** vs **additive (layers on top)**, a Task × Option matrix with SP, a plain "key differences" list, "suggestions carried forward", "asks for reviewers"
- DO: fix 4 things; ask only if missing and not inferable: **Audience** (who decides, who builds, who is affected) · **Meeting goal** (decide / align / inform) · **Ask** (exact decisions wanted) · **Key message** (one sentence)
- IF: you can't write the key message in one sentence → the material conflicts; list the conflict to the user and STOP until resolved
- DO: run the first-principles table above on the artefact content

## Phase 2: Shortlist solutions
- DO: build a long-list of every option found in the artefacts and the harvest (spike "Alternatives Considered", ticket "possible approaches", linked spike docs, comments, team discussion) + any option derived from fundamentals in step 3. Long-list table gains no Source column in the deck; sources live in Appendix D
- DO: eliminate options that break a fundamental or are clearly dominated; record the reason (goes to section 5.1)
- DO: keep the **2-3 best** options for discussion. Exactly 1 is marked **Recommended**; never present a single option alone (if only one survives, compare it against "Do nothing / keep today's way")
- DO: for each shortlisted option gather: end-to-end flow, what changes, story points, blockers/dependencies, trade-offs, risks — all from artefacts
- DO: classify each surviving idea as an **option**, a **variant** of an option (alternatives: the team picks one), or an **add on** (additive: layers on top of one or more options). Variants and add-ons don't count toward the 2-3 option limit. Give variants short tags (`2A`, `2B`) reused in every table and diagram
- IF: the user or a source names a new variant mid-way → add it as a variant with its own pros/cons and SP, sized on the same scale; say in Appendix D where it came from

### Story points
- Use feature-flow **Story Points** (one scale across plan, spike, deck, Jira). Show the basis per work item; a work item > 5 SP → split it
- Not from an artefact → label the total `Estimate for discussion`

## Phase 3: Write `presentation.md` (fixed structure)

Sections are numbered and always in this order. Drop a sub-section only if it has no content and renumber the rest; never leave an empty heading. Top-level sections 1-10 are always present (write one line "Not applicable — <reason>" if truly empty).

```md
# <Title: plain words, the topic, ≤ 10 words>

> **<Card key>** · <Team> · <Date YYYY-MM-DD> · Status: For discussion

<Description: 2-3 plain sentences — what this is, why we're looking at it, what we want from the audience>

## Contents
- [1. Summary](#1-summary)
  - [1.1 The answer](#11-the-answer)
  - [1.2 What we need from you](#12-what-we-need-from-you)
- [2. Background](#2-background)
  - … every numbered heading down to level 3 (e.g. 5.2.1) …
- [10. References](#10-references)
- [Appendix](#appendix)

---

## 1. Summary
> 💡 **In short:** <one sentence a non-tech reader understands>

### 1.1 The answer
Option map flowchart first (one node per option/variant/add on, SP in the label, recommended node `auto` green, later options `wait` amber, add ons `human` blue) + colour key. Then `> ⭐ **Recommended:** [link]`, ≤ 3 reasons as `# · Reason · Evidence` table, and a `> ⚠️ **Watch out:**` callout for the biggest caveat

### 1.2 What we need from you
The decisions wanted (short list; full table in [9](#9-decisions-needed))

[↑ Back to contents](#contents)

## 2. Background
### 2.1 How it works today
As-is end-to-end flowchart + 1-line caption
### 2.2 Who is involved
Actors/systems table (who · role · impacted how)

## 3. Problem Statement
### 3.1 The problem
Situation → Complication → Question (3 short lines). Who is affected, what breaks, how often
### 3.2 Why it matters
Impact numbers (big-number table: bold value per column) + a `pie` when a share explains the problem (e.g. new vs change requests): users, time, cost, incidents, risk
### 3.3 What must be true
First-principles fundamentals table: # · Fundamental · Evidence. Plus assumptions challenged (verified ✅ / unverified 🟡 / false ❌)
### 3.4 Scope
In scope / Out of scope (2-col table)

## 4. Hypotheses and Evidence
### 4.1 H1 <hypothesis as a plain statement>
| Hypothesis | How we tested | Evidence | Verdict |
Verdict: ✅ Confirmed · ❌ Rejected · 🟡 Inconclusive. Diagram/screenshot if it proves the point faster
### 4.2 H2 …
### 4.N Research findings
External research table: Topic · Finding · Source link ([10](#10-references))

## 5. Solution Options
### 5.1 All options considered
Long-list table: Option · Kept / Dropped · Why (name the violated fundamental from 3.3)
### 5.2 Option A <name>
> ⭐ **Recommended** (only on the recommended option) · 💡 **In short:** <one plain sentence>
#### 5.2.1 How it works end to end
Flowchart of the full journey (trigger → every actor/system → outcome), then a sequenceDiagram if ≥ 3 systems talk to each other
#### 5.2.2 What changes
| Type (ADD / UPDATE / REMOVE / NO CHANGE) | What | Who notices |
#### 5.2.3 Effort
| Work item | Story points | Basis | + **Total** row
#### 5.2.4 Blockers and dependencies
| Item | Type (⛔ blocker / 🔗 dependency) | Owner team | Unblocks when |
#### 5.2.5 Trade offs
| 👍 Gains | 👎 Costs |
#### 5.2.6 Risks
| Risk | Likelihood | Impact | Mitigation |
### 5.3 Option B <name>
(same 5.3.1-5.3.6)
### 5.4 Option C <name>
Only when 3 options are shortlisted
### 5.x Option with variants (replaces 5.x.1-5.x.6 for that option)
> 💡 **In short:** … then one line: "Foundation, pick one variant: 2A *or* 2B. Add on (optional): <name>"
#### 5.x.1 Variants at a glance
Comparison table: rows = what differs (✅ 🟡 ❌ per cell), columns = variants tagged 🟧 2A / 🟦 2B, last row Effort. Then a `> 💡 **Key difference:**` callout in ≤ 3 plain sentences (what each variant reduces, moves or risks)
#### 5.x.2 Variant 2A <name>
Flowchart (palette classes, red `risk` node for one-off migrations) + caption · 👍 Pros / 👎 Cons table · optional "Suggestions carried from <source>" line · optional sub-choice table (Choice · Verdict) when the variant has an open design choice
#### 5.x.3 Variant 2B <name>
Same shape as 5.x.2
#### 5.x.4 Add on <name>
Same shape; first line states which variants it sits on
#### 5.x.5 Effort
Task × variant matrix: | Work item | 2A | 2B | Story points | with ✅ / — per cell, a **Foundation total** row per variant and one add-on row. Then a combinations table (Build · SP): each variant alone, each with the add on, and any cross-option pairing
#### 5.x.6 Blockers and dependencies
Same table; prefix variant-only items (`⛔ blocker, 2A only`)
#### 5.x.7 Risks
Same table; prefix each risk with its variant (`2A:` / `2B:` / `Both:`)

## 6. Comparison and Recommendation
### 6.1 Side by side
Criteria rows × option columns (one column per variant, plus one per option + add on combination): fits fundamentals, user impact, story points, time to value, blockers, risk, reversibility, run cost. Use ✅ 🟡 ❌ ⛔ at the start of every cell so the table reads as a colour scorecard
### 6.2 Effort vs value
quadrantChart (or a 2×2 table) placing each option and variant; caption says positions are relative, for discussion
### 6.3 Why we recommend Option X
3 reasons, each pointing back to evidence (e.g. "see 4.1")

## 7. Delivery Plan
Phases/milestones of the recommended option: table Phase · Scope · SP · Depends on. Optional flowchart of phases. No calendar dates unless an artefact gives them

## 8. Risks, Blockers and Open Questions
### 8.1 Top risks (≤ 5, across the recommendation)
### 8.2 Open questions
| # | Question (public wording) | Why it matters | Who can answer |

## 9. Decisions Needed
| # | Decision / question | Options | Recommended |
Owner column only when already agreed

## 10. References
Numbered list: artefacts in DOCS_DIR as relative links (`[spike.md](./spike.md)`), official docs/standards with URL, related tickets (key only). Every external claim in the doc cites one of these

## Appendix
### A. Glossary
Term · Plain meaning (every acronym/jargon used anywhere above)
### B. Technical detail
Endpoints, configs, limits, error codes, field names, file paths — anything engineers need to verify later
### C. How we estimated
Story-point scale used (feature-flow) + basis per item + assumptions
### D. Source coverage
| Source item | Where covered | — one row per harvested item (ticket description, each comment, each linked doc's options, suggestions and questions); "dropped" items link to 5.1
```

### Writing rules
- **Headings**: `## N. Title`, `### N.M Title`, `#### N.M.K Title`. Only letters, digits, single spaces, commas and the leading number's dots — no emoji, dashes, `/`, `&`, `:`, `(`, `)` or `—` in headings (they break or diverge anchors across GitLab/GitHub/VS Code). Every heading text is unique
- **Anchors**: slug = heading text → lowercase → delete every char except letters, digits, spaces, `-` → spaces to `-`. `### 5.2.1 How it works end to end` → `#521-how-it-works-end-to-end`. Contents lists every heading to level 4 (`####`) except `Contents`; each top-level section ends with `[↑ Back to contents](#contents)`
- **Cross-references**: cite by section link, e.g. `proved in [4.1](#41-h1-<slug>)`. Forward links allowed only from 1 Summary, or to 10 References and the Appendix
- **Plain first, detail after**: each `##` starts with the `> 💡 **In short:**` line; technical depth lives in the sub-sections and Appendix B. Explain each acronym on first use or link to `[Glossary](#a-glossary)`
- **Paragraphs** ≤ 3 sentences. Prefer table > bullets > prose. Table cells ≤ 12 words
- **Icons** carry meaning, one per cell max: ✅ yes/works · 🟡 partial · ❌ no · ⛔ blocker · 🔗 dependency · ⭐ recommended · 👤 person · ⚙️ automated · 🗄️ data store · 🌐 external system · ⏳ waiting · 🟧 🟦 variant tags
- **Callouts** (blockquote + emoji + bold label, renders everywhere): `> 💡 **In short:**` · `> ⭐ **Recommended:**` · `> ⚠️ **Watch out:**` · `> 💡 **Key difference:**`. Max one ⚠️ per section
- **Pros and cons** always as a 2-column `| 👍 Pros | 👎 Cons |` (or Gains/Costs) table, ≤ 6 rows, one idea per cell, per option, per variant and per add on
- **Tone**: neutral and factual; state options and the recommendation with evidence, never persuasion tactics

### Visuals
Every option's 5.x.1 MUST have an end-to-end flowchart. Sections 2.1 and 6.2 SHOULD have one. Add more wherever a picture explains faster.

| Visual | Use for | Mermaid |
|---|---|---|
| End-to-end flow | journeys, as-is vs to-be | `flowchart LR` (≤ 6 nodes) / `TD`, ≤ 12 nodes, `subgraph` per actor/system |
| Interaction | ≥ 3 systems exchanging calls | `sequenceDiagram`, ≤ 6 participants |
| Effort vs value | option comparison | `quadrantChart` |
| Phases | delivery plan | `flowchart LR` of phases (no dates) |
| Share / volume | where time/cost/errors go | `pie` |
| Option map | 1.1: every option, variant, add on and its SP | `flowchart LR` with palette classes |

Flowchart template — always the init line, a class on **every** node, the `linkStyle` line (readable in light AND dark viewers and on a projector):
```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'18px','lineColor':'#777777','edgeLabelBackground':'#ffffff','primaryTextColor':'#111111'}}}%%
flowchart LR
  A[👤 Agency fills form]:::human --> B[⚙️ Bot drafts card]:::auto --> C{👤 Engineer approves}:::human
  C -->|No| D[⛔ Rejected]:::risk
  C -->|Yes| E[🗄️ Saved]:::neutral
  classDef neutral fill:#ffffff,stroke:#333333,stroke-width:2px,color:#111111
  classDef auto fill:#1e6b3a,stroke:#0f3d20,stroke-width:2px,color:#ffffff
  classDef human fill:#1f4e79,stroke:#0b2a4a,stroke-width:2px,color:#ffffff
  classDef wait fill:#7a4f00,stroke:#4a3000,stroke-width:2px,color:#ffffff
  classDef risk fill:#9b1c1c,stroke:#5c0f0f,stroke-width:2px,color:#ffffff
  linkStyle default stroke:#777777,stroke-width:3px
```
- Only these 5 classes (text contrast ≥ 6.5:1; WCAG 2.2 SC 1.4.3/1.4.11). Every `classDef` sets `fill`, `stroke`, `color`. No pastel fills. Labels ≤ 5 words, no `<br/>`, never a bare lowercase `end` in a label
- Colour key line under any diagram where ≥ 2 colours carry meaning: "Blue = person · Green = automated · Amber = waiting · Red = blocked/risk"
- sequenceDiagram: start with `%%{init: {'theme':'base','themeVariables':{'fontSize':'16px','actorBkg':'#1f4e79','actorTextColor':'#ffffff','actorBorder':'#0b2a4a','signalColor':'#777777','signalTextColor':'#111111','noteBkgColor':'#ffffff','noteTextColor':'#111111','noteBorderColor':'#333333'}}}%%`
- Caption every visual with one italic line stating what it shows
- pie: start with `%%{init: {'theme':'base','themeVariables':{'fontSize':'18px','pie1':'#1e6b3a','pie2':'#7a4f00','pie3':'#1f4e79','pie4':'#9b1c1c','pieSectionTextColor':'#ffffff','pieTitleTextColor':'#111111','pieLegendTextColor':'#111111','pieStrokeColor':'#ffffff'}}}%%` and `pie showData`
- quadrantChart: start with `%%{init: {'theme':'base','themeVariables':{'quadrant1Fill':'#fdf3e1','quadrant2Fill':'#e6f4ea','quadrant3Fill':'#f2f2f2','quadrant4Fill':'#fbe9e9','quadrantPointFill':'#1f4e79','quadrantPointTextFill':'#111111','quadrantTitleFill':'#111111','quadrantXAxisTextFill':'#111111','quadrantYAxisTextFill':'#111111'}}}%%` (light quadrant fills are allowed here only: dark text sits on them)

**Images / illustrations**
- Reuse images already in `DOCS_DIR` (e.g. `figma/` cache, investigation screenshots) via relative path: `![Agency form today](./figma/<file>.png)`. New images go in `<DOCS_DIR>/presentation-assets/`
- Every image has meaningful alt text + an italic caption. Mask personal data, tokens, hostnames before use
- Never hotlink external images or invent screenshots/mock-ups that don't exist

## Phase 4: Self-check (all must pass before EMIT)
| Check | Pass if |
|---|---|
| Structure | Sections 1-10 + Appendix present in order; 2-3 options in 5; exactly one ⭐ Recommended |
| First principles | 3.3 lists fundamentals with evidence; every dropped option in 5.1 names the fundamental it breaks |
| Hypotheses | Each H has test + evidence + verdict; no ✅ without evidence |
| Option completeness | Every shortlisted option has 5.x.1-5.x.6 incl. an end-to-end flowchart and an SP total; an option with variants has the variant layout (glance table, one section per variant and add on, each with a flowchart and 👍/👎 table, Task × variant matrix) |
| Source coverage | Every harvested item appears in Appendix D with a working link; nothing from the ticket comments or linked spike docs is silently dropped |
| Format | No `marp:`, no YAML front matter, exactly one `---` (after Contents) |
| Links | Every `](#...)` matches a heading slug (rule above); Contents covers all `##`-`####` headings; every relative file link/image exists |
| Headings | No emoji, `-`, `/`, `&`, `:`, `(`, `)`, `—` in headings; all unique |
| Non-tech | Every `##` has the `In short` line; every acronym is explained or in the Glossary |
| Squint test | Reading the `In short` lines alone tells the whole story |
| Visual contrast | Every Mermaid node has a palette class; init + `linkStyle default` present; no pastel node fills; 1.1 has the option map; pie/quadrant use their init lines |
| Traceable | Every number/estimate traces to an artefact or is labelled "Estimate for discussion" with its basis |
| Public-safe | grep: zero `<!--`, `Say:`, `Likely Q`, `Transition`, `my lean`, `meeting goal`, `TBD at meeting`; no secrets/IPs/hostnames/personal data |
| Decisions | 9 lists concrete questions with options and the recommendation |

EMIT: path · section count · options shortlisted (+ recommended) · variants and add ons per option · SP totals per option and variant · source items harvested vs covered · the Decisions table (for pre-read) · viewer note (needs a Mermaid-capable viewer: GitLab, GitHub, or VS Code Markdown preview with Mermaid) · artefact conflicts found.

## Constraints
- Documents only; no Jira/Confluence/Slack writes unless asked
- Never edit other artefacts unless asked — list conflicts instead
- Update `presentation.md` in place on re-run; don't create variants
- After EMIT → CALL: SUGGEST_NEXT(Present, decisions made) — decisions flow back through generate-plan Refine
