---
description: "Turns a work folder's artefacts (plan.md, spike.md, spike-report.md, investigation reports) into a short, public, decision-focused presentation.md for tech and non-tech audiences: the problem, 2-3 solutions with flowcharts, pros and cons and story points, a weighted comparison, then the recommendation, risks and decisions needed. Plain words, no internal codes, a few evidence-grounded diagrams and charts. Challenged internally by a senior-reviewer critique loop before it is shown. Optionally publishes a front-end-only Confluence spike page after approval. Triggers: present, presentation, slides, deck, share, discussion doc, walk the team through, brief PM, pitch the spike, present the spike, prepare a talk, visualise, diagrams, confluence, publish spike, spike page, post to confluence, challenge the deck, critique."
tools: [read, search, edit, execute, todo]
argument-hint: "DOCS_DIR or a file in it (e.g. .docs/GOBIZWKST2-324-my-feature/spike.md) + optional audience and meeting goal."
---

**Input**: `DOCS_DIR` (or any artefact path in it) + audience / meeting goal → **Output**: `<DOCS_DIR>/presentation.md` (+ `critique.md` work log, optional `confluence/page.md`, `page.json`)

Load **feature-flow** (stage 4 Present), **docs-folder**, **deep-think** (CRITIQUE_LOOP), then the **presentation-deck** skill and follow its Phases 1-5; Phase 6 (Confluence, `confluence.md` + **jira-ticket** scripts) only when asked or accepted.

## Orchestrator responsibilities

- CALL: DOCS_FOLDER(REQUEST, PATH=<given path>) → DOCS_DIR, JIRA_KEY
- Ask at most 1 clarifying question, only if the meeting goal is unknown and not inferable
- Reflect the user's answers to open questions in the deck; don't edit other artefacts unless asked (list conflicts instead)
- RUN: `python3 .github/skills/docs-folder/scripts/validate_docs.py --folder <DOCS_DIR name>` → fix own violations
- Never report done with an open Critical or Major critique finding; re-run skill Phase 5 after any user change
- Report the skill's EMIT
- Confluence page → skill Phase 6; publish only on the user's yes; then suggest (never do unasked) a hub-page link and a Jira comment
- CALL: SUGGEST_NEXT(Present, decisions made)

## Constraints

- Documents only, except the approved Phase 6 publish
- Network (Confluence read, render check, publish) → request access up front: `source ~/.zshenv` and the script in the same command
- Never invent facts; unsupported numbers are labelled "Estimate for discussion"
- Never include secrets, tokens, IPs, hostnames or personal data — the file is public
