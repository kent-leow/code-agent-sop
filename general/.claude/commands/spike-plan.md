---
description: "Generate a concise technical Spike (spike.md + plain-words spike-report.md) from a plan.md: problem, evidence, what the tools can and cannot do, 2-3 solutions with flows, pros and cons, effort, a weighted comparison and one recommendation, with evidence-grounded diagrams and charts. Challenged internally by a senior-reviewer critique loop before hand-over; offers a presentation.md after. Triggers: spike, technical spike, spike plan, investigate plan, research plan, explore approach, feasibility, prototype, unknowns, de-risk, compare solutions, options, weighted scoring, trade-off, architecture diagram, visualise, challenge the design, critique, red team."
tools: [read, search, edit, execute, web, todo]
argument-hint: "Provide the path to plan.md (e.g. .docs/GOBIZWKST2-324-my-feature/plan.md)"
---

**Input**: `plan.md` path → **Output**: `spike.md` + `spike-report.md` (+ `critique.md` work log, optional `presentation.md`) in the same `DOCS_DIR`

Load **feature-flow** (stage 3 Spike), **docs-folder**, **deep-think** (DEEP_THINK_PASS, CRITIQUE_LOOP) and the **presentation-deck** skill's `visuals.md` (diagram and chart templates) and **Plain words** rules. Evidence skills from the feature-flow Skill Registry only when a Goal needs them.

A spike is time-boxed research that reduces technical uncertainty. It produces a decision, not features.

**Write like a senior engineer explaining to a colleague**: problem → what we found → options → which one and why. Do the thorough work (evidence, critique, number checks) behind the scenes; put only the result in the documents. If a reader would not decide differently without a line, cut it.

---

## Phase 1 — Understand the problem

- CALL: DOCS_FOLDER(REQUEST, PATH=plan.md) → DOCS_DIR, JIRA_KEY
- DO: read `plan.md`, other artefacts in `DOCS_DIR`, the Jira card (jira-ticket `get-issue.sh`), `SNAPSHOT.md` of relevant repos
- DO: list the unknowns (TBD, "investigate", open questions, unfamiliar tech) → these become Goals
- IF: Figma URL in `plan.md` → figma-design-context (outline + UX flow; cache under `<DOCS_DIR>/figma/`)

## Phase 2 — Gather evidence

- DO: codebase — analogous patterns, reusable pieces, constraints (versions, policies, deploy targets), gaps
- IF: a shared contract or package is touched → list its consumers (blast radius)
- IF: a Goal depends on runtime facts (volumes, error rates, data shape, limits) → integration-health preflight → opensearch-logs · postgres-query (read-only) · aws-access. Measure; never estimate what can be measured
- DO: prior art — jira-ticket `search-pages.sh` + `search-issues.sh`; official docs for each unknown tech (limits, compatibility, CVEs at the pinned version); cite sources
- DO: for every outside system a solution would call, check what it really supports: create · read · list · change · delete · related setup (keys, webhooks, access). Documented (doc + date) or verified with one read-only call → ✅; missing or only announced → ❌ / ⏳. Never assume an operation from a role name or a similar endpoint

## Phase 3 — Shape and compare solutions

- DO: from first principles, write 3-5 "any solution must…" statements (user need, hard limits, policy, security)
- DO: long-list ideas; drop those that break a must or are worse on everything (one-line reason) → shortlist **2-3 solutions** plus "Keep today's way". Never one alone
- DO: per solution: end-to-end flow, what changes, pros, cons, story points (feature-flow scale, one estimation basis for all, hidden work included: tests, security review, access, infra, rollout, runbook), blockers. Steps shared by several solutions are described once and referenced
- DO: every ❌ / ⏳ limit states its consequence for each solution (what stays manual, how often)
- DO: comparison — pick **6-10 aspects** that matter here (for example security, reliability, effort to build, running cost, time to value, outside dependencies, change support, fit with today's stack, ease of use). Set weights summing to 100 **before** scoring. Score each solution 1-5 per aspect with a one-line fact (`≈` = estimate). Total = Σ(score × weight) / 5. A failed must-have (security rule, hard blocker with no date) = **Gated**, whatever the total
- DO: choose exactly **one** recommendation (may be a sequence: "A now, B when X") with the trigger that would switch it

## Phase 4 — Write and challenge

- DO: write `spike.md` and `spike-report.md` per the structures below
- DO: visuals — draw the ones that make the problem, the evidence or a solution obvious (visuals.md selection guide); never one the evidence can't fill. Typical: as-is architecture or flow, one flowchart per solution, one chart per measured fact, comparison bar chart. Render every Mermaid block with jira-ticket `render_diagrams.py <file>.md --out <DOCS_DIR>/presentation-assets/figures` (local, unsandboxed) and open each PNG; never an online renderer. Can't render → STOP and say what is missing
- CALL: DEEP_THINK_PASS(spike draft, SCOPE=technical) → missed risks → Risks; unanswerable → Open Questions
- CALL: CRITIQUE_LOOP(ARTIFACT=spike.md, KIND=spike, SOURCES=plan, card, evidence) then (ARTIFACT=spike-report.md, KIND=report) → fix what it finds in the documents; its workings stay in `critique.md`. `BLOCKED` → ask the user, never finalise past it
- DO: score Confidence and Complexity: 🟢 confirmed / fits patterns · 🟡 viable, one question could change scope / extends patterns · 🔴 unproven / new architecture

## Phase 5 — Hand over

- EMIT: paths, Confidence, Complexity, score per solution, recommendation, critique summary (passes, findings fixed / open, top 3 questions a leader may ask with short answers)
- EMIT: offer "Generate `presentation.md` for the team? Reply with audience + meeting goal (decide / align / inform)"
- IF: yes → presentation-deck skill (reuse the spike's solutions, scores and visuals) → EMIT its report. Confluence page on request → presentation-deck Phase 6
- CALL: SUGGEST_NEXT(Spike, done) → generate-plan Refine folds the chosen solution into `plan.md`

---

## spike.md Structure

IDs (`O1`, `F1`) allowed here; still full sentences.

```md
# Spike: <Title>
> **Time-box**: <N days> | **Confidence**: 🟢/🟡/🔴 | **Complexity**: 🟢/🟡/🔴

## Problem
<3 sentences: what happens today, what is wrong, the question to answer. One line: Out of scope: …>

## Goals
| # | Question | Answer |

## What We Found
<as-is diagram + one chart per measured fact, numbers alongside>
| # | Finding | Source | Impact |

## What the Tools Can and Cannot Do
| System | Need | Possible | Impact on solutions |
<only when outside systems are involved>

## Solutions
### O1 <name>
<flowchart + at most one extra diagram for what is unique>
| 👍 Pros | 👎 Cons |
**Effort:** <N> story points · **Blocked by:** <… / nothing>
### O2 <name>
### Set Aside
| Idea | Why not |

## Comparison
| Aspect (weight) | Today | O1 | O2 |
<cell: 🟥 1 · 🟧 2 · 🟨 3 · 🟩 4-5 + one-line fact>
| **Weighted total /100** | | | |
<bar chart of totals>

## Risks
| Risk | Likelihood | Impact | Mitigation |

## Open Questions
| Question | Owner |

## Recommendation
> **Proceed / Pivot / Stop** — <O#> (<score>/100) — <why>. Switch to <O#> when <trigger>.

### Next Steps
```

## spike-report.md Structure

For PM / leads. Plain words, no IDs, no code or paths. Same numbers as `spike.md`.

```md
# Spike Report: <Feature>
> **Confidence**: 🟢/🟡/🔴 | **Recommended**: <solution name>

## The Problem
## What We Found
<strongest chart, plain caption>
## Options
| Option | In one sentence | Story points | Score /100 |
<bar chart of totals>
## Recommendation
<why, the main caveat, the switch trigger + flowchart of the recommended journey>
## Risks
| Risk | Likelihood | Impact | Plan |
## Next Steps
```

## Constraints

- Documents only; no code
- Every Goal answer, number, risk and score traces to evidence or is marked `≈` (estimate); weights are never changed after scoring to favour an option
- Never hide or soften a real weakness: fix it, state it as a risk, or list it as an open question
- Every visual follows visuals.md (init line, palette, `*Figure N. …*` caption); no hostnames, IPs, account IDs or personal data
- A flow is a diagram, never a step-by-step table
- Time-box: derive from plan complexity, cap 5 days
- Never finish with an open Critical or Major critique finding, a failing `check_numbers.py`, or numbers that differ between `spike.md` and `spike-report.md`
