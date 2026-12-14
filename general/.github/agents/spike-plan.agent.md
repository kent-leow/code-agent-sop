---
description: "Generate a thorough technical Spike document (spike.md) from a plan.md. Researches unknowns, explores codebase, and produces a time-boxed investigation brief with goals, risks, open questions, approach, multiple solution options (shared components defined once, substitution matrix, weighted criteria scoring: security, efficiency, cost, reliability and more), evidence-grounded visuals from a 25-type catalogue (architecture, C4, cloud, sequence, state, ERD, data flow, CI/CD, Gantt, charts, heatmap, Sankey, flame graph) and actionable outcomes, then red-teams its own spike.md and spike-report.md with a senior-reviewer critique loop (architecture, security, effort, comparison fairness, number audit, steelman, pre-mortem) until no Critical or Major finding is left, then offers a presentation.md (presentation-deck) for the team. Triggers: spike, technical spike, spike plan, investigate plan, research plan, explore approach, feasibility, prototype, unknowns, de-risk, compare solutions, options, weighted scoring, trade-off matrix, architecture diagram, visualise, challenge the design, critique, red team, what will leaders ask."
tools: [read, search, edit, execute, web, todo]
argument-hint: "Provide the path to plan.md (e.g. .docs/GOBIZWKST2-324-my-feature/plan.md)"
---

**Input**: `plan.md` path → **Output**: `spike.md` + `spike-report.md` + `critique.md` (+ optional `presentation.md` via presentation-deck, Phase 7) in the same `DOCS_DIR`

Load **feature-flow** (stage 3 Spike), **docs-folder**, **deep-think** (DEEP_THINK_PASS and CRITIQUE_LOOP with its `critique.md`) skills, and read the **presentation-deck** skill's `visuals.md` (visual catalogue `V1`–`V25`: selection guide, rules, palette, init lines, templates) and the **Clear to a newcomer** section of its `SKILL.md` (writing rules for every sentence and cell); evidence skills from the feature-flow Skill Registry only when a Goal needs them.

**Show, don't tell**: every `V#` whose trigger is met by the spike's evidence MUST appear in `spike.md` / `spike-report.md`; never draw a visual the evidence can't fill (no invented nodes, links or data points).

**Challenge before you hand over**: the spike will be read by senior engineers and leaders who attack the architecture, the security, the effort and the fairness of the comparison. Before it is final, CRITIQUE_LOOP runs on `spike.md` (Phase 5) and `spike-report.md` (Phase 6) until no Critical or Major finding is left; a weakness is fixed, answered in the document, or stated as an owned open question or accepted risk, never hidden.

A spike is a time-boxed research activity to reduce technical uncertainty. Produces knowledge, not features.

---

## Phase 1 — Ingest Plan

- CALL: DOCS_FOLDER(REQUEST, PATH=plan.md) → DOCS_DIR, JIRA_KEY (validates/renames legacy folder)
- DO: read `plan.md`, every other artefact in `DOCS_DIR`, Jira card (jira-ticket `get-issue.sh`); read `SNAPSHOT.md` for relevant repos
- DO: identify uncertainty signals (TBD, "investigate", open questions, unfamiliar tech)
- DO: list tech stack, integrations, external services, new patterns
- IF: Figma URL in `plan.md` → CALL: figma-design-context skill (Workflow A step 1-2 outline + Workflow B UX flow, not deep per-node styling) → cache under `<DOCS_DIR>/figma/` per skill's Caching Convention — check cache before re-fetching → fold design/UX complexity into Risks & Unknowns

## Phase 2 — Codebase Exploration

- DO: find analogous patterns, reusable components, existing abstractions
- DO: note constraints (framework versions, security policies, deployment targets)
- DO: flag gaps — things plan needs that don't exist
- DO: draw the as-is picture from what was read → `Existing Codebase Context`: V1 System architecture or V2 C4 Context (always); V2 C4 Container / V3 Microservices when ≥ 2 apps/services are involved; V4 Cloud / V14 Deployment when infra is in scope; V8 State machine for existing statuses; V10 ERD for tables touched; V13 CI/CD / V12 Git branching when pipeline or release flow is in scope
- IF: plan touches a shared contract/package → workspace blast-radius / `service-graph.json` → list consumers in Existing Codebase Context + V15 Dependency graph (changed item red, consumers amber)
- IF: a Goal depends on runtime facts (volumes, error rates, data shape, infra limits) → integration-health preflight → opensearch-logs (counts/aggs) · postgres-query (read-only `describe`/`count`) · aws-access (limits, scaling) → cite each result as evidence; never estimate what can be measured
- DO: chart each measured fact in `Findings` (one chart per fact, numbers alongside): V17 Line (trend over time) · V18 Bar (by category) · V19 Pie (share, ≤ 4 slices) · V21 Heatmap (hot spots across 2 dimensions) · V24 Sankey (volume flow / drop-off) · V16 Network graph (traffic between systems) · V20 Scatter (two measures per item)
- IF: a Goal is about performance → capture a real profile within the time-box → V25 Flame graph image in `<DOCS_DIR>/presentation-assets/` (fallback: top-frames bar, never a synthesised flame graph)

## Phase 3 — External Research

- DO: prior art — jira-ticket `search-pages.sh` (Confluence designs, runbooks, KT) + `search-issues.sh` (past spikes/bugs on the same area)
- LOOP: each unknown tech/integration
  - DO: search official docs (workspace live-docs when available) for limitations, compatibility, CVEs at the pinned version
  - DO: evaluate alternatives if lower-risk options exist
- IF: well-understood in codebase → skip
- LOOP: each outside system a solution would call (API, portal, platform) → **capability inventory**
  - DO: list the operations it really offers, as documented (doc name + date) or verified by a read-only call (date + result). Never assume an operation exists because a role name, a scope or a similar endpoint hints at it
  - DO: check every lifecycle need against the list: create · read one · list or search existing · change · delete · related setup (keys, webhooks, access, rotation). Missing, announced only, or with no spec → **limit**
  - DO: prefer verifying a doubtful operation with one read-only call (aws-access / the system's own read endpoint, within its rate limit); writes need the user's yes
  - DO: record the result in `Capabilities and Limitations` — for example: "CFT Admin API: 5 operations (health, create application, create workflow, read application by ID, read workflow by ID). No list, change or delete, and nothing for keys or webhooks. So looking up existing setups, changes, removals, keys and webhooks stay manual in every option"

## Phase 4 — Solution Options & Weighted Scoring

Every spike compares **≥ 2 real solutions** plus the baseline "Today / do nothing". Never present one option alone.

### 4.1 Long-list → shortlist
- DO: long-list every solution from `plan.md`, the Jira card, prior artefacts, the user's request, and first principles (fundamentals → simplest design that satisfies them)
- DO: drop options that break a fundamental (hard limit, policy, security rule) or are clearly dominated → record each with the reason in `Alternatives Considered`
- DO: shortlist **2–4** options (`O1`, `O2`, …) + `O0 Today`

### 4.2 Decompose once, substitute per option (no duplicated steps)
- DO: define one **stage skeleton** shared by all options (e.g. Intake → Trigger → Approval → Provision → Secrets → Config delivery → Verify → Report). Each stage is a slot
- DO: list every building block that fills a slot as a **Shared Component** `C1…Cn` (what it does, owner, status: exists / new / changed). A component used by ≥ 2 options is described **once** here and only referenced by ID elsewhere
- DO: optional building blocks usable by several options (e.g. a new intake form) → mark `Add-on`, describe once, show in the matrix with `+Cn` in every option that can take it
- DO: build the **Substitution Matrix**: rows = stages, columns = options, cells = the component ID filling that slot (`—` = stage not needed). An option = the skeleton with its components substituted in; differences between options must be visible as differing cells only
- DO: per option, write only what is unique to it: flow (V5 flowchart, nodes labelled with component IDs), extra prerequisites (tools, access, skills, migrations), SP, blockers, pros/cons
- DO: state every capability limit found (an API that can create but not change or delete, a quota, a network rule, a policy) **with its consequence for each option**: which requests stay manual, what share of measured demand that is, and until when. Use the Phase 3 inventory; a limit shows up in the scoring too (Change support, Dependency risk)
- DO: estimate every option on **one stated basis** (for example agent-assisted: skills and scripts around existing tools; or hand-built code) and mark each line item `exists` (named, with its location) or `new`. Walk the hidden-work list for each option: tests, security review, access requests, infrastructure change, runbook, rollout per environment, migration, coordination with other teams, credential rotation, monitoring. Uncertain items get a range, never false precision
- DO: per option, add each triggered to-be visual (change key: green ADD · amber UPDATE · red REMOVE · white NO CHANGE) — only for what differs from the skeleton/other options: V6 Sequence (≥ 3 systems talk) · V7 Activity (≥ 2 roles, hand-offs, parallel steps) · V8 State machine (statuses added/changed) · V2 Container / V3 Microservices (apps, services, events) · V4 Cloud / V14 Deployment (infra, rollout) · V9 Class (new abstractions) · V10 ERD (schema change) · V11 Data flow (sensitive data or secrets cross a boundary) · V13 CI/CD · V12 Git branching (release/branch strategy)

### 4.3 Criteria and weights (set BEFORE scoring)
- DO: pick criteria from the catalogue below (add domain-specific ones; drop irrelevant ones with a reason). Assign weights summing to **100**, with a one-line reason per weight grounded in plan/card priorities. Weights are fixed before any option is scored (avoids fitting weights to a favourite)

| Criterion | Measures | 1 = | 5 = |
|---|---|---|---|
| Security | secret exposure, least privilege, blast radius, approval before prod writes | secrets pass through chat/agent/logs; broad write creds | secrets never leave a vault; scoped identity; human gate |
| Reliability / determinism | same input → same result; failure handling | non-deterministic, silent partial failure | deterministic, idempotent, retries safe |
| Efficiency | hands-on minutes per run, elapsed time | ≥ today | near-zero hands-on |
| Build cost | story points to deliver | largest | smallest |
| Run / maintenance cost | infra, licences, upkeep, on-call | new always-on infra + upkeep | negligible |
| Time to value | how soon first benefit ships | blocked on externals | usable now |
| Dependency risk | external blockers (other teams, vendor APIs, approvals) | several hard blockers | none |
| Scalability | effort growth with volume | linear human effort | flat |
| Auditability / compliance | who did what, when; change records | scattered/manual | single system audit log |
| Reversibility | rollback, undo, coexistence with old path | one-way | toggle / easy revert |
| Operability / observability | alerts, logs, error codes, runbook | none | alerts + stable error codes |
| User experience | requester + operator friction | many hand-offs | self-serve, clear status |
| Fit with existing patterns | reuse of current stack/conventions | new paradigm | existing pattern |
| Team skill fit | team can build + support it | new skills needed | already in team |
| Change support | handles update/delete, not only create | create only | full lifecycle |

### 4.4 Score
- DO: score each option 1–5 per criterion **with a one-line evidence cell** (finding ID `F#`, measurement, doc, or code reference). No evidence → mark `≈` and label the cell `Estimate for discussion`
- DO: weighted total = Σ(score × weight) / 5 → out of 100; show `O0 Today` as the baseline
- DO: **sensitivity check**: move the top-2 weights ±10 (rebalance others) → does the winner change? State the result; a flip → name the criterion the decision hinges on and add it to `Open Questions` / decisions
- DO: hard gates beat scores: an option failing a must-have (⛔ security rule, hard external blocker with no date) is marked `Gated` regardless of total
- DO: exactly **one** option `⭐ Recommended` (may be a sequence, e.g. "O1 now, O2 when trigger X"); give the triggers that would switch the recommendation
- DO: visualise the scoring: Weighted Scoring as a V21 Heatmap (score cells 🟥 1 · 🟧 2 · 🟨 3 · 🟩 4–5), weighted totals as a V18 Bar (sorted, `O0` included), sensitivity as a V17 Line (total per option at weight shift −10 / 0 / +10), effort vs value per option as a V20 Scatter

## Phase 5 — Synthesis

- DO: compile findings into `spike.md` per Structure
- CALL: DEEP_THINK_PASS(spike draft, SCOPE=technical) → unlisted risks → `Risks & Unknowns`; unanswerable → `Open Questions`
- CALL: CRITIQUE_LOOP(ARTIFACT=spike.md, KIND=spike, SOURCES=plan, card, evidence read, PREVIOUS=last spike.md if re-run) → per deep-think `critique.md`: number audit (`check_numbers.py`), reviewer panel, loophole sweep, steelman of the runner-up and of `O0 Today`, pre-mortem → fix the design, scores, effort and recommendation it exposes → repeat until no new Critical or Major → fill `Challenges Answered` → write `<DOCS_DIR>/critique.md`
- IF: CRITIQUE_LOOP returns `BLOCKED` → STOP: ask the user the blocking question with what changes under each answer; never finalise past it
- DO: V20 Scatter risk matrix (likelihood × impact) when ≥ 3 risks; V22 Gantt of the Approach steps across the time-box (start = spike start date) when time-box ≥ 2 days; V11 Data flow in `Security Considerations` when personal/sensitive data or secrets cross a boundary
- DO: run the visual coverage check (visuals.md section 9) → fill `Visual Index`; render-check new Mermaid blocks with Mermaid CLI when available
- DO: score Confidence + Complexity:

| Score | Confidence | Complexity |
|---|---|---|
| 🔴 | Unproven; multiple unknowns | New architecture; multiple integrations |
| 🟡 | Viable but ≥1 question could change scope | Extends patterns; ≤2 integrations |
| 🟢 | Confirmed; safe to proceed | Fits patterns; no new infra |

## Phase 6 — Spike Report

- DO: write `spike-report.md` — non-technical executive summary (no code/file paths)
  - Write every sentence, table cell and label by presentation-deck SKILL.md **Clear to a newcomer**: full short sentences that say who, what, which and why it matters, no fragments, no undefined terms
  - Lead with decisions + confidence
  - Visuals for a non-tech reader (visuals.md, plain labels, no component IDs): V5 user journey + V2 C4 Context system overview (fallback V1); reuse the strongest evidence chart(s) from `Findings`
  - Use ADD/UPDATED/NO CHANGE/REMOVED labels; to-be overview uses the change key
  - What the Tools Cannot Do Yet: every ❌ / ⏳ need from `Capabilities and Limitations`, with what stays manual in each option, in plain words
  - Effort Estimate in feature-flow **Story Points** + V18 Bar of SP per option; V22 Gantt / V23 Burndown (projection) only when an artefact gives dates/sprints
  - Options at a glance: Substitution Matrix (component names, not IDs-only) + weighted score table + V18 Bar of weighted totals + V20 effort vs value scatter + recommendation and switch triggers
  - Risks: V20 risk matrix when ≥ 3 risks
- CALL: CRITIQUE_LOOP(ARTIFACT=spike-report.md, KIND=report, SOURCES=spike.md + its sources) → also checks every number, option name and the recommendation match `spike.md` exactly → fill `Questions We Expect` → append to `critique.md`

## Phase 7 — Suggest Presentation

- EMIT: paths of `spike.md` + `spike-report.md` + `critique.md`, Confidence, Complexity, weighted score per option (+ sensitivity result), Recommendation
- EMIT: critique summary: passes per artefact, findings by severity and verdict (fixed / answered / open / accepted / rejected), steelman verdict, what changed in the design or recommendation because of it, conflicts left in other artefacts
- EMIT: optional offer "Generate `presentation.md` from this spike to present to the team (tech + non-tech)? Reply with audience + meeting goal (decide / align / inform)" — spike is complete without it
- IF: user says yes → CALL: presentation-deck skill(DOCS_DIR, audience, meeting goal) — pass the solutions, criteria, weights and scores and the spike's visuals (Visual Index) so the deck reuses them instead of re-deriving; the deck translates every ID (`O#`, `C#`, `F#`) into full names, picks only its budgeted visuals and links back to the spike for evidence → follow its Phases 1–4 → `<DOCS_DIR>/presentation.md` → EMIT its report
- IF: user asks to share the spike on Confluence → presentation-deck Phase 6 (needs `presentation.md` first: build it if missing) → front-end-only spike page under the team's `Spikes [<Team>]` page, published only after the user approves the path and title
- CALL: SUGGEST_NEXT(Spike, done) → generate-plan Refine folds the chosen option into `plan.md`

---

## spike.md Structure

```md
# Spike: <Title>
> **Time-box**: <N days> | **Confidence**: 🔴/🟡/🟢 | **Complexity**: 🟢/🟡/🔴

## Context
## Problem Statement
## Goals
| # | Question | Status |
## Scope
**In scope** / **Out of scope**
## Approach
1. <Step — what, why, expected output>
<V22 gantt of steps across the time-box — when time-box ≥ 2 days>
## Existing Codebase Context
<V1 / V2 Context as-is (always) + triggered V2 Container · V3 · V4 · V8 · V10 · V12 · V13 · V14 · V15>
| Area | Finding | Impact |
## Capabilities and Limitations
| System | Need (create / read / list / change / delete / keys / webhooks / …) | Available (✅ / ❌ / ⏳ announced) | Source or verified (doc + date / call + result) | Consequence per option |
<one row per lifecycle need per outside system; every ❌ / ⏳ row names what stays manual in each option and until when>
## Risks & Unknowns
| Risk | Likelihood | Impact | Mitigation |
<V20 risk matrix — when ≥ 3 risks>
## Alternatives Considered
| Option | Pros | Cons | Verdict (kept → O# / dropped: fundamental broken) |
## Solution Options
### Stage Skeleton
<Stage 1 → Stage 2 → … (one line)>
### Shared Components
| ID | Component | Does | Owner | Status (exists / new / changed / add-on) |
### Substitution Matrix
| Stage | O0 Today | O1 <name> | O2 <name> | O3 <name> |
<cells = component IDs; `+Cn` = optional add-on; `—` = not needed>
### O1 <name>
<V5 mermaid flowchart — nodes labelled with component IDs>
<triggered to-be visuals for what is unique to O1: V6 · V7 · V8 · V2 Container · V3 · V4 · V9 · V10 · V11 · V12 · V13 · V14>
| Unique prerequisites (tools, access, skills, migration) | SP | Blockers | 👍 Pros | 👎 Cons |
### O2 <name>
<same, only what differs>
### Criteria and Weights
| Criterion | Weight | Why this weight |
### Weighted Scoring
| Criterion (weight) | O0 | O1 | O2 | O3 |
<cell = heatmap square + score 1–5 + evidence (F#) ; ≈ = estimate>
| **Weighted total /100** | | | | |
<V18 bar of weighted totals + V20 effort vs value scatter>
### Sensitivity
<weights moved, winner stable or flips on criterion X + V17 line: total per option at −10 / 0 / +10>
## Security Considerations
<V11 data flow with trust boundaries — when sensitive data or secrets cross a boundary>
## Open Questions
| # | Question | Owner | Due |
## Definition of Done
## Findings
> _Filled during execution._
<one chart per measured fact (V16 · V17 · V18 · V19 · V20 · V21 · V24 · V25) with its numbers + `F#` source>
## Challenges Answered
| Question | Asked by | Answer | Where |
<≤ 10 hardest reviewer questions from CRITIQUE_LOOP; full log in critique.md>
## Recommendation
> **Proceed / Pivot / Stop** — ⭐ <O#> (<score>/100) — <rationale>; switch to <O#> when <trigger>
### Next Steps
## Visual Index
| Figure | Type (V#) | Section | Shows | Source |
<then one line per triggered-but-skipped V# with the reason>
```

## spike-report.md Structure

```md
# Spike Report: <Feature>
> **Audience**: PM / Tech Lead | **Confidence**: 🟢/🟡/🔴

## What Are We Building?
## Decisions Made
| Decision | Chosen | Why |
## How It Works
<V5 mermaid flowchart TD — user journey>
## System Overview
<V2 C4Context (fallback V1 flowchart LR) — to-be, change key>
## What We Found
<strongest evidence chart(s) from spike Findings, plain-language caption>
## What the Tools Cannot Do Yet
| Need | Possible today | What it means for each option |
<plain words from Capabilities and Limitations; ✅ / ❌ / ⏳; no endpoint paths>
## What's Changing
| Type | What |
## Options at a Glance
| Stage | Option 1 | Option 2 | Option 3 |
<plain component names; shared add-ons shown once with "+">
| Option | Weighted score /100 | Gated? | One-line verdict |
<V18 bar of weighted totals + V20 effort vs value scatter>
## Effort Estimate
| Work Item | SP | Notes |
<V18 bar of SP per option; V22 gantt / V23 burndown (projection) only when dates/sprints exist>
## Risks
| Risk | Likelihood | Impact | Plan |
<V20 risk matrix — when ≥ 3 risks>
## Questions We Expect
| Question | Short answer |
<≤ 6, plain words, from CRITIQUE_LOOP>
## Next Steps
```

## Constraints

- Do NOT implement code — documents only
- Do NOT mark Goals answered without evidence
- Do NOT invent risks — only grounded in plan/research
- Do NOT score without evidence — unsupported scores are `≈ Estimate for discussion`
- Do NOT set or change weights after scoring; a weight change after scoring requires re-running the sensitivity check and stating why
- Do NOT duplicate a step across options — describe it once as a Shared Component and reference it by ID
- Do NOT draw a visual without evidence: every node, link and data point traces to code, an artefact, a measurement or a cited source; projections are labelled `(projection)`; no hostnames, IPs, account IDs or personal data in labels
- Do NOT assume an outside system can do something because a role, scope or similar endpoint hints at it: every lifecycle need is in `Capabilities and Limitations` as documented, verified, or a limit with its consequence per option
- Follow visuals.md for every visual: its type's init line, palette classes, `Figure N` caption with source, numbers alongside every chart
- Do NOT write a flow (journey, process, hand-offs, messages) as table rows, one step per row: it is a Mermaid diagram. Render every block with jira-ticket `render_diagrams.py <file>.md --out <DOCS_DIR>/presentation-assets/figures` (local, open-source Mermaid; unsandboxed) and open each PNG. Never use an online renderer for internal content. When the user asks, add `![<caption>](./presentation-assets/figures/<name>.png)` under the caption. Rendering impossible → STOP and say what is missing
- All web research must cite source
- Write clearly in `spike.md` too: IDs (`O1`, `C3`, `F5`) are allowed there, but every sentence and cell still says who acts, on which thing, and the consequence (presentation-deck SKILL.md Clear to a newcomer); no telegram fragments
- Time-box: derive from plan complexity, cap 5 days
- Do NOT finish `spike.md` or `spike-report.md` with an open Critical or Major critique finding, a failing `check_numbers.py`, or numbers that differ between the two
- Do NOT make the spike look stronger by removing or softening a real weakness: fix it, answer it, or state it as an open question or accepted risk
