---
name: jira-ticket
description: "Read/search/create/update Jira issues (summary, description, comments, story points, sub-tasks; JQL search) and read/search Confluence pages (CQL) via Atlassian REST; convert a page.md to Confluence storage, render its Mermaid diagrams to PNG locally, render-check it, and create/update a Confluence page with the diagrams uploaded as image attachments (presentation-deck Phase 6). Use for prior-art lookup (similar bugs, runbooks, KT pages) and publishing a spike page. Requires JIRA_EMAIL, JIRA_TOKEN, JIRA_BASE_URL (+ JIRA_PROJECT_KEY to create)."
argument-hint: '<issue key | page id/url | title> [description] [story_points] [parent_key]'
---

# jira-ticket

`S=.github/skills/jira-ticket/scripts` — all scripts source `_http.sh`: env guard, credentials via curl config (never argv/logs), 10s connect / 60s total timeout, GET/PUT retry 429/5xx with backoff, POST never retried, non-expected HTTP → `Error: METHOD PATH -> HTTP n` + body excerpt on stderr, exit 1.

## Prerequisites

- `source ~/.zshenv`; IF any of `JIRA_EMAIL`, `JIRA_TOKEN`, `JIRA_BASE_URL` (`https://<org>.atlassian.net`) unset → STOP, name it. Never print values.
- Network → request access up front.

## Operations

| Need | Command | Writes? |
|---|---|---|
| Read issue (fields, links, description, comments as text) | `bash $S/get-issue.sh --issue-key PROJ-1 [--no-comments] [--json]` | no |
| Read comments (+ inline images → `/tmp/jira-images/<KEY>/`) | `bash $S/get-comments.sh --issue-key PROJ-1 [--max-results N] [--order-by -created]` | no |
| Read Confluence page (text + version) | `bash $S/get-page.sh --page-id N \| --url <page URL> [--json]` | no |
| Search issues (JQL) → `KEY \| type \| status \| updated \| summary` | `bash $S/search-issues.sh --jql '<JQL>' [--max-results 20] [--json]` | no |
| Search Confluence (CQL) → id, space, modified, title, URL, excerpt | `bash $S/search-pages.sh --text "<words>" [--space MOLBLT] [--limit 10]` · or `--cql '<CQL>'` | no |
| Find story-points field | `bash $S/get-fields.sh` (default `customfield_10274`) | no |
| Create issue / sub-task | `bash $S/create-ticket.sh --title T [--description MD] [--issue-type Story] [--story-points N] [--parent PROJ-1] [--assignee <accountId>]` | **yes** |
| Update title/description/SP | `bash $S/update-ticket.sh --issue-key PROJ-1 [--title T] [--description MD] [--story-points N]` | **yes** |
| Update SP only | `bash $S/update-story-points.sh --issue-key PROJ-1 --story-points N [--field-id F]` | **yes** |
| Render page.md's ```` ```mermaid ```` blocks → PNG + `manifest.json` (local; run unsandboxed) | `python3 $S/render_diagrams.py page.md --out FIGURES [--scale 2] [--force]` | no |
| Convert page.md → Confluence storage (offline) | `python3 $S/md_to_confluence.py page.md [--figures FIGURES] -o page.storage.html` | no |
| Render-check a page on Confluence (saves nothing) | `bash $S/publish-page.sh --file page.md [--figures FIGURES] --check` | no |
| Create Confluence page (refuses if the title exists) | `bash $S/publish-page.sh --file page.md [--figures FIGURES] --space KEY --parent-id N [--message M]` | **yes** |
| Update Confluence page in place (version + 1) | `bash $S/publish-page.sh --file page.md [--figures FIGURES] --page-id N [--message M]` | **yes** |

## Confluence pages

- `page.md` dialect (panels, status lozenges, Jira smart links, coloured cells, native charts, expand, task list, Page Metadata) is documented in the `md_to_confluence.py` header; page layout, placement and the visual translation rules are in presentation-deck `confluence.md`.
- The converter refuses what Confluence can't render (PlantUML, raw HTML, relative links, and a Mermaid block without a current PNG) with a line number, so nothing is silently dropped. `--check` uses `/wiki/rest/api/contentbody/convert/view` and fails on an unknown macro.
- Diagrams: `render_diagrams.py` runs Mermaid CLI (pinned `@mermaid-js/mermaid-cli@12.2.0` + `puppeteer@25.19.0` through npx, or `$MMDC` / `mmdc`) with an installed Chrome, Chromium or Edge; no diagram text leaves the machine. It needs Node.js ≥ 22.13 (PATH, else the newest `~/.nvm` Node) and must run outside the command sandbox, where the browser can't start. With `--figures`, each block becomes `<ac:image>` of `<name>.png` (alt text = its `*Figure N. …*` caption); a block whose source changed since its render is refused. `publish-page.sh --figures` uploads each PNG with `PUT /wiki/rest/api/content/<id>/child/attachment` (create, or a new version), before the body on update and after it on create, then reads the saved page and fails if any image shows as missing.
- Writes need the user's yes for that page, after they have seen the parent path and title. The create `POST` is not retried: on a network error, search the title before re-running.
- Find a parent page by reading, never by guessing an ID: `search-pages.sh --cql 'type = page AND title ~ "<words>"'` then `get-page.sh` / `/wiki/rest/api/content/<id>?expand=ancestors`.

- `--description` is Markdown → ADF. Pipe-tables become native Jira tables: always pass Acceptance Criteria as pipe-tables (same shape as `plan.md` `| **AC1** | <title> |` + Given/When/Then rows), never bullets. Headings, emphasis, code, lists, blockquotes preserved.
- Issue type names are case-sensitive and per-project (`Story`, `Task`, `Bug`, `Sub-task`; team-managed projects use `Child Issue`).
- `create-ticket` is not retried: on network error/5xx, search Jira for the title before re-running (avoid duplicates) — `search-issues.sh --jql 'summary ~ "<title>" AND created >= -1d'`.
- Prior-art JQL: `project = <KEY> AND text ~ "<symptom words>" ORDER BY updated DESC` (add `AND type = Bug` for past bugs). Confluence text search is fuzzy — prefer 2–4 distinctive words (service, error, agency).

## Persist State

`<DOCS_DIR>/jira.json` (`DOCS_DIR` from docs-folder skill DOCS_FOLDER):
```json
{ "parent": { "key": "PROJ-123", "url": "...", "story_points": 5 },
  "subtasks": { "task-001.md": { "key": "PROJ-124", "url": "...", "story_points": 2 } } }
```

## Errors

| HTTP | Fix |
|---|---|
| 401 | Check `JIRA_EMAIL` + `JIRA_TOKEN` pair |
| 400 | Issue type / field id wrong → `get-fields.sh` |
| 403 | No permission on project/space |
| 404 | Key/page id or `JIRA_BASE_URL` wrong |
| 429 / 5xx | Already retried; wait and retry once, don't loop |
| `self signed certificate` | `export CURL_CA_BUNDLE=<corporate CA bundle>`; never `-k` |
