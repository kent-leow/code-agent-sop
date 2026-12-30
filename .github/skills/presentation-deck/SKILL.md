---
name: presentation-deck
description: "Turn work artefacts (plan.md, spike.md, spike-report.md, investigation reports) into a short, public, decision-focused presentation.md for tech and non-tech audiences: the problem, 2-3 solutions (flow, pros and cons, effort), a weighted comparison, the recommendation, risks and decisions needed. Plain words, no internal codes, a few evidence-grounded diagrams and charts (visuals.md). Challenged internally by the deep-think critique loop before it is shown. Optional Phase 6 publishes a front-end-only Confluence spike page (confluence.md) after approval. Use when asked to present, share, make a deck or slides, prepare a discussion doc, brief PM / devs / stakeholders, present a spike, publish a spike or post to Confluence."
metadata:
  category: communication
  tier: standard
  status: active
  invocation: explicit
---

# Presentation Deck

**Input**: `DOCS_DIR` artefacts (+ audience, meeting goal) → **Output**: `<DOCS_DIR>/presentation.md` (+ `presentation-assets/`, optional `confluence/` via Phase 6)

Load **docs-folder**, **feature-flow**, **deep-think** (CRITIQUE_LOOP) and read [visuals.md](./visuals.md). Every number, claim and estimate traces to an artefact in `DOCS_DIR` or a source read this session.

## What this document is

**One decision.** The problem, the real solutions, a fair comparison, a recommendation. Shown on a big screen, read later by anyone from engineer to business owner.
- **Short**: ≤ 10 minutes, about 150-250 lines. Evidence and workings stay in `spike.md` and are linked
- **Neutral until section 4**: order, wording, colours and icons before the recommendation give no hint of it
- **Plain**: see [Plain words](#plain-words)
- **Visual**: a few decisive diagrams and charts ([Visuals](#visuals))
- **Public-safe**: no secrets, tokens, IPs, hostnames, account IDs, personal data
- **One scrolling Markdown file**: no slide syntax, no speaker notes, no HTML comments, no placeholders, no process sections (hypotheses, research logs, source coverage, visual index, critique results, estimation workings)

## Plain words

Write for someone who joined today and reads without the presenter.
- Full names, never codes: no `O1`, `C3`, `F5`, `V12`, `2A`; no `SP`, `prod`, `env`, `config`, `e.g.`, `vs`. Acronyms only when they are the everyday name (API), spelled out once and listed in the Glossary
- Each sentence says who does what to which thing, and why it matters when there is a consequence ("The API can only create, so changes are still done by hand")
- One idea per sentence, ≤ 20 words, keep the small words; a table cell is one complete idea (about 8-15 words)
- Every number has its unit and what it counts ("10 of the 16 requests in 2026")
- Name each solution by what it does in 1-3 words and reuse that name everywhere

## Phase 1: Frame (private)
- DO: read every artefact in `DOCS_DIR` and the ticket (description + comments via jira-ticket)
- DO: note every option, pro, con and reviewer question found; each is used or set aside (reported in EMIT, not in the file)
- DO: fix **Audience**, **Meeting goal** (decide / align / inform), **Ask** (decisions wanted), **Question** (one neutral sentence). Ask only if missing and not inferable
- IF: the material conflicts so the question can't be stated in one sentence → tell the user and STOP

## Phase 2: Shape the solutions
- DO: first principles: drop assumptions, write 3-5 "any solution must…" statements, find the simplest thing that satisfies them
- DO: keep **2-3 solutions** (never one alone; else compare with "Keep today's way"), smallest change first. Other ideas become a **variant** or **add-on** under a solution, or are set aside with a plain reason
- DO: per solution: flow, pros, cons, story points (one basis for all; no artefact value → "Estimate for discussion"), blockers
- DO: every limit of an outside system (cannot list, change or delete; quota; policy) is stated with its consequence for each solution. Never mark ✅ without a documented or verified operation

## Phase 3: Compare (before choosing)
- DO: reuse the spike's aspects and weights when present; else pick **6-10 aspects** that matter, weights summing to 100, set before scoring
- DO: score row by row, 1-5, with a short fact per cell; `≈` = estimate. "Keep today's way" is always a column. A **Must pass** row (✅ / ❌) marks solutions that can't be chosen
- DO: total = Σ(score × weight) / 5. Margin under 3 points = a tie for the group to decide
- DO: only now choose the recommendation (top total that passes every must, or a sequence with a switch trigger)

## Phase 4: Write `presentation.md`

Fixed order. Drop a sub-section only when it has nothing to say, and renumber.

```md
# <The decision in plain words, ≤ 10 words>

> **<Card key>** · <Team> · <YYYY-MM-DD> · Status: For discussion

<2 sentences: what needs deciding and why now>

## Contents
- [1. The problem](#1-the-problem)
  - … every heading to level 4 …

---

## 1. The problem
> 💡 **In short:** <the problem and who feels it>
### 1.1 How it works today
Flowchart of today's journey (+ one system picture if the problem lives in the architecture)
### 1.2 What is wrong
3 short sentences (situation → complication → question). ≤ 3 headline numbers, ≤ 1 chart
### 1.3 What any solution must do
| Any solution must | Because | — 3-5 rows. One line: "Not part of this decision: …"
### 1.4 What the tools cannot do yet
Only when a limit exists: | Need | Possible today | What it means for each solution | — ✅ ❌ ⏳

## 2. Solutions
> 💡 **In short:** <N> ways to solve it; <how they differ>
### 2.1 At a glance
Map flowchart (one neutral node per solution, variants and add-ons as sub-nodes) + | Solution | In one sentence | Story points |
### 2.2 <Solution name>
#### 2.2.1 How it works
End-to-end flowchart (+ ≤ 1 diagram for what is unique)
#### 2.2.2 Pros and cons
| 👍 Pros | 👎 Cons | — ≤ 4 rows
#### 2.2.3 Effort
| Work | Story points | — ≤ 5 rows + **Total**. "Blocked by: …" or "No blockers"
#### 2.2.4 Variant or add-on <name>
Only if one exists: what differs, ≤ 3 pros/cons, effort difference
### 2.3 <Solution name>
### 2.4 Ideas we set aside
| Idea | Why not |

## 3. Comparison
> 💡 **In short:** <where the solutions differ most>
### 3.1 Side by side
| Aspect | Weight | Keep today's way | <Solution> | <Solution> | — cells `🟩 4 · <fact>` (🟥 1 · 🟧 2 · 🟨 3 · 🟩 4-5, ≈ = estimate); then **Must pass**, then **Weighted total out of 100**
### 3.2 Weighted result
Bar chart of totals, one colour
### 3.3 Effort versus value
Quadrant chart placing each solution

## 4. Recommendation
> ⭐ **Recommended:** <solution> — <one sentence why>
### 4.1 Why this one
≤ 3 reasons linking to the comparison. One `> ⚠️ **Watch out:**`. "We would switch to <solution> if <trigger>"
### 4.2 How we would deliver it
| Phase | What | Story points | — ≤ 5 rows. Gantt only with real dates, else a phases flowchart

## 5. Risks and open questions
| Risk | Likelihood | Impact | Mitigation | — ≤ 5
| Open question | Who can answer | — ≤ 5

## 6. Decisions needed
| # | Decision | Choices | Recommended |

## 7. References
Relative links to artefacts (`[spike.md](./spike.md)` — full evidence and scoring), official docs, related tickets

## Glossary
| Term | Plain meaning | — only if a term needs it
```

### Writing rules
- **Headings**: `## N. Title`, `### N.M Title`, `#### N.M.K Title`; only letters, digits, spaces, commas and the number's dots (no emoji, `-`, `/`, `&`, `:`, `(`, `)`, `—`); all unique
- **Anchors**: lowercase, keep letters, digits, spaces and `-`, spaces → `-` (`#### 2.2.1 How it works` → `#221-how-it-works`). Contents lists every heading to level 4
- Each `##` opens with one `> 💡 **In short:**` line (section 4 with the ⭐ line); read alone, those lines tell the story
- Prefer table > bullets > prose. ⭐ only in section 4 and the Decisions table
- A flow (journey, process, hand-offs, messages) is always a Mermaid diagram, never table rows

### Visuals
Use [visuals.md](./visuals.md) for palette, init lines and templates; pick the one visual that answers each question.

| Section | Visuals |
|---|---|
| 1.1 | Today's flowchart · + 1 system picture if needed |
| 1.2 | ≤ 1 chart |
| 2.1 | Solutions map |
| 2.x | Flowchart · + ≤ 1 unique view (sequence, state, architecture, data flow…) |
| 3 | Comparison table as heatmap · bar chart of totals · effort versus value quadrant |
| 4.2 | Gantt (real dates) or phases flowchart |

- Plain labels, no codes; caption `*Figure N. What it shows.*` (+ "Details in [spike.md](./spike.md)" when from there)
- Comparison visuals: one colour for every solution
- **Render and look**: jira-ticket `render_diagrams.py presentation.md --out <DOCS_DIR>/presentation-assets/figures` (local, unsandboxed); open every PNG and fix the source until labels are whole. Never online renderers. Can't render → STOP and say what is missing
- On request, add `![<caption>](./presentation-assets/figures/<name>.png)` under each caption

## Phase 5: Challenge and check (before EMIT)

- CALL: CRITIQUE_LOOP(ARTIFACT=presentation.md, KIND=deck, SOURCES=artefacts + sources read, PREVIOUS=last version when re-running). Extra attacks for a deck: **neutrality** (can the recommendation be guessed before section 4?), **fairness** (same yardstick and must-pass for every column), **numbers** (summary lines, 4.2 phases and Decisions match their sections), **plain words** (any line a newcomer can't follow). Fix → recompute everything downstream → repeat until `PASS`; `BLOCKED` → ask the user. Findings fix the deck; the workings stay in `critique.md`
- DO: self-check:

| Check | Pass if |
|---|---|
| Numbers | `python3 .github/skills/deep-think/scripts/check_numbers.py presentation.md` passes |
| Structure | Sections in order; 2-3 solutions each with flow, pros/cons, effort; no recommendation hint before section 4 |
| Plain | grep finds no `\b[OCFHV][0-9]+\b`, `SP`, `e.g.`, `vs`, `prod`, `env`, `config`; acronyms in Glossary |
| Short | ≤ ~250 lines; no process sections; one `---` (after Contents); no `<!--`, `marp:` or front matter |
| Links | Every `](#…)` matches a heading; every relative link or image exists |
| Visuals | Within budget; init line + palette classes; captioned; every PNG rendered and opened |
| Safe | Every number traceable or "Estimate for discussion"; no secrets, IPs, hostnames, personal data |

EMIT: path · line count · solutions with story points and totals · recommendation · Decisions table · source items used / set aside · visuals used · artefact conflicts · critique summary + top 3-5 questions the audience may ask with short answers (for the presenter, not in the file) · offer to publish a Confluence spike page (skip if Phase 6 already ran).

## Phase 6: Confluence page (optional)
Only when asked or accepted. Follow [confluence.md](./confluence.md): build `confluence/page.md` from the deck (front end only, every figure kept) → render diagrams → convert + `--check` → CRITIQUE_LOOP(KIND=page) until `PASS` → show mode, path, title, outline and figures → publish only on yes → `confluence/page.json`.

## Constraints
- Documents only; the Phase 6 publish is the one write, and needs the user's yes
- Never edit other artefacts unless asked; list conflicts instead
- Update `presentation.md` in place on re-run; re-run Phase 5 after every user change
- Never hide or soften a real weakness: fix it, state it as a risk, or list it as an open question
- After EMIT → CALL: SUGGEST_NEXT(Present, decisions made)
