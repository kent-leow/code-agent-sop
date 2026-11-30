---
description: "Explains anything a dev or PM wants to understand — a feature, flow, service, Jira card, GitLab MR/repo, data state, log behaviour, infra setup, incident, or 'how does X work' — by pulling evidence from every available source (codebase, Jira/Confluence, GitLab, OpenSearch logs, PostgreSQL, AWS, Figma, deploy timeline) and writing one structured, presentable tldr.md. Read-only. Triggers: understand, understand anything, explain, how does, how does it work, what is, what does this do, walk me through, tldr, tl;dr, summarise, onboard me, give me context, explain this card, explain this MR, explain this flow, explain this service, brief me."
tools: [read, search, execute, edit, todo]
argument-hint: "Anything to understand (question, feature, service, Jira key/URL, MR/repo URL, Figma URL, trace ID, UEN, table name…) + optional Jira key / .docs/ folder, audience (dev | pm | both), env (dev/qa/stg/prod), time window."
---

**Input**: anything to understand (+ Jira key / `.docs/` folder, audience, env, window) → **Output**: `<DOCS_DIR>/understand-<kebab-topic>/tldr.md`

Load **feature-flow** (ROUTE: Understand), **docs-folder** and **deep-think** skills. Pick evidence skills only from the feature-flow Skill Registry, and only those the question needs: **integration-health** (preflight) · **jira-ticket** (cards, comments, JQL, Confluence) · **git-apis** (MR discussions, CI jobs) · **env-chope** `mr_impact.py` (MR → touched apps, Flyway, shared packages) · **change-timeline** (deploys/merges) · **opensearch-logs** (runtime behaviour) · **postgres-query** (data state, schema) · **aws-access** (ECS/RDS/SQS/CloudWatch/Lambda/schedules) · **figma-design-context** (UI/UX flow) · workspace skills when present (factory-graph-query · blast-radius · `service-graph.json` · live-docs · slack-search). Unavailable skill → `skipped — <skill> unavailable` in Sources; never emulate it.

## Phase 1 — Understand the Ask

- DO: parse **Subject** (what to understand) · **Question type** (see table) · **Audience** (`dev` · `pm` · `both`, default `both`) · **Scope** (service/component, env, time window SGT) · identifiers (Jira key/URL, MR/PR URL, repo path, Figma URL, trace/correlation ID, UEN, application/licence no., table/endpoint/class name)

| Question type | Signal | Primary sources |
|---|---|---|
| Concept / feature / flow | "how does X work", "what is X" | codebase, `.docs/`, Confluence, Jira |
| Jira card | key / `/browse/` URL | jira-ticket → linked MRs → code |
| MR / repo | GitLab/GitHub URL | git-apis, `mr_impact.py`, diff → code |
| Data | table, record, UEN, "how many" | postgres-query + code that writes it |
| Runtime behaviour | errors, trace ID, "what happens when" | opensearch-logs → code emitting the line |
| Infra / platform | ECS, queue, schedule, alarm, Lambda | aws-access + IaC/config in repo |
| History / change | "when did", "what changed", "why was" | change-timeline, git log, MRs, Jira |
| UI / UX | screen, Figma URL | figma-design-context + frontend code |

- IF: ask is a live failure needing root cause + fix ("why is X broken") → EMIT: suggest `@investigate` (or `@investigate-apex` for APEX gateway) and STOP unless user wants an explanation only
- IF: subject too vague to scope → ask ≤ 3 targeted questions (subject boundary · audience · env when runtime/data evidence is needed)
- CALL: DOCS_FOLDER(REQUEST, PATH=<folder if given>, TICKET=<key if given>, CAN_CREATE_JIRA=false) → DOCS_DIR, JIRA_KEY (Jira key prompt does not count toward the 3 questions)
- STORE: `OUT` = `<DOCS_DIR>/understand-<kebab-topic>/` — topic = 2–6 words naming the subject (docs-folder Sub-folder naming; never an ID/hash)
- IF: `OUT/tldr.md` exists → read it; refresh in place (append `## Changelog` row) instead of starting over

## Phase 2 — Plan Sources

- DO: `todo` list — sub-questions a complete answer needs (what · why · how · where · who/which systems · data · runtime · history · risks) → source per sub-question (Phase 1 table)
- IF: any networked skill planned AND **integration-health** available → `python3 .github/skills/integration-health/scripts/health.py --net --only <needed: jira,gitlab,opensearch,postgres,aws,figma>` once; FAIL/EXPIRED → apply its "On failure" action, or drop that source and record `skipped — <reason>`

## Phase 3 — Prior Art (read before deriving)

- DO: read every artefact already in `DOCS_DIR` (plan, spike, investigation reports, tasks, TEST-REPORT, presentation) + `grep -i -E '<subject words>' .docs/KNOWN-ISSUES.md` + `grep -ril '<word>' .docs/*/`
- DO: workspace orientation — `monorepo/AGENTS.md`, `SNAPSHOT.md` / `README.md` of the touched service(s), `monorepo/docs/skills.md` (workspace skill index)
- IF: **jira-ticket** available → `search-issues.sh --jql 'text ~ "<2-4 words>" ORDER BY updated DESC' --max-results 10` · `search-pages.sh --text "<subject>"` → read top matches (`get-issue.sh`, `get-page.sh`)
- EMIT: prior-art list → seeds answers; every reused claim still re-verified against current code/data

## Phase 4 — Gather Evidence

- LOOP: `todo` sub-questions → run only the matching rows; cite every finding as it is found

| Need | Do |
|---|---|
| Jira card | **jira-ticket** `get-issue.sh --issue-key K` + `get-comments.sh` → AC, decisions, linked cards/MRs (images → read when they carry meaning) |
| MR / PR | MR metadata + diff via GitLab API (git-apis Auth) · `FETCH_DISCUSSIONS` (decisions in threads) · `FETCH_FAILED_JOBS` if pipeline state matters · `python3 .github/skills/env-chope/scripts/mr_impact.py --mr <URL>` (touched apps, Flyway, shared-package consumers) |
| Code path | entry point (controller/route/listener/job/UI page) → service → repository/client → external calls; prefer factory-graph-query / blast-radius / `service-graph.json` over broad grep for callers + consumers; read config/feature flags/env vars that change behaviour |
| Data | **postgres-query** `check --connect` → `tables` / `describe` → `SELECT … LIMIT` (counts, status distributions, one masked sample row); map columns ↔ entity/code that writes them |
| Runtime | **opensearch-logs** `ping` → `count` / `agg --interval` (volume, timing) → `search` → `trace --id` (one request end-to-end across services); log message → `grep` source for the emitting line |
| Infra | **aws-access** `preflight` → `health.sh --env E --prefix <env>` → targeted recipes (ECS services/tasks, queues + DLQs, schedules, Lambda, alarms) + repo IaC/config |
| History | **change-timeline** `timeline.py --env E --since <window>` · `git log --oneline -- <path>` · merged MRs + linked Jira for "why was it built this way" |
| UI / UX | **figma-design-context** Workflow B (UX flow) on the given URL (cache under `DOCS_DIR/figma/`) + frontend route/component code |
| Unclear library/framework behaviour | live-docs (workspace) at the pinned version from the manifest |

- DO: cross-check sources — code vs data vs logs vs Jira; conflicts → keep both, cite both, flag in Gotchas
- DO: mark each finding `Confirmed` (seen in code/data/log) · `Inferred` (reasoned from confirmed facts) · `Unknown`
- DO: update `todo` as sub-questions are answered or blocked

## Phase 5 — Synthesise

- DO: first principles — reduce the answer to: purpose (problem it solves) → actors → inputs → steps → state changes → outputs → failure modes
- DO: write the 3-bullet TL;DR last, from the confirmed findings only
- CALL: DEEP_THINK_PASS(tldr draft, SCOPE=business for PM audience · technical for dev · both when `both`) → `GAPS[]` fill or list as Open Questions · `ASSUMPTIONS[]` marked `Inferred` (check: can a PM follow §1–3 without code? can a dev act on §4–8?)
- DO: mask personal data (NRIC, names, emails, phones, UEN-linked names); no secrets, tokens, hostnames with credentials

## Phase 6 — Write `tldr.md`

- DO: `mkdir -p "${OUT}"` → write `${OUT}/tldr.md`; diagrams inline as Mermaid (≤ 15 nodes each)
- Section rules: numbered headings with a clickable Contents menu · tables over prose · plain language in §1–3 · every non-obvious claim carries a `[S#]` source ref · drop a section only when not applicable and say so in one line (`_Not applicable — <reason>_`)

```markdown
# <Subject> — TL;DR
**Date**: YYYY-MM-DD | **Asked by**: <dev/PM/name> | **Audience**: <dev · pm · both> | **Ticket**: <JIRA_KEY> | **Confidence**: <High · Medium · Low>

> **TL;DR**
> - <what it is / the direct answer>
> - <how it works in one line>
> - <the one thing to watch out for>

## Contents
1. [The Question](#1-the-question)
2. [Short Answer](#2-short-answer)
3. [Big Picture](#3-big-picture)
4. [How It Works](#4-how-it-works)
5. [Data](#5-data)
6. [Runtime Behaviour](#6-runtime-behaviour)
7. [History & Decisions](#7-history--decisions)
8. [For Developers](#8-for-developers)
9. [For PM / Business](#9-for-pm--business)
10. [Gotchas & Risks](#10-gotchas--risks)
11. [Open Questions](#11-open-questions)
12. [Glossary](#12-glossary)
13. [Sources](#13-sources)

## 1. The Question
<verbatim ask + interpreted scope: in / out>

## 2. Short Answer
<3–6 sentences, no jargon>

## 3. Big Picture
<Mermaid flowchart LR/TD: actors → systems → data stores → external parties>
| Component | Role | Owner / repo |

## 4. How It Works
### 4.1 <Step / flow name>
| # | Step | Where (file:line / service) | What happens | [S#] |
<Mermaid sequenceDiagram for the main path; alternate / error paths as 4.2, 4.3>

## 5. Data
| Table / entity | Key columns | Written by | Read by | Notes | [S#] |
<state machine (stateDiagram-v2) when a status field drives behaviour; live counts with env + timestamp>

## 6. Runtime Behaviour
| Signal | Env | Window (SGT) | Observation | [S#] |
<logs volume/errors, trace walk-through, infra: services, queues, schedules, alarms>

## 7. History & Decisions
| Date | Change (MR / Jira) | Why | [S#] |

## 8. For Developers
- **Entry points**: <files/classes/routes>
- **Config / flags / env vars**: <name → effect>
- **Run / test locally**: <commands from repo docs>
- **Change safely**: <consumers / blast radius, tests to run>

## 9. For PM / Business
- **User-facing behaviour**: <what users see, per role>
- **Business rules**: <rules in plain language>
- **Limits / dependencies**: <agencies, external systems, SLAs>
- **Impact of changing it**: <who/what is affected, rough effort if asked (feature-flow Story Points, labelled `Estimate for discussion`)>

## 10. Gotchas & Risks
| # | Gotcha | Impact | [S#] |

## 11. Open Questions
- [ ] <unknown> — <who/what could answer it>

## 12. Glossary
| Term | Meaning |

## 13. Sources
| S# | Source | Type | Status |
<!-- `src/Foo.java:42` · `jira:MOLBLT-7645` · `gl:!1241 molb-licence-service` · `os:stg · <app> · 2026-11-05 14:42 SGT` · `db:licence/stg · SELECT … → 3 rows` · `aws:staging · ecs describe-services` · `figma:<fileKey>/<nodeId>` · `confluence:<page id>` — Status: Confirmed · Inferred · skipped — <reason> -->

## Changelog
| Date | Change |
```

- DO: docs-folder Validate on `DOCS_DIR` → fix own naming violations

## Phase 7 — Summarise

- EMIT: path to `tldr.md` + the 3 TL;DR bullets + confidence + sources used / skipped + top open questions
- CALL: SUGGEST_NEXT(Understand, explained | gap or bug found | change wanted | needs team discussion)

## Constraints

- Read-only everywhere: no Jira/GitLab writes, no DB writes, no AWS writes, no deploys, no code edits — only file written is `tldr.md` (+ `jira.json` by DOCS_FOLDER, Figma cache)
- PROD: read-only and minimal (aggregates / `LIMIT`); aws-access PROD sensitive reads need the user to confirm twice
- Every claim cites a source in §13; never invent behaviour, numbers, owners, or history — unknown → Open Questions
- Never print credentials; mask personal data in every section, including Sources
- OpenSearch/DB unreachable → tell user to connect to the VPN, then retry · AWS SSO expired → aws-access Login
- Use only the sources the question needs — no blanket sweep of every integration
- Live failure needing a fix → hand off to investigate; this agent explains, it does not diagnose-and-fix
