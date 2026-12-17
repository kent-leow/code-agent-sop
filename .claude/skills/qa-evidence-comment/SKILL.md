---
name: qa-evidence-comment
description: "Post or update the QA evidence comment on a Jira card in a fixed, readable layout: AC summary table, then per AC one bordered panel PER CASE (grey BEFORE / green AFTER / blue regression) with Setup → Expected → Observed → numbered typed evidence (Recording / Screenshot / Log screenshot / DB screenshot / Inbox email PDF) → Case result → why it proves the AC. Enforces an image audit gate: every screenshot must be viewed and confirmed to show what its caption claims (right area of the screen, labels not cut off, cursor not covering controls) before anything is posted. Annotates BEFORE/AFTER screenshots (red BEFORE / green AFTER banner + box around the exact region + observed-value label, scripts/annotate.py) and the trimmed recordings with the same banner + boxes per step (scripts/annotate_recording.py). Edits an existing comment in place with a backup, then verifies the rendered comment. Use when: post evidence to jira, update QA comment, restructure evidence comment, fix evidence screenshots, annotate / highlight screenshots or recordings, publish test results."
argument-hint: "DOCS_DIR with test-artifacts/ + Jira key (+ existing comment id to update)"
metadata:
  category: qa
  tier: standard
  status: active
---

# qa-evidence-comment

**Input**: `DOCS_DIR` (evidence in `test-artifacts/`, `TEST-REPORT.md`) + Jira key (+ comment id when updating) → **Output**: one Jira comment in the case-panel layout, every image audited, BEFORE/AFTER form shots annotated, `jira-comment.json` (+ `.audit.json`, `.published.json`, body backups in `jira-comment/`).

`C=.github/skills/qa-evidence-comment/scripts/evidence_comment.py` — uses the HTTP/upload helpers of `qa-evidence-testing/scripts/jira_publish.py` (keep both skills installed side by side). Networked commands: `source ~/.zshenv && python3 $C …` with network escalation.

## Layout (fixed)

| Part | Content |
|---|---|
| Header | bullets: MR + pipeline, env + apps + chope cards, BEFORE ref @ sha, AFTER merge-ref @ sha, test data / inboxes |
| Verdict | `(/) PASS` / `(x) FAIL` / `(!) BLOCKED` + one line |
| Summary table | AC · What must be true · Cases tested · Result (plain text only — images/links break table cells) |
| Per AC | `----` rule → `h2` AC id · title · result → `bq.` criterion (source) → **one panel per case** → *Why this proves it* |
| Case panel | title `AC<n> · BEFORE (default branch) · <case>` · Setup · Expected · Observed bullets · numbered Evidence · Case result; phase `CHECK` (green, "Verification") = a one-off check with no BEFORE, e.g. cft-admin-api evidence |
| Regression | `h2 No regression` → one blue panel per check: BEFORE · AFTER · evidence · result |
| Observations | severity first; last line = run id marker (duplicate guard) |

Case results: `PASS` · `FAIL` · `OLD` (old behaviour confirmed — BEFORE) · `REPRODUCED` (bug reproduced — BEFORE) · `NA` · `BLOCKED`.

## Evidence rules

- Every case lists its own evidence, even if a file is reused in another case. Order: recording → form/step screenshots → result screenshot → log/DB screenshot → inbox PDF
- Recordings attached are the **trimmed** clips (qa-evidence-testing `ac_end` / `trim_recording.py`: idle gaps cut, real frames only) — never the `raw/` capture; a clip with multi-second frozen gaps between steps → trim it first (`trim_recording.py RAW OUT`, new name e.g. `-fast` if already attached). Caption may say "idle gaps trimmed"
- Caption = **what is on screen + what it proves**. If the image was re-staged (re-captured later to show a state clearly), say so in the caption and point to the record that proves the submitted value (DB row, log line)
- A form/toggle/checkbox claim needs a screenshot of **that region**: scroll the scroll container (not the window) so the field, its heading and its neighbours are in view; move the cursor away (`ab mouse move 1700 950`); never rely on "modal top" or "bottom" shots
- An absence claim (BEFORE has no X) needs a screenshot of **where X would be** (between the neighbouring fields), ideally annotated, plus the DOM fact (e.g. `0 checkboxes`) in the observed bullets
- A "nothing happened" log claim needs a positive signal: the line that shows the request was handled (e.g. validation failure / response) **and** a correctly-scoped zero for the side effect — check the zero query against a run where the effect did happen (positive control). Search full identifiers; partial tokens can return 0 falsely
- Form/state screenshots **and the recordings** that carry a BEFORE/AFTER claim are **annotated** (see below) — a viewer must see what to look at and what it means without reading the caption
- Changed evidence → save it under a **new file name** (`-v2`); Jira attachments with the same name and a different size are refused

## Annotated screenshots

Colour = phase, box = where to look, text = what it proves. `D=.github/skills/qa-evidence-comment/scripts`.

| Element | Rule |
|---|---|
| Colour (`kind`) | `before` red `#DE350B` (master / old / absent / defect) · `after` green `#00875A` (MR / new behaviour) · `reg` blue `#0052CC` (regression check) · `warn` orange `#FF8B00` (observation) — one colour per image, matching its case panel |
| Banner (top strip) | `<PHASE> (<ref>): <the claim in one line>` — e.g. "BEFORE (master): the Transfer modal has no option to choose which owners are emailed" |
| Crop | the container the claim lives in (modal, card, table) — not the full page, not a fragment that loses the neighbouring headings |
| Box | tight around the exact region: the control + its heading; for an absence, the gap between the neighbouring fields where it would be |
| Box label | inside the box, top-right, never over the field heading; states the **observed value**, not intent — "Notify previous owner = unticked · Notify new owner = ticked" |
| Step series | same crop + box coordinates across the series, so only the state changes between images |

1. Capture the raw shot (region in frame, cursor away) → `v2/raw-<state>.png`
2. Coordinates in raw-image pixels: element rect via `ab eval "JSON.stringify(document.querySelector('<sel>').getBoundingClientRect())"` in the same viewport as the raw shot, or measured on the raw image; check by eye
3. Spec JSON (schema in `$D/annotate.py` docstring) → `python3 $D/annotate.py --spec <spec.json> --art <DOCS_DIR>/test-artifacts` → prints `<html> <png>` pairs; refuses missing sources, unknown `kind`, no box
4. Per pair: `ab open "file://<html>" && ab screenshot '#f' "<png>"` — an element shot of `#f`, never the viewport (viewport shots come out offset)
5. Open each annotated PNG (audit gate): box on the right region, label readable and not over the heading, colour + banner match the case — else fix coordinates and re-render

### Annotated recordings

Same colour / banner / boxes as the screenshots, so a viewer of the clip knows what to look at at each step. `$D/annotate_recording.py` reuses the screenshot spec — no second set of coordinates.

| Element | Rule |
|---|---|
| Banner | bar **added above** the frame (page never covered): the step's banner while that step's screen is on, else `<PHASE> (<ref>): <case title>` |
| Boxes + labels | the step's spec boxes, drawn only while its screen is on (located by SSIM of the step's raw shot `src` against every frame) |
| Short screens | on screen < `--min-show` (1.2 s) → frozen on its own last frame until readable — never left over the next screen |
| Input / output | the **trimmed** clip in → `<clip>-ann.mp4` (new name; never overwrite the input) |

1. Per recorded case: `python3 $D/annotate_recording.py --video <art>/<clip>.mp4 --spec <spec.json> --art <art> --steps <out1>,<out2>… --title "<case title>" --out <art>/<clip>-ann.mp4` — steps = the case's annotated shots that were taken **during that recording**, in order
2. A step not found (best SSIM < 0.90) fails the run; a shot taken during another recording (e.g. a regression clip) → `--skip-missing`, and say in the caption that the clip has no box for it
3. Audit gate: extract one frame from the middle of each printed step window (`ffmpeg -ss <t> -i <clip>-ann.mp4 -frames:v 1 …`), tile them (`-nostdin` inside shell loops), and open the sheet — box on the right region, label not over the text it describes, banner/colour match the case. `audit-init` lists the clip like an image: set its `shows` (steps checked) + `verdict: "ok"`; `render` refuses an unaudited or re-encoded clip
4. Attach `<clip>-ann.mp4` in place of the plain trimmed clip; caption may say "annotated: banner + boxes per step"

## Procedure

1. **Manifest** — write `<DOCS_DIR>/jira-comment.json` (schema in `$C` docstring) from `TEST-REPORT.md`; one `acs[].cases[]` entry per BEFORE/AFTER run; same-named files as in `test-artifacts/`
2. **Audit (mandatory)** — `python3 $C audit-init --manifest <M> --art <DOCS_DIR>/test-artifacts` → for **every** listed image (and recording — via its frame sheet, see **Annotated recordings**): open it (Read tool), compare with each claim, then set `shows` (what you actually saw) and `verdict: "ok"` in `<M>.audit.json`. Reject (`verdict: "bad"` + fix) when:
   - the claimed area is not in frame (scrolled past, top/bottom of a modal instead of the field)
   - two "different" steps are byte-identical (`shasum`) or visually the same
   - a label, heading or value the caption relies on is cut off
   - the cursor, a tooltip or a toast covers the control in question
   - a log/DB shot is empty or its zero comes from an unverified query
   - the caption claims more than the image shows
   - a BEFORE/AFTER form/state shot is not annotated, or its colour/banner contradicts the case (green on a BEFORE)
   - a recording attached without its `-ann` version, or an annotated clip whose box sits on the wrong screen
   Re-captured or edited images / re-encoded clips reset to `todo` automatically (sha256 changes). Never mark `ok` without viewing.
3. **Render** — `python3 $C render --manifest <M> --art … --out <DOCS_DIR>/jira-comment/<name>.wiki` → refuses on missing files/captions or any unaudited image
4. **Preview** — `python3 $C preview …` (read-only) → files to upload, name conflicts, comment text
5. **Ask** (AskUserQuestion, standalone): issue key, new comment vs update of comment `<id>`, files to upload, verdict → options **Post/Update** · **Show the comment first** · **Don't post**. An explicit user request to fix/update that comment counts as the yes
6. **Write** — new: `python3 $C publish --manifest … --art … --confirmed` · existing: `python3 $C update --comment-id <id> --manifest … --art … --confirmed` (backs up the live body to `jira-comment/comment-<id>-<ts>.wiki` first, uploads only missing files, PUT never retried)
7. **Verify** — runs automatically after write; or `python3 $C verify --comment-id <id> …` → `panels == panels_expected`, `files_missing_in_render: []`, `render_errors: []`. Not ok → fix and update again; report the result
8. **Report** — comment URL, files uploaded, verify result; superseded attachments stay on the card — ask before deleting any

## Constraints

- Jira writes only after the user's yes (step 5); never delete attachments or other comments without asking
- Never mark an image audited without opening it; never caption beyond what it shows
- Mask NRIC/UEN/emails of real users; test identities and test inboxes are fine; never print tokens
- Wiki escaping: free text goes through `esc()`; links in header values use `[text|url]` — never `!` in link text (starts an image)
