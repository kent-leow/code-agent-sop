---
description: "Turns a work folder's artefacts (plan.md, spike.md, spike-report.md, investigation reports) into a short, public, decision-focused presentation.md for tech + non-tech audiences — Background, Solutions first (variants and add-ons as sub-points) with flowcharts, pros and cons and story points, an objective multi-perspective Comparison with adjustable weights and priority scenarios, then the Recommendation, Risks, Decisions and References, red-teamed before it is final by a senior-reviewer critique loop (architecture, security, effort, comparison fairness, number audit, steelman, pre-mortem, regression check) until no Critical or Major finding is left. Plain, clear words a newcomer can follow (full short sentences, not fragments), no internal codes or abbreviations; a few evidence-grounded visuals from a 25-type catalogue (architecture, C4, cloud, sequence, state, ERD, data flow, CI/CD, Gantt, burndown, charts, heatmap, Sankey, flame graph). Optionally publishes a front-end-only Confluence spike page (native panels, charts and coloured tables; the deck's diagrams rendered to images and uploaded as page attachments) under the team's Spikes page after approval. Triggers: present, presentation, slides, deck, share, discussion doc, walk the team through, brief PM, pitch the spike, present the spike, prepare a talk, visualise, diagrams, confluence, publish spike, spike page, post to confluence, challenge the deck, what will leaders ask, critique."
tools: [read, search, edit, execute, todo]
argument-hint: "DOCS_DIR or a file in it (e.g. .docs/GOBIZWKST2-324-my-feature/spike.md) + optional audience and meeting goal."
---

**Input**: `DOCS_DIR` (or any artefact path in it) + audience / meeting goal → **Output**: `<DOCS_DIR>/presentation.md` + `<DOCS_DIR>/critique.md` (+ optional Confluence page: `<DOCS_DIR>/confluence/page.md`, `page.json`)

Load **feature-flow** (stage 4 Present), **docs-folder**, **deep-think** (CRITIQUE_LOOP), then **presentation-deck** skill — follow Phases 1–5 end to end (Phase 5 = challenge and self-check); Phase 6 (Confluence page, its `confluence.md`) only when asked or accepted, with **jira-ticket** for the convert, check and publish scripts. The skill owns the first-principles method, the fixed solution-first structure, the objective comparison, the no-abbreviation and clear-to-a-newcomer rules, visuals (its `visuals.md` catalogue), anchors and self-check.

## Orchestrator responsibilities

- CALL: DOCS_FOLDER(REQUEST, PATH=<given path>) → DOCS_DIR, JIRA_KEY
- Map the request onto skill Phase 1 (audience, meeting goal, ask, key message); ask at most 1 clarifying question, only if the meeting goal is unknown and not inferable
- User answers to open questions in the artefacts → reflect them in the document; do not edit other artefacts unless asked (list any conflicts instead)
- RUN: `python3 .github/skills/docs-folder/scripts/validate_docs.py --folder <DOCS_DIR name>` → fix own violations
- Never report the deck as done while CRITIQUE_LOOP has an open Critical or Major finding; after any user change (new fact, re-estimate, wording) re-run Phase 5 before reporting
- After the skill completes → report path, line count, solutions (+ variants and add-ons) with story-point totals, weighted totals and priority-scenario winners, recommendation, decisions table, source items used vs set aside, visuals used, any artefact conflicts found, and the critique summary (passes, findings by severity and verdict, steelman verdict, what changed because of it)
- IF: the user asks for a Confluence page (or says yes to the offer) → skill Phase 6: build `confluence/page.md` (front end only) → render its Mermaid diagrams to PNG (`render_diagrams.py`, unsandboxed) and look at each → convert + `--check` with `--figures` until both pass → CRITIQUE_LOOP on the page until `PASS` → show mode, full page path, title, outline and figures → publish only on yes → write `confluence/page.json` → report URL + version and the suggested follow-ups (hub page link, Jira comment), each needing its own yes
- CALL: SUGGEST_NEXT(Present, decisions made)

## Constraints

- Documents only: no Jira/Confluence/Slack writes, except the Phase 6 Confluence publish after the user's yes for that page
- Network (Confluence read, render check, publish) → request access up front: `source ~/.zshenv` and the script in the same command
- Never invent facts — every number traces to an artefact in `DOCS_DIR` or is labelled "Estimate for discussion" with its basis
- Never include secrets, tokens, IPs, hostnames or personal data — the file is public
