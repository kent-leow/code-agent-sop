# Visual Catalogue

Shared by **presentation-deck** (`presentation.md`) and **spike-plan** (`spike.md`, `spike-report.md`). 25 visual types `V1`–`V25`, each with when to use it, the Mermaid type, a copy-ready template and its rules.

**Goal: show, don't tell.** Never draw a visual the evidence can't fill.
- `spike.md` / `spike-report.md`: every entry whose **Trigger** is met MUST appear (the spike is the evidence record)
- `presentation.md`: pick only the decisive visuals within the deck's budget (presentation-deck SKILL.md, Visuals); the rest stay in the spike

The `V#` codes are authoring shorthand: write them in spike Visual Index tables only, never in `presentation.md` text, labels or captions.

## Contents
- [1. Rules for every visual](#1-rules-for-every-visual)
- [2. Palette and init lines](#2-palette-and-init-lines)
- [3. Selection guide](#3-selection-guide)
- [4. Architecture and structure](#4-architecture-and-structure) — V1 System architecture · V2 C4 · V3 Microservices · V4 Cloud · V14 Deployment · V15 Dependency graph · V16 Network graph
- [5. Behaviour and process](#5-behaviour-and-process) — V5 Flowchart · V6 Sequence · V7 Activity · V8 State machine
- [6. Data and code](#6-data-and-code) — V9 Class · V10 ERD · V11 Data flow
- [7. Delivery and engineering](#7-delivery-and-engineering) — V12 Git branching · V13 CI/CD pipeline · V22 Gantt · V23 Burndown
- [8. Data charts](#8-data-charts) — V17 Line · V18 Bar · V19 Pie · V20 Scatter · V21 Heatmap · V24 Sankey · V25 Flame graph
- [9. Visual coverage check](#9-visual-coverage-check)

---

## 1. Rules for every visual

| Rule | Detail |
|---|---|
| Grounded | Structure diagrams only from code, configs, docs or artefacts read this session. Data charts only from numbers in artefacts, measurements (logs, DB counts, profiler, CI history) or cited sources. Never invent data points, nodes or links |
| Estimates | Projected or estimated series → series name ends `(projection)`, caption says `Estimate for discussion` + basis |
| One idea | One question answered per visual. ≤ 12 nodes / ≤ 6 participants / ≤ 8 series categories; split into two visuals rather than cram |
| Labels | ≤ 5 words, plain words first, no `<br/>`, never a bare lowercase `end` in a label |
| Caption | One italic line under every visual: `*Figure N. What it shows. Source: [ref]*`. In `spike.md` the source may be a finding ID (`F#`); in `spike-report.md` and `presentation.md` use plain words and links only (no IDs) |
| Plain labels | In `spike-report.md` and `presentation.md` every node, axis, legend and series uses full names — no option/component IDs (`O1`, `C3`) or shorthand. Comparison visuals there give every solution the same colour (no hint of the recommendation) |
| Data table | Every data chart (V17–V25) is followed by its numbers (small table or caption) — the content survives a render failure and is accessible |
| Legend | A colour key line under any visual where ≥ 2 colours carry meaning (key text in [2](#2-palette-and-init-lines)) |
| Public-safe | Logical names only ("Licence API", "Prod account"). No hostnames, IPs, account IDs, ARNs, bucket names, emails, personal names, tokens |
| No front matter | Never YAML `---` config inside a Mermaid block (it breaks the deck's single `---` rule and older renderers) — use the `%%{init: …}%%` line |
| Beta keywords | Write `xychart-beta`, `sankey-beta`, `architecture-beta`; older GitLab/GitHub renderers don't know the unprefixed names |
| Render check | Render every block with jira-ticket `render_diagrams.py <file>.md --out <figures dir>` (pinned Mermaid CLI, local headless browser, unsandboxed) and open each PNG. A block that fails is fixed, or replaced by its fallback diagram. A flow never falls back to a table. Rendering impossible → STOP and tell the user what is missing |
| Flows are pictures | A journey, process, hand-off or message sequence is a diagram, never one table row per step |
| Images | Reuse images already in `DOCS_DIR` (`figma/`, investigation screenshots) by relative path. New images (exported flame graphs, profiler screenshots, dashboards) go in `<DOCS_DIR>/presentation-assets/`. Meaningful alt text + caption; mask personal data, tokens, hostnames. Never hotlink external images or invent screenshots/mock-ups |

**Render support** — Mermaid features differ by viewer version:

| Tier | Types | Use |
|---|---|---|
| Stable | `flowchart`, `sequenceDiagram`, `classDiagram`, `stateDiagram-v2`, `erDiagram`, `gantt`, `pie`, `gitGraph`, `quadrantChart` | Freely |
| Newer (Mermaid ≥ 10.3) | `xychart-beta`, `sankey-beta`, `C4Context` family (experimental) | Freely; the data table / caption under it is the fallback |
| Newest (Mermaid ≥ 11.1) | `architecture-beta` | Only when the target viewer is known to support it; default to the flowchart form of V4 |

## 2. Palette and init lines

Five node classes only (text contrast ≥ 6.5:1; WCAG 2.2 SC 1.4.3/1.4.11), readable in light and dark viewers and on a projector. Every `classDef` sets `fill`, `stroke`, `color`; no pastel node fills.

```text
classDef neutral fill:#ffffff,stroke:#333333,stroke-width:2px,color:#111111
classDef auto fill:#1e6b3a,stroke:#0f3d20,stroke-width:2px,color:#ffffff
classDef human fill:#1f4e79,stroke:#0b2a4a,stroke-width:2px,color:#ffffff
classDef wait fill:#7a4f00,stroke:#4a3000,stroke-width:2px,color:#ffffff
classDef risk fill:#9b1c1c,stroke:#5c0f0f,stroke-width:2px,color:#ffffff
linkStyle default stroke:#777777,stroke-width:3px
```

Two meanings for the same 5 classes — state which one in the key line:

| Key | Line under the visual |
|---|---|
| Actor key (journeys, processes) | Blue = person · Green = automated · Amber = waiting · Red = blocked/risk · White = data/other |
| Change key (architecture, data, code) | Green = ADD · Amber = UPDATE · Red = REMOVE/risk · White = NO CHANGE · Blue = person/external |

Init lines (first line of the block):

| For | Init line |
|---|---|
| `flowchart` (V1, V3, V4, V5, V7, V11, V13–V16) | `%%{init: {'theme':'base','themeVariables':{'fontSize':'18px','lineColor':'#777777','edgeLabelBackground':'#ffffff','primaryTextColor':'#111111','clusterBkg':'#f5f5f5','clusterBorder':'#333333','titleColor':'#111111'}}}%%` |
| `sequenceDiagram` (V6) | `%%{init: {'theme':'base','themeVariables':{'fontSize':'16px','actorBkg':'#1f4e79','actorTextColor':'#ffffff','actorBorder':'#0b2a4a','signalColor':'#777777','signalTextColor':'#111111','noteBkgColor':'#ffffff','noteTextColor':'#111111','noteBorderColor':'#333333'}}}%%` |
| `stateDiagram-v2`, `classDiagram`, `erDiagram` (V8–V10) | `%%{init: {'theme':'base','themeVariables':{'fontSize':'16px','primaryColor':'#ffffff','primaryBorderColor':'#333333','primaryTextColor':'#111111','lineColor':'#777777','secondaryColor':'#f5f5f5','tertiaryColor':'#ffffff'}}}%%` |
| `gitGraph` (V12) | `%%{init: {'theme':'base','themeVariables':{'git0':'#1f4e79','git1':'#1e6b3a','git2':'#7a4f00','git3':'#9b1c1c','gitBranchLabel0':'#ffffff','gitBranchLabel1':'#ffffff','gitBranchLabel2':'#ffffff','gitBranchLabel3':'#ffffff','commitLabelColor':'#111111','commitLabelBackground':'#ffffff','tagLabelColor':'#ffffff','tagLabelBackground':'#1f4e79','tagLabelBorder':'#0b2a4a'}}}%%` |
| `gantt` (V22) | `%%{init: {'theme':'base','themeVariables':{'fontSize':'16px','taskBkgColor':'#1f4e79','taskBorderColor':'#0b2a4a','taskTextColor':'#ffffff','taskTextDarkColor':'#ffffff','taskTextOutsideColor':'#111111','activeTaskBkgColor':'#1e6b3a','activeTaskBorderColor':'#0f3d20','doneTaskBkgColor':'#777777','doneTaskBorderColor':'#333333','critBkgColor':'#9b1c1c','critBorderColor':'#5c0f0f','sectionBkgColor':'#f5f5f5','altSectionBkgColor':'#ffffff','gridColor':'#cccccc','titleColor':'#111111'}}}%%` |
| `pie` (V19) | `%%{init: {'theme':'base','themeVariables':{'fontSize':'18px','pie1':'#1e6b3a','pie2':'#7a4f00','pie3':'#1f4e79','pie4':'#9b1c1c','pieSectionTextColor':'#ffffff','pieTitleTextColor':'#111111','pieLegendTextColor':'#111111','pieStrokeColor':'#ffffff'}}}%%` |
| `quadrantChart` (V20) | `%%{init: {'theme':'base','themeVariables':{'quadrant1Fill':'#fdf3e1','quadrant2Fill':'#e6f4ea','quadrant3Fill':'#f2f2f2','quadrant4Fill':'#fbe9e9','quadrantPointFill':'#1f4e79','quadrantPointTextFill':'#111111','quadrantTitleFill':'#111111','quadrantXAxisTextFill':'#111111','quadrantYAxisTextFill':'#111111'}}}%%` (light quadrant fills allowed here only: dark text sits on them) |
| `xychart-beta` (V17, V18, V23, V25 fallback) | `%%{init: {'theme':'base','themeVariables':{'xyChart':{'plotColorPalette':'#1f4e79, #1e6b3a, #7a4f00, #9b1c1c, #777777','titleColor':'#111111','xAxisLabelColor':'#111111','yAxisLabelColor':'#111111','xAxisTitleColor':'#111111','yAxisTitleColor':'#111111','xAxisLineColor':'#777777','yAxisLineColor':'#777777','xAxisTickColor':'#777777','yAxisTickColor':'#777777'}}}}%%` |
| `sankey-beta` (V24) | `%%{init: {'theme':'base','sankey':{'showValues':true,'linkColor':'source','nodeAlignment':'justify'}}}%%` |
| `C4*` (V2), `architecture-beta` (V4 alt) | none — keep default C4 colours (white text on dark blue/grey, high contrast) |

## 3. Selection guide

Pick by the reader's question, not by taste. One question → one visual.

| Reader's question | Visual |
|---|---|
| What are the big pieces and how do they connect? | V1 System architecture · V2 C4 Context (non-tech) |
| Which apps/containers change inside the system? | V2 C4 Container · V3 Microservices |
| Where does it run, on what infra, in which account/region/network? | V4 Cloud · V14 Deployment |
| What breaks if we change X? (blast radius) | V15 Dependency graph |
| Who talks to whom, how much? | V16 Network graph |
| What happens, step by step, end to end? | V5 Flowchart |
| In what order do systems call each other? | V6 Sequence |
| Who does which step, what runs in parallel? | V7 Activity (swimlanes) |
| What statuses can a record have and what moves it? | V8 State machine |
| What new classes/interfaces/abstractions? | V9 Class |
| What tables/columns/relations change? | V10 ERD |
| Where does sensitive data go, across which trust boundaries? | V11 Data flow |
| How do branches, releases, hotfixes flow? | V12 Git branching |
| How does code get from commit to prod, with which gates? | V13 CI/CD pipeline |
| How did a number change over time? | V17 Line |
| How do categories/options compare? | V18 Bar |
| What share of the whole is each part? (≤ 4 slices) | V19 Pie |
| How do two measures relate? where does each item sit? | V20 Scatter |
| Where are the hot spots across two dimensions? | V21 Heatmap |
| When does each piece of work happen? | V22 Gantt |
| Are we on track to finish the scope? | V23 Burndown |
| How does volume flow and split between stages? | V24 Sankey |
| Where is the time spent in code? | V25 Flame graph |

---

## 4. Architecture and structure

### V1 System architecture
- **Trigger**: any spike/deck — the as-is picture (deck 2.1, spike Existing Codebase Context) and the to-be picture of the recommended option
- **Type**: `flowchart LR`, one `subgraph` per layer (Users · Channels · Services · Data · External). Change key on to-be diagrams

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'18px','lineColor':'#777777','edgeLabelBackground':'#ffffff','primaryTextColor':'#111111','clusterBkg':'#f5f5f5','clusterBorder':'#333333','titleColor':'#111111'}}}%%
flowchart LR
  subgraph Users
    U[👤 Agency officer]:::human
  end
  subgraph Services
    W[⚙️ Web portal]:::neutral --> A[⚙️ Licence API]:::wait
    A --> N[⚙️ Notify service]:::auto
  end
  subgraph Data
    D[(🗄️ Licence DB)]:::neutral
  end
  subgraph External
    X[🌐 Payment gateway]:::human
  end
  U --> W
  A --> D
  A --> X
  classDef neutral fill:#ffffff,stroke:#333333,stroke-width:2px,color:#111111
  classDef auto fill:#1e6b3a,stroke:#0f3d20,stroke-width:2px,color:#ffffff
  classDef human fill:#1f4e79,stroke:#0b2a4a,stroke-width:2px,color:#ffffff
  classDef wait fill:#7a4f00,stroke:#4a3000,stroke-width:2px,color:#ffffff
  linkStyle default stroke:#777777,stroke-width:3px
```
*Figure N. To-be architecture: Notify service added, Licence API updated. Source: [spike.md](./spike.md).* Change key line below.

### V2 C4 diagram
- **Trigger**: ≥ 2 systems or ≥ 2 deployable apps involved. Level by audience: **Context** (people + systems) for non-tech sections and `spike-report.md`; **Container** (apps, DBs, queues) for the option sections; **Component** (inside one app) only in Appendix B / spike detail
- **Type**: `C4Context` / `C4Container` / `C4Component` / `C4Dynamic` / `C4Deployment` (experimental). Fallback: V1 flowchart with a `subgraph` per boundary
- **Rules**: `Rel` labels say what flows ("Submits renewal", "JSON over HTTPS"); `_Ext` suffix for systems we don't own; `UpdateLayoutConfig` to keep it ≤ 3 per row

```mermaid
C4Context
  title Licence renewal system context
  Person(officer, "Agency officer", "Reviews renewals")
  System(portal, "Licence portal", "Renewals and payments")
  System_Ext(pay, "Payment gateway", "Card payments")
  System_Ext(id, "Identity provider", "Single sign on")
  Rel(officer, portal, "Uses")
  Rel(portal, pay, "Charges fee", "HTTPS")
  Rel(portal, id, "Authenticates", "OIDC")
  UpdateLayoutConfig($c4ShapeInRow="3", $c4BoundaryInRow="1")
```

```mermaid
C4Container
  title Licence portal containers
  Person(officer, "Agency officer")
  System_Boundary(b, "Licence portal") {
    Container(web, "Web app", "React", "Renewal screens")
    Container(api, "Licence API", "Spring Boot", "Business rules")
    ContainerDb(db, "Licence DB", "PostgreSQL", "Applications")
  }
  System_Ext(pay, "Payment gateway")
  Rel(officer, web, "Uses")
  Rel(web, api, "Calls", "JSON")
  Rel(api, db, "Reads and writes", "SQL")
  Rel(api, pay, "Charges fee", "HTTPS")
```

### V3 Microservices architecture
- **Trigger**: ≥ 3 services involved, or an option adds/splits/merges a service or introduces async messaging
- **Type**: `flowchart LR`: gateway → one `subgraph` per service (service + its own store) → broker. Solid arrow = sync call, dotted `-.->` = async event (label with the event name). Change key

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'18px','lineColor':'#777777','edgeLabelBackground':'#ffffff','primaryTextColor':'#111111','clusterBkg':'#f5f5f5','clusterBorder':'#333333','titleColor':'#111111'}}}%%
flowchart LR
  G[⚙️ API gateway]:::neutral
  subgraph Licence
    L[⚙️ Licence svc]:::wait --> LD[(🗄️ Licence DB)]:::neutral
  end
  subgraph Payment
    P[⚙️ Payment svc]:::neutral --> PD[(🗄️ Payment DB)]:::neutral
  end
  subgraph Notify
    N[⚙️ Notify svc]:::auto
  end
  B[⏳ Event broker]:::neutral
  G --> L
  G --> P
  L -.->|RenewalApproved| B
  B -.->|RenewalApproved| N
  classDef neutral fill:#ffffff,stroke:#333333,stroke-width:2px,color:#111111
  classDef auto fill:#1e6b3a,stroke:#0f3d20,stroke-width:2px,color:#ffffff
  classDef wait fill:#7a4f00,stroke:#4a3000,stroke-width:2px,color:#ffffff
  linkStyle default stroke:#777777,stroke-width:3px
```

### V4 Cloud architecture
- **Trigger**: an option adds/changes cloud resources, networking, accounts, regions, or the spike measured infra limits
- **Type**: `flowchart TB` with nested `subgraph` Cloud account → Region → Network → Subnet; emoji as icons (🌐 internet/edge · ⚙️ compute · 🗄️ storage/DB · ⏳ queue · 🔒 secrets/IAM). Change key. Logical names only (never real account IDs, VPC IDs, hostnames)
- **Alt**: `architecture-beta` (Mermaid ≥ 11.1, built-in icons `cloud`, `database`, `disk`, `internet`, `server`) only when the viewer supports it

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'18px','lineColor':'#777777','edgeLabelBackground':'#ffffff','primaryTextColor':'#111111','clusterBkg':'#f5f5f5','clusterBorder':'#333333','titleColor':'#111111'}}}%%
flowchart TB
  I[🌐 Users on internet]:::human --> E[🌐 CDN and WAF]:::neutral
  subgraph Prod account
    subgraph Region
      subgraph Public subnet
        LB[⚙️ Load balancer]:::neutral
      end
      subgraph Private subnet
        S[⚙️ Container service]:::wait --> Q[⏳ Queue]:::auto
        S --> R[(🗄️ Managed DB)]:::neutral
      end
      K[🔒 Secrets store]:::neutral
    end
  end
  E --> LB --> S
  S -.-> K
  classDef neutral fill:#ffffff,stroke:#333333,stroke-width:2px,color:#111111
  classDef auto fill:#1e6b3a,stroke:#0f3d20,stroke-width:2px,color:#ffffff
  classDef human fill:#1f4e79,stroke:#0b2a4a,stroke-width:2px,color:#ffffff
  classDef wait fill:#7a4f00,stroke:#4a3000,stroke-width:2px,color:#ffffff
  linkStyle default stroke:#777777,stroke-width:3px
```

```mermaid
architecture-beta
  group cloud(cloud)[Prod account]
  service lb(internet)[Load balancer] in cloud
  service app(server)[Container service] in cloud
  service db(database)[Managed DB] in cloud
  service files(disk)[Object storage] in cloud
  lb:R --> L:app
  app:R --> L:db
  app:B --> T:files
```

### V14 Deployment diagram
- **Trigger**: an option changes what is deployed where (new app, new env, scaling, runtime, config delivery), or the rollout/rollback path matters
- **Type**: `flowchart LR`, one `subgraph` per environment or node, artefacts inside with runtime + instance count in the label ("Licence API x2"). Change key. Alt: `C4Deployment` with `Deployment_Node`

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'18px','lineColor':'#777777','edgeLabelBackground':'#ffffff','primaryTextColor':'#111111','clusterBkg':'#f5f5f5','clusterBorder':'#333333','titleColor':'#111111'}}}%%
flowchart LR
  R[🗄️ Image registry]:::neutral
  subgraph Staging
    S1[⚙️ Licence API x1]:::wait
  end
  subgraph Production
    P1[⚙️ Licence API x2]:::wait
    P2[⚙️ Notify worker x1]:::auto
    PD[(🗄️ Licence DB)]:::neutral
  end
  R -->|image v2| S1
  R -->|image v2| P1
  R -->|new image| P2
  P1 --> PD
  classDef neutral fill:#ffffff,stroke:#333333,stroke-width:2px,color:#111111
  classDef auto fill:#1e6b3a,stroke:#0f3d20,stroke-width:2px,color:#ffffff
  classDef wait fill:#7a4f00,stroke:#4a3000,stroke-width:2px,color:#ffffff
  linkStyle default stroke:#777777,stroke-width:3px
```

### V15 Dependency graph
- **Trigger**: the change touches a shared contract, library, schema, API or package (spike Phase 2 blast radius, `service-graph.json`, manifests, import scans)
- **Type**: `flowchart TD`, arrows point from consumer → what it depends on. Changed item `risk` red, direct consumers `wait` amber, unaffected `neutral`. Caption gives the consumer count

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'18px','lineColor':'#777777','edgeLabelBackground':'#ffffff','primaryTextColor':'#111111'}}}%%
flowchart TD
  A[⚙️ Portal web]:::wait --> C[📦 Licence contract v2]:::risk
  B[⚙️ Agency API]:::wait --> C
  D[⚙️ Reporting job]:::neutral --> E[📦 Common utils]:::neutral
  B --> E
  classDef neutral fill:#ffffff,stroke:#333333,stroke-width:2px,color:#111111
  classDef wait fill:#7a4f00,stroke:#4a3000,stroke-width:2px,color:#ffffff
  classDef risk fill:#9b1c1c,stroke:#5c0f0f,stroke-width:2px,color:#ffffff
  linkStyle default stroke:#777777,stroke-width:3px
```
*Figure N. Changing the licence contract affects 2 consumers. Source: F3.* Key: Red = changed · Amber = must update · White = unaffected.

### V16 Network graph
- **Trigger**: integration mesh, many-to-many connections, or measured traffic between systems (who talks to whom, how much)
- **Type**: `flowchart LR` with undirected links `---`; edge label = measured volume; heaviest links thicker via `linkStyle N stroke-width:6px` (N = 0-based link order)

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'18px','lineColor':'#777777','edgeLabelBackground':'#ffffff','primaryTextColor':'#111111'}}}%%
flowchart LR
  P[⚙️ Portal]:::neutral ---|12k per day| L[⚙️ Licence API]:::neutral
  L ---|9k per day| G[🌐 Gateway]:::human
  L ---|300 per day| N[⚙️ Notify]:::neutral
  G ---|9k per day| A[🌐 Agency systems]:::human
  classDef neutral fill:#ffffff,stroke:#333333,stroke-width:2px,color:#111111
  classDef human fill:#1f4e79,stroke:#0b2a4a,stroke-width:2px,color:#ffffff
  linkStyle default stroke:#777777,stroke-width:3px
  linkStyle 0 stroke:#777777,stroke-width:6px
```

## 5. Behaviour and process

### V5 Flowchart
- **Trigger**: always — as-is journey, every option/variant end to end, option map, delivery phases
- **Type**: `flowchart LR` (≤ 6 nodes) / `TD` (≤ 12 nodes), `subgraph` per actor/system. Actor key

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

### V6 Sequence diagram
- **Trigger**: ≥ 3 systems exchange calls, or timing/order/retries/auth handshakes matter
- **Type**: `sequenceDiagram`, ≤ 6 participants, `autonumber`, `alt`/`else` for the failure path, `Note` for the key rule

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'16px','actorBkg':'#1f4e79','actorTextColor':'#ffffff','actorBorder':'#0b2a4a','signalColor':'#777777','signalTextColor':'#111111','noteBkgColor':'#ffffff','noteTextColor':'#111111','noteBorderColor':'#333333'}}}%%
sequenceDiagram
  autonumber
  actor U as Agency officer
  participant P as Portal
  participant L as Licence API
  participant G as Payment gateway
  U->>P: Submit renewal
  P->>L: Create renewal
  L->>G: Charge fee
  alt Payment ok
    G-->>L: Paid
    L-->>P: Renewal approved
  else Payment failed
    G-->>L: Declined
    L-->>P: Ask to retry
  end
  Note over L,G: Idempotency key prevents double charge
```

### V7 Activity diagram
- **Trigger**: a process with ≥ 2 roles, hand-offs, parallel work or loops (ops runbooks, approvals, onboarding)
- **Type**: `flowchart TD` with one `subgraph` per swimlane (role), `((Start))`/`((Done))` circles, `{decision}` diamonds, parallel branches via `A --> B & C`. Actor key

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'18px','lineColor':'#777777','edgeLabelBackground':'#ffffff','primaryTextColor':'#111111','clusterBkg':'#f5f5f5','clusterBorder':'#333333','titleColor':'#111111'}}}%%
flowchart TD
  subgraph Requester
    S((Start)):::neutral --> R[👤 Submit request]:::human
  end
  subgraph Platform
    V[⚙️ Validate]:::auto --> OK{Valid}:::neutral
  end
  subgraph Engineer
    A[👤 Approve]:::human
  end
  subgraph Automation
    C[⚙️ Create config]:::auto
    K[⚙️ Create secret]:::auto
    J[⏳ Wait for both]:::wait
    F((Done)):::neutral
  end
  R --> V
  OK -->|No| R
  OK -->|Yes| A
  A --> C & K
  C --> J
  K --> J
  J --> F
  classDef neutral fill:#ffffff,stroke:#333333,stroke-width:2px,color:#111111
  classDef auto fill:#1e6b3a,stroke:#0f3d20,stroke-width:2px,color:#ffffff
  classDef human fill:#1f4e79,stroke:#0b2a4a,stroke-width:2px,color:#ffffff
  classDef wait fill:#7a4f00,stroke:#4a3000,stroke-width:2px,color:#ffffff
  linkStyle default stroke:#777777,stroke-width:3px
```

### V8 State machine diagram
- **Trigger**: a record/job/request has statuses (status column, enum, workflow), or an option adds/changes statuses or transitions
- **Type**: `stateDiagram-v2`; transitions labelled with the event that causes them; new states `auto`, changed `wait`, terminal failure `risk` (classes can't apply to `[*]`)

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'16px','primaryColor':'#ffffff','primaryBorderColor':'#333333','primaryTextColor':'#111111','lineColor':'#777777','secondaryColor':'#f5f5f5','tertiaryColor':'#ffffff'}}}%%
stateDiagram-v2
  [*] --> Draft
  Draft --> Submitted: officer submits
  Submitted --> PendingPayment: validated
  PendingPayment --> Approved: payment ok
  PendingPayment --> Expired: 7 days unpaid
  Approved --> [*]
  Expired --> [*]
  classDef auto fill:#1e6b3a,stroke:#0f3d20,stroke-width:2px,color:#ffffff
  classDef risk fill:#9b1c1c,stroke:#5c0f0f,stroke-width:2px,color:#ffffff
  class PendingPayment auto
  class Expired risk
```

## 6. Data and code

### V9 Class diagram
- **Trigger**: an option adds/changes classes, interfaces or abstractions (strategy, adapter, port), or a shared model
- **Type**: `classDiagram`; only members that matter to the decision; mark new/changed classes with the `<<new>>` / `<<changed>>` annotation. Engineering sections only (deck 5.x.2 / Appendix B, spike option detail)

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'16px','primaryColor':'#ffffff','primaryBorderColor':'#333333','primaryTextColor':'#111111','lineColor':'#777777','secondaryColor':'#f5f5f5','tertiaryColor':'#ffffff'}}}%%
classDiagram
  class Notifier {
    <<interface>>
    +send(message) Result
  }
  class EmailNotifier {
    <<new>>
    +send(message) Result
  }
  class SmsNotifier {
    +send(message) Result
  }
  class RenewalService {
    <<changed>>
    -Notifier notifier
    +approve(id) Renewal
  }
  Notifier <|.. EmailNotifier
  Notifier <|.. SmsNotifier
  RenewalService --> Notifier
```

### V10 Entity relationship diagram
- **Trigger**: any schema change (new table/column/index/relation, migration) or the spike reads data shape from the DB
- **Type**: `erDiagram`; only affected tables + direct neighbours; key columns `PK`/`FK`/`UK`; new or changed columns carry the comment `"NEW"` / `"CHANGED"`. Caption states row counts if measured

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'16px','primaryColor':'#ffffff','primaryBorderColor':'#333333','primaryTextColor':'#111111','lineColor':'#777777','secondaryColor':'#f5f5f5','tertiaryColor':'#ffffff'}}}%%
erDiagram
  LICENCE ||--o{ RENEWAL : has
  RENEWAL ||--o| PAYMENT : "paid by"
  LICENCE {
    uuid id PK
    string licence_no UK
    string status
  }
  RENEWAL {
    uuid id PK
    uuid licence_id FK
    string status "CHANGED"
    timestamp expires_at "NEW"
  }
  PAYMENT {
    uuid id PK
    uuid renewal_id FK
    string idempotency_key UK "NEW"
  }
```

### V11 Data flow diagram
- **Trigger**: personal/sensitive data, secrets or files cross a system or trust boundary (MANDATORY then in spike Security Considerations and deck Appendix B)
- **Type**: `flowchart LR`, DFD shapes: external entity `[ ]` blue, process `(( ))` green, data store `[( )]` white; trust boundary = `subgraph` with a red dashed border via `style`. Edge labels name the data; 🔒 marks encrypted, ⚠️ marks sensitive in clear

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'18px','lineColor':'#777777','edgeLabelBackground':'#ffffff','primaryTextColor':'#111111','clusterBkg':'#f5f5f5','clusterBorder':'#333333','titleColor':'#111111'}}}%%
flowchart LR
  A[👤 Applicant]:::human -->|🔒 NRIC and address| P1((⚙️ Validate)):::auto
  subgraph TB1 [Trust boundary internal]
    P1 -->|🔒 Applicant record| D1[(🗄️ Applicant DB)]:::neutral
    P1 -->|⚠️ Masked ID only| P2((⚙️ Notify)):::auto
  end
  P2 -->|Status update| X[🌐 Agency system]:::human
  style TB1 stroke:#9b1c1c,stroke-width:3px,stroke-dasharray:6 4
  classDef neutral fill:#ffffff,stroke:#333333,stroke-width:2px,color:#111111
  classDef auto fill:#1e6b3a,stroke:#0f3d20,stroke-width:2px,color:#ffffff
  classDef human fill:#1f4e79,stroke:#0b2a4a,stroke-width:2px,color:#ffffff
  linkStyle default stroke:#777777,stroke-width:3px
```

## 7. Delivery and engineering

### V12 Git branching diagram
- **Trigger**: an option changes branching, release, hotfix or feature-flag strategy, or delivery spans several MRs/branches that must merge in order
- **Type**: `gitGraph`; short commit ids (`id: "contract v2"`), `tag:` for releases; ≤ 4 branches

```mermaid
%%{init: {'theme':'base','themeVariables':{'git0':'#1f4e79','git1':'#1e6b3a','git2':'#7a4f00','git3':'#9b1c1c','gitBranchLabel0':'#ffffff','gitBranchLabel1':'#ffffff','gitBranchLabel2':'#ffffff','gitBranchLabel3':'#ffffff','commitLabelColor':'#111111','commitLabelBackground':'#ffffff','tagLabelColor':'#ffffff','tagLabelBackground':'#1f4e79','tagLabelBorder':'#0b2a4a'}}}%%
gitGraph
  commit id: "baseline"
  branch feature/contract-v2
  checkout feature/contract-v2
  commit id: "add v2 fields"
  commit id: "consumer update"
  checkout main
  merge feature/contract-v2 tag: "v2.0"
  branch hotfix/retry
  checkout hotfix/retry
  commit id: "retry fix"
  checkout main
  merge hotfix/retry tag: "v2.0.1"
```

### V13 CI/CD pipeline diagram
- **Trigger**: an option adds/changes build, test, scan, deploy or approval steps, or the spike found pipeline time/failure data
- **Type**: `flowchart LR`, one `subgraph` per pipeline stage; automated jobs `auto`, manual gates `{ }` `human`, failing/slow jobs `risk` (label with measured duration/failure rate when known)

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'18px','lineColor':'#777777','edgeLabelBackground':'#ffffff','primaryTextColor':'#111111','clusterBkg':'#f5f5f5','clusterBorder':'#333333','titleColor':'#111111'}}}%%
flowchart LR
  subgraph Build
    B1[⚙️ Compile]:::auto --> B2[⚙️ Unit tests]:::auto
  end
  subgraph Verify
    V1[⚙️ SAST scan]:::auto --> V2[⚙️ Image scan 9 min]:::risk
  end
  subgraph Deploy
    D1[⚙️ Deploy staging]:::auto --> G{👤 Approve prod}:::human --> D2[⚙️ Deploy prod]:::auto
  end
  B2 --> V1
  V2 --> D1
  classDef auto fill:#1e6b3a,stroke:#0f3d20,stroke-width:2px,color:#ffffff
  classDef human fill:#1f4e79,stroke:#0b2a4a,stroke-width:2px,color:#ffffff
  classDef risk fill:#9b1c1c,stroke:#5c0f0f,stroke-width:2px,color:#ffffff
  linkStyle default stroke:#777777,stroke-width:3px
```

### V22 Gantt chart
- **Trigger**: delivery plan or spike time-box with real dates (artefact/sprint dates, or the spike's own start date). No dates in any artefact → use the V5 phases flowchart instead; never invent a calendar
- **Type**: `gantt`, `todayMarker off`, one `section` per phase; `crit` for the critical path, `milestone` for decisions/releases, `after` for dependencies

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'16px','taskBkgColor':'#1f4e79','taskBorderColor':'#0b2a4a','taskTextColor':'#ffffff','taskTextDarkColor':'#ffffff','taskTextOutsideColor':'#111111','activeTaskBkgColor':'#1e6b3a','activeTaskBorderColor':'#0f3d20','doneTaskBkgColor':'#777777','doneTaskBorderColor':'#333333','critBkgColor':'#9b1c1c','critBorderColor':'#5c0f0f','sectionBkgColor':'#f5f5f5','altSectionBkgColor':'#ffffff','gridColor':'#cccccc','titleColor':'#111111'}}}%%
gantt
  title Recommended option delivery
  dateFormat YYYY-MM-DD
  axisFormat %d %b
  todayMarker off
  section Foundation
    Contract v2           :crit, a1, 2026-01-05, 5d
    Consumer updates      :a2, after a1, 4d
  section Rollout
    Staging verification  :a3, after a2, 2d
    Go live decision      :milestone, m1, after a3, 0d
```

### V23 Burndown chart
- **Trigger**: delivery spans ≥ 2 sprints/phases with SP totals (planned burn = projection), or sprint data exists (actual burn from Jira via jira-ticket)
- **Type**: `xychart-beta`, x = day/sprint, y = SP remaining; `line "Ideal"` + `line "Actual"` (real data only) or `line "Plan (projection)"`

```mermaid
%%{init: {'theme':'base','themeVariables':{'xyChart':{'plotColorPalette':'#777777, #1f4e79','titleColor':'#111111','xAxisLabelColor':'#111111','yAxisLabelColor':'#111111','xAxisTitleColor':'#111111','yAxisTitleColor':'#111111','xAxisLineColor':'#777777','yAxisLineColor':'#777777','xAxisTickColor':'#777777','yAxisTickColor':'#777777'}}}}%%
xychart-beta
  title "Recommended option burndown"
  x-axis "Sprint" ["Start", "S1", "S2", "S3"]
  y-axis "Story points left" 0 --> 21
  line "Ideal" [21, 14, 7, 0]
  line "Plan (projection)" [21, 16, 8, 0]
```

## 8. Data charts

### V17 Line chart
- **Trigger**: any measured trend over time (errors/day, latency p95, volumes, queue depth, cost/month), before vs after, or a sensitivity sweep (weighted total vs weight shift)
- **Type**: `xychart-beta` with ≥ 1 named `line`; ≤ 4 series; y-axis title carries the unit

```mermaid
%%{init: {'theme':'base','themeVariables':{'xyChart':{'plotColorPalette':'#1f4e79, #9b1c1c','titleColor':'#111111','xAxisLabelColor':'#111111','yAxisLabelColor':'#111111','xAxisTitleColor':'#111111','yAxisTitleColor':'#111111','xAxisLineColor':'#777777','yAxisLineColor':'#777777','xAxisTickColor':'#777777','yAxisTickColor':'#777777'}}}}%%
xychart-beta
  title "Renewal API latency, last 6 weeks"
  x-axis ["W1", "W2", "W3", "W4", "W5", "W6"]
  y-axis "Milliseconds" 0 --> 2000
  line "p50" [220, 240, 230, 260, 250, 270]
  line "p95" [900, 1100, 1300, 1500, 1700, 1850]
```

### V18 Bar chart
- **Trigger**: comparing categories — weighted totals per option, SP per option/variant, errors by type, volume by agency, cost per option
- **Type**: `xychart-beta` (`xychart-beta horizontal` for long labels); bars sorted high → low; one colour unless a second series is compared

```mermaid
%%{init: {'theme':'base','themeVariables':{'xyChart':{'plotColorPalette':'#1e6b3a','titleColor':'#111111','xAxisLabelColor':'#111111','yAxisLabelColor':'#111111','xAxisTitleColor':'#111111','yAxisTitleColor':'#111111','xAxisLineColor':'#777777','yAxisLineColor':'#777777','xAxisTickColor':'#777777','yAxisTickColor':'#777777'}}}}%%
xychart-beta
  title "Weighted score out of 100"
  x-axis ["Pipeline", "Chat bot", "Keep today"]
  y-axis "Score" 0 --> 100
  bar [78, 64, 41]
```

### V19 Pie chart
- **Trigger**: share of a whole with ≤ 4 slices (request mix, where time/cost/errors go). More slices → V18 bar
- **Type**: `pie showData`

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'18px','pie1':'#1e6b3a','pie2':'#7a4f00','pie3':'#1f4e79','pie4':'#9b1c1c','pieSectionTextColor':'#ffffff','pieTitleTextColor':'#111111','pieLegendTextColor':'#111111','pieStrokeColor':'#ffffff'}}}%%
pie showData
  title Requests last quarter
  "New onboarding" : 42
  "Change requests" : 31
  "Offboarding" : 7
```

### V20 Scatter plot
- **Trigger**: two measures per item — effort vs value per option, likelihood vs impact per risk (risk matrix), payload size vs latency, cost vs volume
- **Type**: `quadrantChart` (Mermaid's only point plot): coordinates must be 0–1, so normalise (`value / max`) and say so in the caption; quadrant labels name the action ("Do first", "Avoid")

```mermaid
%%{init: {'theme':'base','themeVariables':{'quadrant1Fill':'#fdf3e1','quadrant2Fill':'#e6f4ea','quadrant3Fill':'#f2f2f2','quadrant4Fill':'#fbe9e9','quadrantPointFill':'#1f4e79','quadrantPointTextFill':'#111111','quadrantTitleFill':'#111111','quadrantXAxisTextFill':'#111111','quadrantYAxisTextFill':'#111111'}}}%%
quadrantChart
  title Risks by likelihood and impact
  x-axis Unlikely --> Likely
  y-axis Low impact --> High impact
  quadrant-1 Act now
  quadrant-2 Plan mitigation
  quadrant-3 Accept
  quadrant-4 Monitor
  R1 vendor API delay: [0.7, 0.8]
  R2 schema migration: [0.3, 0.75]
  R3 alert noise: [0.6, 0.25]
```

### V21 Heatmap
- **Trigger**: a grid of values where hot spots matter — weighted scoring matrix (criteria × options), side-by-side scorecard, errors by hour × weekday, risk likelihood × impact grid, coverage per module × test type
- **Type**: Markdown table (Mermaid has no heatmap), each cell = colour square + value. Fixed 5-step scale, legend line under it

| Aspect (weight) | Keep today's way | Pipeline | Chat bot |
|---|---|---|---|
| Security (25) | 🟥 1 | 🟩 5 | 🟨 3 |
| Reliability (20) | 🟧 2 | 🟩 4 | 🟨 3 |
| Efficiency (15) | 🟥 1 | 🟩 5 | 🟩 4 |
| Build cost (15) | 🟩 5 | 🟨 3 | 🟩 4 |

*Figure N. Option scores per criterion. Source: [spike.md](./spike.md) Weighted Scoring.* Scale: 🟥 1 · 🟧 2 · 🟨 3 · 🟩 4–5 (for non-score data state the value ranges per colour).

### V24 Sankey diagram
- **Trigger**: volume that flows and splits across stages — request funnel and drop-off, records through a pipeline (in → valid → rejected), cost allocation, traffic routing
- **Type**: `sankey-beta`, CSV lines `source,target,value`; values from measurements (logs/DB counts); quote names containing commas; ≤ 12 nodes

```mermaid
%%{init: {'theme':'base','sankey':{'showValues':true,'linkColor':'source','nodeAlignment':'justify'}}}%%
sankey-beta
Submitted,Validated,820
Submitted,Rejected at form,180
Validated,Paid,700
Validated,Abandoned at payment,120
Paid,Approved,690
Paid,Manual review,10
```
*Figure N. Of 1000 renewals submitted last month, 690 were approved. Source: F5.*

### V25 Flame graph
- **Trigger**: performance problem where CPU/wall time per code path matters, and a real profile exists or can be captured in the time-box (py-spy, async-profiler, perf + FlameGraph, Chrome DevTools, speedscope, language profilers)
- **Type**: not in Mermaid → export the profiler's own flame graph as SVG/PNG into `<DOCS_DIR>/presentation-assets/` and embed: `![CPU flame graph of renewal approve](./presentation-assets/flame-approve.svg)`. Caption: what was profiled, duration, environment class (never hostnames), widest frames
- **Fallback** (only top-N frame numbers available, no image): `xychart-beta horizontal` bar of self-time % per frame, titled "Top frames by self time" — never call it a flame graph, never synthesise one from guesses

```mermaid
%%{init: {'theme':'base','themeVariables':{'xyChart':{'plotColorPalette':'#9b1c1c','titleColor':'#111111','xAxisLabelColor':'#111111','yAxisLabelColor':'#111111','xAxisTitleColor':'#111111','yAxisTitleColor':'#111111','xAxisLineColor':'#777777','yAxisLineColor':'#777777','xAxisTickColor':'#777777','yAxisTickColor':'#777777'}}}}%%
xychart-beta horizontal
  title "Top frames by self time"
  x-axis ["JSON serialise", "DB query", "PDF render", "Auth check"]
  y-axis "Percent of CPU" 0 --> 50
  bar [38, 27, 18, 6]
```

---

## 9. Visual coverage check

Run before finishing `spike.md`, `spike-report.md` or `presentation.md`:

| Check | Pass if |
|---|---|
| Triggers | Spike: every V-entry whose trigger is met is present, each skipped one has a reason in Visual Index. Deck: within its budget, each visual answers one decision question |
| Grounded | Every node, link and data point traces to code/artefact/measurement; projections labelled |
| Caption | Every visual has `*Figure N. … Source: …*`; figure numbers are sequential |
| Palette | Every flowchart/state node has a palette class; init line present; key line under multi-colour visuals |
| Data tables | Every V17–V25 visual has its numbers in a table or caption |
| Render | `render_diagrams.py` renders every block and each PNG was opened; beta types have a fallback (a data table for charts, a flowchart for diagrams) |
| Public-safe | No hostnames, IPs, account IDs, ARNs, personal data in any label, caption or image |
