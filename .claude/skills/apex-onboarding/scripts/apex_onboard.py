#!/usr/bin/env python3
"""APEX onboarding: Jira card text + Onboarding Portal (OP) DB state -> checked request -> reconcile -> plan
with a progress view (offline; no network, no DB: the agent fetches the card and the DB through other skills).

Subcommands (problems -> one `field: reason` line each on stderr; exit 0 ok · 1 usage/IO error · 2 problems):
  check <card.txt> --env stg|prod --out RUN [--licence-id N] [--licence-name NAME] [--scenario 1-4]
              [--endpoint TYPE=URL]... [--header NAME]... [--no-headers]
        Reads the card text (jira-ticket get-issue.sh output), checks it and writes RUN/request.json.
        Nothing is written when any problem is found. Never stored: header values, contact emails.
  sql RUN --kind state|verify --out FILE
        The one OP statement for this licence: `state` (the licence, the agency's licences, interceptors) or
        `verify` (the licence, its API rows, the newest connectivity-test call logs).
  reconcile RUN <op-state.csv> [--answer QUESTION=OPTION]... [--set interceptor:<Header>=NAME]...
        Mandatory before a plan. Compares the card with the OP rows fetched this run -> change type
        (new-licence · new-endpoints · update · already-configured · status-push-only · gobiz-apis-only), per endpoint create / update / done with the
        evidence, licence base path, interceptors, the open questions with their side effects, the OP rows to
        create or update -> RUN/reconcile.json + RUN/reconcile.md + RUN/op-rows.json. Answers and names are kept.
  record RUN [--gateway-path PATH] [--agency-base-url URL] [--backend-base-url URL]
        Records values a person read in the APEX portal (the gateway path of the API made in APEX; the backend
        base URL APEX calls when it is not the one the plan proposed), then re-runs reconcile on the same CSV and
        rewrites the plan.
  plan RUN
        reconcile.json (no open question) -> RUN/run-plan.json + RUN/run-plan.md: one ordered list of steps,
        mapped to the card's Tech Notes steps, saying who does each (agent / person).
  status RUN [--brief]
        Progress view: Done / Now / Also ready / Waiting / Blocked summary, the plan table (not with --brief),
        how to do the steps to do now -> stdout + RUN/run-plan.md.
  done RUN --row N [N...] [--skip --note TEXT] [--undo]
        Marks person steps done or skipped (a row done before the rows it waits for is noted, not refused).
        Rows closed by `record` or `verify` cannot be marked by hand.
  verify RUN <op-verify.csv> [--routed TYPE=EVIDENCE]...
        After a person changed OP rows or ran the OP connectivity test: config per endpoint (by the URL OP calls:
        any base path / API path split that gives the expected URL is fine) and the newest call log per endpoint
        -> PASS / ROUTED / FAIL / UNCLEAR with the action -> RUN/verify/verify-<n>.json; closes the config row
        when the config is right and the test row when every endpoint is PASS or ROUTED. ROUTED = the APEX trace
        shows the agency backend answered (`--routed`, kept for that call): the agency's error is an open item.

Sources: OP models + validators (molb-monorepo onboarding-portal-service: Api unique per (licence,
common_api_type); full URL = agency.apex_cloud_base_url + licence.apex_cloud_licence_base_path +
api.apex_cloud_api_url_path; path ^(/[A-Za-z0-9_-]+)+$; APEX base URL host public-stg.api.gov.sg (non-prod) /
public.api.gov.sg (prod); AddFixedValue arguments "Header, ${MOLB_...}" resolved from Secrets Manager).
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

SCHEMA = 1
ENVS = {"stg": "stg", "staging": "stg", "prod": "prod", "production": "prod", "prd": "prod"}
ENV_TITLE = {"stg": "Staging", "prod": "Production"}
TITLE_ENV_TAG = {"STG": "stg", "PROD": "prod", "PRD": "prod"}
APEX_HOSTS = {"stg": ("public-stg.api.gov.sg", "castle-mock.gobusiness.io"), "prod": ("public.api.gov.sg",)}
PATH_RE = re.compile(r"^(/[A-Za-z0-9_\-]+)+$")
HEADER_RE = re.compile(r"^[A-Za-z][A-Za-z0-9\-]*$")
SECRET_NAME = {"stg": "/staging/staging_common_l1t_apex_interceptors_sensitive",
               "prod": "/production/prod_common_l1t_apex_interceptors_sensitive"}
OP_ADMIN = {"licence": "/admin/onboarding_portal/licence/", "api": "/admin/onboarding_portal/api/",
            "interceptor": "/admin/onboarding_portal/interceptor/", "agency": "/admin/onboarding_portal/agency/"}
SCENARIOS = {1: "GobizInternet-GobizIntranet", 2: "GobizInternet", 3: "GobizInternet-AgencyIntranet",
             4: "AgencyInternet"}
# APIs exposed by GoBiz (agency -> GoBiz): card wording -> APEX API name (Confluence BIZSG "Granting Agencies access
# to Gobiz exposed APIs"); the inbound setup is set by the zone the agency calls from.
GOBIZ_APIS = ((r"status push", "molb-l1t-status-push"), (r"licen[cs]e create push", "molb-l1t-licence-create-push"),
              (r"auto[- ]?renewal", "molb-l1t-licence-auto-renewal"), (r"\bsfa\b", "molb-sfa-proxy"))
INBOUND_SETUPS = {"Internet": "AgencyInternet-GobizInternet", "Intranet": "AgencyIntranet-GobizIntranet-GobizInternet"}
STATUS_PUSH_TEST_URL = ("https://developer.gobusiness.io/docs/guides/apis-exposed-by-gobiz/status-push/getting-started"
                        "#step-3-test-apex-connection")
COMMON_API_TYPES = (  # OP Api.CommonApiType
    "CREATE_APPLICATION", "CREATE_APPLICATION_AMEND", "CREATE_APPLICATION_RENEW", "CREATE_APPLICATION_CANCEL",
    "CREATE_APPLICATION_RFA", "VALIDATION", "VALIDATION_AMEND", "VALIDATION_RENEW", "VALIDATION_CANCEL",
    "CALCULATE_FEE", "CALCULATE_FEE_AMEND", "CALCULATE_FEE_RENEW", "CALCULATE_FEE_CANCEL", "PRE_POPULATE",
    "STATUS_POLL", "STATUS_UPDATE", "WITHDRAW", "REMOVE", "PING", "PAYMENT", "DATA_MIGRATION_REQUEST")
# Card endpoint label (lower case, letters and digits only) -> OP common_api_type.
TYPE_BY_LABEL = {
    "createapplication": "CREATE_APPLICATION", "create": "CREATE_APPLICATION",
    "validate": "VALIDATION", "validation": "VALIDATION",
    "statusupdate": "STATUS_UPDATE", "statuspoll": "STATUS_POLL",
    "prepopulate": "PRE_POPULATE", "calculatefee": "CALCULATE_FEE", "payment": "PAYMENT",
    "withdraw": "WITHDRAW", "withdrawapplication": "WITHDRAW",
    "clarification": "CREATE_APPLICATION_RFA",
}
NONE_VALUE = re.compile(r"^\s*(na|n/a|n\.a\.?|none|nil|-|—|not provided|not specified|not applicable|no)\b", re.I)
URL_RE = re.compile(r"https://[^\s|)\"'<>]+")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
NRIC_RE = re.compile(r"\b[STFGM]\d{7}[A-Z]\b")
LONG_DIGITS_RE = re.compile(r"\b\d{8,}\b")

WHO = {"you": "👤 you", "agent": "🤖 agent", "record": "👤 you → 🤖 records", "both": "🤖 + 👤"}
WHO_LEGEND = ("Who: **👤 you** do it in the APEX portal / OP admin, then say done · **👤 you → 🤖 records** you read "
              "a value in the portal, the agent records it · **🤖 agent** the agent does it · **🤖 + 👤** both")
STATE_TEXT = {"done": "✅ done", "skipped": "⏭ skipped", "ready": "▶️ ready", "waiting": "⏳ waiting",
              "blocked": "⛔ blocked"}
FINISHED = ("done", "skipped")


def die(msg: str, code: int = 1):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(code)


def problems_exit(items: list):
    for p in items:
        print(p, file=sys.stderr)
    sys.exit(2)


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError) as e:
        die(f"cannot read {path}: {e}")


def save_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def truthy(v) -> bool:
    return str(v or "").strip().lower() in ("t", "true", "1", "yes")


def norm_label(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def segs(path: str) -> list:
    return [s for s in path.strip("/").split("/") if s]


# ---------------------------------------------------------------- card parsing

TABLE_KINDS = {("field", "value"): "fields", ("api", "url"): "endpoints", ("step", "status"): "steps",
               ("name", "url"): "additional"}


def parse_tables(text: str) -> dict:
    """Markdown-ish tables in the rendered card: `| a | b |` rows, typed by their header row. A table row may
    start after other text on the same line (an inline image)."""
    out = {"fields": [], "endpoints": [], "steps": [], "additional": []}
    kind = None
    for line in text.splitlines():
        i = line.find("|")
        s = line[i:].strip() if i >= 0 else ""
        if s.startswith("|") and s.endswith("|") and s.count("|") >= 3:
            cells = [c.strip() for c in s.strip("|").split("|")]
            head = tuple(c.lower() for c in cells[:2])
            if head in TABLE_KINDS:
                kind = TABLE_KINDS[head]
                continue
            if kind:
                out[kind].append(cells)
            continue
        if line.strip():
            kind = None
    return out


def field(fields: list, *patterns: str) -> str | None:
    for cells in fields:
        label = cells[0].lower()
        if any(re.search(p, label) for p in patterns):
            return cells[1] if len(cells) > 1 else ""
    return None


def is_none(v) -> bool:
    return v is None or not v.strip() or bool(NONE_VALUE.match(v))


def apex_ids(fields: list) -> dict:
    """The agency's APEX org / app per zone from the card ("APEX Organization ID (Internet Zone)", "APEX Application
    ID (Internet Zone)", older "APEX Org ID" / "APEX App ID" without a zone -> key None). A label naming both org and
    app ("APEX Intranet Org / App ID") keeps the value whole under "org_app"."""
    out: dict = {}
    for cells in fields:
        label, value = cells[0].lower(), (cells[1] if len(cells) > 1 else "")
        if "apex" not in label or is_none(value) or not re.search(r"\bid\b|\bname\b", label):
            continue
        org, app = re.search(r"\borg(?:ani[sz]ation)?\b", label), re.search(r"\bapp(?:lication)?\b", label)
        if not (org or app):
            continue
        zone = "Intranet" if "intranet" in label else "Internet" if "internet" in label else None
        kind = "org_app" if org and app else "org" if org else "app"
        out.setdefault(zone, {}).setdefault(kind, value.strip())
    return out


def zone_name(value) -> str | None:
    v = (value or "").lower()
    return "Intranet" if "intranet" in v else "Internet" if "internet" in v else None


def header_names(value: str) -> tuple[list, list]:
    """Header NAMES only (a value after `:` / `=` is dropped and never stored)."""
    if is_none(value):
        return [], []
    v = re.sub(r"\([^)]*\)", " ", value)
    names, bad = [], []
    for part in re.split(r"[,;/]|\band\b", v):
        part = re.split(r"[:=]", part, maxsplit=1)[0].strip()
        if not part:
            continue
        (names if HEADER_RE.match(part) else bad).append(part)
    return list(dict.fromkeys(names)), bad


def scenario_from_steps(steps: list):
    """Scenario from Tech Notes Step 1 remarks, by NAME (the number on cards is not reliable: "1. GobizInternet"
    appears for scenario 2). Returns (scenario, step status, warning)."""
    for cells in steps:
        if cells and re.match(r"step\s*1\b", cells[0], re.I):
            remarks = " ".join(cells[2:] if len(cells) > 2 else cells[1:])
            status = cells[1] if len(cells) > 1 else ""
            m = re.search(r"\b(?:([1-4])\.\s*)?(GobizInternet-GobizIntranet|GobizInternet-AgencyIntranet|GobizInternet|"
                          r"AgencyInternet)\b", remarks, re.I)
            if not m:
                return None, status, None
            by_name = {v.lower(): k for k, v in SCENARIOS.items()}[m.group(2).lower()]
            warn = (f"Tech Notes Step 1 says '{m.group(0)}': number {m.group(1)} ≠ {by_name}. {m.group(2)}; "
                    "the name is used") if m.group(1) and int(m.group(1)) != by_name else None
            return by_name, status, warn
    return None, "", None


def scenario_from_fields(zone: str | None, setup: str | None):
    if not zone or not setup:
        return None
    z = zone.lower()
    own = None
    if re.search(r"don'?t have|do not have|no apex", setup, re.I):
        own = False
    elif re.search(r"\bwe have\b|\bhave an apex\b", setup, re.I):
        own = True
    if own is None or ("internet" not in z and "intranet" not in z):
        return None
    intranet = "intranet" in z
    return {(True, False): 1, (False, False): 2, (True, True): 3, (False, True): 4}[(intranet, own)]


def licence_code(name: str | None, licence_id) -> str:
    """Short licence code for names: the last (ABC) group of the licence name, else the licence ID."""
    for g in reversed(re.findall(r"\(([^)]+)\)", name or "")):
        if re.fullmatch(r"[A-Z0-9]{2,10}", g.strip()):
            return g.strip()
    return str(licence_id or "LICENCE")


def build_request(text: str, a) -> tuple[dict, list]:
    problems, warnings, open_items = [], [], []
    lines = text.splitlines()
    m = re.match(r"^([A-Z][A-Z0-9]+-\d+)\s+[—-]\s+(.*)$", lines[0].strip() if lines else "")
    key, summary = (m.group(1), m.group(2)) if m else (None, lines[0].strip() if lines else "")
    tags = re.findall(r"\[([^\]]+)\]", summary)
    tables = parse_tables(text)
    f = tables["fields"]

    # env
    env = ENVS.get((a.env or "").lower())
    if not env:
        problems.append(f"--env: '{a.env}' is not stg or prod")
    card_env = next((TITLE_ENV_TAG[t.upper()] for t in tags if t.upper() in TITLE_ENV_TAG), None)
    env_field = field(f, r"^environment")
    if env_field:
        fe = "stg" if re.search(r"non[- ]?prod|staging|uat", env_field, re.I) else \
            "prod" if re.search(r"prod", env_field, re.I) else None
        if card_env and fe and fe != card_env:
            problems.append(f"env: card title says {card_env}, Environment field says '{env_field}': ask the PM")
        card_env = card_env or fe
    if env and card_env and env != card_env:
        problems.append(f"--env: {env} but the card is for {card_env}")
    if env and not card_env:
        warnings.append(f"env: the card does not say the environment; using --env {env}")

    # licence
    lid_text = field(f, r"^licen[cs]e id")
    lid = a.licence_id
    if lid is None and lid_text and re.fullmatch(r"\s*\d+\s*", lid_text):
        lid = int(lid_text)
    if lid is None:
        t = re.search(r"\((\d+)\)\s*$", re.sub(r"(\[[^\]]+\])", "", summary).strip())
        if t:
            lid = int(t.group(1))
    lname = a.licence_name or field(f, r"^licen[cs]e name")
    if lid is None and lid_text:
        open_items.append(f"Licence ID on the card is '{lid_text}': ask the agency to confirm it "
                          "(the OP lookup goes by licence name until then)")
    if lid is None and not lname:
        problems.append("licence: no licence ID and no licence name on the card: give --licence-id or --licence-name")

    agency_text = field(f, r"^agency$")
    agency = (agency_text or "").split("(")[0].strip() or next(
        (t for t in tags if t.upper() not in TITLE_ENV_TAG and t.upper() != "APEX"), None)

    # endpoints
    endpoints, na, additional = {}, [], []
    for cells in tables["endpoints"]:
        label, value = cells[0], " ".join(cells[1:])
        if label.lower().startswith("additional"):
            u = URL_RE.search(value)
            additional.append({"name": label.split(":", 1)[-1].strip(), "url": u.group(0) if u else value})
            continue
        if is_none(value):
            na.append(label)
            continue
        t = TYPE_BY_LABEL.get(norm_label(label))
        u = URL_RE.search(value)
        if not t:
            problems.append(f"endpoint '{label}': unknown card label; give --endpoint <COMMON_API_TYPE>=URL "
                            "(types: query distinct common_api_type, never guess)")
            continue
        if not u:
            problems.append(f"endpoint '{label}': no https URL in '{value}'")
            continue
        if t in endpoints:
            problems.append(f"endpoint '{label}': {t} is on the card twice")
            continue
        endpoints[t] = {"type": t, "label": label, "url": u.group(0).rstrip("/"), "source": "card"}
    for cells in tables["additional"]:
        u = URL_RE.search(" ".join(cells[1:]))
        additional.append({"name": cells[0], "url": u.group(0) if u else cells[1] if len(cells) > 1 else ""})
    for spec in a.endpoint or []:
        t, _, url = spec.partition("=")
        t = t.strip().upper()
        if t not in COMMON_API_TYPES:
            problems.append(f"--endpoint {spec}: {t} is not an OP common_api_type")
            continue
        if not url.startswith("https://") or any(c.isspace() for c in url):
            problems.append(f"--endpoint {spec}: URL must be https:// with no spaces")
            continue
        endpoints[t] = {"type": t, "label": t, "url": url.rstrip("/"), "source": "--endpoint"}

    # GoBiz-exposed APIs (agency -> GoBiz)
    exposed = field(f, r"which apis exposed by gobiz", r"^apis exposed by gobiz") or ""
    onboarding_to = field(f, r"^apis onboarding to") or ""
    gobiz_apis = [] if is_none(exposed) else [n for p, n in GOBIZ_APIS if re.search(p, exposed, re.I)]
    status_push = "molb-l1t-status-push" in gobiz_apis
    others = [n for n in gobiz_apis if n != "molb-l1t-status-push"]
    if others:
        open_items.append(f"APIs exposed by GoBiz: {', '.join(others)}: the grant is in this plan; the rest of their "
                          "onboarding is not: follow the card's guide link by hand")
    ids = apex_ids(f)
    calling_zone = zone_name(field(f, r"^calling zone", r"zone calling from"))
    if gobiz_apis and not calling_zone:
        zoned = [z for z in ids if z]
        calling_zone = zoned[0] if len(zoned) == 1 else None
    own_ids = {**ids.get(None, {}), **ids.get(calling_zone, {})} if calling_zone else ids.get(None, {})
    if gobiz_apis:
        if not calling_zone:
            open_items.append("Calling zone (Internet / Intranet) of the agency's APEX app is not on the card: ask "
                              "the agency; it decides the APEX portal and the org to grant")
        elif not own_ids.get("org") and any(z and z != calling_zone and v.get("org") for z, v in ids.items()):
            open_items.append(f"The card gives an APEX org for another zone than the calling zone {calling_zone}: "
                              "confirm with the agency (a grant to another zone's org breaks, MOLBLT-5541)")
        if own_ids.get("org_app") and not own_ids.get("org"):
            open_items.append(f"APEX org / app given together ('{own_ids['org_app']}'): confirm which is the org")
    if not endpoints and not gobiz_apis:
        hints = sorted(set(URL_RE.findall(text)) - {u for u in URL_RE.findall(text) if "form.gov.sg" in u
                                                   or "slack.com" in u or "atlassian.net" in u})
        problems.append("endpoints: none on the card and no API exposed by GoBiz (Status Push, Licence Create Push, "
                        "Licence Auto Renewal): give --endpoint <COMMON_API_TYPE>=URL"
                        + (f" (URLs in the card text: {', '.join(hints)})" if hints else ""))
    if status_push and "STATUS_UPDATE" in endpoints:
        open_items.append("The card has a StatusUpdate URL and Status Push: ask the agency which one; Status Push "
                          "replaces Status Update (MOLBLT-7845)")

    # scenario
    sc_notes, step1_status, sc_warn = scenario_from_steps(tables["steps"])
    if sc_warn:
        warnings.append(sc_warn)
    zone = field(f, r"^server zone")
    setup = field(f, r"^apex setup", r"server zone / apex setup")
    sc_fields = scenario_from_fields(zone, setup)
    scenario, sc_source = a.scenario, "--scenario"
    if scenario is None:
        scenario, sc_source = (sc_notes, "Tech Notes Step 1") if sc_notes else (sc_fields, "Server Zone + APEX setup")
    if sc_notes and sc_fields and sc_notes != sc_fields and a.scenario is None:
        warnings.append(f"scenario: Tech Notes say {sc_notes}, Server Zone + APEX setup give {sc_fields}: "
                        "Tech Notes win; confirm with the PM")
    if re.search(r"check with pm", step1_status, re.I):
        open_items.append("Tech Notes Step 1 says 'Check with PMs': confirm the scenario with the PM")
    if endpoints and scenario is None:
        problems.append("scenario: not on the card (Tech Notes Step 1, Server Zone, APEX setup): give --scenario 1-4")

    # headers
    if a.no_headers:
        headers = []
    elif a.header:
        headers = list(dict.fromkeys(h.strip() for h in a.header))
        for h in headers:
            if not HEADER_RE.match(h):
                problems.append(f"--header {h}: not a header name")
    else:
        headers, bad = header_names(field(f, r"^static http headers") or "")
        for b in bad:
            problems.append(f"static headers: cannot read a header name from '{b}': give --header NAME or --no-headers")
    props = field(f, r"api authentication properties", r"other properties provided") or ""
    for h in ("Host", "Accept", "Content-Type"):
        if re.search(rf"\b{h}\s*:", props, re.I) and h.lower() not in (x.lower() for x in headers):
            warnings.append(f"'{h}' is listed under authentication properties: not added as a static header (a standard "
                            "HTTP header" + ("; APEX sets Host from the backend URL" if h == "Host" else "") + "); only if "
                            "the agency says it must be a fixed value: re-run `check` with --header for every header")
    sigv4 = field(f, r"aws sigv4", r"api authentication \(aws sigv4\)")
    if sigv4 and not is_none(sigv4):
        open_items.append("AWS SigV4 properties are on the card: an AddAwsSigV4 interceptor is not in this plan; "
                          "set it up by hand with the agency")
    if additional:
        open_items.append(f"{len(additional)} additional API(s) on the card: OP keeps them in Additional APIs (one "
                          "per agency, identifier <AGENCY>_..., request/response schemas), not in the common API rows")

    req = {
        "schema": SCHEMA, "key": key, "summary": summary, "env": env, "licence_id": lid, "licence_name": lname,
        "agency": agency, "scenario": scenario, "scenario_name": SCENARIOS.get(scenario),
        "scenario_source": sc_source if scenario else None, "zone": zone, "apex_setup": setup,
        "apex_api_name": field(f, r"^apex api name"), "apis_onboarding_to": onboarding_to,
        "endpoints": [endpoints[t] for t in COMMON_API_TYPES if t in endpoints], "na": na,
        "additional": additional, "headers": headers, "status_push": status_push, "gobiz_exposed": exposed,
        "gobiz_apis": gobiz_apis, "org_id": own_ids.get("org"), "app_id": own_ids.get("app"),
        "calling_zone": calling_zone, "inbound_setup": INBOUND_SETUPS.get(calling_zone) if gobiz_apis else None,
        "tech_notes": [{"step": c[0], "status": c[1] if len(c) > 1 else "", "remarks": c[2] if len(c) > 2 else ""}
                       for c in tables["steps"]],
        "warnings": warnings, "open_items": open_items, "checked_at": now_utc(),
    }
    return req, problems


def cmd_check(a):
    try:
        text = Path(a.card).read_text()
    except OSError as e:
        die(f"cannot read {a.card}: {e}")
    req, problems = build_request(text, a)
    if problems:
        problems_exit(problems)
    out = Path(a.out)
    save_json(out / "request.json", req)
    print(f"OK: {out / 'request.json'}")
    print(f"  licence {req['licence_id'] or '(by name)'} {req['licence_name'] or ''} · agency {req['agency']} · "
          f"env {req['env']} · scenario {req['scenario'] or '—'} {req['scenario_name'] or ''} "
          f"({req['scenario_source'] or 'none'})")
    print(f"  endpoints: {', '.join(e['type'] for e in req['endpoints']) or 'none'} · headers: "
          f"{', '.join(req['headers']) or 'none'} · Status Push: {'yes' if req['status_push'] else 'no'}")
    if req["gobiz_apis"]:
        print(f"  APIs exposed by GoBiz: {', '.join(req['gobiz_apis'])} · calling zone {req['calling_zone'] or '—'} "
              f"({req['inbound_setup'] or 'setup unknown'}) · org {req['org_id'] or '—'} · app {req['app_id'] or '—'}")
    for w in req["warnings"]:
        print(f"  WARNING: {w}")
    for o in req["open_items"]:
        print(f"  OPEN: {o}")


# ---------------------------------------------------------------- SQL

def sql_quote(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def target_where(req: dict) -> str:
    if req.get("licence_id") is not None:
        return f"l.l1t_licence_id = {int(req['licence_id'])}"
    return f"l.name ilike {sql_quote('%' + req['licence_name'].strip() + '%')}"


def state_sql(req: dict) -> str:
    return f"""with target as (
  select l.id, l.agency_id from onboarding_portal_licence l
  where {target_where(req)}
), rows_ as (
  select case when l.id = (select id from target) then 'own' else 'agency' end as src,
         a.short_name, a.apex_cloud_base_url, a.apex_cloud_enabled,
         l.l1t_licence_id, l.name, l.apex_cloud_licence_base_path,
         api.id as api_id, api.common_api_type, api.http_method,
         api.host_endpoint, api.is_apex_enabled, api.apex_cloud_api_url_path
  from onboarding_portal_licence l
  join onboarding_portal_agency a on a.id = l.agency_id
  left join onboarding_portal_api api on api.licence_id = l.id
  where l.agency_id = (select agency_id from target)
    and (l.apex_cloud_licence_base_path is not null or l.id = (select id from target))
)
select src, short_name, apex_cloud_base_url, apex_cloud_enabled, l1t_licence_id,
       name, apex_cloud_licence_base_path, common_api_type, http_method,
       host_endpoint, is_apex_enabled, apex_cloud_api_url_path,
       null::text as ic_name, null::text as ic_header_type, null::text as ic_arguments
from rows_
union all
select 'ic', r.short_name, null, null, r.l1t_licence_id, null, null, r.common_api_type,
       null, null, null, null, i.name, i.header_type,
       case when i.is_sensitive then '<redacted>' else i.arguments::text end
from rows_ r
join onboarding_portal_api_interceptors ai on ai.api_id = r.api_id
join onboarding_portal_interceptor i on i.id = ai.interceptor_id
order by 1, l1t_licence_id, common_api_type
limit 200
"""


def verify_sql(lid: int) -> str:
    return f"""with lic as (
  select l.id, l.apex_cloud_licence_base_path, a.apex_cloud_base_url, a.apex_cloud_enabled
  from onboarding_portal_licence l join onboarding_portal_agency a on a.id = l.agency_id
  where l.l1t_licence_id = {int(lid)}
), apis as (
  select api.id, api.common_api_type, api.http_method, api.host_endpoint, api.is_apex_enabled, api.apex_cloud_api_url_path
  from onboarding_portal_api api where api.licence_id = (select id from lic)
)
select 'lic' as src, null::text as common_api_type, apex_cloud_base_url as a, apex_cloud_licence_base_path as b,
       apex_cloud_enabled::text as c, null::text as d, null::text as e
from lic
union all
select 'api', common_api_type, http_method, host_endpoint, is_apex_enabled::text, apex_cloud_api_url_path,
       (select string_agg(i.name, '|') from onboarding_portal_api_interceptors ai
          join onboarding_portal_interceptor i on i.id = ai.interceptor_id where ai.api_id = apis.id)
from apis
union all
select * from (
  select 'log', c.common_api_type, c.url, c.status_code::text,
         to_char(c.created_at at time zone 'UTC','YYYY-MM-DD"T"HH24:MI:SS"Z"'), left(c.response_body::text, 600), null
  from onboarding_portal_apicalllog c
  where c.api_id in (select id from apis)
  order by c.created_at desc limit 10
) logs
order by 1, 2
"""


def cmd_sql(a):
    run = Path(a.run)
    req = load_json(run / "request.json")
    if a.kind == "state":
        text = state_sql(req)
    else:
        lid = req.get("licence_id")
        if lid is None and (run / "reconcile.json").exists():
            lid = (load_json(run / "reconcile.json").get("licence") or {}).get("l1t_licence_id")
        if not lid:
            die("verify needs the licence ID: not on the card and not found by `reconcile` yet", 2)
        text = verify_sql(int(lid))
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text)
    print(f"OK: {out}")


# ---------------------------------------------------------------- reconcile

def read_csv(path: Path) -> list:
    try:
        with path.open(newline="") as fh:
            return list(csv.DictReader(fh))
    except OSError as e:
        die(f"cannot read {path}: {e}")


def pattern_of(lid, path: str):
    s = segs(path or "")
    if not s:
        return None
    if len(s) == 2 and s[0] == str(lid):
        return "id_action"
    return "action" if len(s) == 1 else f"last{len(s)}"


def pattern_len(p: str) -> int:
    return {"action": 1, "id_action": 2}.get(p) or int(p[4:])


def choose_pattern(lid, card_urls: list, own: dict, siblings: dict):
    """API path pattern from the licence's own rows, else from the sibling licences whose pattern fits the card URLs."""
    if own:
        c = Counter(pattern_of(lid, r["apex_cloud_api_url_path"]) for r in own.values() if r["apex_cloud_api_url_path"])
        if c:
            p = c.most_common(1)[0][0]
            ex = next(r["apex_cloud_api_url_path"] for r in own.values() if pattern_of(lid, r["apex_cloud_api_url_path"]) == p)
            return p, f"own rows ({ex})"
    seen = {}
    for slid, rows in siblings.items():
        for r in rows:
            if r["apex_cloud_api_url_path"]:
                seen.setdefault(pattern_of(slid, r["apex_cloud_api_url_path"]), (slid, r["apex_cloud_api_url_path"]))
    card_has_id = all(len(segs(urlparse(u).path)) >= 2 and segs(urlparse(u).path)[-2] == str(lid) for u in card_urls)
    for p in (["id_action"] if card_has_id else []) + ["action"] + sorted(k for k in seen if k.startswith("last")):
        if p in seen and all(len(segs(urlparse(u).path)) >= pattern_len(p) for u in card_urls):
            slid, ex = seen[p]
            return p, f"sibling licence {slid} ({ex})"
    return None, "no own or sibling row fits the card URLs"


def api_path_for(url: str, p: str) -> str:
    return "/" + "/".join(segs(urlparse(url).path)[-pattern_len(p):])


def endpoint_routes(eps: list, gateway: list, agency_base, inputs: dict, pattern, warnings: list):
    """Per endpoint: the route OP must call after the agency gateway URL, and (backend URLs) the backend path APEX
    must add to its backend base URL. Gateway card URL: route = card URL − agency gateway URL. Backend card URL:
    route = recorded gateway path + (card URL − backend base URL), the backend base URL as recorded, else the card
    URL minus the API path pattern (what the plan proposes). None = not known yet."""
    bb = (inputs.get("backend_base_url") or "").rstrip("/")
    gp = inputs.get("gateway_path")
    routes, backend_paths = {}, {}
    for e in eps:
        if e in gateway:
            ok = agency_base and e["url"].startswith(agency_base + "/")
            routes[e["type"]] = e["url"][len(agency_base):] if ok else None
            continue
        rem = None
        if bb:
            if e["url"].startswith(bb + "/"):
                rem = e["url"][len(bb):]
            else:
                warnings.append(f"{e['type']}: card URL {e['url']} is not under the recorded backend base URL {bb}")
        elif pattern:
            rem = api_path_for(e["url"], pattern)
        if rem:
            backend_paths[e["type"]] = rem
        routes[e["type"]] = gp + rem if gp and rem else None
    return routes, backend_paths


def fits_routes(b: str, routes: dict) -> bool:
    return bool(b) and bool(routes) and all(r and r.startswith(b + "/") and PATH_RE.match(r[len(b):])
                                            for r in routes.values())


def split_cost(b: str, cur_base, routes: dict, own: dict) -> int:
    """Live changes a split needs: the base path change + the own API rows whose path would change."""
    return (b != cur_base) + sum(1 for t, r in own.items() if routes.get(t) and r["apex_cloud_api_url_path"]
                                 and r["apex_cloud_api_url_path"] != routes[t][len(b):])


def option(key, label, effects, recommended=False) -> dict:
    return {"key": key, "label": label, "side_effects": effects, "recommended": recommended}


def ic_header(args: str) -> str:
    return (args or "").split(",", 1)[0].strip().lower()


def reconcile_run(req: dict, rows: list, prev: dict, answers: dict, sets: dict, inputs: dict) -> dict:
    env, lid_card = req["env"], req.get("licence_id")
    own_rows = [r for r in rows if r["src"] == "own"]
    ic_rows = [r for r in rows if r["src"] == "ic"]
    warnings, questions, evidence = [], [], []
    rec = {"schema": SCHEMA, "env": env, "answers": answers, "sets": sets, "inputs": inputs, "warnings": warnings,
           "questions": questions, "reconciled_at": now_utc()}
    if not own_rows:
        rec.update(change_type="new-licence", licence=None, agency=None, endpoints=[], interceptors=[],
                   base_path={"status": "required", "current": None, "expected": None},
                   summary=f"licence {lid_card or req.get('licence_name')} is not in OP {env}: create it first",
                   op_rows=[])
        return rec
    o = own_rows[0]
    lid = int(o["l1t_licence_id"])
    if lid_card is not None and int(lid_card) != lid:
        warnings.append(f"OP licence {lid} differs from the card's licence ID {lid_card}")
    if lid_card is None:
        warnings.append(f"licence found by name: OP licence {lid} '{o['name']}' (confirm it is the card's licence)")
    if o["name"] and re.search("[\u200b-\u200f\u2060\ufeff]", o["name"]):
        warnings.append(f"OP licence name has an invisible character (zero-width space): {o['name']!r}")
    own = {r["common_api_type"]: r for r in own_rows if r["common_api_type"]}
    siblings = {}
    for r in rows:
        if r["src"] == "agency" and r["common_api_type"]:
            siblings.setdefault(int(r["l1t_licence_id"]), []).append(r)
    agency = {"short_name": o["short_name"], "apex_cloud_base_url": o["apex_cloud_base_url"] or None,
              "apex_cloud_enabled": truthy(o["apex_cloud_enabled"])}
    licence = {"l1t_licence_id": lid, "name": o["name"], "apex_cloud_licence_base_path": o["apex_cloud_licence_base_path"] or None}
    agency_base = inputs.get("agency_base_url") or agency["apex_cloud_base_url"]
    agency["status"] = "done" if agency["apex_cloud_base_url"] and agency["apex_cloud_enabled"] else "required"
    if inputs.get("agency_base_url") and inputs["agency_base_url"] != agency["apex_cloud_base_url"]:
        agency["status"], agency["expected"] = "required", inputs["agency_base_url"]

    eps = req["endpoints"]
    gateway = [e for e in eps if urlparse(e["url"]).hostname in APEX_HOSTS[env]]
    via_gobiz = [e for e in eps if e not in gateway]
    if gateway and via_gobiz:
        warnings.append("some card URLs are APEX gateway URLs and some are not: check the scenario per endpoint")
    pattern, p_ev = choose_pattern(lid, [e["url"] for e in eps], own, siblings) if eps else (None, "")

    # licence base path
    cur_base = licence["apex_cloud_licence_base_path"]
    derived, base_ev = None, ""
    if gateway and pattern and agency_base:
        cands = set()
        for e in gateway:
            ap = api_path_for(e["url"], pattern)
            if not e["url"].startswith(agency_base + "/"):
                warnings.append(f"{e['type']}: card URL {e['url']} is not under the agency's OP gateway URL {agency_base}")
                continue
            cands.add(e["url"][len(agency_base):-len(ap)] if e["url"].endswith(ap) else None)
        if len(cands) == 1 and None not in cands:
            derived, base_ev = cands.pop(), "card URL − agency gateway URL − API path"
        elif cands:
            warnings.append(f"card URLs give different licence base paths {sorted(c for c in cands if c)}: "
                            "open item for the agency (one licence = one base path)")
    elif via_gobiz:
        derived = inputs.get("gateway_path")
        base_ev = "gateway path recorded from the APEX portal" if derived else ""
    base = {"current": cur_base, "expected": derived, "evidence": base_ev,
            "siblings": sorted({r["apex_cloud_licence_base_path"] for r in rows
                                if r["src"] == "agency" and r["apex_cloud_licence_base_path"]})}
    if derived and not PATH_RE.match(derived):
        warnings.append(f"licence base path {derived!r} fails the OP validator ^(/[A-Za-z0-9_-]+)+$")
        base["expected"] = derived = None

    # routes: what OP must call after the agency gateway URL (= licence base path + API path), per endpoint
    routes, backend_paths = endpoint_routes(eps, gateway, agency_base, inputs, pattern, warnings)
    # Any split of a route into base path + API path calls the same URL: keep OP's base path when it already
    # composes every route and moves fewer live rows than the default split.
    if cur_base and cur_base != derived and fits_routes(cur_base, routes) and (
            derived is None or split_cost(cur_base, cur_base, routes, own) <= split_cost(derived, cur_base, routes, own)):
        derived = base["expected"] = cur_base
        base["evidence"] = ("OP's current base path: with the API paths below it calls the expected URLs (kept: "
                            "no live call moves)")
    if derived is None:
        base["status"] = "needs-input" if via_gobiz and not cur_base else ("done-unverified" if cur_base else "unvalidated")
        if via_gobiz and cur_base:
            base["note"] = ("set; the card has backend URLs, so it cannot be checked against the card: confirm it is "
                            "the gateway path of the Gobiz APEX API (`record --gateway-path` to check)")
    elif cur_base == derived:
        base["status"] = "done"
    elif not cur_base:
        base["status"] = "required"
    else:
        ans = answers.get("base_path")
        if ans == "update":
            base["status"] = "update"
        elif ans == "keep":
            base.update(status="kept", card_value=derived, expected=cur_base)
            warnings.append(f"licence base path kept as {cur_base}: the called URLs will not equal the card URLs")
        else:
            base["status"] = "question"
            hint = (" (If the APEX backend base URL was set without part of the backend path, record it first — "
                    "`record --backend-base-url` — the current split may then be right.)") if via_gobiz else ""
            questions.append({"id": "base_path", "ask": f"OP licence {lid} has APEX base path `{cur_base}`; the card "
                              f"gives `{derived}`. Change it?{hint}", "options": [
                option("update", f"Change to {derived}", [f"every API row of licence {lid} calls the new path at once, "
                       "including rows not on this card", "live calls on the old path stop working"]),
                option("keep", f"Keep {cur_base}", ["the called URLs will not equal the card URLs: the card endpoints "
                       "show as mismatch", "ask the agency which URL is right"])]})

    # interceptors (static headers)
    interceptors = []
    fixed_shape = next((r for r in ic_rows if r["ic_header_type"] == "AddFixedValue"
                        and re.fullmatch(r"\s*[^,]+,\s*\$\{MOLB_[A-Z0-9_]+\}\s*", r["ic_arguments"] or "")), None)
    for h in req["headers"]:
        linked_own = sorted({r["ic_name"] for r in ic_rows if int(r["l1t_licence_id"]) == lid
                             and ic_header(r["ic_arguments"]) == h.lower()})
        agency_ics = sorted({r["ic_name"] for r in ic_rows if ic_header(r["ic_arguments"]) == h.lower()} - set(linked_own))
        sensitive = sorted({r["ic_name"] for r in ic_rows if r["ic_arguments"] == "<redacted>"})
        prefix = (agency_ics[0].split("_", 1)[0] if agency_ics and "_" in agency_ics[0] else agency["short_name"]) or "AGENCY"
        default = f"{prefix}_{licence_code(req.get('licence_name'), lid)}-{h.upper()}"
        item = {"header": h, "linked": linked_own, "candidates": agency_ics, "sensitive_unknown": sensitive}
        if sensitive and not linked_own:
            warnings.append(f"interceptor(s) {', '.join(sensitive)} are sensitive (arguments not readable): check in "
                            f"OP whether one of them already sends {h}")
        ans = answers.get(f"header:{h}")
        if linked_own:
            item.update(status="done", name=linked_own[0])
        elif ans and ans.startswith("reuse:"):
            item.update(status="reuse", name=ans.split(":", 1)[1])
        else:
            # Default without a question: a new interceptor + key is always safe (nothing shared with other
            # licences); OP keeps only the key name, so whether an existing one holds the same value cannot be read.
            if agency_ics and not ans:
                item["default"] = True
                warnings.append(f"header {h}: new interceptor by default; the agency's {', '.join(agency_ics)} send "
                                f"{h} for other licences: reuse one (`--answer header:{h}=reuse:NAME`) only if the "
                                "agency says the value is the same (a later key change then changes both)")
            name = sets.get(f"interceptor:{h}") or default
            env_var = "MOLB_APEX_" + re.sub(r"[^A-Z0-9]+", "_", name.upper()).strip("_")
            item.update(status="new" if fixed_shape else "unvalidated", name=name, header_type="AddFixedValue",
                        arguments=f"{h}, ${{{env_var}}}", is_sensitive=False, env_var=env_var,
                        secret=SECRET_NAME[env],
                        shape_evidence=(f"{fixed_shape['ic_name']} ({fixed_shape['ic_header_type']}, "
                                        f"'{fixed_shape['ic_arguments']}')" if fixed_shape else
                                        "no AddFixedValue ${MOLB_...} row fetched: shape unvalidated"))
        interceptors.append(item)
    ic_names = {i["header"]: i.get("name") for i in interceptors}
    ic_ok = all(i["status"] in ("done", "reuse", "new") for i in interceptors)

    # endpoints
    out_eps = []
    card_types = {e["type"] for e in eps}
    for e in eps:
        route = routes.get(e["type"]) if base["status"] != "kept" else None
        if route and base["expected"] and route.startswith(base["expected"] + "/"):
            exp_path = route[len(base["expected"]):]
        elif e["type"] in backend_paths:
            exp_path = backend_paths[e["type"]]
        else:
            exp_path = api_path_for(e["url"], pattern) if pattern else None
        if exp_path and not PATH_RE.match(exp_path):
            warnings.append(f"{e['type']}: API path {exp_path!r} fails the OP validator")
            exp_path = None
        want_ics = sorted(n for n in ic_names.values() if n)
        cur = own.get(e["type"])
        linked = sorted({r["ic_name"] for r in ic_rows if int(r["l1t_licence_id"]) == lid
                         and r["common_api_type"] == e["type"]})
        item = {"type": e["type"], "label": e["label"], "card_url": e["url"],
                "route": route, "backend_path": backend_paths.get(e["type"]),
                "expected_url": (agency_base + route) if agency_base and route else None,
                "expected": {"http_method": "POST", "host_endpoint": "APEX", "is_apex_enabled": True,
                             "apex_cloud_api_url_path": exp_path, "interceptors": want_ics},
                "evidence": f"op · {env} · state query · pattern {pattern} from {p_ev}" if pattern else
                p_ev if not route else f"op · {env} · state query · route − licence base path"}
        if cur:
            item["current"] = {"http_method": cur["http_method"], "host_endpoint": cur["host_endpoint"],
                               "is_apex_enabled": truthy(cur["is_apex_enabled"]),
                               "apex_cloud_api_url_path": cur["apex_cloud_api_url_path"] or None, "interceptors": linked}
        if exp_path is None or not ic_ok:
            item["status"] = "unvalidated"
            item["why"] = "no API path pattern in OP" if exp_path is None else "interceptor not decided / unvalidated"
        elif not cur:
            item["status"] = "create"
        else:
            diffs = [k for k in ("http_method", "host_endpoint", "is_apex_enabled")
                     if item["current"][k] != item["expected"][k]]
            missing = sorted(set(want_ics) - set(linked))
            extra = sorted(set(linked) - set(want_ics))
            if missing:
                diffs.append("interceptors")
            if extra:
                warnings.append(f"{e['type']}: interceptor(s) {extra} linked in OP but no such header on the card: "
                                "left as is; confirm with the agency")
            if item["current"]["apex_cloud_api_url_path"] != exp_path:
                ans = answers.get(f"path:{e['type']}")
                if ans == "update":
                    diffs.append("apex_cloud_api_url_path")
                elif ans == "keep":
                    item["card_path"] = exp_path
                    item["route"] = item["expected_url"] = None
                    item["expected"]["apex_cloud_api_url_path"] = item["current"]["apex_cloud_api_url_path"]
                    warnings.append(f"{e['type']}: OP path kept as {item['current']['apex_cloud_api_url_path']} "
                                    f"(card gives {exp_path})")
                else:
                    item["status"] = "question"
                    questions.append({"id": f"path:{e['type']}", "ask": f"{e['type']}: OP path is "
                                      f"`{item['current']['apex_cloud_api_url_path']}`, the card gives `{exp_path}`. "
                                      "Change it?", "options": [
                        option("update", f"Change to {exp_path}", ["live calls on the old path stop working"]),
                        option("keep", "Keep the OP path", ["the called URL will not equal the card URL"])]})
            if item.get("status") != "question":
                item["status"], item["diffs"] = ("update", diffs) if diffs else ("done", [])
        out_eps.append(item)
    not_on_card = [{"type": t, "apex_cloud_api_url_path": r["apex_cloud_api_url_path"],
                    "is_apex_enabled": truthy(r["is_apex_enabled"])} for t, r in own.items() if t not in card_types]
    na_types = {TYPE_BY_LABEL.get(norm_label(x)) for x in req.get("na") or []}
    for x in not_on_card:
        if x["type"] in na_types:
            warnings.append(f"{x['type']}: the card says NA, but OP has a row ({x['apex_cloud_api_url_path']}): left "
                            "as is; never delete without the PM")

    op_rows = [{"l1t_licence_id": lid, "interceptors": i["expected"]["interceptors"], "common_api_type": i["type"],
                "http_method": "POST", "host_endpoint": "APEX", "is_apex_enabled": True,
                "apex_cloud_api_url_path": i["expected"]["apex_cloud_api_url_path"], "_action": i["status"]}
               for i in out_eps if i["status"] in ("create", "update")]
    todo = [i for i in out_eps if i["status"] not in ("done",)]
    base_ok = base["status"] in ("done", "done-unverified", "kept")
    if not own:
        change = "new-endpoints"
    elif not todo and base_ok and agency["status"] == "done" and all(i["status"] in ("done", "reuse") for i in interceptors):
        change = "already-configured"
    else:
        change = "update"
    if not eps:
        change = "status-push-only" if req.get("status_push") else "gobiz-apis-only" if req.get("gobiz_apis") else change
    rec.update(change_type=change, licence=licence, agency=agency, base_path=base, pattern=pattern,
               pattern_evidence=p_ev, endpoints=out_eps, interceptors=interceptors, not_on_card=not_on_card,
               op_rows=op_rows, uses_gobiz_api=bool(via_gobiz), migrating_status=sorted(
                   t for t in ("STATUS_UPDATE", "STATUS_POLL") if t in own))
    return rec


def reconcile_markdown(req: dict, rec: dict) -> str:
    L = [f"# Reconcile — {req.get('key') or ''} licence {req.get('licence_id') or req.get('licence_name')} "
         f"({ENV_TITLE[rec['env']]})", "", f"**Change type: `{rec['change_type']}`**", ""]
    if rec["change_type"] == "new-licence":
        return "\n".join(L + [rec["summary"], ""])
    lic, ag, b = rec["licence"], rec["agency"], rec["base_path"]
    L += ["| Item | Card / expected | OP now | Status |", "|---|---|---|---|",
          f"| Agency gateway URL | set, enabled | `{ag['apex_cloud_base_url']}` enabled={ag['apex_cloud_enabled']} | "
          f"{ag['status']} |",
          f"| Licence base path | `{b.get('expected') or '—'}` | `{b['current'] or 'NULL'}` | {b['status']} |"]
    for e in rec["endpoints"]:
        cur = (e.get("current") or {}).get("apex_cloud_api_url_path")
        L.append(f"| {e['type']} | `{e['expected']['apex_cloud_api_url_path'] or '—'}` "
                 f"{'+ ' + ', '.join(e['expected']['interceptors']) if e['expected']['interceptors'] else ''} | "
                 f"`{cur or 'no row'}` | {e['status']}{' (' + ', '.join(e.get('diffs') or []) + ')' if e.get('diffs') else ''} |")
    for i in rec["interceptors"]:
        L.append(f"| Header {i['header']} | interceptor that sends `{i['header']}` | "
                 f"{', '.join(i['linked']) or 'not linked'} | {i['status']}{' (default)' if i.get('default') else ''}"
                 f"{' → OP label ' + i['name'] if i.get('name') else ''} |")
    L += ["", f"Evidence: API path pattern `{rec.get('pattern')}` from {rec.get('pattern_evidence')}; base path "
          f"{b.get('evidence') or '—'}; sibling base paths {', '.join(f'`{s}`' for s in b.get('siblings') or []) or '—'}."]
    if rec["interceptors"]:
        L += ["", "Interceptor name = an OP label only; the header sent is the first value of `arguments`."]
    urls = [f"{e['type']} `{e['expected_url']}`" for e in rec["endpoints"] if e.get("expected_url")]
    if urls:
        L += ["", "Expected called URLs (any base path / API path split that gives these is fine): " + " · ".join(urls)]
    if b.get("note"):
        L += ["", f"Base path: {b['note']}"]
    if rec["not_on_card"]:
        L += ["", "In OP, not on the card (left as is): " + ", ".join(f"{x['type']} `{x['apex_cloud_api_url_path']}`"
                                                                   for x in rec["not_on_card"])]
    for w in rec["warnings"]:
        L.append(f"- ⚠️ {w}")
    if rec["questions"]:
        L += ["", "## Open questions", ""] + [f"- `{q['id']}`: {q['ask']}" for q in rec["questions"]]
    return "\n".join(L) + "\n"


def do_reconcile(run: Path, csv_path: Path, answers: dict, sets: dict) -> dict:
    req = load_json(run / "request.json")
    prev = load_json(run / "reconcile.json") if (run / "reconcile.json").exists() else {}
    inputs = load_json(run / "inputs.json") if (run / "inputs.json").exists() else {}
    rows = read_csv(csv_path)
    need = {"src", "short_name", "l1t_licence_id", "common_api_type", "apex_cloud_api_url_path", "ic_name"}
    if rows and not need <= set(rows[0]):
        die(f"{csv_path}: not the `sql --kind state` result (columns {sorted(need - set(rows[0]))} missing)", 2)
    if len(rows) >= 200:
        print("WARNING: 200 rows = the LIMIT: the result may be cut; narrow the agency rows and fetch again",
              file=sys.stderr)
    rec = reconcile_run(req, rows, prev, answers, sets, inputs)
    rec["source"] = {"csv": str(csv_path), "rows": len(rows)}
    save_json(run / "reconcile.json", rec)
    (run / "reconcile.md").write_text(reconcile_markdown(req, rec))
    save_json(run / "op-rows.json", [{k: v for k, v in r.items() if not k.startswith("_")} for r in rec["op_rows"]])
    return rec


def cmd_reconcile(a):
    run = Path(a.run)
    prev = load_json(run / "reconcile.json") if (run / "reconcile.json").exists() else {}
    answers, sets = dict(prev.get("answers") or {}), dict(prev.get("sets") or {})
    for s in a.answer or []:
        k, _, v = s.partition("=")
        if not v:
            die(f"--answer {s}: use QUESTION=OPTION", 2)
        answers[k] = v
    for s in a.set or []:
        k, _, v = s.partition("=")
        if not k.startswith("interceptor:") or not v:
            die(f"--set {s}: use interceptor:<Header>=NAME", 2)
        sets[k] = v
    rec = do_reconcile(run, Path(a.csv), answers, sets)
    print((run / "reconcile.md").read_text(), end="")
    for q in rec["questions"]:
        print(f"\nQUESTION {q['id']}: {q['ask']}")
        for o in q["options"]:
            print(f"  --answer {q['id']}={o['key']}  {o['label']}{' (Recommended)' if o['recommended'] else ''}")
            for s in o["side_effects"]:
                print(f"      · {s}")
    if (run / "run-plan.json").exists() and not rec["questions"]:
        build_and_save_plan(run)
        print(f"\nplan rewritten: {run / 'run-plan.md'}")


def cmd_record(a):
    run = Path(a.run)
    rec = load_json(run / "reconcile.json")
    inputs = load_json(run / "inputs.json") if (run / "inputs.json").exists() else {}
    if a.gateway_path:
        p = a.gateway_path.rstrip("/")
        if not PATH_RE.match(p):
            die(f"--gateway-path {a.gateway_path}: must match ^(/[A-Za-z0-9_-]+)+$ (the path after the agency's OP "
                "gateway URL, e.g. /agency/licence/v1)", 2)
        inputs["gateway_path"] = p
    if a.agency_base_url:
        u = a.agency_base_url
        if urlparse(u).scheme != "https" or urlparse(u).hostname not in APEX_HOSTS[rec["env"]] or u.endswith("/"):
            die(f"--agency-base-url {u}: https, host one of {APEX_HOSTS[rec['env']]}, no trailing / (OP validator)", 2)
        inputs["agency_base_url"] = u
    if a.backend_base_url:
        u = a.backend_base_url
        pu = urlparse(u)
        if pu.scheme != "https" or not pu.hostname or u.endswith("/") or pu.query or any(c.isspace() for c in u):
            die(f"--backend-base-url {u}: the URL APEX prefixes to every outbound call (https, no trailing /, no "
                "query; the path of the spec's servers[0].url counts)", 2)
        inputs["backend_base_url"] = u
    if not (a.gateway_path or a.agency_base_url or a.backend_base_url):
        die("nothing to record: give --gateway-path, --agency-base-url or --backend-base-url", 2)
    inputs["recorded_at"] = now_utc()
    save_json(run / "inputs.json", inputs)
    rec = do_reconcile(run, Path(rec["source"]["csv"]), rec.get("answers") or {}, rec.get("sets") or {})
    print(f"OK: recorded; reconcile: {rec['change_type']}, base path {rec['base_path']['status']}")
    if (run / "run-plan.json").exists() and not rec["questions"]:
        print(build_and_save_plan(run), end="")


# ---------------------------------------------------------------- plan

def row(rid, step, task, who, title, fields=(), how=(), after=(), auto=None) -> dict:
    return {"id": rid, "step": step, "task": task, "who": who, "title": title, "fields": [list(x) for x in fields],
            "how": list(how), "after": list(after), "auto": auto}


def backend_bases(rec: dict) -> dict:
    out = {}
    for e in rec["endpoints"]:
        p = e.get("backend_path") or e["expected"]["apex_cloud_api_url_path"]
        if p and e["card_url"].endswith(p):
            out.setdefault(e["card_url"][:-len(p)], []).append((e["type"], p))
    return out


def apex_rows(req: dict, rec: dict) -> list:
    sc, env = req["scenario"], rec["env"]
    if not req["endpoints"] or not sc:
        return []
    code = licence_code(req.get("licence_name"), rec["licence"]["l1t_licence_id"]).lower()
    name = f"molb-l1t-{(req.get('agency') or rec['agency']['short_name'] or 'agency').lower()}-{code}"
    banner = f"{ENV_TITLE[env]} · {'Intranet' if sc == 1 else 'Internet'}"
    rows, bases = [], backend_bases(rec)
    if sc in (1, 2):
        spec = [("Portal banner \"You are currently on\"", banner),
                ("Menu", "Publish > Manage APIs > Create API > REST"), ("Name", name + "  (suggestion)"),
                ("Version", "1.0.0"), ("OpenAPI", "3.0.2 from the generic template")]
        for base, items in bases.items():
            spec += [("servers[0].url / Backend base URL", base),
                     ("paths (POST)", ", ".join(p for _, p in items) + "  (exact backend paths, or one catch-all "
                      "`/{path:.+|}` that forwards any path; remove unused samples)")]
        if len(bases) > 1:
            spec.append(("Note", f"{len(bases)} different backend base URLs: one APEX API per base URL"))
        spec.append(("Outbound rule", "APEX calls the backend base URL (incl. the path of servers[0].url) + the "
                     "request path after the gateway path: the backend path prefix goes in exactly one place, "
                     "never in both the backend base URL and the OP paths"))
        rows.append(row("apex-create", "Step 1", "A", WHO["you"], f"Create the APEX API ({banner})", spec,
                        ["Load from file, Lint (warnings OK), set the Backend base URL, submit",
                         "Check: Draft with REST + JWT badges"]))
        last = "apex-create"
        if sc == 1:
            rows.append(row("apex-bridge", "Step 1", "C", WHO["you"], "Bridge the API to the Internet zone",
                            [("Where", "API > Relevant actions > Bridge to other zone"), ("Name", f"[Bridge] {name}"),
                             ("Spec", "same as the Intranet API")], after=[last]))
            last = "apex-bridge"
        rows.append(row("apex-subscribe", "Step 1", "B", WHO["you"], "Subscribe L1T to the API"
                        + (" (Internet, bridged)" if sc == 1 else ""),
                        [("Where", "API > Subscriptions > l1t > Subscribe (one per API)")], after=[last]))
        rows.append(row("apex-gateway", "Step 1", "A", WHO["record"], "Record the gateway path of the API",
                        [("Where", "APEX portal → the API → gateway URL (or paste the API's details page)"),
                         ("Value", f"the path after `{rec['agency'].get('apex_cloud_base_url') or '<agency gateway URL>'}`"
                                   " and before the endpoint paths"),
                         ("Also", "the backend base URL APEX calls, only if it is not the one in the create step")],
                        ["Give me both in one go: `record RUN --gateway-path /… [--backend-base-url https://…]` (the "
                         "gateway path becomes the OP licence base path)"],
                        after=[last], auto="gateway"))
    else:
        rows.append(row("apex-subscribe-agency", "Step 1", "E", WHO["you"],
                        f"Subscribe L1T to the agency API `{req.get('apex_api_name') or '<APEX API name>'}`",
                        [("Before", "the agency publishes the API and grants the Gobiz org"),
                         ("Where", "Consume > Approved APIs > find by name > Subscriptions > l1t > Subscribe, every API"),
                         ("Empty list", "access not granted yet: ask the agency")]))
        if sc == 3:
            rows.append(row("apex-hop", "Step 1", "A", WHO["you"], "Gobiz Internet API for the hop (scenario 3 guide)",
                            [("Guide", "the card's Tech Notes scenario link (3. GobizInternet-AgencyIntranet)")],
                            after=["apex-subscribe-agency"]))
            rows.append(row("apex-gateway", "Step 1", "A", WHO["record"], "Record the gateway path of the hop API",
                            [("Value", "the path after the agency's OP gateway URL")],
                            ["`record RUN --gateway-path /…`"], after=["apex-hop"], auto="gateway"))
    return rows


def op_rows_plan(req: dict, rec: dict, apex_ids: list) -> list:
    env, lid = rec["env"], rec["licence"]["l1t_licence_id"]
    rows, before_api = [], []
    gw = "apex-gateway" if "apex-gateway" in apex_ids else None
    if rec["agency"]["status"] != "done":
        exp = rec["agency"].get("expected") or rec["agency"].get("apex_cloud_base_url")
        rows.append(row("op-agency", "Step 2", "OP", WHO["you"], f"Agency {rec['agency']['short_name']}: APEX Cloud "
                        "gateway URL + enabled",
                        [("Where", OP_ADMIN["agency"] + " → " + str(rec["agency"]["short_name"])),
                         ("APEX Cloud Base URL", exp or "«needs a value: `record RUN --agency-base-url https://…`»"),
                         ("APEX Cloud Enabled", "ticked")]))
        before_api.append("op-agency")
    b = rec["base_path"]
    if b["status"] in ("required", "update", "needs-input"):
        val = b.get("expected") or "«the gateway path from row `apex-gateway`»"
        rows.append(row("op-base-path", "Step 2", "OP", WHO["you"], f"Licence {lid}: APEX Cloud Licence Base Path",
                        [("Where", OP_ADMIN["licence"] + f" → licence {lid}"), ("APEX Cloud Licence Base Path", val),
                         ("Why first", "every API call 404s without it; the API rows only add the endpoint part")],
                        after=[gw] if gw else []))
        before_api.append("op-base-path")
    for i in rec["interceptors"]:
        if i["status"] != "new":
            continue
        sid, iid = f"secret-{i['header'].lower()}", f"op-ic-{i['header'].lower()}"
        rows.append(row(sid, "Step 3", "OP", WHO["you"], f"Secrets Manager key for header {i['header']}",
                        [("Secret", i["secret"]), ("Key", i["env_var"]),
                         ("Value", "the agency's value from the FormSG submission (never in Jira, Slack or docs)")],
                        ["Add the key to the JSON of the secret (keep every other key)",
                         "Secret managed as code (its name is in an infra repo)? Say so and paste the value once: "
                         "the agent encrypts it the repo's way, opens the MR and applies it after the plan shows "
                         "only this key (the value is never echoed or asked for again)"]))
        rows.append(row(iid, "Step 3", "OP", WHO["you"], f"OP interceptor {i['name']}",
                        [("Where", OP_ADMIN["interceptor"] + " → Add"),
                         ("Name", f"{i['name']}  (OP label only; the header sent is the first value of Arguments)"),
                         ("Header type", i["header_type"]), ("Arguments", i["arguments"]), ("Is sensitive", "no"),
                         ("Shape from", i["shape_evidence"])], after=[sid]))
        before_api.append(iid)
    todo = [e for e in rec["endpoints"] if e["status"] in ("create", "update")]
    if todo:
        f = [("Where", OP_ADMIN["api"] + f" (search {lid}) → Add, or open the row to update")]
        for e in todo:
            x = e["expected"]
            f.append((f"{e['status']} {e['type']}", f"path {x['apex_cloud_api_url_path']} · POST · APEX · APEX "
                      f"enabled · interceptors {', '.join(x['interceptors']) or 'none'}"
                      + (f" · changes: {', '.join(e['diffs'])}" if e.get("diffs") else "")))
        f.append(("JSON", "RUN/op-rows.json"))
        rows.append(row("op-api-rows", "Step 2", "OP", WHO["you"], f"OP common API rows ({len(todo)})", f,
                        after=before_api))
    return rows


def gobiz_api_rows(req: dict, rec: dict) -> list:
    """APIs exposed by GoBiz (agency -> GoBiz, the other way round): grant the agency's org in the zone it calls
    from, then (Status Push only) the x-gobiz-apikey read and share, then the agency subscribes and tests."""
    apis = req.get("gobiz_apis") or (["molb-l1t-status-push"] if req.get("status_push") else [])
    if not apis:
        return []
    env, zone, sp = rec["env"], req.get("calling_zone"), "molb-l1t-status-push" in apis
    lid = (rec.get("licence") or {}).get("l1t_licence_id") or req.get("licence_id")
    org, app = req.get("org_id"), req.get("app_id")
    rows = [
        row("sp-grant", "Step 4", "I", WHO["you"], f"Grant the agency access to {', '.join(apis)}",
            [("Portal banner \"You are currently on\"",
              f"{ENV_TITLE[env]} · {zone}" if zone else "«needs a value: the zone the agency calls from (Internet / "
                                                         "Intranet), ask the agency»"),
             ("Setup", INBOUND_SETUPS.get(zone) or "«from the calling zone»"),
             ("Where", " · ".join(f"Publish > Manage APIs > search {a} > Access > Grant access to organization"
                                  for a in apis)),
             ("Org", f"{org} (the agency's APEX {zone.lower()} org)" if org and zone else
              "«needs a value: the agency's APEX org for the calling zone, not on the card»"),
             ("Rule", "AgencyInternet-GobizInternet → the agency's internet org only · AgencyIntranet-GobizIntranet-"
                      "GobizInternet → its intranet org only; another zone's org breaks (MOLBLT-5541)"),
             ("Check", "the org appears under View by Organizations")]),
    ]
    if sp:
        rows += [
            row("sp-key", "Step 4", "I", WHO["both"], "Read x-gobiz-apikey (licence DB)",
                [("Needs", "licence + operation type in OP, form in Form Builder, ~5 min sync"),
                 ("Query", f"SELECT gobiz_l1t_api_key FROM licence_metadata WHERE licence_id = '{lid}';"),
                 ("No row", "check the licence, operation type and Form Builder form, then wait for the next sync"),
                 ("Rule", "own ask before the read (PROD: one session); never print the key")]),
            row("sp-share", "Step 4", "I", WHO["you"], "Share the key with the agency",
                [("How", "password-protected ZIP to the manager or authorised person you name, for onward sharing "
                         "with the agency; the password over a separate approved channel"),
                 ("Never", "the key in Jira, email, Teams, Slack or documentation")], after=["sp-key"]),
        ]
    f = [("Agency does", f"subscribe its APEX app{' ' + app if app else ''} to {', '.join(apis)}")]
    if sp:
        f.append(("Test", f"dev portal 'Step 3: Test APEX Connection': {STATUS_PUSH_TEST_URL}"))
    f += [("When", "after the grant" + (" and the key share (the agency may need the key to subscribe)" if sp else "")),
          ("Check", f"View by Applications (the API's Access tab) shows the agency app {app or '(name and ID)'}")]
    rows.append(row("sp-agency", "Step 4", "I", WHO["you"], "Tell the agency to subscribe" + (" and test" if sp else ""),
                    f, after=["sp-grant", "sp-share"] if sp else ["sp-grant"]))
    if sp and rec.get("migrating_status"):
        rows.append(row("sp-decom", "Step 6", "I", WHO["you"], "After go-live: remove Status Update / Poll from OP",
                        [("Rows", ", ".join(rec["migrating_status"])),
                         ("When", "only after the agency's Status Push go-live date (never before)"),
                         ("DynamoDB", "Status Update: the endpoint may also need removing from the status-update "
                                      "DynamoDB table; not when it is shared with other licences the agency keeps on "
                                      "Status Update / Poll"),
                         ("First", "MOLBLT-7645 deployed to PROD")],
                        after=["sp-agency"]))
    return rows


def build_plan(req: dict, rec: dict) -> dict:
    if rec["change_type"] == "new-licence":
        rows = [row("op-licence", "Step 2", "OP", WHO["you"], "Create the licence in OP first",
                    [("Where", OP_ADMIN["licence"] + " → Add"), ("L1T licence ID", req.get("licence_id") or "«ask the agency»"),
                     ("Name", req.get("licence_name") or ""), ("Agency", req.get("agency") or "")],
                    ["Then I fetch the OP state again and re-plan (sql --kind state → reconcile → plan)"])]
        return {"schema": SCHEMA, "change_type": rec["change_type"], "rows": rows, "built_at": now_utc()}
    rows = apex_rows(req, rec)
    rows += op_rows_plan(req, rec, [r["id"] for r in rows])
    if req["endpoints"]:
        prev_ids = [r["id"] for r in rows]
        rows.append(row("verify-config", "Step 2", "2c", WHO["agent"], "Re-check the OP config (verify query)",
                        [("How", "sql --kind verify → pg_query (one session) → verify RUN <csv>")],
                        after=[i for i in prev_ids if i.startswith("op-")], auto="config"))
        rows.append(row("conn-test", "Step 5", "D", WHO["both"], "OP connectivity test per endpoint, then I check it",
                        [("Where", OP_ADMIN["api"] + f" (search {rec['licence']['l1t_licence_id']}) → each row → "
                          "Connectivity Test"),
                         ("Endpoints", ", ".join(e["type"] for e in rec["endpoints"])),
                         ("Then", "say 'check': I fetch the call log (verify) and give PASS / FAIL per endpoint")],
                        after=["verify-config"], auto="test"))
    gobiz = gobiz_api_rows(req, rec)
    rows += gobiz
    last = "conn-test" if req["endpoints"] else ("sp-agency" if gobiz else None)
    rows.append(row("hand-back", "Step 5", "J", WHO["both"], "Hand back to the agency (golden transaction)",
                    [("When", "only when you ask, after the test routed every endpoint (agency-side errors go in "
                      "the comment as the ask)"), ("Who to tag", "the person you name (usually the PM)")],
                    after=[last] if last else []))
    return {"schema": SCHEMA, "change_type": rec["change_type"], "rows": rows, "built_at": now_utc()}


def latest_verify(run: Path):
    files = sorted((run / "verify").glob("verify-*.json"), key=lambda p: int(p.stem.split("-")[1]))
    return load_json(files[-1]) if files else None


def load_marks(run: Path) -> dict:
    return load_json(run / "progress.json") if (run / "progress.json").exists() else {}


def progress_rows(run: Path, plan: dict) -> list:
    marks, inputs = load_marks(run), (load_json(run / "inputs.json") if (run / "inputs.json").exists() else {})
    ver = latest_verify(run)
    rows = [dict(r) for r in plan["rows"]]
    by_id = {r["id"]: r for r in rows}
    for r in rows:
        m = marks.get(r["id"]) or {}
        if r["auto"] == "gateway":
            r["state"] = "done" if inputs.get("gateway_path") else None
            r["note"] = f"recorded {inputs['gateway_path']}" if inputs.get("gateway_path") else None
        elif r["auto"] == "config":
            r["state"] = "done" if ver and ver["config_ok"] else None
            r["note"] = f"verify-{ver['n']} {ver['fetched_at']}" if ver else None
        elif r["auto"] == "test":
            r["state"] = "done" if ver and ver.get("all_routed", ver["all_pass"]) else None
            r["note"] = f"verify-{ver['n']}: " + ", ".join(f"{e['type']} {e['verdict']}" for e in ver["endpoints"]) \
                if ver else None
        else:
            r["state"] = m.get("state")
            r["note"] = m.get("note")
    for r in rows:
        if r["state"] in FINISHED:
            continue
        r["waits"] = [a for a in r["after"] if a in by_id and by_id[a]["state"] not in FINISHED]
        vals = " ".join(str(v) for _, v in r["fields"])
        r["state"] = "waiting" if r["waits"] else "blocked" if "«needs a value" in vals else "ready"
    now = next((r for r in rows if r["state"] == "ready"), None)
    for r in rows:
        r["now"] = r is now
    return rows


def progress_markdown(run: Path, plan: dict, details="active") -> list:
    """`all` = every row's form (run-plan.md) · `active` = summary + plan table + the forms to do now ·
    `brief` = summary + the forms to do now (no plan table)."""
    rows = progress_rows(run, plan)
    num = {r["id"]: n for n, r in enumerate(rows, 1)}
    fin = [r for r in rows if r["state"] in FINISHED]
    ref = lambda ids: ", ".join(f"#{num[i]}" for i in ids)
    title = lambda r: f"#{num[r['id']]} {r['title']}"
    now = next((r for r in rows if r["now"]), None)
    groups = [("✅ Done", fin), ("👉 Now", [now] if now else []),
              ("▶️ Also ready (any order)", [r for r in rows if r["state"] == "ready" and not r["now"]]),
              ("⏳ Waiting", [r for r in rows if r["state"] == "waiting"]),
              ("⛔ Blocked", [r for r in rows if r["state"] == "blocked"])]
    L = ["## Progress", "", f"**{len(fin)} of {len(rows)} steps done**" + (" — all done" if len(fin) == len(rows) else ""),
         "", "| | Steps |", "|---|---|"]
    for label, rs in groups:
        if rs:
            L.append(f"| {label} | " + " · ".join(title(r) + (f" (after {ref(r['waits'])})" if r.get("waits") else "")
                                                 for r in rs) + " |")
    if details != "brief":
        L += ["", "## Plan (in order)", "", WHO_LEGEND, "",
              "| # | Status | Who | Card step | Task | Action | Still needed |", "|---|---|---|---|---|---|---|"]
    for r in (rows if details != "brief" else []):
        st = ("👉 **now** · " if r["now"] else "") + STATE_TEXT[r["state"]]
        need = (f"— ({r['note']})" if r.get("note") else "—") if r["state"] in FINISHED else \
            f"after {ref(r['waits'])}" if r["state"] == "waiting" else \
            "a value (see the form)" if r["state"] == "blocked" else \
            {"gateway": "the gateway path (`record`)", "config": "I run the verify query",
             "test": "you run the test, then say 'check'"}.get(r["auto"], "you say it is done (`done --row N`)")
        L.append(f"| {num[r['id']]} | {st} | {r['who'] if r['state'] not in FINISHED else '—'} | {r['step']} | "
                 f"{r['task']} | {r['title']} | {need} |")
    show = [r for r in rows if r["state"] not in FINISHED and (details == "all" or r["state"] == "ready")]
    if show:
        L += ["", "## How to do it" + (" (the steps to do now)" if details != "all" else ""), ""]
        for r in show:
            L += [f"### #{num[r['id']]} · {'👉 now' if r['now'] else STATE_TEXT[r['state']]} · {r['title']}", ""]
            if r["fields"]:
                L += ["| Field | Value |", "|---|---|"] + [f"| {k} | {str(v).replace('|', '/')} |" for k, v in r["fields"]] + [""]
            L += [f"{i}. {t}" for i, t in enumerate(r["how"], 1)] + ([""] if r["how"] else [])
    if details == "brief":
        L += ["", f"(full plan table: `status {run}`; file: {run / 'run-plan.md'})"]
    return L


def plan_markdown(run: Path, req: dict, rec: dict, plan: dict) -> str:
    L = [f"# APEX run — {req.get('key') or ''} {req.get('summary') or ''}", "",
         f"Env **{ENV_TITLE[rec['env']]}** · scenario **{req.get('scenario') or '—'}. {req.get('scenario_name') or ''}** "
         f"({req.get('scenario_source') or '—'}) · change type **`{rec['change_type']}`**", ""]
    L += progress_markdown(run, plan, details="all")
    L += ["", "---", "", (run / "reconcile.md").read_text() if (run / "reconcile.md").exists() else ""]
    rows = json.loads((run / "op-rows.json").read_text()) if (run / "op-rows.json").exists() else []
    if rows:
        b = rec["base_path"]
        if b["status"] in ("required", "update", "needs-input"):
            L += [f"**Set licence {rec['licence']['l1t_licence_id']} APEX base path = "
                  f"`{b.get('expected') or '<gateway path, not recorded yet>'}` first: the JSON below 404s without it.**", ""]
        L += ["OP rows (`op-rows.json`):", "", "```json", json.dumps(rows, indent=2), "```", ""]
    unval = [e for e in rec.get("endpoints") or [] if e["status"] == "unvalidated"]
    if unval:
        L += ["Not proposed (unvalidated, excluded from the JSON): " + ", ".join(f"{e['type']} ({e['why']})" for e in unval), ""]
    items = (req.get("open_items") or []) + (req.get("warnings") or [])
    if items:
        L += ["## Open items", ""] + [f"- {x}" for x in items] + [""]
    ver = latest_verify(run)
    if ver:
        L += [f"## Last check (verify-{ver['n']}, {ver['fetched_at']})", ""] + verify_table(ver) + [""]
    return "\n".join(L)


def build_and_save_plan(run: Path) -> str:
    req, rec = load_json(run / "request.json"), load_json(run / "reconcile.json")
    if rec["questions"]:
        die("reconcile has open questions: " + ", ".join(q["id"] for q in rec["questions"])
            + " (answer each with `reconcile RUN <csv> --answer ID=OPTION`)", 2)
    plan = build_plan(req, rec)
    old = load_json(run / "run-plan.json") if (run / "run-plan.json").exists() else None
    if old:
        marks = load_marks(run)
        keep = {r["id"] for r in plan["rows"]}
        save_json(run / "progress.json", {k: v for k, v in marks.items() if k in keep})
    save_json(run / "run-plan.json", plan)
    (run / "run-plan.md").write_text(plan_markdown(run, req, rec, plan))
    return "\n".join(progress_markdown(run, plan)) + "\n"


def cmd_plan(a):
    run = Path(a.run)
    if not (run / "reconcile.json").exists():
        die("OP state not fetched: no plan without it. Run `sql --kind state`, the pg_query fetch and `reconcile` "
            "first (DB unreadable → report it with the SQL; never plan from the card alone)", 2)
    print(build_and_save_plan(run), end="")
    print(f"\nplan: {run / 'run-plan.md'}")


def cmd_status(a):
    run = Path(a.run)
    plan = load_json(run / "run-plan.json")
    req, rec = load_json(run / "request.json"), load_json(run / "reconcile.json")
    (run / "run-plan.md").write_text(plan_markdown(run, req, rec, plan))
    print("\n".join(progress_markdown(run, plan, details="brief" if getattr(a, "brief", False) else "active")))


def cmd_done(a):
    """Marks one or more person rows. A row done before the rows it waits for is accepted with a note (people do
    portal steps in their own order); rows closed by `record` / `verify` are refused."""
    run = Path(a.run)
    plan = load_json(run / "run-plan.json")
    rows = progress_rows(run, plan)
    num = {r["id"]: n for n, r in enumerate(rows, 1)}
    for n in a.row:
        if not 1 <= n <= len(rows):
            die(f"--row {n}: the plan has rows 1-{len(rows)}", 2)
        if rows[n - 1]["auto"]:
            die(f"row {n} is closed by `{'record' if rows[n - 1]['auto'] == 'gateway' else 'verify'}`, not by hand", 2)
    if a.skip and not a.note and not a.undo:
        die("--skip needs --note: say why the step is not needed", 2)
    marks = load_marks(run)
    for n in a.row:
        r = rows[n - 1]
        if a.undo:
            marks.pop(r["id"], None)
            print(f"OK: row {n} {r['title']} -> not done")
            continue
        note = a.note
        if r["state"] == "waiting" and not a.skip:
            early = ", ".join(f"#{num[w]}" for w in r["waits"] if w not in {rows[m - 1]["id"] for m in a.row})
            if early:
                print(f"WARNING: row {n} marked done before {early}: noted; check it once those are done",
                      file=sys.stderr)
                note = (note + "; " if note else "") + f"done before {early}"
        marks[r["id"]] = {"state": "skipped" if a.skip else "done", "at": now_utc(), **({"note": note} if note else {})}
        print(f"OK: row {n} {r['title']} -> {marks[r['id']]['state']}")
    save_json(run / "progress.json", marks)
    a.brief = True
    cmd_status(a)


# ---------------------------------------------------------------- verify (2c)

def mask(body: str) -> str:
    b = EMAIL_RE.sub("<email>", body or "")
    b = NRIC_RE.sub("<id>", b)
    b = LONG_DIGITS_RE.sub("<num>", b)
    b = re.sub(r"\s+", " ", b).strip()
    return b[:160] + ("…" if len(b) > 160 else "")


def verdict(url: str, status: str, expected_url: str):
    s = int(status) if (status or "").strip().isdigit() else None
    if url.rstrip("/") != expected_url:
        if s == 404:
            return "FAIL", "OP config: the called URL is not the expected URL (licence base path NULL / wrong?) → fix, re-test"
        return "FAIL", f"called URL differs from the expected {expected_url} → fix the OP row / base path, re-test"
    if s is not None and 200 <= s < 300:
        return "PASS", "routing works"
    if s in (401, 403):
        return "FAIL", "subscription or access not in place → APEX subscribe (B/E) or grant (F)"
    if s == 526:
        return "FAIL", "certificate → install the agency ROOT cert (H)"
    if s is not None and 400 <= s < 500 and s != 404:
        return "PASS", "routing works (agency business / validation error on a test payload is expected)"
    if s == 404:
        return "UNCLEAR", ("right URL, 404: run investigate-apex on the correlation ID now (no need to ask) — the "
                           "outbound (leg1) URL with a doubled or missing backend path prefix = APEX backend base URL "
                           "vs OP paths (fix one side); the agency answered with its own error = `--routed`")
    return "UNCLEAR", ("run investigate-apex on the correlation ID now (no need to ask): the backend answered "
                       "(leg1 status) → `verify --routed TYPE=\"<corr id>: agency <status>\"`; not reached → the trace "
                       "says why")


def verify_run(rec: dict, rows: list, routed: dict | None = None) -> dict:
    """Config per endpoint + the newest call log. When the route is known, OP is judged by the URL it calls
    (licence base path + API path = route), so any split works. `routed`: TYPE -> {at, evidence} from the APEX
    trace (the backend answered): that call is ROUTED (routing proven, the agency's error is an open item)."""
    routed = routed or {}
    lic = next((r for r in rows if r["src"] == "lic"), None)
    if not lic:
        die("verify CSV has no `lic` row: the licence was not found", 2)
    base_url, base_path, enabled = lic["a"] or "", lic["b"] or "", truthy(lic["c"])
    apis = {r["common_api_type"]: r for r in rows if r["src"] == "api"}
    logs = {}
    for r in sorted((r for r in rows if r["src"] == "log"), key=lambda r: r["c"] or "", reverse=True):
        logs.setdefault(r["common_api_type"], r)
    exp_base = rec["base_path"].get("expected") or rec["base_path"].get("current")
    eps = rec["endpoints"]
    if eps and all(e.get("route") for e in eps):
        base_ok = bool(base_path) and all(e["route"].startswith(base_path + "/") for e in eps)
    else:
        base_ok = bool(base_path) and (exp_base is None or base_path == exp_base)
    out = {"licence": {"apex_cloud_base_url": base_url, "apex_cloud_licence_base_path": base_path or None,
                       "apex_cloud_enabled": enabled, "base_path_ok": base_ok}, "endpoints": []}
    for e in eps:
        x, a, route = e["expected"], apis.get(e["type"]), e.get("route")
        problems = []
        if not a:
            problems.append("no row")
        else:
            composed = (base_path or "") + (a["d"] or "")
            if route and composed != route:
                problems.append(f"OP calls …{composed} ≠ …{route}")
            elif not route and a["d"] != x["apex_cloud_api_url_path"]:
                problems.append(f"path {a['d']} ≠ {x['apex_cloud_api_url_path']}")
            if a["a"] != "POST" or a["b"] != "APEX" or not truthy(a["c"]):
                problems.append(f"method/host/enabled = {a['a']}/{a['b']}/{a['c']}")
            missing = set(x["interceptors"]) - set(filter(None, (a["e"] or "").split("|")))
            if missing:
                problems.append(f"interceptor(s) not linked: {', '.join(sorted(missing))}")
        expected_url = base_url + (route or ((base_path or "") + (x["apex_cloud_api_url_path"] or "")))
        item = {"type": e["type"], "config_ok": not problems, "config_problems": problems, "expected_url": expected_url}
        lg = logs.get(e["type"])
        if lg:
            v, action = verdict(lg["a"] or "", lg["b"] or "", expected_url)
            rt = routed.get(e["type"])
            if v == "UNCLEAR" and rt and rt.get("at") == lg["c"] and (lg["a"] or "").rstrip("/") == expected_url:
                v, action = "ROUTED", (f"routing confirmed ({rt['evidence']}); the agency's {lg['b']} is theirs to "
                                       "fix: open item for the agency")
            item.update(url=lg["a"], status=lg["b"] or "none", created_at=lg["c"], body=mask(lg["d"] or ""),
                        verdict=v, action=action)
        else:
            item.update(verdict="NOT TESTED", action="run the OP connectivity test for this row")
        out["endpoints"].append(item)
    out["config_ok"] = out["licence"]["base_path_ok"] and enabled and all(i["config_ok"] for i in out["endpoints"])
    out["all_pass"] = out["config_ok"] and bool(out["endpoints"]) and all(i["verdict"] == "PASS" for i in out["endpoints"])
    out["all_routed"] = out["config_ok"] and bool(out["endpoints"]) and all(
        i["verdict"] in ("PASS", "ROUTED") for i in out["endpoints"])
    out["agency_errors"] = [f"{i['type']} {i['status']}" for i in out["endpoints"] if i["verdict"] == "ROUTED"]
    return out


def verify_table(ver: dict) -> list:
    lic = ver["licence"]
    L = [f"Licence base path `{lic['apex_cloud_licence_base_path'] or 'NULL'}` {'✅' if lic['base_path_ok'] else '❌'} · "
         f"agency gateway `{lic['apex_cloud_base_url']}` enabled={lic['apex_cloud_enabled']}", "",
         "| Endpoint | Config | URL called | Status | At (UTC) | Body (masked) | Verdict |", "|---|---|---|---|---|---|---|"]
    for e in ver["endpoints"]:
        cfg = "✅" if e["config_ok"] else "❌ " + "; ".join(e["config_problems"])
        L.append(f"| {e['type']} | {cfg} | {e.get('url') or '—'} | {e.get('status') or '—'} | {e.get('created_at') or '—'} "
                 f"| {(e.get('body') or '—').replace('|', '/')} | **{e['verdict']}** — {e['action']} |")
    return L


def cmd_verify(a):
    run = Path(a.run)
    rec = load_json(run / "reconcile.json")
    rows = read_csv(Path(a.csv))
    if rows and not {"src", "common_api_type", "a", "b", "c", "d", "e"} <= set(rows[0]):
        die(f"{a.csv}: not the `sql --kind verify` result", 2)
    inputs = load_json(run / "inputs.json") if (run / "inputs.json").exists() else {}
    routed = dict(inputs.get("routed") or {})
    if a.routed:
        newest = {}
        for r in rows:
            if r["src"] == "log" and (r["c"] or "") > newest.get(r["common_api_type"], ""):
                newest[r["common_api_type"]] = r["c"] or ""
        types = {e["type"] for e in rec["endpoints"]}
        for s in a.routed:
            t, _, ev = s.partition("=")
            t = t.strip().upper()
            if t not in types or not ev.strip():
                die(f"--routed {s}: use TYPE=EVIDENCE with a card endpoint type ({', '.join(sorted(types))})", 2)
            if t not in newest:
                die(f"--routed {s}: no call log for {t} in this CSV: run the connectivity test first", 2)
            routed[t] = {"at": newest[t], "evidence": ev.strip()}
        inputs["routed"] = routed
        save_json(run / "inputs.json", inputs)
    ver = verify_run(rec, rows, routed)
    n = len(list((run / "verify").glob("verify-*.json"))) + 1 if (run / "verify").exists() else 1
    ver.update(n=n, csv=str(a.csv), fetched_at=now_utc())
    save_json(run / "verify" / f"verify-{n}.json", ver)
    print("\n".join(verify_table(ver)))
    test = "PASS" if ver["all_pass"] else ("ROUTED (agency errors: " + ", ".join(ver["agency_errors"]) + ")"
                                         if ver["all_routed"] else "not all PASS")
    print(f"\nconfig {'OK' if ver['config_ok'] else 'NOT OK'} · test {test} → {run / 'verify' / f'verify-{n}.json'}")
    if (run / "run-plan.json").exists():
        print()
        a.brief = True
        cmd_status(a)


# ---------------------------------------------------------------- main

def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("card")
    c.add_argument("--env", required=True)
    c.add_argument("--out", required=True)
    c.add_argument("--licence-id", type=int)
    c.add_argument("--licence-name")
    c.add_argument("--scenario", type=int, choices=sorted(SCENARIOS))
    c.add_argument("--endpoint", action="append", help="TYPE=URL (adds or replaces a card endpoint)")
    c.add_argument("--header", action="append", help="static header NAME (replaces the card's list)")
    c.add_argument("--no-headers", action="store_true")
    c.set_defaults(fn=cmd_check)
    c = sub.add_parser("sql")
    c.add_argument("run")
    c.add_argument("--kind", choices=("state", "verify"), required=True)
    c.add_argument("--out", required=True)
    c.set_defaults(fn=cmd_sql)
    c = sub.add_parser("reconcile")
    c.add_argument("run")
    c.add_argument("csv")
    c.add_argument("--answer", action="append")
    c.add_argument("--set", action="append")
    c.set_defaults(fn=cmd_reconcile)
    c = sub.add_parser("record")
    c.add_argument("run")
    c.add_argument("--gateway-path")
    c.add_argument("--agency-base-url")
    c.add_argument("--backend-base-url")
    c.set_defaults(fn=cmd_record)
    c = sub.add_parser("plan")
    c.add_argument("run")
    c.set_defaults(fn=cmd_plan)
    c = sub.add_parser("status")
    c.add_argument("run")
    c.add_argument("--brief", action="store_true", help="summary + how to do the steps to do now (no plan table)")
    c.set_defaults(fn=cmd_status)
    c = sub.add_parser("done")
    c.add_argument("run")
    c.add_argument("--row", type=int, nargs="+", required=True)
    c.add_argument("--skip", action="store_true")
    c.add_argument("--note")
    c.add_argument("--undo", action="store_true")
    c.set_defaults(fn=cmd_done)
    c = sub.add_parser("verify")
    c.add_argument("run")
    c.add_argument("csv")
    c.add_argument("--routed", action="append", default=[], metavar="TYPE=EVIDENCE",
                   help="the APEX trace shows the call reached the agency backend (e.g. '<corr id>: agency 500')")
    c.set_defaults(fn=cmd_verify)
    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
