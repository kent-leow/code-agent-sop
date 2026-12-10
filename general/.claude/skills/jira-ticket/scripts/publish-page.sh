#!/usr/bin/env bash
# publish-page.sh — Check, create or update a Confluence page from a page.md (md_to_confluence.py dialect)
# Usage:
#   bash publish-page.sh --file page.md --check                                # render-check only, writes nothing
#   bash publish-page.sh --file page.md --space BIZSG --parent-id N            # create (refuses if the title exists)
#   bash publish-page.sh --file page.md --page-id N [--message "why"]          # update in place (version + 1)
# Prints: page id, version and URL. Title = the page.md H1.

set -euo pipefail

FILE=""; SPACE=""; PARENT_ID=""; PAGE_ID=""; CHECK=false; MESSAGE="Updated by presentation-deck"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --file)      FILE="$2";      shift 2 ;;
    --space)     SPACE="$2";     shift 2 ;;
    --parent-id) PARENT_ID="$2"; shift 2 ;;
    --page-id)   PAGE_ID="$2";   shift 2 ;;
    --message)   MESSAGE="$2";   shift 2 ;;
    --check)     CHECK=true;     shift ;;
    *) echo "Unknown argument: $1" >&2; exit 1 ;;
  esac
done

source "$(dirname "${BASH_SOURCE[0]}")/_http.sh"

[[ -f "$FILE" ]] || { echo "Error: --file <page.md> is required and must exist" >&2; exit 1; }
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

python3 "$SCRIPTS_DIR/md_to_confluence.py" "$FILE" -o "$WORK/body.html" --print-title 2> "$WORK/title" || {
  cat "$WORK/title" >&2; exit 2; }
TITLE=$(tail -n 1 "$WORK/title")

# Render check: Confluence renders the storage without saving; an unknown macro or render error fails.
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

if $CHECK; then echo "Title: $TITLE"; exit 0; fi

if [[ -n "$PAGE_ID" ]]; then
  jira_request GET 200 "/wiki/rest/api/content/${PAGE_ID}?expand=version,space" > "$WORK/current.json"
  python3 - "$WORK/current.json" "$WORK/body.html" "$TITLE" "$MESSAGE" > "$WORK/req.json" <<'EOF'
import json, sys
cur = json.load(open(sys.argv[1]))
print(json.dumps({"id": cur["id"], "type": "page", "title": sys.argv[3],
                  "space": {"key": cur["space"]["key"]},
                  "version": {"number": cur["version"]["number"] + 1, "message": sys.argv[4]},
                  "body": {"storage": {"value": open(sys.argv[2]).read(), "representation": "storage"}}}))
EOF
  jira_request PUT 200 "/wiki/rest/api/content/${PAGE_ID}" -H "Content-Type: application/json" \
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
  python3 - "$WORK/body.html" "$TITLE" "$SPACE" "$PARENT_ID" > "$WORK/req.json" <<'EOF'
import json, sys
print(json.dumps({"type": "page", "title": sys.argv[2], "space": {"key": sys.argv[3]},
                  "ancestors": [{"id": sys.argv[4]}],
                  "body": {"storage": {"value": open(sys.argv[1]).read(), "representation": "storage"}}}))
EOF
  # POST is never retried (_http.sh): on a network error, search the title before re-running.
  jira_request POST 200 "/wiki/rest/api/content" -H "Content-Type: application/json" \
    --data "@$WORK/req.json" > "$WORK/out.json"
fi

python3 - "$WORK/out.json" "$JIRA_BASE_URL" <<'EOF'
import json, sys
o = json.load(open(sys.argv[1]))
print(f"Page: {o['id']} · version {o['version']['number']} · {o['title']}")
print(f"URL: {sys.argv[2]}/wiki{o['_links']['webui']}")
EOF
