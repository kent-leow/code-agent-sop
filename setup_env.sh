#!/usr/bin/env bash
# setup_env.sh — interactive arrow-key menu to fill integration secrets/config into ~/.zshenv.
#
#   ./setup_env.sh                                     # interactive menu (needs a terminal)
#   ./setup_env.sh --status                            # which sets are configured (names only, never values)
#   pbpaste | ./setup_env.sh --set GITLAB_TOKEN        # non-interactive set; value read from stdin, never argv
#   ./setup_env.sh --unset GITLAB_TOKEN
#   ./setup_env.sh --file PATH ...                     # operate on another file (default ~/.zshenv)
#
# Menu:  ✓ green = every required var set · ◐ yellow = partially set · ○ grey = nothing set.
# Keys:  ↑/↓ or j/k move · Enter open/edit · d unset var · ←/Esc back · q quit.
#
# Status is parsed statically from the file (it is never sourced/executed). Values are written as
# `export NAME='value'`: an existing definition is replaced in place, new ones go into one managed block.
# The original file is backed up once per run (<file>.bak-YYYYmmdd-HHMMSS); the file is kept chmod 600.
# Secret values are never echoed or printed. Run `source ~/.zshenv` (or open a new terminal) afterwards.
# Compatible with macOS stock bash 3.2 and bash 4/5.

ROOT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
HEALTH="$ROOT_DIR/.github/skills/integration-health/scripts/health.py"
BLOCK_BEGIN="# >>> code-agent-sop integrations (managed by setup_env.sh) >>>"
BLOCK_END="# <<< code-agent-sop integrations <<<"
UNSET_RE='^[[:space:]]*unset[[:space:]]+(.*)$'
URL_RE='^https?://[^[:space:]/]+[^[:space:]]*$'
EMAIL_RE='^[^@[:space:]]+@[^@[:space:]]+[.][^@[:space:]]+$'
ESC_T=1
(( BASH_VERSINFO[0] >= 4 )) && ESC_T=0.05

die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

# ── catalog ───────────────────────────────────────────────────────────────────
# Group: id / title / help.  Var: "group|NAME|kind|required|default|label|hint"
# kind: secret | url | email | port | text
G_ID=(); G_TITLE=(); G_HELP=(); CATALOG=()
add_group() { G_ID+=("$1"); G_TITLE+=("$2"); G_HELP+=("$3"); }
add_var() { CATALOG+=("$1|$2|$3|$4|$5|$6|$7"); }

add_group jira "Jira / Confluence" "Used by jira-ticket, env-chope, cft-agency-onboarding, apex-onboarding, testing agents."
add_var jira JIRA_BASE_URL url 1 "" "Atlassian site URL" "e.g. https://your-org.atlassian.net (no trailing slash)"
add_var jira JIRA_EMAIL email 1 "" "Atlassian login email" ""
add_var jira JIRA_TOKEN secret 1 "" "Atlassian API token" "Create at https://id.atlassian.com/manage-profile/security/api-tokens"
add_var jira JIRA_PROJECT_KEY text 0 "" "Default project key" "Only needed to create tickets, e.g. GOBIZWKST2"

add_group gitlab "GitLab" "Used by git-review, git-fix-review, env-chope, change-timeline, fix-vulnerabilities."
add_var gitlab GITLAB_TOKEN secret 1 "" "GitLab personal access token" "https://sgts.gitlab-dedicated.com/-/user_settings/personal_access_tokens — scope read_api (api to comment / resolve threads)"
add_var gitlab GITLAB_HOSTS text 0 "" "Allowed GitLab hosts (replaces default)" "Comma-separated; REPLACES the default sgts.gitlab-dedicated.com, so include it. Leave empty unless needed."

add_group github "GitHub" "Used by git-apis / git-workflow for GitHub PRs."
add_var github GITHUB_TOKEN secret 1 "" "GitHub personal access token" "https://github.com/settings/tokens — repo scope for PR review/comments"

add_group figma "Figma" "Used by figma-design-context."
add_var figma FIGMA_TOKEN secret 1 "" "Figma personal access token" "Figma → Settings → Security → Personal access tokens (file read scope)"

add_group opensearch "OpenSearch logs" "Used by opensearch-logs, investigate."
add_var opensearch OPENSEARCH_URL_NONPROD url 1 "" "OpenSearch URL — dev/qa/staging" "Endpoint URL; VPN required"
add_var opensearch OPENSEARCH_URL_PROD url 1 "" "OpenSearch URL — production" "Endpoint URL; VPN required"

add_group apex "APEX logs" "Used by investigate-apex."
add_var apex APEX_LOG_TOKEN_STAGING secret 1 "" "APEX Elastic API key — staging" "Read access to apigw-traffic-summary*"
add_var apex APEX_LOG_TOKEN_PROD secret 1 "" "APEX Elastic API key — production" "Read access to apigw-traffic-summary*"

add_group cft "CFT Admin API (staging)" "GoBiz STG app for the CFT Admin API (TechPass login). Values: password-protected GoBiz STG CFT Admin API Guide PDF."
add_var cft CFT_STG_TENANT_ID text 1 "" "Directory (tenant) ID" "Guide PDF → GoBiz STG App Credentials → Directory (Tenant) ID"
add_var cft CFT_STG_CLIENT_ID text 1 "" "Client ID (GoBiz STG app)" "Guide PDF → GoBiz STG App Credentials → Client ID"
add_var cft CFT_STG_CLIENT_SECRET secret 1 "" "Client secret" "Guide PDF → Client Secret (valid 1 year; rotate per the guide)"
add_var cft CFT_STG_SCOPE text 0 "" "Token scope (optional)" "Empty = api://1d52a527-ce0f-4fc2-9bbe-b6647009a67a/.default (staging); cft-admin-api skill"
add_var cft CFT_STG_PROJECT_ID text 0 "" "CFT project ID (optional)" "Empty = 01HKNY9FQR83XA52QTV0ZTKT3E (GoBiz staging project); cft-admin-api skill"
add_var cft CFT_STG_WORKFLOW_ID text 0 "" "Test workflow ID (read-only test)" "Staging workflow ULID (26 chars) from the CFT portal; used only for GET /admin/workflows/{id}"
add_var cft CFT_STG_APPLICATION_ID text 0 "" "Test application ID (read-only test)" "Staging application ULID (26 chars) from the CFT portal; used only for GET /admin/applications/{id}"

add_group slack "Slack" "Optional."
add_var slack SLACK_TOKEN secret 1 "" "Slack token" "Used by the monorepo slack-search skill"

TOP_GROUPS=${#G_ID[@]}

# PostgreSQL: must match postgres-query/scripts/pg_query.py (DBS, ENVS, FIELDS, REQUIRED) — enforced by tests.
PG_DBS=(LICENCE AGENCY_PORTAL FORMBUILDER ONBOARDING_PORTAL PAYMENT COMPANY_PROFILE HSCODECHECKER)
PG_NAMES=(licence agency-portal formbuilder onboarding-portal payment company-profile hscodechecker)
PG_ENVS=(DEV QA STG PROD)
for ((d = 0; d < ${#PG_DBS[@]}; d++)); do
  for e in "${PG_ENVS[@]}"; do
    gid="pg_${PG_DBS[d]}_$e"; p="DB_${PG_DBS[d]}_${e}"; h="Copy from the DBeaver connection settings"
    add_group "$gid" "${PG_NAMES[d]} ($e)" "PostgreSQL ${PG_NAMES[d]} ($e) — VPN required."
    add_var "$gid" "${p}_HOST" text 1 "" "Host" "$h"
    add_var "$gid" "${p}_PORT" port 0 5432 "Port" "$h"
    add_var "$gid" "${p}_NAME" text 1 "" "Database name" "$h"
    add_var "$gid" "${p}_USER" text 1 "" "Username" "$h"
    add_var "$gid" "${p}_PASSWORD" secret 1 "" "Password" "$h"
    add_var "$gid" "${p}_ROLE" text 0 "" "Role (SET ROLE after connect)" "$h"
  done
done

spec() { IFS='|' read -r S_GROUP S_NAME S_KIND S_REQ S_DEF S_LABEL S_HINT <<<"${CATALOG[$1]}"; }
group_vars() { # → GV = catalog indexes of group $1
  GV=(); local i
  for ((i = 0; i < ${#CATALOG[@]}; i++)); do [[ ${CATALOG[i]%%|*} == "$1" ]] && GV+=("$i"); done
}
find_spec() { # NAME → SI (catalog index) or return 1
  local i
  for ((i = 0; i < ${#CATALOG[@]}; i++)); do spec "$i"; [[ $S_NAME == "$1" ]] && { SI=$i; return 0; }; done
  return 1
}

# ── file model ────────────────────────────────────────────────────────────────
FL=(); KEYS=(); VALS=(); BACKUP=""; CHANGED=0

parse_word() { # RAW → PV literal value of one shell word, PN chars consumed (stops at unquoted space ; & | < > ( ))
  local raw=$1 out="" i=0 n=${#1} c j d
  while ((i < n)); do
    c=${raw:i:1}
    case $c in
      "'")
        j=$((i + 1)); while ((j < n)) && [[ ${raw:j:1} != "'" ]]; do j=$((j + 1)); done
        out+=${raw:i+1:j-i-1}; i=$((j + 1)) ;;
      '"')
        j=$((i + 1))
        while ((j < n)) && [[ ${raw:j:1} != '"' ]]; do
          if [[ ${raw:j:1} == '\' ]] && ((j + 1 < n)) && [[ '"\$`' == *"${raw:j+1:1}"* ]]; then j=$((j + 1)); fi
          out+=${raw:j:1}; j=$((j + 1))
        done
        i=$((j + 1)) ;;
      '\')
        ((i + 1 < n)) && out+=${raw:i+1:1}; i=$((i + 2)) ;;
      '$')
        if [[ ${raw:i+1:1} == '(' || ${raw:i+1:1} == '{' ]]; then # $( … ) / ${ … } kept verbatim
          j=$((i + 2)); d=1
          while ((j < n && d > 0)); do
            case ${raw:j:1} in '(' | '{') d=$((d + 1)) ;; ')' | '}') d=$((d - 1)) ;; esac
            j=$((j + 1))
          done
          out+=${raw:i:j-i}; i=$j
        else
          out+=$c; i=$((i + 1))
        fi ;;
      '`')
        j=$((i + 1)); while ((j < n)) && [[ ${raw:j:1} != '`' ]]; do j=$((j + 1)); done
        out+=${raw:i:j-i+1}; i=$((j + 1)) ;;
      [[:space:]] | ';' | '&' | '|' | '<' | '>' | '(' | ')') break ;;
      *) out+=$c; i=$((i + 1)) ;;
    esac
  done
  PV=$out; PN=$i
}

scan_line() { # LINE → SC_NAMES/SC_VALS (assignments found), SC_SIMPLE=1 when the line is exactly one assignment
  local s=$1 n=0 other=0
  SC_NAMES=(); SC_VALS=()
  while true; do
    s=${s#"${s%%[![:space:]]*}"}
    [[ -z $s || $s == '#'* ]] && break
    if [[ $s =~ ^export[[:space:]]+ ]]; then s=${s:${#BASH_REMATCH[0]}}; continue; fi
    if [[ $s =~ ^([A-Za-z_][A-Za-z0-9_]*)= ]]; then
      SC_NAMES+=("${BASH_REMATCH[1]}"); s=${s:${#BASH_REMATCH[0]}}
      parse_word "$s"; SC_VALS+=("$PV"); s=${s:PN}; n=$((n + 1))
      continue
    fi
    if [[ $s == '&&'* || $s == '||'* ]]; then other=1; s=${s:2}; continue; fi
    if [[ $s == ';'* ]]; then other=1; s=${s:1}; continue; fi
    other=1; break # a command (if, [[, source, alias …) — assignments after it are conditional / unknown
  done
  SC_SIMPLE=0; ((n == 1 && other == 0)) && SC_SIMPLE=1
}

kv_find() { local i; for ((i = 0; i < ${#KEYS[@]}; i++)); do [[ ${KEYS[i]} == "$1" ]] && { KI=$i; return 0; }; done; return 1; }
kv_put() { if kv_find "$1"; then VALS[KI]=$2; else KEYS+=("$1"); VALS+=("$2"); fi; }
kv_del() { kv_find "$1" && { unset "KEYS[$KI]" "VALS[$KI]"; KEYS=("${KEYS[@]}"); VALS=("${VALS[@]}"); }; }
get_val() { GVAL=""; kv_find "$1" && GVAL=${VALS[KI]}; }
is_set() { get_val "$1"; [[ -n ${GVAL//[[:space:]]/} ]]; }

parse_lines() { # FL → KEYS/VALS (shell last-wins semantics), SOURCES_OTHER
  KEYS=(); VALS=(); SOURCES_OTHER=0
  local line i k names
  for ((i = 0; i < ${#FL[@]}; i++)); do
    line=${FL[i]}
    if [[ $line =~ $UNSET_RE ]]; then
      names=(); read -ra names <<<"${BASH_REMATCH[1]}"
      for k in "${names[@]}"; do kv_del "$k"; done
      continue
    fi
    [[ $line =~ ^[[:space:]]*(source|\.)[[:space:]] ]] && SOURCES_OTHER=1
    scan_line "$line"
    for ((k = 0; k < ${#SC_NAMES[@]}; k++)); do kv_put "${SC_NAMES[k]}" "${SC_VALS[k]}"; done
  done
}

load_file() {
  FL=()
  local line
  if [[ -f $FILE ]]; then
    while IFS= read -r line || [[ -n $line ]]; do FL+=("$line"); done <"$FILE"
  fi
  parse_lines
}

find_defs() { # NAME → DL/DS = defining line indexes + simple flags, UL_LAST = last `unset` line naming it (-1)
  DL=(); DS=(); UL_LAST=-1
  local i k names
  for ((i = 0; i < ${#FL[@]}; i++)); do
    if [[ ${FL[i]} =~ $UNSET_RE ]]; then
      names=(); read -ra names <<<"${BASH_REMATCH[1]}"
      for k in "${names[@]}"; do [[ $k == "$1" ]] && UL_LAST=$i; done
      continue
    fi
    scan_line "${FL[i]}"
    for k in "${SC_NAMES[@]}"; do [[ $k == "$1" ]] && { DL+=("$i"); DS+=("$SC_SIMPLE"); break; }; done
  done
}

insert_line() { FL=("${FL[@]:0:$1}" "$2" "${FL[@]:$1}"); } # INDEX TEXT

save_file() {
  local dir tmp
  dir=$(dirname "$FILE"); mkdir -p "$dir" || die "cannot create $dir"
  if [[ -z $BACKUP && -f $FILE ]]; then
    BACKUP="$FILE.bak-$(date +%Y%m%d-%H%M%S)"
    cp -p "$FILE" "$BACKUP" && chmod 600 "$BACKUP" || die "backup to $BACKUP failed — nothing written"
  fi
  tmp="$dir/.$(basename "$FILE").setup_env.tmp"
  (umask 077; : >"$tmp") || die "cannot write $tmp"
  if ((${#FL[@]})); then printf '%s\n' "${FL[@]}" >"$tmp"; fi
  chmod 600 "$tmp" && mv -f "$tmp" "$FILE" || die "cannot replace $FILE"
  CHANGED=1
  parse_lines
}

set_var() { # NAME VALUE — never rewrites a line that holds anything besides this one assignment
  local q="'\\''" new last=-1 simple=0 i end=-1
  new="export $1='${2//\'/$q}'"
  find_defs "$1"
  if ((${#DL[@]})); then last=${DL[${#DL[@]}-1]}; simple=${DS[${#DS[@]}-1]}; fi
  if ((last >= 0 && simple == 1 && UL_LAST < last)); then
    FL[last]=$new # shell is last-wins → replace the effective definition in place
  elif ((last >= 0 || UL_LAST >= 0)); then
    ((UL_LAST > last)) && last=$UL_LAST
    insert_line $((last + 1)) "$new" # compound line / later unset → override right after it, leave it intact
  else
    for ((i = ${#FL[@]} - 1; i >= 0; i--)); do [[ ${FL[i]} == "$BLOCK_END" ]] && { end=$i; break; }; done
    if ((end < 0)); then
      if ((${#FL[@]})) && [[ -n ${FL[${#FL[@]}-1]//[[:space:]]/} ]]; then FL+=(""); fi
      FL+=("$BLOCK_BEGIN" "$BLOCK_END"); end=$((${#FL[@]} - 1))
    fi
    insert_line "$end" "$new"
  fi
  save_file
}

unset_var() { # NAME — drops its own simple lines; compound lines are kept and neutralised with `unset NAME`
  local keep=() i d skip last=-1
  find_defs "$1"
  ((${#DL[@]})) || return 0
  for ((i = 0; i < ${#FL[@]}; i++)); do
    skip=0
    for ((d = 0; d < ${#DL[@]}; d++)); do ((DL[d] == i && DS[d] == 1)) && skip=1; done
    ((skip)) || keep+=("${FL[i]}")
  done
  FL=("${keep[@]}")
  find_defs "$1"
  if ((${#DL[@]})); then
    last=${DL[${#DL[@]}-1]}
    ((UL_LAST < last)) && insert_line $((last + 1)) "unset $1"
  fi
  save_file
}

# ── validation / status ───────────────────────────────────────────────────────
validate() { # KIND VALUE → VV (normalised), VERR ('' when valid)
  local v=$2
  v=${v#"${v%%[![:space:]]*}"}; v=${v%"${v##*[![:space:]]}"}
  VERR=""
  if [[ $v == *[[:cntrl:]]* ]]; then
    VERR="control characters / newlines are not allowed"
  elif [[ $1 == secret && $v == *[[:space:]]* ]]; then
    VERR="secret must not contain spaces"
  elif [[ $1 == url ]]; then
    while [[ $v == */ ]]; do v=${v%/}; done
    [[ $v =~ $URL_RE ]] || VERR="must be a URL starting with https:// or http://"
  elif [[ $1 == email ]]; then
    [[ $v =~ $EMAIL_RE ]] || VERR="not a valid email address"
  elif [[ $1 == port ]]; then
    { [[ $v =~ ^[0-9]{1,5}$ ]] && ((10#$v >= 1 && 10#$v <= 65535)); } || VERR="port must be a number 1-65535"
  fi
  VV=$v
}

group_state() { # GROUP_ID → GS (ok|partial|none), GD required set, GT required total
  local i any=0 all=0 allset=0
  GD=0; GT=0; group_vars "$1"
  for i in "${GV[@]}"; do
    spec "$i"; all=$((all + 1))
    if is_set "$S_NAME"; then any=1; allset=$((allset + 1)); fi
    if [[ $S_REQ == 1 ]]; then GT=$((GT + 1)); is_set "$S_NAME" && GD=$((GD + 1)); fi
  done
  ((GT == 0)) && { GT=$all; GD=$allset; }
  if ((GD == GT)); then GS=ok; elif ((any)); then GS=partial; else GS=none; fi
}

pg_state() { # → PS, PO configured, PT total
  local g none=0; PO=0; PT=0
  for ((g = TOP_GROUPS; g < ${#G_ID[@]}; g++)); do
    group_state "${G_ID[g]}"; PT=$((PT + 1))
    [[ $GS == ok ]] && PO=$((PO + 1)); [[ $GS == none ]] && none=$((none + 1))
  done
  if ((PO == PT)); then PS=ok; elif ((none == PT)); then PS=none; else PS=partial; fi
}

display_value() { # catalog index → DV
  spec "$1"
  if ! is_set "$S_NAME"; then
    DV="not set"; [[ -n $S_DEF ]] && DV+=" (default $S_DEF)"; [[ $S_REQ == 1 ]] || DV+=" · optional"
  elif [[ $S_KIND == secret ]]; then DV="set (hidden)"
  else get_val "$S_NAME"; DV=$GVAL; fi
}

case "${LC_ALL:-${LC_CTYPE:-${LANG:-}}}" in
  *[Uu][Tt][Ff]-8* | *[Uu][Tt][Ff]8*) I_OK="✓"; I_PART="◐"; I_NONE="○"; I_ACT="›"; I_BACK="↩"; I_SEL="❯"; I_MASK="•" ;;
  *) I_OK="+"; I_PART="~"; I_NONE="-"; I_ACT=">"; I_BACK="<"; I_SEL=">"; I_MASK="*" ;;
esac
icon_for() { case $1 in ok) IC=$I_OK ;; partial) IC=$I_PART ;; none) IC=$I_NONE ;; back) IC=$I_BACK ;; *) IC=$I_ACT ;; esac; }

E=$'\033'
C_RESET="$E[0m"; C_BOLD="$E[1m"; C_DIM="$E[2m"; C_REV="$E[7m"
C_GREEN="$E[32m"; C_YELLOW="$E[33m"; C_GREY="$E[90m"; C_CYAN="$E[36m"; C_RED="$E[1;31m"
color_for() { case $1 in ok) CC=$C_GREEN ;; partial) CC=$C_YELLOW ;; none) CC=$C_GREY ;; *) CC=$C_CYAN ;; esac; }

# ── non-interactive ───────────────────────────────────────────────────────────
print_status() {
  local g i c0="" c1=""
  printf '%s\n' "$FILE"
  ((SOURCES_OTHER)) && printf 'Note: this file sources other files — variables defined there are not detected.\n'
  for ((g = 0; g < TOP_GROUPS; g++)); do
    group_state "${G_ID[g]}"; icon_for "$GS"
    if [[ -t 1 ]]; then color_for "$GS"; c0=$CC; c1=$C_RESET; fi
    printf '%s%s %-22s %d/%d%s\n' "$c0" "$IC" "${G_TITLE[g]}" "$GD" "$GT" "$c1"
    group_vars "${G_ID[g]}"
    for i in "${GV[@]}"; do
      spec "$i"
      if is_set "$S_NAME"; then IC=$I_OK; else IC=$I_NONE; fi
      printf '    %s %s%s\n' "$IC" "$S_NAME" "$([[ $S_REQ == 1 ]] || echo ' (optional)')"
    done
  done
  pg_state; icon_for "$PS"
  if [[ -t 1 ]]; then color_for "$PS"; c0=$CC; c1=$C_RESET; fi
  printf '%s%s %-22s %d/%d db/env configured%s\n' "$c0" "$IC" "PostgreSQL" "$PO" "$PT" "$c1"
  for ((g = TOP_GROUPS; g < ${#G_ID[@]}; g++)); do
    group_state "${G_ID[g]}"
    [[ $GS == none ]] && continue
    icon_for "$GS"; printf '    %s %s %d/%d\n' "$IC" "${G_TITLE[g]}" "$GD" "$GT"
  done
}

cli_set() { # NAME; value from stdin (hidden prompt when stdin is a terminal)
  find_spec "$1" || die "unknown variable '$1' (see --status for the list)"
  local v=""
  if [[ -t 0 ]]; then
    printf '%s (%s): ' "$S_NAME" "$S_LABEL" >&2; IFS= read -rs v; printf '\n' >&2
  else
    IFS= read -r v || true
  fi
  [[ -z ${v//[[:space:]]/} && -n $S_DEF ]] && v=$S_DEF
  [[ -n ${v//[[:space:]]/} ]] || die "empty value for $S_NAME — nothing written"
  validate "$S_KIND" "$v"
  [[ -z $VERR ]] || die "$S_NAME: $VERR — nothing written"
  set_var "$S_NAME" "$VV"
  printf '%s saved to %s\n' "$S_NAME" "$FILE"
}

# ── interactive UI ────────────────────────────────────────────────────────────
STTY_SAVED=""; UI_ON=0; FLASH=""
ui_start() {
  STTY_SAVED=$(stty -g)
  stty -echo
  printf '%s' "$E[?1049h$E[?25l"
  UI_ON=1
}
ui_stop() {
  ((UI_ON)) || return 0
  UI_ON=0
  printf '%s' "$E[?25h$E[?1049l"
  [[ -n $STTY_SAVED ]] && stty "$STTY_SAVED"
}
finish() {
  ui_stop
  if ((CHANGED)); then
    printf 'Saved %s%s\n' "$FILE" "$([[ -n $BACKUP ]] && printf ' (backup: %s)' "$BACKUP")"
    printf 'Load it now:  source ~/.zshenv   (or open a new terminal)\n'
    [[ -f $HEALTH ]] && printf 'Verify:       python3 %s --net\n' "$HEALTH"
  else
    printf 'No changes made.\n'
  fi
}

term_size() {
  local s; s=$(stty size 2>/dev/null) || s="24 80"
  T_ROWS=${s% *}; T_COLS=${s#* }
  ((T_ROWS > 0)) || T_ROWS=24; ((T_COLS > 0)) || T_COLS=80
}
at() { printf '%s' "$E[$1;$2H$E[K"; } # move to row/col (1-based) and clear the rest of the line
clip() { CL=${1:0:$((T_COLS - $2 - 1))}; }

read_key() { # → KEY (UP DOWN LEFT RIGHT HOME END PGUP PGDN ENTER ESC BS CTRLU CHAR EOF), KCH
  local k rest=""
  KCH=""
  IFS= read -rsn1 k || { KEY=EOF; return; }
  case $k in
    "$E")
      IFS= read -rsn2 -t "$ESC_T" rest
      case $rest in
        '[A' | 'OA') KEY=UP ;; '[B' | 'OB') KEY=DOWN ;; '[C' | 'OC') KEY=RIGHT ;; '[D' | 'OD') KEY=LEFT ;;
        '[H' | 'OH') KEY=HOME ;; '[F' | 'OF') KEY=END ;;
        '[5' | '[6') IFS= read -rsn1 -t "$ESC_T" k; [[ $rest == '[5' ]] && KEY=PGUP || KEY=PGDN ;;
        *) KEY=ESC ;;
      esac ;;
    '') KEY=ENTER ;;
    $'\177' | $'\b') KEY=BS ;;
    $'\025') KEY=CTRLU ;;
    *) KEY=CHAR; KCH=$k ;;
  esac
}

header() { # TITLE SUBTITLE
  term_size
  printf '%s' "$E[H$E[2J"
  clip "$1" 2; at 1 3; printf '%s' "$C_CYAN$C_BOLD$CL$C_RESET"
  clip "$2" 2; at 2 3; printf '%s' "$C_GREY$CL$C_RESET"
}
footer() { # TEXT
  if [[ -n $FLASH ]]; then
    clip "$FLASH" 2; at $((T_ROWS - 1)) 3
    if [[ $FLASH == '!'* ]]; then printf '%s' "$C_RED$CL$C_RESET"; else printf '%s' "$C_GREEN$CL$C_RESET"; fi
  fi
  clip "$1" 2; at "$T_ROWS" 3; printf '%s' "$C_GREY$CL$C_RESET"
}

# Rows live in R_STATE / R_LABEL / R_DETAIL. choose TITLE SUBTITLE FOOTER CUR EXTRA_KEYS → ACT (select|back|<key>), CUR
choose() {
  local title=$1 sub=$2 foot=$3 extra=$5 n=${#R_LABEL[@]} avail off i y idx lab
  CUR=$4; ((CUR >= n)) && CUR=$((n - 1)); ((CUR < 0)) && CUR=0
  while true; do
    header "$title" "$sub"
    avail=$((T_ROWS - 6)); ((avail < 1)) && avail=1
    off=$((CUR - avail / 2)); ((off > n - avail)) && off=$((n - avail)); ((off < 0)) && off=0
    for ((i = 0; i < avail && off + i < n; i++)); do
      idx=$((off + i)); y=$((4 + i))
      icon_for "${R_STATE[idx]}"; color_for "${R_STATE[idx]}"
      printf -v lab '%-28s' "${R_LABEL[idx]}"
      at "$y" 1
      if ((idx == CUR)); then
        printf '%s' " $C_CYAN$I_SEL$C_RESET $CC$IC$C_RESET  $C_BOLD$C_REV $lab$C_RESET  $C_GREY${R_DETAIL[idx]}$C_RESET"
      else
        printf '%s' "   $CC$IC$C_RESET   $lab  $C_GREY${R_DETAIL[idx]}$C_RESET"
      fi
    done
    ((off + avail < n)) && { at $((4 + avail)) 4; printf '%s' "$C_GREY…$C_RESET"; }
    footer "$foot"
    read_key
    FLASH=""
    case $KEY in
      UP) CUR=$(((CUR - 1 + n) % n)) ;; DOWN) CUR=$(((CUR + 1) % n)) ;;
      HOME) CUR=0 ;; END) CUR=$((n - 1)) ;;
      PGUP) CUR=$((CUR - avail)); ((CUR < 0)) && CUR=0 ;;
      PGDN) CUR=$((CUR + avail)); ((CUR >= n)) && CUR=$((n - 1)) ;;
      ENTER | RIGHT) ACT=select; return ;;
      ESC | LEFT | BS) ACT=back; return ;;
      EOF) exit 0 ;;
      CHAR)
        case $KCH in
          k) CUR=$(((CUR - 1 + n) % n)) ;; j) CUR=$(((CUR + 1) % n)) ;;
          g) CUR=0 ;; G) CUR=$((n - 1)) ;;
          l | ' ') ACT=select; return ;; h) ACT=back; return ;;
          q | Q) exit 0 ;;
          *) [[ -n $extra && $extra == *"$KCH"* ]] && { ACT=$KCH; return; } ;;
        esac ;;
    esac
  done
}

confirm() { # QUESTION → 0 on y
  at $((T_ROWS - 1)) 3; printf '%s' "$C_YELLOW$C_BOLD$1 [y/N] $C_RESET"
  read_key
  [[ $KEY == CHAR && ($KCH == y || $KCH == Y) ]]
}

read_line() { # ROW COL SECRET INITIAL → LINE; return 1 on Esc
  local row=$1 col=$2 secret=$3 shown width
  LINE=$4
  printf '%s' "$E[?25h"
  while true; do
    width=$((T_COLS - col - 2)); ((width < 10)) && width=10
    if ((secret)); then printf -v shown '%*s' "${#LINE}" ''; shown=${shown// /$I_MASK}; else shown=$LINE; fi
    ((${#shown} > width - 1)) && shown=${shown:${#shown}-width+1}
    if ((secret)); then at $((row + 1)) "$col"; printf '%s' "$C_GREY${#LINE} chars$C_RESET"; fi
    at "$row" "$col"; printf '%s' "$C_BOLD$shown$C_RESET"
    read_key
    case $KEY in
      ENTER) break ;;
      ESC) printf '%s' "$E[?25l"; return 1 ;;
      EOF) exit 0 ;;
      BS) LINE=${LINE%?} ;;
      CTRLU) LINE="" ;;
      CHAR) [[ $KCH == [[:print:]] || $KCH == [![:cntrl:]] ]] && LINE+=$KCH ;;
    esac
  done
  printf '%s' "$E[?25l"
  return 0
}

edit_var() { # GROUP_INDEX CATALOG_INDEX → ER (saved|kept|cancel)
  local g=$1 ci=$2 err="" isset=0 empty tips initial value
  spec "$ci"
  is_set "$S_NAME" && isset=1
  while true; do
    spec "$ci"
    header "${G_TITLE[g]}  ›  $S_NAME" "${G_HELP[g]}"
    at 4 3; printf '%s' "$C_BOLD$S_LABEL$([[ $S_REQ == 1 ]] || echo '  (optional)')$C_RESET"
    [[ -n $S_HINT ]] && { clip "$S_HINT" 2; at 5 3; printf '%s' "$C_GREY$CL$C_RESET"; }
    display_value "$ci"
    at 7 3; printf '%s' "${C_GREY}Current: $C_RESET"
    if ((isset)); then printf '%s' "$C_GREEN$DV$C_RESET"; else printf '%s' "$C_GREY$DV$C_RESET"; fi
    [[ -n $err ]] && { at 11 3; printf '%s' "$C_RED$err$C_RESET"; }
    if ((isset)); then empty="keep current"
    elif [[ -n $S_DEF ]]; then empty="use default $S_DEF"
    elif [[ $S_REQ != 1 ]]; then empty="skip"
    else empty=""; fi
    tips="Enter save · Esc cancel · Ctrl-U clear"; [[ -n $empty ]] && tips+=" · empty Enter = $empty"
    FLASH=""; footer "$tips"
    at 9 3; printf '%s' "$C_CYAN›$C_RESET "
    initial=""; if ((isset)) && [[ $S_KIND != secret ]]; then get_val "$S_NAME"; initial=$GVAL; fi
    read_line 9 5 "$([[ $S_KIND == secret ]] && echo 1 || echo 0)" "$initial" || { ER=cancel; return; }
    value=$LINE
    if [[ -z ${value//[[:space:]]/} ]]; then
      if ((isset)) || [[ $S_REQ != 1 && -z $S_DEF ]]; then ER=kept; return; fi
      if [[ -z $S_DEF ]]; then err="! a value is required (Esc to cancel)"; continue; fi
      value=$S_DEF
    fi
    validate "$S_KIND" "$value"
    [[ -n $VERR ]] && { err="! $VERR"; continue; }
    if ((isset)); then get_val "$S_NAME"; [[ $VV == "$GVAL" ]] && { ER=kept; return; }; fi
    set_var "$S_NAME" "$VV"
    FLASH="$I_OK $S_NAME saved"
    ER=saved; return
  done
}

walk() { # GROUP_INDEX CATALOG_INDEXES...
  local g=$1 ci; shift
  for ci in "$@"; do
    edit_var "$g" "$ci"
    [[ $ER == cancel ]] && { FLASH="! Stopped — remaining values left untouched"; return; }
  done
}

group_screen() { # GROUP_INDEX
  local g=$1 i cur=0 n todo=()
  group_vars "${G_ID[g]}"
  local vars=("${GV[@]}")
  for i in "${vars[@]}"; do spec "$i"; [[ $S_REQ == 1 ]] && ! is_set "$S_NAME" && todo+=("$i"); done
  ((${#todo[@]})) && walk "$g" "${todo[@]}"
  n=${#vars[@]}
  while true; do
    R_STATE=(); R_LABEL=(); R_DETAIL=()
    for i in "${vars[@]}"; do
      spec "$i"; display_value "$i"
      if is_set "$S_NAME"; then R_STATE+=(ok); else R_STATE+=(none); fi
      R_LABEL+=("$S_NAME"); R_DETAIL+=("$DV")
    done
    R_STATE+=(action back); R_LABEL+=("Fill in everything not set" "Back"); R_DETAIL+=("" "")
    choose "${G_TITLE[g]}" "${G_HELP[g]}" "↑↓ move · Enter edit · d unset · ←/Esc back · q quit" "$cur" "d"
    cur=$CUR
    [[ $ACT == back ]] && return
    [[ $ACT == select ]] && ((CUR == n + 1)) && return
    if [[ $ACT == d ]] && ((CUR < n)); then
      spec "${vars[CUR]}"
      if is_set "$S_NAME" && confirm "Remove $S_NAME from $(basename "$FILE")?"; then
        unset_var "$S_NAME"; FLASH="$S_NAME removed"
      fi
    elif [[ $ACT == select ]] && ((CUR < n)); then
      edit_var "$g" "${vars[CUR]}"
    elif [[ $ACT == select ]]; then
      todo=(); for i in "${vars[@]}"; do spec "$i"; is_set "$S_NAME" || todo+=("$i"); done
      if ((${#todo[@]})); then walk "$g" "${todo[@]}"; else FLASH="Everything in this set is already filled in"; fi
    fi
  done
}

pg_screen() {
  local cur=0 g n=$((${#G_ID[@]} - TOP_GROUPS))
  while true; do
    R_STATE=(); R_LABEL=(); R_DETAIL=()
    for ((g = TOP_GROUPS; g < ${#G_ID[@]}; g++)); do
      group_state "${G_ID[g]}"; R_STATE+=("$GS"); R_LABEL+=("${G_TITLE[g]}"); R_DETAIL+=("$GD/$GT required set")
    done
    R_STATE+=(back); R_LABEL+=("Back"); R_DETAIL+=("")
    choose "PostgreSQL" "One entry per database x environment. Fill only what you use." \
      "↑↓ move · Enter open · ←/Esc back · q quit" "$cur" ""
    cur=$CUR
    [[ $ACT == back ]] || ((CUR == n)) && return
    group_screen $((TOP_GROUPS + CUR))
  done
}

main_menu() {
  local cur=0 g
  while true; do
    R_STATE=(); R_LABEL=(); R_DETAIL=()
    for ((g = 0; g < TOP_GROUPS; g++)); do
      group_state "${G_ID[g]}"; R_STATE+=("$GS"); R_LABEL+=("${G_TITLE[g]}"); R_DETAIL+=("$GD/$GT required set")
    done
    pg_state; R_STATE+=("$PS"); R_LABEL+=("PostgreSQL"); R_DETAIL+=("▸ $PO/$PT db/env configured")
    R_STATE+=(back); R_LABEL+=("Quit"); R_DETAIL+=("")
    choose "Integration setup — ~/.zshenv" "$FILE$( ((SOURCES_OTHER)) && echo '  (sources other files: vars set there show as missing)')" \
      "$I_OK set · $I_PART partial · $I_NONE not set    ↑↓ move · Enter open · q quit" "$cur" ""
    cur=$CUR
    [[ $ACT == back ]] && return
    if ((CUR < TOP_GROUPS)); then group_screen "$CUR"
    elif ((CUR == TOP_GROUPS)); then pg_screen
    else return; fi
  done
}

# ── entry ─────────────────────────────────────────────────────────────────────
usage() { sed -n '2,17p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; }

FILE="$HOME/.zshenv"; MODE=menu; ARG=""
while (($#)); do
  case $1 in
    --file) [[ $# -ge 2 ]] || die "--file needs a path"; FILE=$2; shift 2 ;;
    --status) MODE=status; shift ;;
    --set | --unset) [[ $# -ge 2 ]] || die "$1 needs a variable name"; MODE=${1#--}; ARG=$2; shift 2 ;;
    -h | --help) usage; exit 0 ;;
    *) die "unknown argument '$1' (see --help)" ;;
  esac
done
FILE=${FILE/#\~/$HOME}
hops=0
while [[ -L $FILE ]]; do # write through dotfile symlinks instead of replacing them
  hops=$((hops + 1)); ((hops > 40)) && die "$FILE: too many levels of symbolic links"
  t=$(readlink "$FILE"); if [[ $t == /* ]]; then FILE=$t; else FILE="$(dirname "$FILE")/$t"; fi
done
load_file

case $MODE in
  status) print_status ;;
  set) cli_set "$ARG" ;;
  unset)
    find_spec "$ARG" || die "unknown variable '$ARG' (see --status for the list)"
    unset_var "$ARG"; printf '%s removed from %s\n' "$ARG" "$FILE" ;;
  menu)
    [[ -t 0 && -t 1 ]] || die "interactive menu needs a terminal — run it directly in your shell, or use --status"
    trap finish EXIT
    trap 'exit 130' INT TERM
    ui_start
    main_menu ;;
esac
