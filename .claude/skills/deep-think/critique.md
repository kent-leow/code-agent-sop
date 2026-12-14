# Critique loop

**CRITIQUE_LOOP** — red-team a design or decision document the way the most senior, most sceptical reviewers would, then fix it before anyone sees it. Used by spike-plan (`spike.md`, `spike-report.md`) and presentation-deck (`presentation.md`, `confluence/page.md`).

**Inputs:** `ARTIFACT` (file path) · `KIND` (`spike` | `report` | `deck` | `page`) · `SOURCES` (every artefact and piece of evidence the artefact is built on) · `PREVIOUS` (the artefact's last version, when re-running) → **Outputs:** the fixed `ARTIFACT`, `<DOCS_DIR>/critique.md` (updated), `EXIT` (`PASS` | `BLOCKED`)

## Contents
- [1. Rules](#1-rules)
- [2. The loop](#2-the-loop)
- [3. Reviewer panel](#3-reviewer-panel)
- [4. Loophole sweep](#4-loophole-sweep)
- [5. Severity and verdicts](#5-severity-and-verdicts)
- [6. What the artefact shows](#6-what-the-artefact-shows)
- [7. critique.md format](#7-critiquemd-format)
- [8. Exit gate](#8-exit-gate)

## 1. Rules

- **Assume the audience is hostile and expert.** Every claim will be attacked, every number recomputed, every omission noticed, and every weak point quoted back. Find it first.
- **"Undefeatable" means answered honestly, never hidden.** Every attack ends in one of four places: a fix in the design, an answer written in the artefact, an open question with an owner, or an accepted risk stated plainly. Never remove an inconvenient fact, soften a real weakness, overstate certainty, or tune weights or scores to protect a favourite. A weakness the document admits is a strength; one the audience discovers is fatal.
- **Re-read from the file, not from memory**, at the start of every pass. Fixes introduce new errors.
- **Evidence beats opinion.** A finding is rejected only with evidence (a source, a measurement, a recomputation). "Seems fine" is not a verdict.
- **Same basis for every option.** Effort, risk and scores use one method across all columns (for example all agent-assisted, or all hand-built). Mixed bases are a Critical finding.
- **Silent in the artefact.** The loop's workings live in `critique.md`; the artefact only gains fixes, answers and the short questions table (section 6).

## 2. The loop

| Step | Do | Output |
|---|---|---|
| 0. Snapshot | Copy `ARTIFACT` to `$TMPDIR/<name>-<YYYY-MM-DD-HHMM>.bak`. If `PREVIOUS` exists, diff it: list every removed row, risk, claim, constraint and number | Regression list: each removal is intentional (reason) or restored |
| 1. Claim inventory | List every claim: fact, number, estimate, capability or limit of a system, comparison cell, reason for the recommendation | Each claim tagged `source` (artefact and section, evidence, measurement) or `estimate` (with basis). Untraceable claim = Critical |
| 2. Number audit | Run `python3 .github/skills/deep-think/scripts/check_numbers.py <ARTIFACT>` (weighted totals, weights sum, effort sums, chart values). Then by hand: the same number in every section it appears; phases sum to the option total; scenario totals recomputed; spike, report, deck and page agree | Every mismatch = Critical. Cross-artefact conflicts listed |
| 3. Reviewer panel | Each persona in section 3 asks its question bank **plus ≥ 3 questions specific to this artefact**, then tries to answer each from the artefact alone | Questions with verdict: answered (where) · weakly answered · not answered · design flaw |
| 4. Loophole sweep | Walk every area of section 4 against the proposed design and every option, not only the favourite | Findings |
| 5. Steelman | Write the strongest honest case (≤ 5 lines each) for the runner-up and for "keep today's way". Re-score with the priorities the audience stated | It wins → change the recommendation or make it a sequence with a trigger. It loses → one line why, answered in the artefact |
| 6. Pre-mortem | "It is 12 months later and this failed." List the 5 most likely causes | Each maps to a risk row, a design change or a decision. Unmapped = Major |
| 7. Classify | Severity and verdict per finding (section 5) | Findings table |
| 8. Fix | Apply every Critical and Major fix in `ARTIFACT` and everything that depends on it: totals, scenarios, charts, summary lines, the recommendation, decisions, glossary. Then run the artefact's own self-check | Fixed artefact |
| 9. Repeat | Next pass from step 1 on the fixed file. **At least 2 passes, at most 5.** Stop when a full pass finds no new Critical or Major | `PASS_COUNT` |
| 10. Record | Write or update `critique.md` (section 7). Add the questions table to the artefact (section 6) | `critique.md` |

**Blocked:** a finding that could change the recommendation and can't be resolved from the sources (a missing fact, a policy only a person can state) → `EXIT = BLOCKED`: ask the user the exact question, with what changes under each answer. Never guess past it.

## 3. Reviewer panel

| Persona | Cares about | Must ask (plus ≥ 3 of their own) |
|---|---|---|
| Chief architect | Structure, boundaries, coupling, long-term shape | Where is the source of truth for each piece of data? What happens when a step fails halfway: what's created, what's left, how is it reconciled? Which component owns each write? What's the simplest design that meets the musts, and why isn't it this one? What breaks at 10 times the volume, and what's wasted at a tenth? |
| Security and risk lead | Secrets, identities, trust boundaries, audit, abuse | Where does each secret live at rest, in transit and in memory, and who can read it? Which identity makes each production write, and what else can it do? Which trust boundary does each option cross that today's way doesn't? Who approves before a production change, and can the approver be the requester? What's the worst a compromised component can do? |
| Head of engineering | Effort realism, sequencing, capacity | Which line items are new and which reuse something that exists (named)? What's missing from the estimate: tests, security review, access requests, infrastructure change, runbook, rollout per environment, migration, coordination, rotation, monitoring? Is every option estimated on the same basis? What did similar past work actually cost? What's the first slice that proves the riskiest assumption? |
| Operations lead | Failure, monitoring, recovery, support | How do we know it failed, and who gets told? Can it run twice safely? How do we undo a bad run in production? What does on-call need at 3 a.m.? What new thing must be kept alive, renewed or rotated? |
| Product or business owner | Value, volume, priority | How many times a year does this happen, and what does each one cost today? Which requests does it **not** cover, and what share of demand is that? When does the first user feel the benefit? What do we stop doing? What if we do nothing for a year? |
| Budget holder | Running cost, people time | What does it cost to run and maintain each year, including people? What's the payback against today's cost at the measured volume? |
| Requester advocate | The person waiting | How long does the requester wait, and how do they see progress or errors? What do they do when it fails? |
| Devil's advocate | The answer is wrong | Argue for the runner-up and for doing nothing. Which single fact, if wrong, flips the recommendation? Is any must-pass rule applied to one option and not another? |
| Newcomer | Can I follow this cold? | Which sentence or cell makes me ask "which one?", "what is that?" or "so what?" (a fragment that leaves out who acts, on which thing, or the consequence)? Which term is undefined? Where does the story jump? Which number has no unit or date? Could a sentence be quoted out of context to mislead? |

## 4. Loophole sweep

| Area | Hunt for |
|---|---|
| Problem framing | Problem sized by measured data, not anecdote · the question asked is the decision actually needed · "do nothing" honestly evaluated · scope stated, and creep absent |
| Constraints become consequences | Every limit of a system (an API that can create but not change or delete, a quota, a network rule, a policy) is stated **with its consequence for every option**: which requests stay manual, what share of demand that is, until when. A limit mentioned only in passing = Major. A lifecycle need (list, change, delete, keys, webhooks) assumed possible with no documented or verified operation = Major |
| Architecture and design | One source of truth per data item; drift between copies · trust boundaries drawn; secrets never cross them in plain form · each write has one owning identity with least access · single points of failure · partial failure across an external call and a local store (created there, not recorded here) → idempotency, read-before-create, reconciliation, undo steps · two requests for the same subject at once · ordering and retries · external limits (rate, quota, name length, versioning) · full lifecycle: create, change, remove, rotate, expire, offboard · coexistence with the old path and how it ends · rollback per environment · scale at 10× and 0.1× · reuse versus build · will the external party ship this soon and make our build redundant? |
| Effort | Each line item marked new or existing (named) · one estimation basis across options · hidden work checklist (Head of engineering row) · ranges where uncertain, not false precision · items over 5 story points split · shared work counted once, totals include it where claimed · phase totals equal option totals · sanity against past actuals of similar cards |
| Comparison fairness | Weights set before scoring, each with a reason · one yardstick per aspect, applied to every column · every cell has a fact; `≈` where it's an estimate · no double counting (the same cost scored in two aspects) · blind test: with names hidden, would the cells read the same? · aspects where the favourite is weak are present · must-pass rows match the cells (a ❌ for security next to a middling security score is a contradiction) · margins under 3 points called a tie and left to the group |
| Recommendation | Survives the steelman · addresses the top pre-mortem cause · first step cheap, reversible and proves the riskiest assumption · switch or stop trigger measurable (a number, a date, an event) · says what we will **not** do · names who decides |
| Risks and unknowns | Each risk has likelihood, impact, mitigation and the residual after it · each unknown has an owner, a due point and what it changes · "Unknown" likelihood has a way to learn it |
| Omissions and consistency | Every harvested item used or set aside with a reason · nothing dropped since `PREVIOUS` by accident · reviewer comments on the card answered · spike, report, deck and page tell the same numbers and the same story |
| Communication | Neutral before the recommendation (deck and page) · plain words · full short sentences, not telegram fragments: each line says who, what and which, and why it matters (presentation-deck SKILL.md Clear to a newcomer) · each section answers one question · the summary lines alone tell the story · hedged exactly as much as the evidence |

## 5. Severity and verdicts

| Severity | Means | Examples |
|---|---|---|
| Critical | The document is wrong or unsafe | Arithmetic error · untraceable or false fact · mixed estimation basis · security hole in the proposed design · the recommendation flips under the audience's own priorities · must-pass rule violated or applied unevenly |
| Major | A senior reviewer would stop the meeting | Leader question with no answer in the artefact · material constraint without its consequence · hidden work worth more than about 20% of an estimate · unfair or unsupported cell · pre-mortem cause unmapped · item dropped since the last version without reason · conflict between artefacts · an `In short` line, problem statement, must-do row, pro or con, or the recommendation that a newcomer can't follow without the presenter |
| Minor | Polish | Wording, order, a clearer label, a missing unit |

| Verdict | When |
|---|---|
| Fixed | Design, number or text changed in the artefact (say where) |
| Answered | The answer is now written in the artefact (say where) |
| Open question | Needs a person; owner and due point added to Open Questions |
| Accepted risk | Real, can't be removed now; stated in Risks with its residual |
| Rejected | Not a real problem; the evidence is quoted |

## 6. What the artefact shows

The artefact never shows the workings, only the result.

| Artefact | Adds |
|---|---|
| `spike.md` | `## Challenges Answered` before `## Recommendation`: `\| Question \| Asked by \| Answer \| Where \|`, ≤ 10 rows, the hardest questions, IDs allowed. Links `critique.md` |
| `spike-report.md` | `## Questions We Expect` before `## Next Steps`: `\| Question \| Short answer \|`, ≤ 6 rows, plain words |
| `presentation.md` | In section 5, a third table `\| Question we expect \| Short answer \| See \|`, ≤ 6 rows, plain words, `See` = section link |
| `confluence/page.md` | In section 6, the same table with plain-text `See` (section number) |

Pick the questions a leader is most likely to ask **and** that the document would otherwise answer worst.

## 7. critique.md format

One file per work folder, newest run first; earlier runs stay below for history.

```md
# Critique: <title>

## Run <YYYY-MM-DD> · <artefacts> · passes <N> · exit ✅ PASS / ⛔ BLOCKED

### Questions we expect
| # | Who asks | Question | Short answer | Where answered |

### Findings
| Pass | Persona or area | Finding | Severity | Verdict | Where fixed |

### Regression check
<removed since the last version: item → restored / removed on purpose because …>

### Steelman
**Runner-up, <name>:** <≤ 5 lines> → <why it still loses, or what changed>
**Keep today's way:** <≤ 5 lines> → <same>

### Pre-mortem
| If it failed because | Now covered by |

### Number audit
<check_numbers.py result> · | Number | spike | report | deck | page | (only numbers that appear in more than one)

### Not fixed: conflicts in other artefacts
<artefact · section · what differs> (other artefacts are edited only when the user asks)

### Accepted risks
```

## 8. Exit gate

`EXIT = PASS` only when all hold:
- No open Critical or Major finding
- `check_numbers.py` passes, and the hand checks in step 2 found nothing open
- Every persona's questions are answered, open, or accepted with a reason
- Steelman and pre-mortem done and mapped
- Regression list resolved
- The artefact's own self-check passes after the last fix
- `critique.md` written, and the questions table is in the artefact

EMIT to the caller: passes · findings by severity (fixed / answered / open / accepted / rejected) · the steelman verdict · conflicts left in other artefacts.
