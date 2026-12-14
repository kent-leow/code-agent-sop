#!/usr/bin/env python3
"""CFT agency onboarding: FormSG export -> checked request -> call plan (offline; no network).

Subcommands (problems -> one `field: reason` line each on stderr; exit 0 ok · 1 usage/IO error · 2 problems):
  check <csv> --env staging|prod --out DIR [--team T] [--env-label L] [--gobiz-ssh-pub FILE]
              [--response-id ID] [--allow-test]
        Reads ONE response of the "CFT onboarding" FormSG export, checks it and writes DIR/request.json.
        Nothing is written when any problem is found.
  plan  <DIR/request.json> --out DIR
        Builds the CFT calls in the guide's order and names (GoBiz app, agency app, workflows) plus
        the steps left for a person -> DIR/run-plan.json + DIR/run-plan.md.

Never copied into any output: the webhook password and the contact email from the form.
Source of the names and settings: Confluence "CFT: Guide for Devs" (Steps 1-10) and the CFT Admin API specs.
"""
from __future__ import annotations

import argparse
import base64
import csv
import ipaddress
import json
import re
import struct
import sys
from pathlib import Path

SCHEMA = 1
MAX_ID_LEN = 24          # CFT workflow vanity ID / folder name limit (guide Step 7, API spec 8-24)
MIN_ID_LEN = 8
ENVS = {"staging": "staging", "stg": "staging", "prod": "prod", "production": "prod"}
FORM_ENVS = {"staging": "staging", "production": "prod"}
TEST_AGENCY = "TEST"
WEBHOOK_PASSWORD_NOTE = "in the form export only; type it into the portal yourself (never copied by this tool)"

# Form column -> header text (matched case-insensitively on the start of the header cell).
COLS = {
    "response_id": "Response ID",
    "timestamp": "Timestamp",
    "download_status": "Download Status",
    "agency": "Agency",
    "env": "Is this application meant for Staging or Production",
    "protocol": "Which protocol will you be using for file transfers",
    "zone": "Which zone/environment is your app hosted on",
    "ip_addresses": "Next step (IP address(es) / CIDR block(s))",
    "webhook": "Do you want to subscribe to file event notification via webhook",
    "webhook_url": "Webhook URL",
    "webhook_password": "Webhook password",
    "ssh_public_key": "Public key for SSH client authentication",
    "gobiz_to_agency": "Do you require file transfer from GoBusiness to Agency",
    "gobiz_to_agency_encrypted": "Do you require file encryption from GoBusiness to Agency",
    "pgp_public_key": "Public key for PGP file encryption",
    "agency_to_gobiz": "Do you require file transfer from Agency to GoBusiness",
    "agency_to_gobiz_encrypted": "Do you require file encryption from Agency to GoBusiness",
    "email": "Email address",
}
REQUIRED_COLS = ("response_id", "agency", "env", "protocol", "zone", "webhook", "gobiz_to_agency", "agency_to_gobiz")

EVT_NOT_CLEAN = "File Not Clean"
EVT_DECRYPT_FAIL = "File Decrypt Failure"
EVT_ENCRYPT_FAIL = "File Encrypt Failure"
EVT_READY = "File Ready For Download"
STRUCTURED_TYPES = "xlsx,xls"                                   # guide Step 7: Structured = XLSX and XLS
OTHER_TYPES = "doc, docx, jpeg, jpg, pdf, png, dfx"             # guide Step 7: Others
HTTPS_ALLOWED_EXT = "doc,docx,jpeg,jpg,pdf,png,xls,xlsx,dfx"    # guide Step 7, agency to GoBiz over HTTPS
HTTPS_MAX_SIZE = "1024MB"
GOVTECH = "GovTech"
SFTP_AUTH = "SSH Key AND Password"                              # guide Steps 3 and 4.1


class Problems(Exception):
    def __init__(self, items):
        super().__init__("; ".join(items))
        self.items = items


def die(msg: str, code: int = 1):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(code)


# ---------------------------------------------------------------- form parsing

def read_export(path: Path):
    """Return (header, rows) of a FormSG export; the header row is the one whose first cell is 'Response ID'."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        die(f"cannot read {path}: {e}")
    rows = list(csv.reader(text.splitlines(keepends=True)))
    for i, row in enumerate(rows):
        if row and row[0].strip() == COLS["response_id"]:
            body = [r for r in rows[i + 1:] if r and r[0].strip()]
            return [c.strip() for c in row], body
    raise Problems(["export: no header row starting with 'Response ID' (is this the FormSG CSV export?)"])


def column_index(header):
    idx, missing = {}, []
    lowered = [h.lower() for h in header]
    for key, title in COLS.items():
        t = title.lower()
        hits = [i for i, h in enumerate(lowered) if h == t] or [i for i, h in enumerate(lowered) if h.startswith(t)]
        if hits:
            idx[key] = hits[0]
        elif key in REQUIRED_COLS:
            missing.append(f"export: column '{title}' missing")
    if missing:
        raise Problems(missing)
    return idx


def pick_response(rows, idx, response_id):
    if response_id:
        hit = [r for r in rows if r[idx["response_id"]].strip() == response_id]
        if not hit:
            raise Problems([f"response_id: {response_id} not in the export"])
        return hit[0]
    if len(rows) != 1:
        raise Problems([f"export: {len(rows)} responses found; pass --response-id to pick one"])
    return rows[0]


def cell(row, idx, key) -> str:
    i = idx.get(key)
    return row[i].strip() if i is not None and i < len(row) else ""


def yes_no(value: str):
    v = value.strip().lower()
    return True if v == "yes" else False if v == "no" else None


# ---------------------------------------------------------------- key checks

def _ssh_blob_type(b64: str):
    try:
        blob = base64.b64decode(b64, validate=True)
        (n,) = struct.unpack(">I", blob[:4])
        return blob[4:4 + n].decode("ascii")
    except Exception:
        return None


def normalize_ssh_key(raw: str):
    """Return (one-line 'ssh-rsa <base64>', None) or (None, reason). Converts the SSH2 block format (guide Step 4.1)."""
    text = raw.strip().lstrip("'").strip()
    if not text:
        return None, "empty"
    if "PRIVATE KEY" in text.upper():
        return None, "this is a private key; only a public key is accepted"
    if text.startswith("---- BEGIN SSH2 PUBLIC KEY ----"):
        lines, body, cont = text.splitlines()[1:], [], False
        for line in lines:
            line = line.strip()
            if line.startswith("---- END SSH2 PUBLIC KEY ----"):
                break
            if cont or ":" in line:          # header lines (Comment: ...), may continue with a trailing backslash
                cont = line.endswith("\\")
                continue
            body.append(line)
        b64 = "".join(body)
        if _ssh_blob_type(b64) != "ssh-rsa":
            return None, "SSH2 block does not hold a valid ssh-rsa key"
        return f"ssh-rsa {b64}", None
    parts = text.split()
    if len(parts) < 2 or parts[0] != "ssh-rsa":
        return None, "must be one line in 'ssh-rsa AAAA...' form (CFT guide Step 4.1)"
    if _ssh_blob_type(parts[1]) != "ssh-rsa":
        return None, "ssh-rsa key data is not valid"
    return f"ssh-rsa {parts[1]}", None


def check_pgp_public_key(raw: str):
    """Return (armored key, None) or (None, reason)."""
    text = raw.strip().lstrip("'").strip().replace("\r\n", "\n")
    if "PRIVATE KEY" in text.upper():
        return None, "this is a private key; only a public key is accepted"
    begin, end = "-----BEGIN PGP PUBLIC KEY BLOCK-----", "-----END PGP PUBLIC KEY BLOCK-----"
    if not (text.startswith(begin) and text.endswith(end)):
        return None, "must be an armored PGP public key block (BEGIN/END PGP PUBLIC KEY BLOCK)"
    inner = text[len(begin):-len(end)].strip().splitlines()
    body = [ln.strip() for ln in inner if ln.strip() and ":" not in ln and not ln.strip().startswith("=")]
    try:
        data = base64.b64decode("".join(body), validate=True)
    except Exception:
        return None, "PGP key data is not valid base64"
    if not data or not data[0] & 0x80:
        return None, "PGP key data is not an OpenPGP packet"
    tag = data[0] & 0x3F if data[0] & 0x40 else (data[0] >> 2) & 0x0F
    if tag != 6:
        return None, "PGP block does not start with a public key packet"
    return text, None


# ---------------------------------------------------------------- naming

def names(code: str, team, env_label: str) -> dict:
    agency = code.lower()
    slug = f"{agency}-{team}" if team else agency
    return {
        "agency": agency,
        "slug": slug,
        "gobiz_app": f"gobiz ({agency})",                                       # Step 3
        "agency_app": slug,                                                     # Step 4
        "gobiz_to_agency": f"gobiz-to-{slug}-{env_label}",                      # Step 7
        "agency_to_gobiz": f"{slug}-to-gobiz-{env_label}",                      # Step 7
        "key_gobiz_to_agency_decrypt": f"gobiz-uses-this-public-key-to-encrypt-files-via-cft-to-{agency}",   # Step 5a
        "key_gobiz_to_agency_encrypt": f"cft-uses-this-key-to-encrypt-files-from-gobiz-via-cft-to-{slug}",   # Step 5a
        "key_agency_to_gobiz_decrypt": f"{agency}-uses-this-public-key-to-encrypt-files-via-cft-to-gobiz",   # Step 5b
        "key_agency_to_gobiz_encrypt": f"cft-uses-this-key-to-encrypt-files-from-{agency}-via-cft-to-gobiz", # Step 5b
        "webhook_notification": f"{env_label}-cft-notification-service",       # Step 7a
        "webhook_consumer": f"{env_label}-cft-webhook-consumer",               # Step 7a
        "webhook_agency": f"{slug}-{env_label}-webhook",                       # Step 6
    }


# ---------------------------------------------------------------- check

def build_request(csv_path: Path, env: str, team, env_label, gobiz_ssh_pub, response_id, allow_test) -> dict:
    header, rows = read_export(csv_path)
    idx = column_index(header)
    row = pick_response(rows, idx, response_id)
    p, notes = [], []

    m = re.match(r"^(.*?)\s*\(([^()]+)\)\s*$", cell(row, idx, "agency"))
    agency_name, code = (m.group(1).strip(), m.group(2).strip().upper()) if m else ("", "")
    if not m:
        p.append("agency: expected 'Agency name (CODE)'")
    elif not re.fullmatch(r"[A-Z][A-Z0-9]{1,9}", code):
        p.append("agency: code must be 2-10 letters or digits")
    elif code == TEST_AGENCY and not allow_test:
        p.append("agency: TEST is the test agency; pass --allow-test for a proof-of-concept run")

    if team is not None and not re.fullmatch(r"[a-z0-9]{1,10}", team):
        p.append("team: 1-10 lower-case letters or digits")
    env_label = env_label or env
    if not re.fullmatch(r"[a-z0-9]{2,10}", env_label):
        p.append("env_label: 2-10 lower-case letters or digits")

    form_env = FORM_ENVS.get(cell(row, idx, "env").lower())
    if form_env is None:
        p.append("env: form value must be Staging or Production")
    elif form_env != env:
        p.append(f"env: form asks for {form_env} but --env is {env}")

    proto_raw = cell(row, idx, "protocol").upper()
    protocol = "SFTP" if "SFTP" in proto_raw else "HTTPS" if "HTTPS" in proto_raw else None
    if protocol is None:
        p.append("protocol: must be SFTP or HTTPS")
    zone_raw = cell(row, idx, "zone")
    zone = "Intranet" if "intranet" in zone_raw.lower() else "Internet" if "internet" in zone_raw.lower() else None
    if zone is None:
        p.append("zone: must name Internet or Intranet")

    directions = {}
    for key in ("gobiz_to_agency", "agency_to_gobiz"):
        enabled = yes_no(cell(row, idx, key))
        if enabled is None:
            p.append(f"{key}: answer must be Yes or No")
            enabled = False
        encrypted = yes_no(cell(row, idx, f"{key}_encrypted")) if enabled else False
        if enabled and encrypted is None:
            p.append(f"{key}_encrypted: answer must be Yes or No when {key} = Yes")
            encrypted = False
        directions[key] = {"enabled": enabled, "encrypted": bool(encrypted)}
    if not any(d["enabled"] for d in directions.values()):
        p.append("directions: at least one of gobiz_to_agency / agency_to_gobiz must be Yes")

    agency_ssh = None
    ssh_raw = cell(row, idx, "ssh_public_key")
    if protocol == "SFTP":
        if not ssh_raw:
            p.append("ssh_public_key: required for an SFTP agency (guide Step 4.1)")
        else:
            agency_ssh, why = normalize_ssh_key(ssh_raw)
            if why:
                p.append(f"ssh_public_key: {why}")
            elif not ssh_raw.strip().lstrip("'").startswith("ssh-rsa"):
                notes.append("ssh_public_key: converted from SSH2 block to one-line ssh-rsa")
    elif ssh_raw:
        notes.append("ssh_public_key: given but not used for an HTTPS agency")

    pgp = None
    pgp_raw = cell(row, idx, "pgp_public_key")
    if directions["gobiz_to_agency"]["encrypted"]:
        if not pgp_raw:
            p.append("pgp_public_key: required when gobiz_to_agency_encrypted = Yes")
        else:
            pgp, why = check_pgp_public_key(pgp_raw)
            if why:
                p.append(f"pgp_public_key: {why}")
    elif pgp_raw:
        notes.append("pgp_public_key: given but GoBiz to agency encryption is not requested; not used")

    webhook_wanted = yes_no(cell(row, idx, "webhook"))
    webhook_url = cell(row, idx, "webhook_url")
    if webhook_wanted is None:
        p.append("webhook: answer must be Yes or No")
        webhook_wanted = False
    if webhook_wanted:
        if not webhook_url:
            p.append("webhook_url: required when webhook = Yes")
        elif not re.fullmatch(r"https://[^\s/]+(/\S*)?", webhook_url):
            p.append("webhook_url: must be an https:// URL")
        if not cell(row, idx, "webhook_password"):
            p.append("webhook_password: required when webhook = Yes (the portal asks for it)")

    ips_raw = [x for x in re.split(r"[\s,;]+", cell(row, idx, "ip_addresses")) if x]
    ips = []
    for x in ips_raw:
        try:
            ips.append(str(ipaddress.ip_network(x, strict=False)))
        except ValueError:
            p.append("ip_addresses: an entry is not an IP address or CIDR block")
    allow_list_needed = protocol == "SFTP" and zone == "Internet"            # guide Step 1
    if allow_list_needed and not ips:
        p.append("ip_addresses: required for an Internet SFTP agency (guide Step 1 allow-list)")
    if ips and not allow_list_needed:
        notes.append("ip_addresses: given but the allow-list applies only to Internet SFTP agencies (guide Step 1)")

    gobiz_ssh = None
    if gobiz_ssh_pub:
        try:
            gobiz_ssh, why = normalize_ssh_key(Path(gobiz_ssh_pub).read_text())
        except OSError as e:
            why = f"cannot read file ({e.strerror})"
        if why:
            p.append(f"gobiz_ssh_pub: {why}")

    status = cell(row, idx, "download_status")
    if status and not status.lower().startswith("success"):
        notes.append("download_status: the export reports a download problem for this response")

    n = names(code or "x", team, env_label)
    for key in ("gobiz_to_agency", "agency_to_gobiz"):
        if directions[key]["enabled"] and code:
            wf = n[key]
            if not MIN_ID_LEN <= len(wf) <= MAX_ID_LEN:
                p.append(f"name: {wf} is {len(wf)} characters (CFT allows {MIN_ID_LEN}-{MAX_ID_LEN}); "
                         "use --env-label (for example stg) or a shorter --team")

    if p:
        raise Problems(p)
    return {
        "schema": SCHEMA,
        "source": {"file": csv_path.name, "response_id": cell(row, idx, "response_id"),
                   "timestamp": cell(row, idx, "timestamp")},
        "agency": {"name": agency_name, "code": code},
        "team": team,
        "env": env,
        "env_label": env_label,
        "protocol": protocol,
        "app_type": f"{protocol} Client",
        "zone": zone,
        "zone_label": zone_raw,
        "directions": directions,
        "agency_ssh_public_key": agency_ssh,
        "agency_pgp_public_key": pgp,
        "gobiz_ssh_public_key": gobiz_ssh,
        "webhook": {"wanted": webhook_wanted, "url": webhook_url if webhook_wanted else None,
                    "password": WEBHOOK_PASSWORD_NOTE if webhook_wanted else None},
        "ip_allow_list": {"needed": allow_list_needed, "entries": ips},
        "contact_present": bool(cell(row, idx, "email")),
        "notes": notes,
        "names": n,
    }


def cmd_check(a):
    env = ENVS.get(a.env.lower())
    if env is None:
        die("--env must be staging or prod")
    try:
        req = build_request(Path(a.csv), env, a.team, a.env_label, a.gobiz_ssh_pub, a.response_id, a.allow_test)
    except Problems as e:
        for item in e.items:
            print(item, file=sys.stderr)
        print(f"{len(e.items)} problem(s); nothing written, no CFT call made", file=sys.stderr)
        sys.exit(2)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "request.json").write_text(json.dumps(req, indent=2) + "\n")
    print(f"OK: {req['agency']['code']} {env} {req['protocol']} {req['zone']} -> {out / 'request.json'}")
    for note in req["notes"]:
        print(f"note: {note}")


# ---------------------------------------------------------------- plan

def ref(kind: str, name: str) -> dict:
    return {"$ref": f"{kind}:{name}"}


def find_refs(obj, acc=None):
    acc = [] if acc is None else acc
    if isinstance(obj, dict):
        if set(obj) == {"$ref"}:
            acc.append(obj["$ref"])
        for v in obj.values():
            find_refs(v, acc)
    elif isinstance(obj, list):
        for v in obj:
            find_refs(v, acc)
    return acc


def workflow_step(req, n, direction) -> dict:
    to_agency = direction == "gobiz_to_agency"
    d = req["directions"][direction]
    code, name = req["agency"]["code"], n[direction]
    sender, receiver = (n["gobiz_app"], n["agency_app"]) if to_agency else (n["agency_app"], n["gobiz_app"])
    policy = {}
    if not to_agency and req["protocol"] == "HTTPS":
        policy.update(allowedFileExt=HTTPS_ALLOWED_EXT, allowedFileSize=HTTPS_MAX_SIZE)
    if d["encrypted"]:
        dec, enc = (("key_gobiz_to_agency_decrypt", "key_gobiz_to_agency_encrypt") if to_agency
                    else ("key_agency_to_gobiz_decrypt", "key_agency_to_gobiz_encrypt"))
        policy.update(sensitive="yes", scanbypass="no",
                      senderDecrypt={"type": "PGP", "keyId": ref("key", n[dec])},
                      receiverEncrypt={"type": "PGP", "keyId": ref("key", n[enc]), "format": "Binary"})
    enc_events = [EVT_DECRYPT_FAIL, EVT_ENCRYPT_FAIL] if d["encrypted"] else []
    hooks = []
    if not to_agency:
        hooks.append({"webhookId": ref("webhook", n["webhook_consumer"]), "eventSubs": [EVT_READY]})
    hooks.append({"webhookId": ref("webhook", n["webhook_notification"]), "eventSubs": [EVT_NOT_CLEAN, *enc_events]})
    if req["webhook"]["wanted"]:                                          # guide Step 7a, optional agency webhook
        if to_agency:
            events = ([EVT_ENCRYPT_FAIL] if d["encrypted"] else []) + [EVT_READY]
        else:
            events = ([EVT_DECRYPT_FAIL] if d["encrypted"] else []) + [EVT_NOT_CLEAN]
        hooks.append({"webhookId": ref("webhook", n["webhook_agency"]), "eventSubs": events})
    body = {
        "workflowName": name,
        "vanityId": name,
        "senderApp": {"appId": ref("app", sender)},
        "receiverApp": {"appId": ref("app", receiver)},
        "webhooks": hooks,
        "metadata": {
            "sender_agency": GOVTECH if to_agency else code,
            "receiver_agency": code if to_agency else GOVTECH,
            "workflow_type": "inter-agency",
            "structured": True, "structured_data_types": STRUCTURED_TYPES,
            "others": True, "others_data_types": OTHER_TYPES,
            "description": f"{name} workflow",
        },
    }
    if policy:
        body["policyConfig"] = policy
    return {"name": name, "kind": "workflow", "op": "create-workflow", "guide": "Step 7 + 7a", "body": body}


def build_plan(req: dict) -> dict:
    n = req["names"]
    steps = []
    gobiz = {"name": n["gobiz_app"], "kind": "app", "op": "create-app", "guide": "Step 3",
             "body": {"appName": n["gobiz_app"], "appZone": "Internet", "appType": "SFTP Client",
                      "sftpClientAuth": SFTP_AUTH, "sftpClientSSH": req["gobiz_ssh_public_key"]}}
    if not req["gobiz_ssh_public_key"]:
        gobiz["blocked"] = "GoBiz SSH key not given (guide Step 2); re-run check with --gobiz-ssh-pub, " \
                           "or record the existing GoBiz application ID if this agency already has one"
    steps.append(gobiz)
    agency_body = {"appName": n["agency_app"], "appZone": req["zone"], "appType": req["app_type"]}
    if req["protocol"] == "SFTP":
        agency_body.update(sftpClientAuth=SFTP_AUTH, sftpClientSSH=req["agency_ssh_public_key"])
    else:
        agency_body["httpsspa"] = False                                   # guide Step 4.2: never SPA
    steps.append({"name": n["agency_app"], "kind": "app", "op": "create-app",
                  "guide": "Step 4.1" if req["protocol"] == "SFTP" else "Step 4.2", "body": agency_body})
    for direction in ("gobiz_to_agency", "agency_to_gobiz"):
        if req["directions"][direction]["enabled"]:
            steps.append(workflow_step(req, n, direction))

    produced = {f"app:{s['name']}" for s in steps if s["kind"] == "app"}
    for i, s in enumerate(steps, 1):
        s["id"] = i
        s["needs"] = sorted({r for r in find_refs(s["body"]) if r not in produced})
    return {"schema": SCHEMA, "env": req["env"], "agency": req["agency"], "team": req["team"],
            "steps": steps, "manual": manual_steps(req, n)}


def manual_steps(req, n) -> list:
    m = []
    if req["ip_allow_list"]["needed"]:
        m.append({"guide": "Step 1", "what": "Ask CFT to allow-list the agency's IP addresses",
                  "values": req["ip_allow_list"]["entries"]})
    if not req["gobiz_ssh_public_key"]:
        m.append({"guide": "Step 2", "what": "Generate the GoBiz SSH key pair with the molb-util onboarding tool "
                  "(npm run generate-gobiz-ssh-key), then re-run check with --gobiz-ssh-pub", "values": []})
    for direction, dec, enc, part in (("gobiz_to_agency", "key_gobiz_to_agency_decrypt", "key_gobiz_to_agency_encrypt", "5a"),
                                      ("agency_to_gobiz", "key_agency_to_gobiz_decrypt", "key_agency_to_gobiz_encrypt", "5b")):
        if req["directions"][direction]["encrypted"]:
            m.append({"guide": f"Step {part}", "what": "Create the PGP keys in the CFT portal (Tenant Manager), "
                      "then record each key ID", "values": [n[dec], n[enc]], "record": ["key:" + n[dec], "key:" + n[enc]]})
    if req["webhook"]["wanted"]:
        m.append({"guide": "Step 6", "what": f"Create the agency webhook in the portal (zone {req['zone']}) with the URL "
                  "from the form and the password from the form export, then record its ID",
                  "values": [n["webhook_agency"], req["webhook"]["url"]], "record": ["webhook:" + n["webhook_agency"]]})
    gobiz_hooks = [n["webhook_notification"]] + ([n["webhook_consumer"]] if req["directions"]["agency_to_gobiz"]["enabled"] else [])
    m.append({"guide": "Step 7a", "what": "Look up the IDs of the GoBiz webhooks in the portal and record them",
              "values": gobiz_hooks, "record": ["webhook:" + h for h in gobiz_hooks]})
    m.append({"guide": "Step 8", "what": "Test the connection and a file transfer with the agency", "values": []})
    m.append({"guide": "Step 9", "what": "Add the job settings (cft_onboard.py config) and the KMS-encrypted values "
              "(molb-util onboarding tool); open the merge request", "values": []})
    m.append({"guide": "Step 10", "what": "Pass the account details to the agency in a password-protected zip", "values": []})
    return m


def short_settings(s) -> str:
    b = s["body"]
    if s["kind"] == "app":
        bits = [b["appZone"], b["appType"]] + ([b["sftpClientAuth"]] if "sftpClientAuth" in b else [])
        return ", ".join(bits)
    pc = b.get("policyConfig", {})
    bits = ["encrypted (PGP, Binary)" if "senderDecrypt" in pc else "not encrypted",
            f"{len(b['webhooks'])} webhook(s)", f"{b['metadata']['sender_agency']} to {b['metadata']['receiver_agency']}"]
    if "allowedFileExt" in pc:
        bits.append(f"extensions {pc['allowedFileExt']}")
    return ", ".join(bits)


def plan_markdown(req, plan) -> str:
    lines = [f"# CFT onboarding plan: {req['agency']['name']} ({req['agency']['code']}) on {req['env']}", "",
             f"Form response `{req['source']['response_id']}` ({req['source']['timestamp']}) · "
             f"{req['protocol']} · {req['zone_label']} → {req['zone']}"
             + (f" · team `{req['team']}`" if req["team"] else ""), "",
             "## CFT calls (each needs your yes)", "",
             "| # | Create | Name | Settings | Waits for | Guide |", "|---|---|---|---|---|---|"]
    for s in plan["steps"]:
        waits = "⛔ " + s["blocked"] if s.get("blocked") else ", ".join(f"`{r}`" for r in s["needs"]) or "—"
        lines.append(f"| {s['id']} | {s['kind']} | `{s['name']}` | {short_settings(s)} | {waits} | {s['guide']} |")
    lines += ["", "## Steps for a person", ""]
    for i, m in enumerate(plan["manual"], 1):
        vals = "; ".join(f"`{v}`" for v in m["values"])
        lines.append(f"{i}. **{m['guide']}** — {m['what']}" + (f": {vals}" if vals else ""))
    if any("senderDecrypt" in s["body"].get("policyConfig", {}) for s in plan["steps"]):
        lines += ["", "> Encrypted workflows set `sensitive=yes`, `scanbypass=no` so CFT accepts the key settings "
                  "(API spec; the guide does not mention it). Check the first created workflow in the portal."]
    if req["webhook"]["wanted"]:
        lines += ["", f"> Webhook password: {WEBHOOK_PASSWORD_NOTE}."]
    for note in req["notes"]:
        lines.append(f"- note: {note}")
    return "\n".join(lines) + "\n"


def load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError) as e:
        die(f"cannot read {path}: {e}")


def cmd_plan(a):
    req = load_json(Path(a.request))
    if req.get("schema") != SCHEMA:
        die(f"{a.request}: not a request.json from 'check' (schema {SCHEMA})")
    plan = build_plan(req)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "run-plan.json").write_text(json.dumps(plan, indent=2) + "\n")
    (out / "run-plan.md").write_text(plan_markdown(req, plan))
    blocked = sum(1 for s in plan["steps"] if s.get("blocked"))
    print(f"OK: {len(plan['steps'])} CFT call(s) ({blocked} blocked), {len(plan['manual'])} step(s) for a person "
          f"-> {out / 'run-plan.md'}")


# ---------------------------------------------------------------- cli

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("check", help="check one form response -> request.json")
    p.add_argument("csv")
    p.add_argument("--env", required=True, help="staging | prod (must match the form)")
    p.add_argument("--out", required=True, help="run folder")
    p.add_argument("--team", help="team name for a multi-team agency (the form has no team field)")
    p.add_argument("--env-label", help="env part of the names (default: --env), for example stg to stay within 24")
    p.add_argument("--gobiz-ssh-pub", help="GoBiz SSH public key file from guide Step 2")
    p.add_argument("--response-id", help="pick one response when the export holds several")
    p.add_argument("--allow-test", action="store_true", help="accept the TEST agency (proof of concept only)")
    p.set_defaults(fn=cmd_check)

    p = sub.add_parser("plan", help="request.json -> run-plan.json + run-plan.md")
    p.add_argument("request")
    p.add_argument("--out", required=True)
    p.set_defaults(fn=cmd_plan)

    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
