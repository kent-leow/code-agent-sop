# CFT evidence helpers — SOURCE me:  . evidence.sh <run>
# Screenshots and recordings of the pages `cft_evidence.py render` writes, with agent-browser in its own headless
# session (no login, no auto-connect). Requires the qa-evidence-testing tools (install.sh): Node 24 (nvm),
# ~/.agent-browser/tools (agent-browser + ffmpeg). Recordings are trimmed with qa-evidence-testing trim_recording.py.
#   ev_shot   <id>   html/<id>.html          -> evidence/<id>.png   (element shot of the evidence card)
#   ev_record <id>   html/<id>-replay.html   -> evidence/<id>.mp4   (raw capture kept in evidence/raw/)

export NVM_DIR="${NVM_DIR:-$HOME/.nvm}"
# shellcheck disable=SC1091
[ -s "$NVM_DIR/nvm.sh" ] && . "$NVM_DIR/nvm.sh" >/dev/null && nvm use 24 >/dev/null
export PATH="$HOME/.agent-browser/tools/bin:$HOME/.agent-browser/tools/node_modules/.bin:$PATH"

_EV_S="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
_EV_TRIM="$_EV_S/../../qa-evidence-testing/scripts/trim_recording.py"
EV_RUN="$(cd "${1:?usage: . evidence.sh <run folder>}" && pwd)"
EV_DIR="$EV_RUN/evidence"

evb()    { agent-browser --session cft-evidence "$@"; }
ev_die() { echo "ERROR: $*" >&2; return 1; }

ev_shot() { local id=${1:?id} h="$EV_DIR/html/$1.html"
  [ -f "$h" ] || { ev_die "no $h — run cft_evidence.py render first"; return 1; }
  evb set viewport 1240 900 >/dev/null &&evb open "file://$h" >/dev/null && evb wait '#f' >/dev/null \
    && evb screenshot '#f' "$EV_DIR/$id.png" >/dev/null || { ev_die "screenshot failed for $id"; return 1; }
  python3 "$_EV_S/cft_evidence.py" attach "$EV_RUN" --id "$id" --file "$EV_DIR/$id.png"; }

ev_record() { local id=${1:?id} h="$EV_DIR/html/$1-replay.html"
  [ -f "$h" ] || { ev_die "no $h — only a timed capture has a replay"; return 1; }
  mkdir -p "$EV_DIR/raw"
  evb set viewport 1240 900 >/dev/null &&evb open "file://$h" >/dev/null && evb wait '#f' >/dev/null || { ev_die "open failed"; return 1; }
  evb record start "$EV_DIR/raw/$id-replay.mp4" >/dev/null || { ev_die "record start failed"; return 1; }
  evb eval "start()" >/dev/null
  local i=0; until evb eval "document.body.innerText.includes('end of capture')" 2>/dev/null | grep -q true; do
    i=$((i + 1)); [ "$i" -ge 300 ] && { ev_die "replay did not finish in 300 s — recording stopped anyway"; break; }; sleep 1; done
  evb wait 1000 >/dev/null; evb record stop >/dev/null
  python3 "$_EV_TRIM" "$EV_DIR/raw/$id-replay.mp4" "$EV_DIR/$id.mp4" \
    || { cp "$EV_DIR/raw/$id-replay.mp4" "$EV_DIR/$id.mp4"; echo "WARN: trim failed — untrimmed $id.mp4 kept" >&2; }
  python3 "$_EV_S/cft_evidence.py" attach "$EV_RUN" --id "$id" --file "$EV_DIR/$id.mp4"; }

ev_close() { evb close >/dev/null 2>&1; }
