# Code Agent SOP

> AI coding agent playbook · Copilot + Claude Code · Status: Active

Platform-agnostic agent instructions that turn raw requirements into production code through a structured, traceable pipeline. Pick a variant, copy two folders into your repo, and invoke agents from your IDE chat.

## Contents
- [1. Overview](#1-overview)
  - [1.1 What you get](#11-what-you-get)
  - [1.2 Variants at a glance](#12-variants-at-a-glance)
- [2. Quick Start](#2-quick-start)
  - [2.1 Install a variant](#21-install-a-variant)
  - [2.2 Set up credentials](#22-set-up-credentials)
  - [2.3 Invoke an agent](#23-invoke-an-agent)
- [3. How It Works](#3-how-it-works)
  - [3.1 Feature flow](#31-feature-flow)
  - [3.2 Core pipeline](#32-core-pipeline)
  - [3.3 Greenfield apps](#33-greenfield-apps)
  - [3.4 Work folder](#34-work-folder)
- [4. Agents](#4-agents)
  - [4.1 Core agents](#41-core-agents)
  - [4.2 Integration agents](#42-integration-agents)
- [5. Skills](#5-skills)
  - [5.1 Core skills](#51-core-skills)
  - [5.2 Integration skills](#52-integration-skills)
- [6. Credentials Setup](#6-credentials-setup)
  - [6.1 Interactive menu](#61-interactive-menu)
  - [6.2 Variable sets](#62-variable-sets)
  - [6.3 Verify connectivity](#63-verify-connectivity)
- [7. Safety Guardrails](#7-safety-guardrails)
- [8. Repository Layout](#8-repository-layout)
  - [8.1 Folder tree](#81-folder-tree)
  - [8.2 Monorepo workspace](#82-monorepo-workspace)
- [9. Maintaining the SOP](#9-maintaining-the-sop)
  - [9.1 Step prefix format](#91-step-prefix-format)
  - [9.2 Broadcast sync](#92-broadcast-sync)
  - [9.3 Tests](#93-tests)
- [10. References](#10-references)
- [Appendix](#appendix)
  - [A. Glossary](#a-glossary)

---

## 1. Overview
> 💡 **In short:** a set of ready-made AI agents that plan, build, review, test and fix features the same way every time.

### 1.1 What you get

| Piece | What it is | Count (root) |
|---|---|---|
| Agents | Chat personas you invoke with `@name` / `/name` | 17 |
| Skills | Reusable know-how + scripts agents load on demand | 20 |
| Instructions | Always-on rules: grounding, honesty, SOLID, quality gates | 1 |
| Claude hooks | Session readiness check + command guard | 2 |
| `setup_env.sh` | Arrow-key menu to fill credentials into `~/.zshenv` | 1 |

Nothing advances until the prior stage's output is verified; every artefact lands in one work folder per ticket.

### 1.2 Variants at a glance

| Variant | Folder | Agents | Skills | Use when |
|---|---|---|---|---|
| ⭐ Extended | `.github/`, `.claude/` | 17 | 20 | GoBusiness repos and the GoBusiness monorepo workspace |
| General | `general/` | 9 | 7 | Any codebase, no integrations required |

Monorepo workspaces need no separate variant: root instructions carry a section that activates only when `monorepo/AGENTS.md` exists — see [8.2](#82-monorepo-workspace).

[↑ Back to contents](#contents)

## 2. Quick Start
> 💡 **In short:** copy two folders, run one setup script, then talk to the agents.

### 2.1 Install a variant

```bash
# Extended (integrations) — a repo, or the workspace root next to monorepo/
cp -r .github your-repo/.github && cp -r .claude your-repo/.claude

# General (any repo)
cp -r general/.github your-repo/.github && cp -r general/.claude your-repo/.claude
```

`.claude/` is optional — only needed for Claude Code.

### 2.2 Set up credentials

The extended variant reads tokens from `~/.zshenv`. From this repo's root:

```bash
./setup_env.sh            # arrow-key menu — ✓ set · ◐ partial · ○ missing
source ~/.zshenv          # load into the current shell
```

Details in [6. Credentials Setup](#6-credentials-setup).

### 2.3 Invoke an agent

| IDE | Syntax | Example |
|---|---|---|
| Copilot Chat | `@<agent>` | `@generate-plan I need a CSV export on the report page` |
| Claude Code | `/<agent>` | `/investigate why did payment callbacks fail at 10am` |

[↑ Back to contents](#contents)

## 3. How It Works
> 💡 **In short:** every feature moves through the same stages, and each stage leaves a document behind.

### 3.1 Feature flow

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'18px','lineColor':'#777777','edgeLabelBackground':'#ffffff','primaryTextColor':'#111111'}}}%%
flowchart LR
  R[👤 Request or bug]:::human --> I[⚙️ investigate]:::auto --> P[⚙️ generate-plan]:::auto --> S[⚙️ spike-plan]:::auto
  S --> D[⚙️ presentation-deck]:::auto --> T[⚙️ generate-task]:::auto --> X[⚙️ execute-task]:::auto
  X --> V[⚙️ git-review]:::auto --> Q[⚙️ testing-task]:::auto --> F[⚙️ fix-task]:::auto --> C[🗄️ Done]:::neutral
  classDef neutral fill:#ffffff,stroke:#333333,stroke-width:2px,color:#111111
  classDef auto fill:#1e6b3a,stroke:#0f3d20,stroke-width:2px,color:#ffffff
  classDef human fill:#1f4e79,stroke:#0b2a4a,stroke-width:2px,color:#ffffff
  linkStyle default stroke:#777777,stroke-width:3px
```
*Full stage order; enter, skip or reorder any stage. Blue = person · Green = agent.*

- Each agent ends with a **suggested next step**; nothing cascades automatically
- Stage gates, entry routing, skill registry and the story-point scale live in the `feature-flow` skill
- `git-fix-review` sits beside `git-review` to act on open review threads

### 3.2 Core pipeline

| Step | Agent | Output |
|---|---|---|
| 1 | `generate-plan` | `plan.md` with acceptance criteria (re-run to refine) |
| 2 | `generate-task` | `task-001.md`, `task-002.md`, … vertical slices |
| 3 | `execute-task` | Production code + tests, task checkboxes ticked |
| 4 | `fix-task` | `fixes/fix-{datetime}-{name}.md` per issue batch |

### 3.3 Greenfield apps

Detected automatically: empty repo, no app manifest, "from scratch" request, or `**Project Type**: Greenfield` in `plan.md`.

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'18px','lineColor':'#777777','edgeLabelBackground':'#ffffff','primaryTextColor':'#111111'}}}%%
flowchart LR
  P[⚙️ plan.md]:::auto --> B[⚙️ blueprint.md]:::auto --> A{👤 Approve blueprint}:::human
  A -->|Yes| T[⚙️ Phased tasks P0 to P6]:::auto --> X[⚙️ One task at a time]:::auto
  A -->|No| B
  classDef auto fill:#1e6b3a,stroke:#0f3d20,stroke-width:2px,color:#ffffff
  classDef human fill:#1f4e79,stroke:#0b2a4a,stroke-width:2px,color:#ffffff
  linkStyle default stroke:#777777,stroke-width:3px
```
*Blueprint stops for human approval before any task is generated.*

| Phase | Scope |
|---|---|
| P0 | Environment and toolchain |
| P1 | Backbone scaffold |
| P2 | Delivery pipeline (CI) |
| P3 | Cross-cutting foundations |
| P4 | App shell, routing, navigation |
| P5 | Features — walking skeleton first |
| P6 | Hardening and release |

The app stays runnable after every task. Rules live in the `app-blueprint` skill.

### 3.4 Work folder

One folder per ticket (`docs-folder` skill):

| Variant | Folder | Example |
|---|---|---|
| Extended | `.docs/<JIRA-KEY>-<kebab-title>/` — Jira key required | `.docs/GOBIZWKST2-324-create-form-and-application/` |
| General | `.docs/<kebab-title>/` | `.docs/create-form-and-application/` |

```
.docs/
├── KNOWN-ISSUES.md                      # Cross-ticket index of confirmed root causes (searched first)
└── <JIRA-KEY>-<kebab-title>/
    ├── plan.md · spike.md · spike-report.md · presentation.md
    ├── critique.md                      # Reviewer questions, findings, steelman, pre-mortem
    ├── confluence/page.md · page.json   # Optional Confluence spike page
    ├── confluence/figures/              # Its diagrams as PNG + manifest.json (uploaded as attachments)
    ├── blueprint.md                     # Greenfield only
    ├── jira.json                        # Story + sub-task keys
    ├── task-NNN.md                      # Vertical slices
    ├── TEST-REPORT.md                   # testing-task evidence
    ├── figma/                           # Cached design assets
    ├── fixes/fix-{dt}-{name}.md
    ├── investigation-<kebab-topic>/     # investigate / investigate-apex reports
    ├── understand-<kebab-topic>/tldr.md # understand-anything explainer
    ├── cft-checklist.md
    ├── env-chope/cleanup-*.sql          # Draft Flyway cleanup
    └── vulnerability/vulnerabilities-{date}.md
```

[↑ Back to contents](#contents)

## 4. Agents
> 💡 **In short:** nine agents work anywhere; eight more need company systems like GitLab, Jira and the test environments.

### 4.1 Core agents

In both variants (extended, general).

| Agent | Purpose | Say |
|---|---|---|
| `generate-plan` | Requirements → `plan.md` with AC; greenfield → product-level plan | plan, I need, new app |
| `spike-plan` | Concise `spike.md` + `spike-report.md`: problem, findings, 2-3 solutions, weighted comparison, recommendation, with diagrams and charts; critique loop runs behind the scenes; offers a deck after | spike, feasibility, de-risk |
| `presentation-deck` | Short, public decision doc: problem, solutions, weighted comparison, recommendation, with diagrams and charts; critique loop runs behind the scenes; optionally a front-end-only Confluence spike page | present, deck, share, publish spike |
| `generate-task` | `plan.md` → `task-NNN.md` slices (greenfield: `blueprint.md` first) | generate tasks, approve blueprint |
| `execute-task` | Implement a task end-to-end: code, tests, checkboxes | execute task, implement |
| `fix-task` | Apply fixes from review / bugs / failing tests + fix log | fix, bug, regression |
| `investigate` | Root cause with evidence from code, logs, DB, AWS | investigate, why is, root cause |
| `broadcast-sync` | Sync root `.github/` to `.claude/` and `general/` | broadcast, sync all |
| `new-agent` | Base mode: worktree discipline + agent authoring standards | new agent |

### 4.2 Integration agents

Extended variant only.

| Agent | Purpose | Say |
|---|---|---|
| `git-review` | Read, review or act on GitHub PRs / GitLab MRs | review MR, show diff |
| `git-fix-review` | Fix or reject open threads, push, poll pipeline, resolve | fix review comments |
| `testing-task` | AC-by-AC BEFORE vs AFTER evidence on dev/qa/staging → `TEST-REPORT.md` | test this MR, QA this |
| `env-chope` | Reserve / release env cards on the Chope board from an MR | chope staging, release env |
| `understand-anything` | Explain a feature, card, MR, flow or incident → `tldr.md` (read-only) | explain, how does, tldr |
| `production-sanity-check` | Post-deploy verdict per app (ECS, ALB, logs before vs after), prod by default (read-only) | sanity check, did the deploy succeed |
| `investigate-apex` | APEX Cloud API failures → Mermaid incident report | apex failure, correlation id |
| `cft-auto-onboarding` | The one CFT onboarding command: form export (CSV or Jira card) → check → plan mode (who does each step: agent or you) → portal check + approved Admin API create per application/workflow → job settings, run report (POC, staging). Agency already in CFT → reads the IDs you give, detects the update (SFTP→HTTPS or zone: replace the channel in the portal, or keep both with a second channel such as `nea-https`; direction, key, webhooks), asks follow-ups with side effects, suggests next steps. Card without a form → read-only checklist from the live guide | cft, cft onboarding, cft form csv, sftp to https, cft update |
| `fix-vulnerabilities` | Fetch all GitLab security findings, fix each, re-sync | fix vulnerabilities, CVE fix |

[↑ Back to contents](#contents)

## 5. Skills
> 💡 **In short:** skills are shared playbooks and scripts the agents load only when needed.

### 5.1 Core skills

In both variants.

| Skill | Provides |
|---|---|
| `feature-flow` | Stage map, exit gates, next-step suggestions, story-point scale |
| `docs-folder` | Work-folder resolver + naming convention (+ validator script) |
| `deep-think` | Multi-lens self-interrogation to surface gaps before finalising; `critique.md` senior-reviewer critique loop for spikes and decks (reviewer panel, loophole sweep, steelman, pre-mortem) + `check_numbers.py` number audit |
| `app-blueprint` | Greenfield blueprint + phased build order |
| `presentation-deck` | Deck structure, first-principles method, `visuals.md` catalogue of 25 render-tested diagram/chart types with an accessible palette; `confluence.md` spike-page blueprint (placement, keep versus cut, diagrams as rendered images, native charts) |
| `jira-ticket` | Jira read/search/create/update + Confluence search; convert, render-check and publish a Confluence page, with Mermaid diagrams rendered locally to PNG and uploaded as attachments |
| `figma-design-context` | Figma REST design context (layout, tokens, components, flow) |

### 5.2 Integration skills

Extended variant only. All network scripts are read-only unless stated.

| Skill | Provides |
|---|---|
| `git-workflow` | Ticket → branch → worktree → commit → MR → threads-first fix → pipeline polling |
| `git-apis` | GitLab + GitHub REST: discussions, comments, resolve, approve, failed CI logs |
| `integration-health` | One-shot readiness check of every integration (offline or `--net`) |
| `opensearch-logs` | Log search, count, aggregate, trace across services (VPN) |
| `postgres-query` | psql on MOLB DBs; PROD read-only, lower-env writes need approval |
| `aws-access` | Guarded read-only AWS via SSO profiles; prod writes need double confirm |
| `change-timeline` | What changed in an env + window: deploys, MRs, chope occupants, ECS |
| `production-sanity-check` | Post-deploy checks per app: ECS rollout, image, crash-loops, ALB targets + 5xx, task drop, startup lines, ERROR rate before vs after |
| `env-chope` | MR impact analysis + Chope board moves + draft Flyway cleanup |
| `qa-evidence-testing` | Browser recordings, screenshots, log/DB proof, Jira evidence post |
| `investigate-apex` | APEX log search + failure-path tracing |
| `apex-onboarding` | APEX onboarding per card: card check → OP DB state (mandatory) → change type (new licence, new endpoints, update, already configured) with questions + side effects → plan mode (who does each step: agent or you) → step-by-step progress view → OP re-check and connectivity-test verdict from the call log (`apex_onboard.py`); the other way round (APIs exposed by GoBiz: Status Push, Licence Create Push, Auto Renewal): grant in the calling zone's portal, x-gobiz-apikey read + share, agency subscribe + test checks; hand-back on request |
| `cft-agency-onboarding` | CFT checklist derived from the live Confluence guide |
| `cft-admin-api` | CFT Admin API through the call runner: form check, call plan, comparison with what is already in CFT (`reconcile`), guarded creates, encrypted one-time secrets, job settings, run report (POC: production refused) |
| `fix-vulnerabilities` | GitLab vulnerability fetch + report |

[↑ Back to contents](#contents)

## 6. Credentials Setup
> 💡 **In short:** run `./setup_env.sh`, pick a system with the arrow keys, paste your token — no hand-editing `~/.zshenv`.

### 6.1 Interactive menu

```bash
./setup_env.sh                                 # menu
./setup_env.sh --status                        # names only — never values
pbpaste | ./setup_env.sh --set GITLAB_TOKEN    # scripted; value from stdin, never argv
./setup_env.sh --unset GITLAB_TOKEN
./setup_env.sh --file PATH                     # another file instead of ~/.zshenv
```

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'18px','lineColor':'#777777','edgeLabelBackground':'#ffffff','primaryTextColor':'#111111'}}}%%
flowchart LR
  M[👤 Pick a set]:::human --> W[⚙️ Prompts missing values]:::auto --> V{⚙️ Valid}:::auto
  V -->|No| W
  V -->|Yes| S[🗄️ Saved to zshenv]:::neutral --> L[👤 source zshenv]:::human
  classDef neutral fill:#ffffff,stroke:#333333,stroke-width:2px,color:#111111
  classDef auto fill:#1e6b3a,stroke:#0f3d20,stroke-width:2px,color:#ffffff
  classDef human fill:#1f4e79,stroke:#0b2a4a,stroke-width:2px,color:#ffffff
  linkStyle default stroke:#777777,stroke-width:3px
```
*Opening a set prompts only for what's missing, then shows the full list for edits.*

| Feature | Behaviour |
|---|---|
| Status icons | ✓ green = all required set · ◐ yellow = partial · ○ grey = nothing set |
| Keys | ↑/↓ or j/k move · Enter open/edit · `d` unset · ←/Esc back · q quit |
| Secrets | Masked as `•••` while typing; never shown or printed |
| Validation | URL, email, port, no spaces in secrets — bad input is never written |
| Writes | `export NAME='value'`; a single-assignment line is replaced in place, new ones go in a managed block |
| Compound lines | Lines like `export A=1; export B=2` are never rewritten — overridden or `unset` right after |
| Safety | Backup `~/.zshenv.bak-<timestamp>` per run; file kept `chmod 600`; symlinks followed |
| Reading | File is parsed, never executed; vars from `source`d files aren't detected (warned) |
| Shell | bash 3.2 (macOS stock) and newer; no Python needed |

### 6.2 Variable sets

| Set | Variables | Required |
|---|---|---|
| Jira / Confluence | `JIRA_BASE_URL` `JIRA_EMAIL` `JIRA_TOKEN` · optional `JIRA_PROJECT_KEY` | ✅ |
| GitLab | `GITLAB_TOKEN` · optional `GITLAB_HOSTS` | ✅ |
| GitHub | `GITHUB_TOKEN` | GitHub PRs only |
| Figma | `FIGMA_TOKEN` | 🟡 optional |
| OpenSearch | `OPENSEARCH_URL_NONPROD` `OPENSEARCH_URL_PROD` | ✅ |
| APEX logs | `APEX_LOG_TOKEN_STAGING` `APEX_LOG_TOKEN_PROD` | 🟡 optional |
| Slack | `SLACK_TOKEN` | 🟡 optional |
| PostgreSQL | `DB_<DB>_<ENV>_{HOST,PORT,NAME,USER,PASSWORD,ROLE}` — 6 DBs × DEV/QA/STG/PROD | Per DB you use |

AWS uses SSO profiles in `~/.aws/config`, not tokens — see the `aws-access` skill. Full list also in `.env.example`.

### 6.3 Verify connectivity

```bash
python3 .github/skills/integration-health/scripts/health.py         # offline: what's configured
python3 .github/skills/integration-health/scripts/health.py --net   # live read-only probes (VPN for OpenSearch/Postgres)
```

[↑ Back to contents](#contents)

## 7. Safety Guardrails
> 💡 **In short:** agents are fenced so they can't leak secrets or change production by accident.

| Guard | Where | Blocks |
|---|---|---|
| `guard_bash.py` hook | `.claude/hooks/` (PreToolUse) | Tokens on argv/echo, raw prod AWS/psql, prod DB writes, prod OpenSearch writes |
| `session_start.sh` hook | `.claude/hooks/` (SessionStart) | Nothing — injects offline integration readiness as context |
| Postgres screen | `postgres-query` | Any write on PROD; lower-env writes without `--write` + approval |
| AWS wrapper | `aws-access` `aws_ro.sh` | Writes and sensitive reads; prod writes need two confirmations |
| Secret hygiene | `integration-health`, `setup_env.sh` | Printing any secret value — booleans and names only |
| Guidelines | `instructions/guidelines.instructions.md` | Unreported or uninstructed work, fabricated output |

[↑ Back to contents](#contents)

## 8. Repository Layout
> 💡 **In short:** root is the source of truth; `.claude/` and `general/` are synced copies.

### 8.1 Folder tree

```
setup_env.sh                 # Credentials menu → ~/.zshenv (not distributed)
.github/                     # ⭐ Source of truth — extended variant
├── agents/                  # 17 agents
├── instructions/            # Always-on guidelines (+ conditional monorepo section)
├── skills/                  # 20 skills (+ scripts/)
└── copilot-instructions.md
.claude/                     # Claude Code copy of root
├── commands/                # Agents as /commands
├── skills/                  # Synced copy of .github/skills
├── hooks/                   # session_start.sh · guard_bash.py
├── settings.json            # Registers hooks (shared); settings.local.json stays personal
└── CLAUDE.md
general/                     # Integration-free variant — 9 agents, 7 skills
├── .github/                 # agents/ · instructions/ · skills/
└── .claude/                 # commands/ · skills/ · hooks/ · settings.json
tests/                       # Guards the SOP itself (not distributed)
.docs-workflow-README.md     # Full pipeline documentation
```

### 8.2 Monorepo workspace

GoBusiness uses a monorepo. Copy root `.github/` + `.claude/` to the workspace root:

```
workspace/
├── .github/  .claude/  # from this repo's root
├── monorepo/           # AGENTS.md, CLAUDE.md, skills/
├── molb-dp-shiok-job/  # Sibling project
└── other-project/
```

The guidelines' **Monorepo Workspace** section applies only if `monorepo/AGENTS.md` exists; anywhere else it is skipped.

| Work on | Agent reads |
|---|---|
| Monorepo | `monorepo/AGENTS.md` → `monorepo/docs/monorepo/intents/` → `monorepo/skills/` |
| A service inside it | The service's own `AGENTS.md`, then `service-context.md` / `.monorepo-context.yml` |
| A sibling project | Its own `SNAPSHOT.md` / `README.md` — no monorepo conventions |

The section is wrapped in `<!-- monorepo-context -->` markers so broadcast strips it from `general/`.

[↑ Back to contents](#contents)

## 9. Maintaining the SOP
> 💡 **In short:** edit root only, broadcast, then run the tests.

### 9.1 Step prefix format

Agent files use machine-readable step prefixes:

| Prefix | Meaning |
|---|---|
| `DO:` | Execute action |
| `IF:` | Conditional branch → action |
| `LOOP:` | Iterate over a collection |
| `CALL:` | Invoke skill(params) → outputs |
| `EMIT:` | Output / write / report |
| `STORE:` | Save value for later |
| `STOP:` | Halt with reason |

### 9.2 Broadcast sync

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'18px','lineColor':'#777777','edgeLabelBackground':'#ffffff','primaryTextColor':'#111111'}}}%%
flowchart LR
  E[👤 Edit root github]:::human --> B[⚙️ broadcast-sync]:::auto --> C[🗄️ claude]:::neutral
  B --> G[🗄️ general minus integrations]:::neutral
  C --> T[⚙️ Run tests]:::auto
  G --> T
  classDef neutral fill:#ffffff,stroke:#333333,stroke-width:2px,color:#111111
  classDef auto fill:#1e6b3a,stroke:#0f3d20,stroke-width:2px,color:#ffffff
  classDef human fill:#1f4e79,stroke:#0b2a4a,stroke-width:2px,color:#ffffff
  linkStyle default stroke:#777777,stroke-width:3px
```
*Never edit copies directly — `test_sync.py` fails on any drift.*

Integration agents/skills excluded from `general/` are listed in `broadcast-sync.agent.md` (Exclusions section).

### 9.3 Tests

```bash
python3 -m unittest discover -s tests -t .
```

| Suite | Guards |
|---|---|
| `test_sync.py` | Every copy equals root after broadcast transforms; monorepo section stripped from general; no orphans |
| `test_guard_bash.py` | Hook denies leaks/bypasses and never blocks a documented command |
| `test_safety_scripts.py` | Postgres read-only screen, `aws_ro.sh` refusals, health never prints secrets, input validation |
| `test_setup_env.py` | `setup_env.sh` quoting, in-place + compound-line safety, backup + 600, validation, no secret output, Postgres catalog, pty-driven menu |
| `test_docs_validator.py` | `.docs/` naming: Jira key, investigation topics, fix logs |
| `test_check_numbers.py` | deep-think number audit: weighted totals, weights sum to 100, effort sums with ranges, chart values match totals |
| `test_confluence_render.py` | Confluence page converter: panels, lozenges, coloured cells, charts, task lists, Mermaid as image attachments (caption alt text, width, stale or missing render refused); refuses PlantUML, raw HTML, relative links |
| `test_cft_admin_api.py` | CFT form check and call plan, call guards (no network when refused, production off), recorded IDs, in-runner secret encryption, job settings shape, run report, existing-setup reconcile (SFTP→HTTPS switch: replace or second channel, follow-up questions, key rotation, repo check), PGP key ID, no secret in any output |
| `test_apex_onboarding.py` | APEX card parsing (format variants, scenario name over number, no header value or email stored), plan refused without OP state, reconcile change types + questions (interceptor reuse, path / base path change), op-rows JSON, record of the gateway path, verify verdicts (PASS, 401/403, 526, URL mismatch, not tested) with masked bodies, done guards, APIs exposed by GoBiz (org / app / calling zone from the card, Internet vs Intranet grant, grant-only for other GoBiz APIs, Status Update / Poll removal with the DynamoDB note) |
| `test_render_diagrams.py` | Diagram renderer with a stub `mmdc`: every block rendered, manifest sizes, unchanged skipped, failures reported, output accepted by the converter |

Offline — no network or real credentials. Run after editing agents/skills and after broadcast-sync.

[↑ Back to contents](#contents)

## 10. References

1. [.docs-workflow-README.md](./.docs-workflow-README.md) — full pipeline documentation
2. [guidelines.instructions.md](./.github/instructions/guidelines.instructions.md) — always-on rules
3. [broadcast-sync.agent.md](./.github/agents/broadcast-sync.agent.md) — sync rules + exclusions
4. [feature-flow skill](./.github/skills/feature-flow/SKILL.md) — stages, gates, story points
5. [integration-health skill](./.github/skills/integration-health/SKILL.md) — readiness probes
6. [setup_env.sh](./setup_env.sh) — credentials menu

[↑ Back to contents](#contents)

## Appendix

### A. Glossary

| Term | Plain meaning |
|---|---|
| Agent | AI persona with a fixed job, invoked from IDE chat |
| Skill | Shared instructions + scripts an agent loads when needed |
| AC | Acceptance criteria — conditions that prove a feature works |
| Spike | Short, time-boxed investigation of unknowns |
| Vertical slice | Task delivering one thin end-to-end piece of value |
| Greenfield | New app built from scratch |
| MR / PR | GitLab merge request / GitHub pull request |
| Chope | Reserve a shared test environment on the Jira board |
| Broadcast | Copy root files to every variant folder |
| Hook | Script Claude Code runs automatically at session start or before a command |
| SSO | Single sign-on — AWS login via browser, no stored keys |
| VPN | Private network needed for OpenSearch and Postgres |
| Flyway | Database migration tool used by MOLB apps |
| CFT | Cloud File Transfer — agency file exchange |
| APEX | Government API gateway / portal |

[↑ Back to contents](#contents)
