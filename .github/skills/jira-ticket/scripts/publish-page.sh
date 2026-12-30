#!/usr/bin/env bash
# publish-page.sh — Check, create or update a Confluence page from a page.md (md_to_confluence.py dialect)
# Usage:
#   bash publish-page.sh --file page.md --check                                # render-check only, writes nothing
#   bash publish-page.sh --file page.md --space BIZSG --parent-id N            # create (refuses if the title exists)
#   bash publish-page.sh --file page.md --page-id N [--message "why"]          # update in place (version + 1)
#   add --figures DIR to any of them when page.md has ```mermaid blocks: DIR = render_diagrams.py output.
#   Each diagram is uploaded as a PNG attachment (created, or a new version if it exists) and shown as an image.
# Prints: page id, version and URL (+ figures uploaded and shown). Title = the page.md H1.

set -euo pipefail

FILE=""; SPACE=""; PARENT_ID=""; PAGE_ID=""; FIGURES=""; CHECK=false; MESSAGE="Updated by presentation-deck"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --file)      FILE="$2";      shift 2 ;;
    --space)     SPACE="$2";     shift 2 ;;
    --parent-id) PARENT_ID="$2"; shift 2 ;;
    --page-id)   PAGE_ID="$2";   shift 2 ;;
    --message)   MESSAGE="$2";   shift 2 ;;
    --figures)   FIGURES="$2";   shift 2 ;;
    --check)     CHECK=true;     shift ;;
    *) echo "Unknown argument: $1" >&2; exit 1 ;;
  esac
done

source "$(dirname "${BASH_SOURCE[0]}")/_http.sh"

[[ -f "$FILE" ]] || { echo "Error: --file <page.md> is required and must exist" >&2; exit 1; }
[[ -z "$FIGURES" || -d "$FIGURES" ]] || { echo "Error: --figures $FIGURES is not a folder (run render_diagrams.py)" >&2; exit 1; }
if ! $CHECK; then
  if [[ -n "$PAGE_ID" ]]; then
    [[ "$PAGE_ID" =~ ^[0-9]+$ ]] || { echo "Error: --page-id must be numeric" >&2; exit 1; }
  else
    [[ "$SPACE" =~ ^[A-Za-z0-9~]+$ && "$PARENT_ID" =~ ^[0-9]+$ ]] || {
      echo "Error: create needs --space KEY and a numeric --parent-id (or --page-id N to update)" >&2; exit 1; }
  fi
fi

WORK=$(mktemp -d "$TMPDIR/confluence_publish_XXXXXX")
trap 'rm -rf "$WORK"' EXIT

FIG_ARGS=()
[[ -n "$FIGURES" ]] && FIG_ARGS=(--figures "$FIGURES" --list-attachments "$WORK/attachments")
python3 "$SCRIPTS_DIR/md_to_confluence.py" "$FILE" -o "$WORK/body.html" --print-title ${FIG_ARGS[@]+"${FIG_ARGS[@]}"} \
  2> "$WORK/title" || { cat "$WORK/title" >&2; exit 2; }
TITLE=$(tail -n 1 "$WORK/title")
touch "$WORK/attachments"
FIG_COUNT=$(grep -c . "$WORK/attachments" || true)

# upload_figures PAGE_ID: each PNG the page uses → attachment (PUT creates it, or adds a new version).
upload_figures() {
  local id="$1" name n=0
  while IFS= read -r name; do
    [[ "$name" =~ ^[a-z0-9][a-z0-9-]*\.png$ ]] || { echo "Error: unexpected attachment name '$name'" >&2; return 1; }
    jira_request PUT 200 "/wiki/rest/api/content/${id}/child/attachment" -H "X-Atlassian-Token: nocheck" \
      -F "file=@${FIGURES}/${name};type=image/png" --form-string "minorEdit=true" \
      --form-string "comment=${MESSAGE//,/;}" > "$WORK/attachment.json"   # Confluence splits comments on commas
    python3 -c '
import json, sys
titles = [r.get("title") for r in json.load(open(sys.argv[1])).get("results", [])]
if sys.argv[2] not in titles:
    sys.exit(f"Error: upload of {sys.argv[2]} returned {titles}, not the file")
' "$WORK/attachment.json" "$name"
    n=$((n + 1))
  done < "$WORK/attachments"
  if [[ "$n" -gt 0 ]]; then echo "Figures: $n uploaded as attachments"; fi
}

# verify_figures PAGE_ID: the saved page must show every image (no "unknown attachment" placeholder).
verify_figures() {
  [[ "$FIG_COUNT" -gt 0 ]] || return 0
  jira_request GET 200 "/wiki/api/v2/pages/${1}?body-format=view" > "$WORK/saved.json"
  python3 -c '
import json, sys
view = json.load(open(sys.argv[1]))["body"]["view"]["value"]
missing = view.count("placeholder/unknown-attachment")
if missing:
    sys.exit(f"Error: the saved page shows {missing} missing image(s); re-run the same command to upload again")
print(f"OK: page shows all {sys.argv[2]} figure(s)")
' "$WORK/saved.json" "$FIG_COUNT"
}

# Render check: Confluence renders the storage without saving; an unknown macro or render error fails.
# Images are not uploaded yet here, so they render as placeholders; verify_figures checks them after publish.
python3 -c 'import json,sys; print(json.dumps({"value": open(sys.argv[1]).read(), "representation": "storage"}))' \
  "$WORK/body.html" > "$WORK/check.json"
jira_request POST 200 "/wiki/rest/api/contentbody/convert/view" -H "Content-Type: application/json" \
  --data "@$WORK/check.json" > "$WORK/view.json"
python3 - "$WORK/view.json" <<'EOF'
import json, re, sys
view = json.load(open(sys.argv[1]))["value"]
bad = sorted(set(re.findall(r"unknown-macro\?name=([\w-]+)", view)))
if bad:
    sys.exit(f"Error: Confluence does not know macro(s): {', '.join(bad)}")
if re.search(r"conf-macro-render-error|error rendering macro", view, re.I):
    sys.exit("Error: Confluence reported a macro render error; open the page.md section that uses it")
print(f"OK: renders on Confluence ({len(view)} chars of view HTML)")
EOF

if $CHECK; then
  echo "Title: $TITLE"
  if [[ "$FIG_COUNT" -gt 0 ]]; then echo "Figures: $FIG_COUNT rendered and current (uploaded on publish)"; fi
  exit 0
fi

if [[ -n "$PAGE_ID" ]]; then
  # Page read/update use the v2 API: v1 GET/PUT /wiki/rest/api/content/{id} answers HTTP 410 (removed).
  jira_request GET 200 "/wiki/api/v2/pages/${PAGE_ID}" > "$WORK/current.json"
  upload_figures "$PAGE_ID"   # before the body, so the new version never shows a missing image
  python3 - "$WORK/current.json" "$WORK/body.html" "$TITLE" "$MESSAGE" > "$WORK/req.json" <<'EOF'
import json, sys
cur = json.load(open(sys.argv[1]))
print(json.dumps({"id": cur["id"], "status": "current", "title": sys.argv[3],
                  "version": {"number": cur["version"]["number"] + 1, "message": sys.argv[4]},
                  "body": {"representation": "storage", "value": open(sys.argv[2]).read()}}))
EOF
  jira_request PUT 200 "/wiki/api/v2/pages/${PAGE_ID}" -H "Content-Type: application/json" \
    --data "@$WORK/req.json" > "$WORK/out.json"
else
  CQL=$(python3 -c 'import sys,urllib.parse; t=sys.argv[2].replace("\\","\\\\").replace("\"","\\\""); print(urllib.parse.quote(f"space = \"{sys.argv[1]}\" AND type = page AND title = \"{t}\""))' "$SPACE" "$TITLE")
  jira_request GET 200 "/wiki/rest/api/content/search?cql=${CQL}&limit=1" > "$WORK/dupe.json"
  python3 - "$WORK/dupe.json" <<'EOF'
import json, sys
hits = json.load(open(sys.argv[1])).get("results", [])
if hits:
    sys.exit(f"Error: a page with this title already exists (id {hits[0]['id']}); pass --page-id {hits[0]['id']} to update it")
EOF
  # v2 create needs the numeric space id, not the key.
  jira_request GET 200 "/wiki/api/v2/spaces?keys=${SPACE}&limit=1" > "$WORK/space.json"
  python3 - "$WORK/body.html" "$TITLE" "$WORK/space.json" "$PARENT_ID" "$SPACE" > "$WORK/req.json" <<'EOF'
import json, sys
spaces = json.load(open(sys.argv[3])).get("results", [])
if not spaces:
    sys.exit(f"Error: space {sys.argv[5]} not found")
print(json.dumps({"spaceId": spaces[0]["id"], "status": "current", "title": sys.argv[2],
                  "parentId": sys.argv[4],
                  "body": {"representation": "storage", "value": open(sys.argv[1]).read()}}))
EOF
  # POST is never retried (_http.sh): on a network error, search the title before re-running.
  jira_request POST 200 "/wiki/api/v2/pages" -H "Content-Type: application/json" \
    --data "@$WORK/req.json" > "$WORK/out.json"
fi

NEW_ID=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["id"])' "$WORK/out.json")
if [[ -z "$PAGE_ID" ]]; then upload_figures "$NEW_ID"; fi   # a new page needs its id before attachments
python3 - "$WORK/out.json" "$JIRA_BASE_URL" <<'EOF'
import json, sys
o = json.load(open(sys.argv[1]))
links = o.get("_links", {})
print(f"Page: {o['id']} · version {o['version']['number']} · {o['title']}")
print(f"URL: {links.get('base', sys.argv[2] + '/wiki')}{links.get('webui', '/pages/' + str(o['id']))}")
EOF
verify_figures "$NEW_ID"
