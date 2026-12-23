#!/usr/bin/env python3
"""CFT agency onboarding: FormSG export -> checked request -> call plan (offline; no network).

Subcommands (problems -> one `field: reason` line each on stderr; exit 0 ok · 1 usage/IO error · 2 problems):
  check <csv> --env staging|prod --out DIR [--team T] [--env-label L] [--gobiz-ssh-pub FILE]
              [--gobiz-pgp-pub FILE] [--response-id ID] [--allow-test]
        Reads ONE response of the "CFT onboarding" FormSG export, checks it and writes DIR/request.json.
        Nothing is written when any problem is found.
  plan  <DIR/request.json> --out DIR
        Builds the CFT calls in the guide's order and names (GoBiz app, agency app, PGP keys, workflows) plus
        the steps left for a person, merged into one ordered list that says who does each
        (agent / person) -> DIR/run-plan.json + DIR/run-plan.md. Uses DIR/reconcile.json when there is one.
  record <DIR> --name NAME --id ID [--kind app|workflow|key|webhook]
        Records an ID made by a person in the portal (webhooks; an app, key or workflow already there) into DIR/ids.json,
        then refreshes the progress in DIR/run-plan.md.
  status <DIR> [--brief]
        Where the run is: every plan row with its status (done, now, ready, waiting for which rows, blocked) and
        what it still needs, plus a Done / Now / Also ready / Waiting / Blocked summary -> stdout + DIR/run-plan.md.
        --brief: the summary and the forms to do now only (no plan table).
  done <DIR> --row N [--skip --note TEXT] [--undo]
        Marks a person's step that has no ID to record (test, merge request, hand-over, portal edit) as done or
        skipped -> DIR/progress.json. Rows with IDs are done by `record` or a create only.
  reconcile <DIR> [--answer QUESTION=OPTION]... [--set agency_app|gobiz_to_agency|agency_to_gobiz|agency_key=NAME]...
              [--repo MONOREPO [--repo-ref REF]]
        The agency already has applications/workflows in CFT: compares the reads saved by `cft_call.py read-app|
        read-workflow` (DIR/existing/) with the form -> change type (new-agency, new-team, update, already-onboarded),
        a question with options and side effects for each difference (protocol or zone change: replace the channel
        or keep both; direction, encryption, key rotation, webhooks), what is reused (recorded into ids.json, source
        "existing"), the job settings already
        in the repo (names only) and the suggested next steps -> DIR/reconcile.json + DIR/reconcile.md; then rewrites
        the plan. Answers are kept: re-run with the next --answer until no question is open.
  config <DIR> --out OUT
        Ready-to-paste job settings (guide Step 9) for the send and receive jobs + Terragrunt variable names.
  apply <DIR> --repo WORKTREE [--base origin/master] [--jira KEY]
        Puts the job settings into a molb-monorepo worktree on a new branch (refused on master/main or with other
        changes): adds only what is missing (the folder under the agency's block, or the whole block), re-reads
        it, checks the YAML parses and the Terragrunt variables are set -> DIR/job-config/apply.json + a draft
        commit-message.txt + mr-description.md. Exit 3: Terragrunt values missing (not ready to commit).
  mr <DIR> --url MR_URL [--branch B] [--commit SHA]
        Records the job settings merge request on the Step 9 row (🔀 merge request open until `done`).
  deploy-check --repo MONOREPO --image IMAGE [--job send|receive] [--base origin/master]
        Before a deploy: is the image now running in the env (tag ends with its commit) on the base branch? Exit 4:
        it holds someone's unmerged changes to the job, which the deploy would remove (listed).
  report <DIR> --out FILE [--config OUT]
        Run report: request summary, call results and IDs, steps left for a person, the evidence log
        (DIR/evidence/evidence.json, cft_evidence.py), where secrets are, next actions.

Never copied into any output: the webhook password and the contact email from the form.
Source of the names and settings: Confluence "CFT: Guide for Devs" (Steps 1-10) and the CFT Admin API spec 1.0.0
(references/cft-admin-apis.yaml).
"""
from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import ipaddress
import json
import re
import struct
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = 1
MAX_ID_LEN = 24          # CFT workflow vanity ID / folder name limit (guide Step 7, API spec 8-24)
MIN_ID_LEN = 8
ENVS = {"staging": "staging", "stg": "staging", "prod": "prod", "production": "prod"}
FORM_ENVS = {"staging": "staging", "production": "prod"}
TEST_AGENCY = "TEST"
ENV_TITLE = {"staging": "Staging", "prod": "Production"}   # guide Step 5b GoBiz PGP key name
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
HTTPS_HOST = {"Internet": "https://api.cft.stack.gov.sg", "Intranet": "https://api.in.cft.stack.gov.sg"}  # Step 4.2
SFTP_HOST = "sftp-pw.cft.stack.gov.sg"                         # guide Steps 3 and 8.1
PORTAL = "https://portal.cft.stack.gov.sg"
PGP_GUIDE = "https://developer.gobusiness.io/docs/guides/file-transfers/pgp-encryption/create-key-pair"
ZIP_PASSWORD_CMD = "openssl rand 1000 | LC_ALL=C tr -dc 'a-zA-Z0-9' | head -c10 | tee >(pbcopy)"   # Step 10
AGENCY_SSH = ("ssh-rsa",)                  # guide Step 4.1
GOBIZ_SSH = ("ssh-ed25519", "ssh-rsa")     # molb-util generate-gobiz-ssh-key makes ed25519
# CFT Admin API spec 1.0.0 (references/cft-admin-apis.yaml)
KEY_REMINDER = {"value": 1, "unit": "MONTH"}                   # guide Step 5: Rotation Reminder 1 Month(s)
WEBHOOK_URL_MAX = 200
WEBHOOK_PASSWORD_LEN = (8, 50)                                 # the HMAC-SHA256 key of x-cft-signature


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


def normalize_ssh_key(raw: str, types: tuple = None):
    """Return (one-line '<type> <base64>', None) or (None, reason). Converts the SSH2 block format (guide Step 4.1).

    types: accepted key types; default AGENCY_SSH (guide 4.1: ssh-rsa). The GoBiz key (molb-util Step 2) is ed25519."""
    types = types or AGENCY_SSH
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
        kind = _ssh_blob_type(b64)
        if kind not in types:
            return None, f"SSH2 block does not hold a valid {' or '.join(types)} key"
        return f"{kind} {b64}", None
    parts = text.split()
    if len(parts) < 2 or parts[0] not in types:
        return None, f"must be one line in '{types[0]} AAAA...' form" + (" (CFT guide Step 4.1)" if types == AGENCY_SSH else "")
    if _ssh_blob_type(parts[1]) != parts[0]:
        return None, f"{parts[0]} key data is not valid"
    return f"{parts[0]} {parts[1]}", None


PGP_BEGIN, PGP_END = "-----BEGIN PGP PUBLIC KEY BLOCK-----", "-----END PGP PUBLIC KEY BLOCK-----"


def _pgp_data(text: str) -> bytes:
    inner = text[len(PGP_BEGIN):-len(PGP_END)].strip().splitlines()
    body = [ln.strip() for ln in inner if ln.strip() and ":" not in ln and not ln.strip().startswith("=")]
    return base64.b64decode("".join(body), validate=True)


def _packets(data: bytes):
    """(tag, body) of each OpenPGP packet in turn (RFC 4880 4.2); the last body is None when its length runs past
    the data or is one this parser does not follow (partial or indeterminate: never used by key packets)."""
    off = 0
    while off < len(data) and data[off] & 0x80:
        b = data[off]
        if b & 0x40:                                      # new format
            tag, l1 = b & 0x3F, data[off + 1] if off + 1 < len(data) else 0
            if l1 < 192:
                size, hdr = l1, 2
            elif l1 < 224:
                size, hdr = ((l1 - 192) << 8) + (data[off + 2] if off + 2 < len(data) else 0) + 192, 3
            elif l1 == 255:
                size, hdr = int.from_bytes(data[off + 2:off + 6], "big"), 6
            else:
                yield tag, None
                return
        else:                                             # old format
            tag, n = (b >> 2) & 0x0F, {0: 1, 1: 2, 2: 4}.get(b & 3)
            if n is None:
                yield tag, None
                return
            size, hdr = int.from_bytes(data[off + 1:off + 1 + n], "big"), 1 + n
        if off + hdr + size > len(data):
            yield tag, None
            return
        yield tag, data[off + hdr:off + hdr + size]
        off += hdr + size


def _first_packet(data: bytes):
    """(tag, body) of the first OpenPGP packet; body is None when the length runs past the data."""
    return next(_packets(data), (None, None))


def _subpackets(area: bytes):
    """(type, data) of each signature subpacket (RFC 4880 5.2.3.1); the critical bit is dropped."""
    off = 0
    while off < len(area):
        l1 = area[off]
        if l1 < 192:
            size, hdr = l1, 1
        elif l1 < 255:
            size, hdr = ((l1 - 192) << 8) + (area[off + 1] if off + 1 < len(area) else 0) + 192, 2
        else:
            size, hdr = int.from_bytes(area[off + 1:off + 5], "big"), 5
        if size < 1 or off + hdr + size > len(area):
            return
        yield area[off + hdr] & 0x7F, area[off + hdr + 1:off + hdr + size]
        off += hdr + size


SELF_SIGS = (0x10, 0x11, 0x12, 0x13, 0x1F)                 # user ID certifications + direct-key signature


def pgp_key_info(armored: str) -> dict:
    """{key_id, created, expires} of a v4 public key ({} when unreadable). Dates are YYYY-MM-DD (UTC); expires is
    None for a key without expiry. The expiry is the key expiration time (subpacket 9) of the newest
    self-signature before the first subkey, counted from the key's creation (RFC 4880 5.2.3.6)."""
    try:
        packets = list(_packets(_pgp_data(armored)))
    except Exception:
        return {}
    if not packets or packets[0][0] != 6 or not packets[0][1] or packets[0][1][0] != 4:
        return {}
    body = packets[0][1]
    fpr = hashlib.sha1(b"\x99" + len(body).to_bytes(2, "big") + body).digest()
    created = int.from_bytes(body[1:5], "big")
    newest = None                                         # (signature time, expiry seconds; 0 = none)
    for tag, sig in packets[1:]:
        if tag == 14:                                     # subkey: its binding does not set the primary's expiry
            break
        if tag != 2 or not sig or len(sig) < 6 or sig[0] != 4 or sig[1] not in SELF_SIGS:
            continue
        hl = int.from_bytes(sig[4:6], "big")
        ul = int.from_bytes(sig[6 + hl:8 + hl], "big")
        sub = dict(reversed(list(_subpackets(sig[6:6 + hl]))))
        for t, d in _subpackets(sig[8 + hl:8 + hl + ul]):
            if t in (16, 33):                             # issuer key ID / fingerprint may sit unhashed
                sub.setdefault(t, d)
        if sub.get(16, fpr[-8:]) != fpr[-8:] or (33 in sub and sub[33][1:] != fpr):
            continue                                      # someone else's certification
        when = int.from_bytes(sub.get(2, b"\0\0\0\0"), "big")
        if newest is None or when >= newest[0]:
            newest = (when, int.from_bytes(sub[9], "big") if 9 in sub else 0)
    day = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d")
    life = newest[1] if newest else 0
    return {"key_id": fpr.hex().upper()[-16:], "created": day(created), "expires": day(created + life) if life else None}


def pgp_key_id(armored: str):
    """PGP key ID (last 16 hex of the v4 fingerprint, what `gpg --import` prints; guide Appendix) or None."""
    return pgp_key_info(armored).get("key_id")


def add_months(day: str, months: int) -> str:
    """YYYY-MM-DD plus whole months; the day is cut to the month's last day (29 Feb + 12 months → 28 Feb)."""
    d = datetime.strptime(day, "%Y-%m-%d")
    y, m = divmod(d.month - 1 + months, 12)
    y, m = d.year + y, m + 1
    last = [31, 29 if y % 4 == 0 and (y % 100 or y % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]
    return f"{y:04d}-{m:02d}-{min(d.day, last):02d}"


def today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def pgp_expiry_problem(field: str, info: dict, today_: str):
    """A key CFT cannot hold: expired, or expiring before the 1-month rotation reminder could be after today
    (spec: the reminder date must be after the key's creation in CFT and before Rotate By)."""
    exp = info.get("expires")
    if not exp:
        return None
    if exp <= today_:
        return f"{field}: the key expired on {exp}; ask for a current key"
    if exp <= add_months(today_, KEY_REMINDER["value"]):
        return (f"{field}: the key expires on {exp}, within a month: CFT's rotation reminder (1 month before Rotate "
                "By) would fall before today; ask for a key that is valid longer")
    return None


def check_pgp_public_key(raw: str):
    """Return (armored key, None) or (None, reason)."""
    text = raw.strip().lstrip("'").strip().replace("\r\n", "\n")
    if "PRIVATE KEY" in text.upper():
        return None, "this is a private key; only a public key is accepted"
    if not (text.startswith(PGP_BEGIN) and text.endswith(PGP_END)):
        return None, "must be an armored PGP public key block (BEGIN/END PGP PUBLIC KEY BLOCK)"
    try:
        data = _pgp_data(text)
    except Exception:
        return None, "PGP key data is not valid base64"
    tag, _ = _first_packet(data)
    if tag is None:
        return None, "PGP key data is not an OpenPGP packet"
    if tag != 6:
        return None, "PGP block does not start with a public key packet"
    return text, None


# ---------------------------------------------------------------- naming

def names(code: str, team, env_label: str, env: str) -> dict:
    """Guide names. env_label (may be shortened, e.g. stg) only shapes workflow names, which CFT limits to 24
    characters; webhooks keep the real env because the GoBiz ones already exist under that name."""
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
        "key_tag_gobiz_to_agency": f"gobiz-to-{agency}",                         # Step 5a KEY 1 tag
        "key_tag_gobiz_to_slug": f"gobiz-to-{slug}",                            # Step 5a KEY 2 tag
        "key_tag_agency_to_gobiz": f"{agency}-to-gobiz",                        # Step 5b KEY 3 + 4 tag
        "gobiz_pgp_key_name": f"GoBusiness {ENV_TITLE[env]} for file transfers from {agency} via cft",  # Step 5b KEY 4
        "webhook_notification": f"{env}-cft-notification-service",             # Step 7a
        "webhook_consumer": f"{env}-cft-webhook-consumer",                     # Step 7a
        "webhook_agency": f"{slug}-{env}-webhook",                             # Step 6
    }


# ---------------------------------------------------------------- check

def build_request(csv_path: Path, env: str, team, env_label, gobiz_ssh_pub, response_id, allow_test,
                  gobiz_pgp_pub=None) -> dict:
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
            else:
                why = pgp_expiry_problem("pgp_public_key", pgp_key_info(pgp), today())
                if why:
                    p.append(why)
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
        elif len(webhook_url) > WEBHOOK_URL_MAX:
            p.append(f"webhook_url: {len(webhook_url)} characters; CFT allows {WEBHOOK_URL_MAX}")
        pw_len = len(cell(row, idx, "webhook_password"))     # length only: the value is never copied or shown
        if not pw_len:
            p.append("webhook_password: required when webhook = Yes (the portal asks for it)")
        elif not WEBHOOK_PASSWORD_LEN[0] <= pw_len <= WEBHOOK_PASSWORD_LEN[1]:
            p.append(f"webhook_password: must be {WEBHOOK_PASSWORD_LEN[0]}-{WEBHOOK_PASSWORD_LEN[1]} characters "
                     f"(CFT rule); the form's has {pw_len} — ask the agency for another")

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
            gobiz_ssh, why = normalize_ssh_key(Path(gobiz_ssh_pub).read_text(), GOBIZ_SSH)
        except OSError as e:
            why = f"cannot read file ({e.strerror})"
        if why:
            p.append(f"gobiz_ssh_pub: {why}")

    gobiz_pgp = None
    if gobiz_pgp_pub:
        try:
            gobiz_pgp, why = check_pgp_public_key(Path(gobiz_pgp_pub).read_text())
        except OSError as e:
            why = f"cannot read file ({e.strerror})"
        why = why or pgp_expiry_problem("gobiz_pgp_pub", pgp_key_info(gobiz_pgp), today())
        if why:
            p.append(why if why.startswith("gobiz_pgp_pub:") else f"gobiz_pgp_pub: {why}")
        elif not directions["agency_to_gobiz"]["encrypted"]:
            notes.append("gobiz_pgp_pub: given but agency to GoBiz encryption is not requested; not used")
            gobiz_pgp = None

    status = cell(row, idx, "download_status")
    if status and not status.lower().startswith("success"):
        notes.append("download_status: the export reports a download problem for this response")

    n = names(code or "x", team, env_label, env)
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
        "agency_pgp_key_id": pgp_key_id(pgp) if pgp else None,
        "agency_pgp_expires": pgp_key_info(pgp).get("expires") if pgp else None,
        "gobiz_ssh_public_key": gobiz_ssh,
        "gobiz_pgp_public_key": gobiz_pgp,
        "gobiz_pgp_key_id": pgp_key_id(gobiz_pgp) if gobiz_pgp else None,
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
        req = build_request(Path(a.csv), env, a.team, a.env_label, a.gobiz_ssh_pub, a.response_id, a.allow_test,
                            a.gobiz_pgp_pub)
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


GOBIZ_PGP_BLOCKED = ("GoBiz PGP public key not given (guide Step 5b); generate the key pair, then re-run check with "
                     "--gobiz-pgp-pub, or record the existing key's ID if this agency already has one")


def key_steps(req, n) -> list:
    """Guide Step 5a/5b PGP keys as Admin API creates (spec: a Sender key's pair is made by CFT, which also sets
    Rotate By to 1 year; a Receiver key takes our public key and a Rotate By date). KEY 1 and KEY 3: Sender;
    KEY 2: the agency's key from the form; KEY 4: the GoBiz key from `check --gobiz-pgp-pub`."""
    out = []

    def step(name, guide, key_type, tags, pub=None, expires=None, blocked=None):
        body = {"keyName": name, "keyType": key_type, "encryptionStandard": "PGP",
                "rotationReminder": dict(KEY_REMINDER), "keyTags": [t for t in tags if t]}
        if key_type == "RECEIVER":
            body.update(publicKey=pub, rotateBy=expires or add_months(today(), 12))
        s = {"name": name, "kind": "key", "op": "create-key", "guide": guide, "body": body}
        if blocked:
            s["blocked"] = blocked
        return s

    if req["directions"]["gobiz_to_agency"]["encrypted"]:
        out.append(step(n["key_gobiz_to_agency_decrypt"], "Step 5a", "SENDER", [n["key_tag_gobiz_to_agency"]]))
        out.append(step(n["key_gobiz_to_agency_encrypt"], "Step 5a", "RECEIVER",
                        [n["key_tag_gobiz_to_slug"], req.get("agency_pgp_key_id")],
                        req["agency_pgp_public_key"], req.get("agency_pgp_expires")))
    if req["directions"]["agency_to_gobiz"]["encrypted"]:
        tag, gobiz = n["key_tag_agency_to_gobiz"], req.get("gobiz_pgp_public_key")
        out.append(step(n["key_agency_to_gobiz_decrypt"], "Step 5b", "SENDER", [tag]))
        out.append(step(n["key_agency_to_gobiz_encrypt"], "Step 5b", "RECEIVER", [tag, req.get("gobiz_pgp_key_id")],
                        gobiz, None, None if gobiz else GOBIZ_PGP_BLOCKED))
    return out


def build_plan(req: dict, rec=None) -> dict:
    """CFT calls + steps for a person. With reconcile.json: names chosen there, items already in CFT are reused
    (no call), and every create waits while a reconcile question is open or the run is stopped."""
    n = names_for(req, rec)
    dec = (rec or {}).get("decisions") or {}
    have = dec.get("records") or {}
    hold = (f"reconcile stopped the run: {dec['stopped']}" if dec.get("stopped") else
            "answer the reconcile question(s) first: " + ", ".join(rec["pending"]) if rec and rec.get("pending") else None)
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
    steps += key_steps(req, n)
    for direction in ("gobiz_to_agency", "agency_to_gobiz"):
        if req["directions"][direction]["enabled"]:
            steps.append(workflow_step(req, n, direction))

    for s in steps:
        own = f"{s['kind']}:{s['name']}"
        if own in have:
            s["existing"] = have[own]
            s.pop("blocked", None)
        elif hold:
            s["blocked"] = hold
    # A key is created only for a workflow this plan still creates (a reused second-channel workflow has its keys)
    used = {r for s in steps if s["kind"] == "workflow" and not s.get("existing") for r in find_refs(s["body"])}
    steps = [s for s in steps if s["kind"] != "key" or s.get("existing") or f"key:{s['name']}" in used]
    produced = {f"{s['kind']}:{s['name']}" for s in steps}
    for i, s in enumerate(steps, 1):
        s["id"] = i
        refs = set() if s.get("existing") else set(find_refs(s["body"]))
        s["needs"] = sorted(r for r in refs if r not in produced)   # recorded by a person (webhooks, ...)
        s["after"] = sorted(r for r in refs if r in produced)       # made by an earlier call of this plan
    for s in steps:
        s["forms"] = call_forms(req, s, n)
    manual = manual_steps(req, n, dec, steps)
    return {"schema": SCHEMA, "env": req["env"], "agency": req["agency"], "team": req["team"],
            "steps": steps, "manual": manual, "order": plan_order(steps, manual)}


# ---------------------------------------------------------------- portal forms (guide field labels and values)
# Each step carries the portal page, the fields to fill with their values (labels as in the guide) and what to do
# after Submit. A value may hold «id:kind:name»: replaced by the recorded ID when the plan is shown.

RECORD_THEN = "Open the new item and copy its ID (26 characters) → give it to me (I run `record`)"


def portal_at(env: str, menu: str, button: str = "") -> str:
    return f"CFT portal ({PORTAL}) → {menu} → Project Selection: the {env} project" + (f" → {button}" if button else "")


def form(title, where, fields=(), steps=(), record=None) -> dict:
    f = {"title": title, "where": where, "fields": [list(x) for x in fields], "steps": list(steps)}
    if record:
        f["record"] = record
    return f


def agency_key_file(k2: str) -> str:
    """The agency's PGP public key from the form, written by `plan` for pasting into KEY 2 (public, not a secret)."""
    return f"portal/{k2}.asc"


WEBHOOK_BY_PERSON = ("A person, not the Admin API: the webhook password is long-lived and the proof-of-concept call "
                     "runner puts the request into the ECS Exec command, which the cloud audit log records")
READ_CHECK = "Optional check: `cft_call.py --env {env} --run <run> read-webhook <ID>` shows its name, URL and zone"


def webhook_form(req, n) -> dict:
    name = n["webhook_agency"]
    return form(f"Webhook `{name}`", portal_at(req["env"], "Webhooks", "Create Webhook"),
                [("Webhook Name", f"`{name}`"), ("Webhook URL", f"`{req['webhook']['url']}`"),
                 ("Password", f"the webhook password from the form export — {WEBHOOK_PASSWORD_NOTE}"),
                 ("Zone", f"{req['zone']} (same as the agency application)")],
                [WEBHOOK_BY_PERSON, "Submit", RECORD_THEN, READ_CHECK.format(env=req["env"])], "webhook:" + name)


def lookup_form(req, name) -> dict:
    return form(f"Webhook `{name}` (GoBiz, already in CFT)", portal_at(req["env"], "Webhooks"),
                [("Find", f"`{name}`")], ["Open it and copy its ID → give it to me (I run `record`)",
                                          READ_CHECK.format(env=req["env"])], "webhook:" + name)


def agent_test_offer(req, job, secrets, does):
    """Step 8 line: the agent may run the test, but it decrypts job credentials, so only after the user's
    explicit permission (auto mode blocks credential decryption without it). Staging only; None in production."""
    env, code = req["env"], req["agency"]["code"]
    if env == "production":
        return None
    names = ", ".join(f"`{s}`" for s in secrets)
    return (f"🤖 I can do this test for you ({env} only), but it decrypts job credentials, so I need your explicit "
            f"permission first. Say: «yes, decrypt the {code} {env} credentials for the Step 8 test». With it I "
            f"KMS-decrypt {names} from `{JOBS[job]}` {env} Terragrunt into 0600 files under `$TMPDIR` (never printed, "
            f"never in the workspace), {does}, then delete the files. The portal Logs and the agency's check stay with you")


def test_forms(req, n) -> list:
    env, code = req["env"], req["agency"]["code"]
    lo, out = code.lower(), []
    login = [f"MOLB_INTERNET_CFT_{code}_PRIVATE_KEY", f"MOLB_INTERNET_CFT_{code}_PASSWORD"]
    connect = (f"Connect as `{n['gobiz_app']}`: `sftp -i ~/.ssh/{lo}.{env}.private «id:app:{n['gobiz_app']}»@{SFTP_HOST}` "
               f"(username = the GoBiz app's ID; `chmod 0600` the key; no key file → decrypt "
               f"`MOLB_INTERNET_CFT_{code}_PRIVATE_KEY`, and the password `MOLB_INTERNET_CFT_{code}_PASSWORD`, from the "
               "job settings); you should see the workflow folders")
    g2a, a2g = req["directions"]["gobiz_to_agency"], req["directions"]["agency_to_gobiz"]
    if g2a["enabled"]:
        f, test = n["gobiz_to_agency"], f"test-{n['agency_app']}-{env}.pdf" + (".pgp" if g2a["encrypted"] else "")
        offer = agent_test_offer(req, "send", login + ([f"MOLB_PGP_FILE_ENCRYPTION_{code}_PUBLIC_KEY_BASE64"]
                                                         if g2a["encrypted"] else []),
                                 f"encrypt and upload `{test}` to `{f}` and list the folder")
        out.append(form(f"Step 8.2 — GoBiz to agency (`{f}`)", "your terminal, then the CFT portal", steps=[
            *([offer] if offer else []),
            connect,
            *([f"Encrypt the guide's test.pdf with KEY 1's public key: `gpg --import keys/"
               f"{n['key_gobiz_to_agency_decrypt']}.asc` (saved by its create; else copy it from the portal and "
               "`pbpaste | gpg --import -`), then "
               f"`gpg --encrypt -r <KEY 1 PGP key ID> --output {test} test.pdf`"] if g2a["encrypted"] else []),
            f"`cd {f}` then `put {test}`; check the upload message",
            f"{portal_at(env, 'Logs')} → Filter Workflows by → Workflow Name `{f}` → find `{test}` and its status",
            *(["Ask the agency to confirm their webhook received the CFT calls"] if req["webhook"]["wanted"] else []),
            *([f"The agency downloads the file over HTTPS ({HTTPS_HOST[req['zone']]}) with the credentials of Step 10"]
              if req["protocol"] == "HTTPS" else [])]))
    if a2g["enabled"]:
        f = n["agency_to_gobiz"]
        offer = agent_test_offer(req, "receive", login + ([f"MOLB_SFTP_PGP_FILE_ENCRYPTION_{code}_RECEIVER_PRIVATE_KEY_BASE64"]
                                                            if a2g["encrypted"] else []),
                                 f"download the agency's file from `{f}`" + (" and decrypt it" if a2g["encrypted"] else ""))
        out.append(form(f"Step 8.3 — agency to GoBiz (`{f}`)", "your terminal", steps=[
            f"Ask the agency to upload a test file to `{f}`", *([offer] if offer else []), connect,
            f"`cd {f}` then `get <filename>`",
            *([f"Decrypt: import the GoBiz private key (`MOLB_SFTP_PGP_FILE_ENCRYPTION_{code}_RECEIVER_PRIVATE_KEY_BASE64`, "
               "decrypted) with `pbpaste | base64 -d | gpg --import -`, then `gpg --decrypt <filename> > <filename>.pdf`"]
              if a2g["encrypted"] else [])]))
    return out


def test_checks(req, n) -> list:
    """What makes the Step 8 test fully verified, one check per fact, per direction: who does it, whether it can be
    done before the hand-over (Step 10) or needs the agency's account details from it, and how to get its evidence.
    Evidence proves a check when it covers it (`cft_evidence.py render|blur --covers KEY`) with verdict pass."""
    env, out = req["env"], []
    g2a, a2g = req["directions"]["gobiz_to_agency"], req["directions"]["agency_to_gobiz"]
    via = (f"over HTTPS ({HTTPS_HOST[req['zone']]}) with the Client Id and Client Secret from the hand-over zip"
           if req["protocol"] == "HTTPS" else f"over SFTP ({SFTP_HOST}) as `{n['agency_app']}` with its own key")
    agency_says = ("After the hand-over the agency confirms it on the card (a reply or its screenshot) → give me the "
                   "screenshot: I blur it and log it (`cft_evidence.py blur … --covers {key}`)")

    def logs(f, enc, key):
        return (f"{portal_at(env, 'Logs')} → Filter Workflows by → Workflow Name `{f}` → the test file's row shows "
                "File Status `FileClean`" + (", Decrypt Status `Success` and Encrypt Status `Success`" if enc else "")
                + " → screenshot the table with the filter on (no other agency's files) → give it to me: I blur it "
                f"and log it (`cft_evidence.py blur … --covers {key}`)")

    def add(key, what, who, before, how):
        out.append({"key": key, "what": what, "who": who, "before_handover": before, "how": how.format(key=key)})

    if g2a["enabled"]:
        f, enc = n["gobiz_to_agency"], g2a["encrypted"]
        add("g2a-upload", f"GoBiz uploads a test file{' encrypted to KEY 1' if enc else ''} to `{f}` as "
            f"`{n['gobiz_app']}`", "🤖 agent (your permission) or 👤 you", True,
            f"Step 8.2 in the terminal: `put` the test file in `{f}`, then `ls` shows it → the agent's capture "
            "(`cft_evidence.py capture` → `render … --covers {key}`), or your terminal screenshot (`blur … --covers {key}`)")
        add("g2a-cft-logs", "CFT received and processed it: File Status FileClean"
            + (", decrypted with KEY 1 and encrypted with the agency's key" if enc else ""), "👤 you", True,
            logs(f, enc, "{key}"))
        if req["webhook"]["wanted"]:
            add("g2a-webhook", "The agency's webhook got CFT's call for the test file", "🏢 agency", False, agency_says)
        add("g2a-agency-download", f"The agency downloads the test file from `{f}` {via}"
            + (" and decrypts it with its own key" if enc else ""), "🏢 agency", False, agency_says)
    if a2g["enabled"]:
        f, enc = n["agency_to_gobiz"], a2g["encrypted"]
        add("a2g-agency-upload", f"The agency uploads a test file to `{f}` {via}", "🏢 agency", False, agency_says)
        add("a2g-cft-logs", "CFT received and processed it: File Status FileClean", "👤 you", False, logs(f, enc, "{key}"))
        add("a2g-gobiz-download", f"GoBiz downloads it from `{f}` as `{n['gobiz_app']}`"
            + (" and decrypts it with the GoBiz key" if enc else ""), "🤖 agent (your permission) or 👤 you", False,
            f"Step 8.3 in the terminal: `get` the file from `{f}` → the agent's capture (`render … --covers {{key}}`) "
            "or your terminal screenshot (`blur … --covers {key}`)")
    return out


def run_checks(run: Path) -> list:
    """test_checks of a run folder (request.json + the reconcile names)."""
    req, _plan, _ids = run_files(run)
    rec = load_rec(run) if (run / "reconcile.json").exists() else None
    return test_checks(req, names_for(req, rec))


def config_form(req) -> dict:
    env = req["env"]
    return form("Job settings", "molb-monorepo (the agent opens the merge request)", steps=[
        "I check what the repo already has (`git fetch origin master`, then `cft_onboard.py reconcile <run> --repo "
        "<molb-monorepo>`, names only) and write the blocks (`cft_onboard.py config <run> --out <run>/job-config`)",
        "You give the team prefix (ws1-ws4); I make a fresh worktree off the latest `origin/master` on the new branch "
        f"`<team>/chore/<card>-<agency app>-cft-{env}` — your own checkout and branch stay untouched",
        "I add only what is missing (`cft_onboard.py apply <run> --repo <worktree> --jira <card>`): the folder under "
        "the agency's block, or the whole block; it checks the folder is in place, the YAML parses and the "
        "Terragrunt variables are set",
        f"Terragrunt values missing (apply says so, exit 3) → you run molb-util `npm run generate-terragrunt-config` "
        f"and paste the KMS values into the worktree's {env} `terragrunt.hcl` (never plain text), then I re-run apply; "
        "nothing missing → no Terragrunt change",
        "I commit, push and open the merge request (monorepo `skills/gitlab-branch-stage-push-mr`), share the link "
        "and record it (`cft_onboard.py mr <run> --url <MR URL>`)",
        f"You get it reviewed, merged and deployed to {env}, then tell me (`done --row N`); I can show the job's next "
        "transfer in OpenSearch as evidence"])


SECRET = "«secret»"      # handover_spec: the decrypted one-time secret goes here (cft_handover.py build)


def handover_spec(req, n) -> dict:
    """Guide Step 10: the credentials file, the zip, the files in it and the fields for the file (values may hold
    «id:…» refs and the SECRET marker), plus which one-time secret of secrets.enc.json fills it."""
    env, slug, app = req["env"], n["agency_app"], n["agency_app"]
    a2g = req["directions"]["agency_to_gobiz"]
    key_file = f"{req['agency']['code'].lower()}-to-gobiz-encryption-public-key.{env}.pgp.asc" if a2g["encrypted"] else None
    if req["protocol"] == "HTTPS":
        cred = f"{slug}-credentials-details.{env}.txt" if slug.endswith("-https") else f"{slug}-https-credentials-details.{env}.txt"
        zipf = cred.replace("-credentials-details", "").replace(".txt", ".zip")
        fields = [("Client Id", f"«id:app:{app}»"), ("Client Secret", SECRET), ("Hostname", HTTPS_HOST[req["zone"]]),
                  ("Upload Folder (workflowID)", n["agency_to_gobiz"] if a2g["enabled"] else "- (no agency to GoBiz)"),
                  ("Download Folder (workflowID)", n["gobiz_to_agency"]
                   if req["directions"]["gobiz_to_agency"]["enabled"] else "- (no GoBiz to agency)")]
        secret = (f"app:{app}", "clientSecret")
    else:
        cred, zipf = f"{slug}-ssh-account-details.{env}.txt", f"{slug}-sftp.{env}.zip"
        fields = [("SFTP username", f"«id:app:{app}»"), ("SFTP password", SECRET)]
        secret = (f"app:{app}", "sftpClientPassword")
    return {"cred": cred, "zip": zipf, "files": [cred] + ([key_file] if key_file else []), "key_file": key_file,
            "fields": fields, "secret": secret}


def handover_form(req, n) -> dict:
    env, app = req["env"], n["agency_app"]
    spec = handover_spec(req, n)
    cred, zipf, key_file = spec["cred"], spec["zip"], spec["key_file"]
    if req["protocol"] == "HTTPS":
        fields = [(k, "decrypt from `secrets.enc.json` into a variable (run-report.md → Secrets, `AGENCY_CLIENTSECRET`) "
                      "and write it into the file only — never into chat" if v == SECRET
                   else f"`{v}`" if k == "Client Id" or (k.endswith("(workflowID)") and not v.startswith("-"))
                   else v.replace("- (", "— (")) for k, v in spec["fields"]]
    else:
        fields = [("SFTP username and password", f"of `{app}`, noted when it was created (one-time password)")]
    offer = (f"🤖 I can do this for you: build the zip and attach it to the Jira card (`cft_handover.py build` + "
             f"`attach`). It decrypts the one-time {spec['secret'][1]} of `{app}`, so I need your explicit permission "
             f"first; the password goes to your clipboard and a 0600 file, and into the chat only if you ask")
    steps = [offer, f"Write `{cred}` with the fields above"]
    if key_file:
        k3 = n["key_agency_to_gobiz_decrypt"]
        steps.append(f"KEY 3's public key into `{key_file}`: `keys/{k3}.asc` (saved by its create; `cft_handover.py "
                     f"build` takes it by itself), else {portal_at(env, 'Keys')} → `{k3}` → copy its public key")
    steps += [f"Zip password: `{ZIP_PASSWORD_CMD}`", f"`zip -e {zipf} {' '.join(spec['files'])}`",
              "Attach the zip to the Jira card; send the password over Slack, not in Jira",
              *(["Point the agency to the CFT curl guide to test the endpoint "
                 "(https://docs.developer.tech.gov.sg/docs/cft-user-guide/integrations/testing-with-curl)"]
                if req["protocol"] == "HTTPS" else [])]
    return form(f"Hand-over zip `{zipf}`", "your machine, then Jira and Slack", fields, steps)


def call_forms(req, s, n) -> list:
    """Create rows: the portal check, then what the create sends in the portal's words (for a check by eye)."""
    env, b = req["env"], s["body"]
    menu = {"app": "Applications", "key": "Keys", "workflow": "Workflows"}[s["kind"]]
    check = form(f"Portal check `{s['name']}`", portal_at(env, menu), [("Find", f"`{s['name']}`")],
                 ["Not there → tell me \"not there — create it\" (I create it through the Admin API)",
                  "Already there → give me its ID (I read it and compare it with the form; no create)"])
    refname = lambda r: f"`{r['$ref'].split(':', 1)[1]}`"
    if s["kind"] == "app":
        f = [("Application Name", f"`{b['appName']}`"), ("Application Zone", b["appZone"]),
             ("Application Type", b["appType"])]
        if "sftpClientAuth" in b:
            f += [("SFTP Client Authentication Method", "SSH Key and Password"),
                  ("SSH Public Key", "the GoBiz key from Step 2" if b["appName"] == n["gobiz_app"]
                   else "the agency's SSH key from the form"), ("SSH Public Key (backup)", "leave blank")]
        if b.get("httpsspa") is False:
            f.append(("This is a Single-Page Application", "never tick it"))
        then = ["One-time credentials are shown once: the create keeps them encrypted in `secrets.enc.json`"]
    elif s["kind"] == "key":
        sender = b["keyType"] == "SENDER"
        f = [("Key Name", f"`{b['keyName']}`"), ("Key Type", b["keyType"].title()),
             ("Encryption Standard", b["encryptionStandard"])]
        if not sender:
            agency = b["keyName"] == n["key_gobiz_to_agency_encrypt"]
            f += [("Public Key", f"the agency's key from the form (`{agency_key_file(b['keyName'])}`)" if agency
                   else "the GoBiz key given to `check --gobiz-pgp-pub`"),
                  ("Rotate By", f"`{b['rotateBy']}`" + (" (the agency key's expiry)" if agency and
                                                         b["rotateBy"] == req.get("agency_pgp_expires") else ""))]
        else:
            f.append(("Rotate By", "set by CFT: 1 year after the create"))
        f += [("Rotation Reminder", f"{KEY_REMINDER['value']} Month(s)"),
              ("Key Tags", ", ".join(f"`{t}`" for t in b["keyTags"]))]
        then = (["CFT makes the key pair: the create saves the public key to `keys/<name>.asc` and prints its PGP "
                 "key ID", "Guide convention: add that PGP key ID as a second Key Tag in the portal (the Admin API "
                 "cannot change a key)"] if sender else [])
    else:
        md, pc = b["metadata"], b.get("policyConfig", {})
        f = [("Workflow Name", f"`{b['workflowName']}`"), ("Use Vanity ID", "ticked"),
             ("Workflow Vanity ID", f"`{b['vanityId']}`"), ("Sender Application", refname(b["senderApp"]["appId"])),
             ("Receiver Application", refname(b["receiverApp"]["appId"]))]
        if "allowedFileExt" in pc:
            f.append(("Allowed File Extensions", f"`{pc['allowedFileExt']}` (file size limit {pc['allowedFileSize']})"))
        f += [("Metadata", f"Sender Agency {md['sender_agency']}, Receiver Agency {md['receiver_agency']}, "
                           "Workflow Type Inter-agency"),
              ("Data Types", f"Structured XLSX, XLS; Others `{md['others_data_types']}`"),
              ("Workflow Description", f"`{md['description']}`")]
        if "senderDecrypt" in pc:
            f += [("Enable sender decryption", f"ticked, PGP, key {refname(pc['senderDecrypt']['keyId'])}"),
                  ("Enable receiver encryption", f"ticked, PGP, key {refname(pc['receiverEncrypt']['keyId'])}, "
                                                 "Format Binary")]
        f += [(f"Webhook {refname(h['webhookId'])}", ", ".join(h["eventSubs"])) for h in b["webhooks"]]
        then = []
    return [check, form(f"What the create sends (portal labels) — `{s['name']}`", "for a check by eye after the create",
                        f, then)]

def manual_steps(req, n, dec=None, steps=()) -> list:
    dec = dec or {}
    have = dec.get("records") or {}
    creates = {s["kind"] for s in steps if not s.get("existing")} if steps else {"workflow"}
    m = []
    if req["ip_allow_list"]["needed"]:
        m.append({"guide": "Step 1", "what": "Ask CFT to allow-list the agency's IP addresses",
                  "values": req["ip_allow_list"]["entries"]})
    if not req["gobiz_ssh_public_key"] and f"app:{n['gobiz_app']}" not in have:
        m.append({"guide": "Step 2", "what": "Generate the GoBiz SSH key pair with the molb-util onboarding tool "
                  "(npm run generate-gobiz-ssh-key), then re-run check with --gobiz-ssh-pub", "values": []})
    app_edit = dec.get("app_edit")
    if app_edit:                                             # replace the channel: same application, edited by a person
        m.append({"guide": "Step 4 (edit)", "what": f"In the CFT portal, edit application {app_edit['app']}: "
                  + "; ".join(app_edit["changes"]) + " (the Admin API cannot update applications; at the switch time "
                  f"agreed with the agency — their {app_edit['old']} connection stops then). Note the new credentials "
                  "for Step 10", "values": []})
    k4 = n["key_agency_to_gobiz_encrypt"]
    if not req.get("gobiz_pgp_public_key") and any(s["kind"] == "key" and s["name"] == k4 and not s.get("existing")
                                                   for s in steps):
        m.append({"guide": "Step 5b", "what": f"Generate the GoBiz PGP key pair ({PGP_GUIDE}): ECC (sign and "
                  f"encrypt), valid `0` (no expiry), name and comment `{n['gobiz_pgp_key_name']}`, no passphrase. Keep "
                  "the private key for the receive job settings (Step 9, KMS-encrypted), then re-run check with "
                  f"--gobiz-pgp-pub (the file of `gpg --armor --export <key ID>`) and plan, so KEY 4 `{k4}` can be "
                  "created", "values": []})
    if req["webhook"]["wanted"]:
        m.append({"guide": "Step 6", "what": f"Create the agency webhook in the portal (zone {req['zone']}) with the URL "
                  "from the form and the password from the form export, then record its ID",
                  "values": [n["webhook_agency"], req["webhook"]["url"]], "record": ["webhook:" + n["webhook_agency"]],
                  "forms": [webhook_form(req, n)]})
    if "workflow" in creates:
        gobiz_hooks = [n["webhook_notification"]] + ([n["webhook_consumer"]] if req["directions"]["agency_to_gobiz"]["enabled"] else [])
        m.append({"guide": "Step 7a", "what": "Look up the IDs of the GoBiz webhooks in the portal and record them",
                  "values": gobiz_hooks, "record": ["webhook:" + h for h in gobiz_hooks],
                  "forms": [lookup_form(req, h) for h in gobiz_hooks]})
    for e in dec.get("edits") or []:
        m.append({"guide": "Step 7 (edit)", "what": f"In the CFT portal, edit workflow `{e['workflow']}` (`{e['id']}`): "
                  + "; ".join(e["fixes"]) + " (the Admin API cannot update workflows; agree the time with the agency)",
                  "values": []})
    for x in dec.get("deactivate") or []:
        m.append({"guide": "Step 7 (deactivate)", "what": f"In the CFT portal, deactivate workflow `{x['workflow']}` "
                  f"(`{x['id']}`), then remove its folder from the {x['job']} settings", "values": []})
    m.append({"guide": "Step 8", "what": "Test the connection and a file transfer with the agency", "values": [],
              "forms": test_forms(req, n)})
    kept = [d for d in DIRS if req["directions"][d]["enabled"] and f"workflow:{n[d]}" in have]
    m.append({"guide": "Step 9", "who": "agent+person", "what": "The agent opens the job settings merge request "
              "(worktree off the latest origin/master, cft_onboard.py apply, commit, push); you add KMS values only "
              "when new ones are needed, then get it merged and deployed"
              + (f". Existing workflow folder(s) {', '.join(f'`{n[d]}`' for d in kept)} stay: if the repo already "
                 "has them (reconcile.md), nothing changes for them" if kept else ""), "values": [],
              "forms": [config_form(req)]})
    if app_edit:
        m.append({"guide": "Step 10", "what": f"Pass the new {req['app_type']} account details of {app_edit['app']} "
                  "(from the portal edit) to the agency in a password-protected zip", "values": []})
    elif f"app:{n['agency_app']}" in have:
        m.append({"guide": "Step 10", "what": "Nothing new to hand over: the agency's application is reused "
                  "(skip unless the agency asks)", "values": []})
    else:
        m.append({"guide": "Step 10", "what": "Pass the account details to the agency in a password-protected zip"
                  + (f" (second channel `{n['agency_app']}`; {dec['old_app']} stays as it is)"
                     if dec.get("channel") == "parallel" else ""), "values": [], "forms": [handover_form(req, n)]})
    for x in m:
        x.setdefault("who", "person")
    return m


def guide_key(guide: str, is_call: bool) -> tuple:
    """Sort key in guide order; a person's step goes before the call of the same step number
    (Step 7a webhook IDs before the Step 7 + 7a workflow that waits for them)."""
    g = re.match(r"Step (\d+)(\S*)", guide)
    return (int(g.group(1)), is_call, g.group(2)) if g else (99, is_call, guide)


def plan_order(steps, manual) -> list:
    """One list in execution order: CFT calls (agent, after the person checks the portal) and steps for a person."""
    rows = [(guide_key(s["guide"], True), i, {"call": s["id"], "who": "agent"}) for i, s in enumerate(steps)]
    rows += [(guide_key(m["guide"], False), i, {"manual": i, "who": m["who"]}) for i, m in enumerate(manual)]
    return [r[2] for r in sorted(rows, key=lambda r: (r[0], r[1]))]


def short_settings(s) -> str:
    b = s["body"]
    if s["kind"] == "key":
        return (f"{b['keyType'].title()}, {b['encryptionStandard']}, "
                + ("CFT makes the key pair" if b["keyType"] == "SENDER" else f"rotate by {b['rotateBy']}")
                + (f", tags {', '.join(b['keyTags'])}" if b["keyTags"] else ""))
    if s["kind"] == "app":
        bits = [b["appZone"], b["appType"]] + ([b["sftpClientAuth"]] if "sftpClientAuth" in b else [])
        return ", ".join(bits)
    pc = b.get("policyConfig", {})
    bits = ["encrypted (PGP, Binary)" if "senderDecrypt" in pc else "not encrypted",
            f"{len(b['webhooks'])} webhook(s)", f"{b['metadata']['sender_agency']} to {b['metadata']['receiver_agency']}"]
    if "allowedFileExt" in pc:
        bits.append(f"extensions {pc['allowedFileExt']}")
    return ", ".join(bits)


WHO = {"call": "👤 check portal → 🤖 create", "record": "👤 you → 🤖 records the ID",
       "person": "👤 you", "agent+person": "🤖 + 👤"}
WHO_LEGEND = ("🤖 = this command does it · 👤 = you, in the CFT portal or outside. The Admin API cannot list "
              "applications, keys or workflows, so before each create you check the portal: already there → give its ID "
              "(recorded, not created); not there → it is created after your yes.")


def plan_markdown(req, plan, ids=None, rec=None, marks=None) -> str:
    lines = [f"# CFT onboarding plan: {req['agency']['name']} ({req['agency']['code']}) on {req['env']}", "",
             f"Form response `{req['source']['response_id']}` ({req['source']['timestamp']}) · "
             f"{req['protocol']} · {req['zone_label']} → {req['zone']}"
             + (f" · team `{req['team']}`" if req["team"] else ""), ""]
    if rec:
        lines += [f"Existing setup in CFT: **{rec['change_type']}**" + (f" ({', '.join(rec['kinds'])})" if rec["kinds"] else "")
                  + " — comparison, questions and next steps in `reconcile.md`.", ""]
        if rec.get("pending"):
            lines += [f"> ⛔ No create until these are answered: {', '.join(f'`{p}`' for p in rec['pending'])}.", ""]
    lines += progress_markdown(plan, ids, marks, details="all")
    if any("senderDecrypt" in s["body"].get("policyConfig", {}) for s in plan["steps"]):
        lines += ["", "> Encrypted workflows set `sensitive=yes`, `scanbypass=no` so CFT accepts the key settings "
                  "(API spec; the guide does not mention it). Check the first created workflow in the portal."]
    if req["webhook"]["wanted"]:
        lines += ["", f"> Webhook password: {WEBHOOK_PASSWORD_NOTE}."]
    for note in req["notes"]:
        lines.append(f"- note: {note}")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- progress (where the run is: done, now, next, waiting)

PROGRESS = "progress.json"       # person steps without an ID to record, marked done or skipped by `done`
FINISHED = ("reused", "created", "recorded", "done", "skipped")
ACTIVE = ("ready", "partial", "check", "error", "mr_open")   # the first of these in plan order is "now"
STATE_TEXT = {"reused": "✅ in CFT (reused)", "created": "✅ created", "recorded": "✅ recorded", "done": "✅ done",
              "skipped": "⏭ skipped", "ready": "▶️ ready", "partial": "🔶 {k} of {t} recorded",
              "waiting": "⏳ waiting", "blocked": "⛔ blocked", "check": "⚠️ check the portal", "error": "❌ failed",
              "mr_open": "🔀 merge request open"}
WAITS_ON_CALLS = ("Step 8", "Step 9", "Step 10")     # test, job settings, hand-over wait for every create


def row_key(plan, o) -> str:
    """Stable key of a plan row: row numbers move when the plan changes, keys do not."""
    if "call" in o:
        s = next(x for x in plan["steps"] if x["id"] == o["call"])
        return f"{s['kind']}:{s['name']}"
    m = plan["manual"][o["manual"]]
    same = [i for i, x in enumerate(plan["manual"]) if x["guide"] == m["guide"]]
    return f"step:{m['guide']}" + (f"#{same.index(o['manual']) + 1}" if len(same) > 1 else "")


def load_marks(run: Path) -> dict:
    p = run / PROGRESS
    return (load_json(p).get("marks") or {}) if p.exists() else {}


def row_title(r) -> str:
    if "call" in r:
        s = r["call"]
        return f"{'Reuse' if r['state'] in ('reused', 'recorded') else 'Create'} {s['kind']} `{s['name']}`"
    m = r["manual"]
    if m.get("record"):
        return f"{m['guide']}: " + ", ".join(f"`{x.split(':', 1)[1]}`" for x in (r.get("left") or m["record"]))
    what = re.split(r" \(|; |: ", m["what"], maxsplit=1)[0]
    return f"{m['guide']}: {what if len(what) <= 70 else what[:67] + '…'}"


def progress_rows(plan, ids=None, marks=None) -> list:
    """One status per plan row, in plan order. A create waits for the rows that record the IDs it needs; the test,
    the job settings and the hand-over wait for the creates; the first active row is `now`."""
    items, marks = (ids or {}).get("items") or {}, marks or {}
    steps = {s["id"]: s for s in plan["steps"]}
    rows, owner = [], {}
    for n, o in enumerate(plan["order"], 1):
        r = {"n": n, "key": row_key(plan, o), "waits": [], "now": False}
        if "call" in o:
            r["call"] = steps[o["call"]]
            owner[r["key"]] = n
        else:
            r["manual"], r["mi"] = plan["manual"][o["manual"]], o["manual"]
            owner.update({ref: n for ref in r["manual"].get("record", [])})
        rows.append(r)
    for r in (x for x in rows if "call" in x):
        s, it = r["call"], items.get(r["key"], {})
        if s.get("existing"):
            r["state"] = "reused"
        elif it.get("id"):
            r["state"] = {"manual": "recorded", "existing": "reused"}.get(it.get("source"), "created")
        elif it.get("status") in ("unknown", "exists_in_cft"):
            r["state"] = "check"
        elif it.get("status") not in (None, ""):
            r["state"] = "error"
        elif s.get("blocked"):
            r["state"] = "blocked"
        else:
            left = [ref for ref in s["needs"] + s.get("after", []) if not items.get(ref, {}).get("id")]
            ws = {owner.get(ref, ref) for ref in left}
            r["waits"] = sorted(w for w in ws if isinstance(w, int)) + sorted(w for w in ws if isinstance(w, str))
            r["state"] = "waiting" if left else "ready"
    calls = [x for x in rows if "call" in x]
    for r in (x for x in rows if "manual" in x):
        m, recs = r["manual"], r["manual"].get("record") or []
        r["left"] = [ref for ref in recs if not items.get(ref, {}).get("id")]
        r["waits"] = [c["n"] for c in calls if m["guide"] in WAITS_ON_CALLS and c["state"] not in FINISHED]
        mark = marks.get(r["key"]) or {}
        if recs and not r["left"]:
            r["state"] = "recorded"
        elif not recs and mark.get("state") in ("done", "skipped"):
            r["state"], r["note"], r["mr"] = mark["state"], mark.get("note"), mark.get("mr")
        elif not recs and mark.get("state") == "mr_open":
            r["state"], r["mr"] = "mr_open", mark["mr"]
        elif r["waits"]:
            r["state"] = "waiting"
        else:
            r["state"] = "partial" if len(r["left"]) < len(recs) else "ready"
    now = next((r for r in rows if r["state"] in ACTIVE), None)
    if now:
        now["now"] = True
    return rows


def _rows_ref(waits) -> str:
    return ", ".join(f"#{w}" if isinstance(w, int) else f"`{w}`" for w in waits)


def still_needed(r) -> str:
    st = r["state"]
    if st in FINISHED:
        extra = "; ".join(x for x in (r.get("note"), r.get("mr") and f"merge request {r['mr']}") if x)
        return f"— ({extra})" if extra else "—"
    if st == "mr_open":
        return f"review, merge and deploy of {r['mr']}, then you tell me (`done --row N`)"
    if st == "waiting":
        return "after " + _rows_ref(r["waits"])
    if st == "blocked":
        return r["call"]["blocked"]
    if st == "check":
        return "the last create had no clear answer: look in the portal, then record its ID"
    if st == "error":
        return "CFT refused the create (run-report.md): fix the cause, then create again only after your yes"
    if "call" in r:
        return "your portal check (not there yet?), then your yes"
    if r["left"]:
        return "the ID of " + ", ".join(f"`{x.split(':', 1)[1]}`" for x in r["left"])
    return "you tell me it is done (`done --row N`)"


def fill_ids(text: str, items: dict) -> str:
    """«id:kind:name» → the recorded ID, or a placeholder until it exists."""
    def one(m):
        own = m.group(1)
        got = (items.get(own) or {}).get("id")
        return got or f"<ID of {own.split(':', 1)[1]} once it exists>"
    return re.sub(r"«id:([a-z]+:[^»]+)»", one, text)


def open_forms(r) -> list:
    """The forms still to fill for a row: a step that records IDs drops the forms of IDs already recorded."""
    fs = (r.get("call") or r.get("manual") or {}).get("forms") or []
    left = r.get("left")
    return [f for f in fs if left is None or not f.get("record") or f["record"] in left]


def forms_markdown(r, items) -> list:
    cell = lambda v: fill_ids(str(v), items).replace("|", "\\|")
    status = ("👉 now" if r["now"] else STATE_TEXT[r["state"]].split(" {")[0])
    lines = [f"### #{r['n']} · {status} · {row_title(r)}", ""]
    for f in open_forms(r):
        lines += [f"**{f['title']}** — {f['where']}", ""]
        if f["fields"]:
            lines += ["| Field | Value |", "|---|---|"] + [f"| {cell(k)} | {cell(v)} |" for k, v in f["fields"]] + [""]
        lines += [f"{i}. {fill_ids(t, items)}" for i, t in enumerate(f["steps"], 1)] + ([""] if f["steps"] else [])
    return lines


def progress_markdown(plan, ids=None, marks=None, details="active") -> list:
    """Summary, plan table and the portal forms: `active` = the rows to do now (👉 + ▶️), `all` = every row
    not finished yet (run-plan.md)."""
    rows = progress_rows(plan, ids, marks)
    items = (ids or {}).get("items") or {}
    fin = [r for r in rows if r["state"] in FINISHED]
    now = next((r for r in rows if r["now"]), None)
    ready = [r for r in rows if r["state"] in ACTIVE and not r["now"]]
    waiting = [r for r in rows if r["state"] == "waiting"]
    blocked = [r for r in rows if r["state"] == "blocked"]
    summary = [("✅ Done", fin, lambda r: " (skipped)" if r["state"] == "skipped" else ""),
               ("👉 Now", [now] if now else [], lambda r: " — " + (
                   "do it in the portal (or look it up), then give me the ID" if r.get("left")
                   else f"needs {still_needed(r)}")),
               ("▶️ Also ready (any order)", ready, lambda r: ""),
               ("⏳ Waiting", waiting, lambda r: f" (after {_rows_ref(r['waits'])})"),
               ("⛔ Blocked", blocked, lambda r: "")]
    lines = ["## Progress", "", f"**{len(fin)} of {len(rows)} steps done**"
             + ("" if now or len(fin) < len(rows) else " — all done"), "", "| | Steps |", "|---|---|"]
    for label, rs, extra in summary:
        if rs:
            lines.append(f"| {label} | " + " · ".join(f"#{r['n']} {row_title(r)}{extra(r)}" for r in rs) + " |")
    if not now and len(fin) < len(rows):
        lines.append("| 👉 Now | nothing can start: clear the blocked steps first |")
    if details != "brief":
        lines += ["", "## Plan (in order)", "", WHO_LEGEND, "",
                  "| # | Status | Who | Guide | Action | Still needed |", "|---|---|---|---|---|---|"]
    for r in (rows if details != "brief" else []):
        st = r["state"]
        text = STATE_TEXT[st].format(k=len(r.get("manual", {}).get("record", [])) - len(r.get("left", [])),
                                     t=len(r.get("manual", {}).get("record", [])))
        status = ("👉 **now** · " + text) if r["now"] else text
        if "call" in r:
            s = r["call"]
            who = "—" if st in FINISHED else WHO["call"]
            got = (items.get(r["key"]) or {}).get("id")
            action = (f"Reuse {s['kind']} `{s['name']}` (`{s['existing']}`), already in CFT" if s.get("existing")
                      else f"Reuse {s['kind']} `{s['name']}` (`{got}`), already in the portal" if st == "recorded"
                      else f"Created {s['kind']} `{s['name']}` (`{got}`)" if st == "created"
                      else f"Create {s['kind']} `{s['name']}` ({short_settings(s)})")
        else:
            m = r["manual"]
            who = "—" if st in FINISHED else WHO["record"] if m.get("record") else WHO[m["who"]]
            vals = "; ".join(f"`{v}`" for v in m["values"])
            fs = open_forms(r) if st not in FINISHED else []
            action = ("; ".join(f["title"] for f in fs) + f" — form in #{r['n']} below" if fs
                      else (m["what"].rstrip(".") + f": {vals}") if vals else m["what"])
        guide = r["call"]["guide"] if "call" in r else r["manual"]["guide"]
        lines.append(f"| {r['n']} | {status} | {who} | {guide} | {action} | {still_needed(r)} |")
    show = [r for r in rows if r["state"] not in FINISHED and (details == "all" or r["state"] in ACTIVE)
            and open_forms(r)]
    if show:
        lines += ["", "## How to do it" + (" (the steps to do now)" if details != "all" else ""), ""]
        for r in show:
            lines += forms_markdown(r, items)
    if details == "brief":
        lines += ["", "(full plan table: `cft_onboard.py status RUN`; file: run-plan.md)"]
    return lines


def write_portal_files(run: Path, req, rec=None):
    """The agency's PGP public key from the form, ready to paste into KEY 2 (public key; never a secret)."""
    pgp = req.get("agency_pgp_public_key")
    if pgp and req["directions"]["gobiz_to_agency"]["encrypted"]:
        f = run / agency_key_file(names_for(req, rec)["key_gobiz_to_agency_encrypt"])
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(pgp if pgp.endswith("\n") else pgp + "\n")


def refresh_plan_md(run: Path, req, plan, ids, details="active") -> str:
    """Rewrite run-plan.md with the current progress; returns the progress Markdown (summary + table; `brief`:
    summary + the forms to do now)."""
    rec, marks = load_rec(run), load_marks(run)
    (run / "run-plan.md").write_text(plan_markdown(req, plan, ids, rec, marks))
    return "\n".join(progress_markdown(plan, ids, marks, details=details)) + "\n"


def cmd_status(a):
    run = Path(a.run)
    req, plan, ids = run_files(run)
    print(refresh_plan_md(run, req, plan, ids, "brief" if getattr(a, "brief", False) else "active"), end="")


def cmd_done(a):
    run = Path(a.run)
    req, plan, ids = run_files(run)
    marks = load_marks(run)
    rows = progress_rows(plan, ids, marks)
    if not 1 <= a.row <= len(rows):
        die(f"--row {a.row}: the plan has rows 1-{len(rows)} (cft_onboard.py status {run})", 2)
    r = rows[a.row - 1]
    if "call" in r:
        die(f"row {a.row} is a CFT call: it is done by `cft_call.py --write create` or by `record` of its ID", 2)
    if r["manual"].get("record"):
        die(f"row {a.row} is done when its IDs are recorded: `cft_onboard.py record {run} --name NAME --id ID`", 2)
    if a.undo:
        marks.pop(r["key"], None)
    else:
        if a.skip and not a.note:
            die("--skip needs --note: say why the step is not needed", 2)
        if r["state"] == "waiting" and not a.skip:
            die(f"row {a.row} waits for rows {_rows_ref(r['waits'])}: finish those first (or --skip --note WHY)", 2)
        old = marks.get(r["key"]) or {}
        marks[r["key"]] = {"state": "skipped" if a.skip else "done", "at": now_utc(),
                           **({"note": a.note} if a.note else {}),
                           **{k: old[k] for k in ("mr", "branch", "commit") if k in old}}
    save_marks(run, marks)
    print(f"OK: row {a.row} {row_title(r)} -> " + ("not done" if a.undo else marks[r["key"]]["state"]))
    print(refresh_plan_md(run, req, plan, ids), end="")


def load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError) as e:
        die(f"cannot read {path}: {e}")


def cmd_plan(a):
    req = load_json(Path(a.request))
    if req.get("schema") != SCHEMA:
        die(f"{a.request}: not a request.json from 'check' (schema {SCHEMA})")
    out = Path(a.out)
    rec = load_rec(out) if (out / "reconcile.json").exists() else None
    if rec and rec.get("env") != req["env"]:
        die(f"{out / 'reconcile.json'} is for {rec.get('env')}, the request for {req['env']}")
    ids = load_json(out / "ids.json") if (out / "ids.json").exists() else None
    plan = build_plan(req, rec)
    out.mkdir(parents=True, exist_ok=True)
    (out / "run-plan.json").write_text(json.dumps(plan, indent=2) + "\n")
    (out / "run-plan.md").write_text(plan_markdown(req, plan, ids, rec, load_marks(out)))
    write_portal_files(out, req, rec)
    if rec:
        print(f"using reconcile.json: {rec['change_type']}" + (f", open: {', '.join(rec['pending'])}" if rec["pending"] else ""))
    blocked = sum(1 for s in plan["steps"] if s.get("blocked"))
    print(f"OK: {len(plan['steps'])} CFT call(s) ({blocked} blocked), {len(plan['manual'])} step(s) for a person "
          f"-> {out / 'run-plan.md'}")


# ---------------------------------------------------------------- record (IDs made by a person in the portal)

ULID = re.compile(r"^[0-9A-HJKMNP-TV-Z]{26}$")
KINDS = ("app", "workflow", "key", "webhook")


def run_files(run: Path):
    """request.json + run-plan.json (required) and ids.json (optional) of one run folder."""
    req, plan = load_json(run / "request.json"), load_json(run / "run-plan.json")
    if req.get("schema") != SCHEMA or plan.get("schema") != SCHEMA:
        die(f"{run}: not a run folder from 'check' + 'plan' (schema {SCHEMA})")
    ids = load_json(run / "ids.json") if (run / "ids.json").exists() else {"schema": SCHEMA, "env": req["env"], "items": {}}
    return req, plan, ids


def known_refs(plan) -> dict:
    """'kind:name' -> kind, for every name the run can hold: plan steps and every slot they wait for."""
    out = {f"{s['kind']}:{s['name']}": s["kind"] for s in plan["steps"]}
    for s in plan["steps"]:
        out.update({r: r.split(":", 1)[0] for r in s["needs"] + s.get("after", [])})
    for m in plan["manual"]:
        out.update({r: r.split(":", 1)[0] for r in m.get("record", [])})
    return out


def cmd_record(a):
    run = Path(a.run)
    req, plan, ids = run_files(run)
    if not ULID.match(a.id):
        die(f"--id {a.id!r} is not a CFT ID (26 characters, 0-9 and A-Z without I, L, O, U)", 2)
    refs = known_refs(plan)
    matches = [r for r in refs if r.split(":", 1)[1] == a.name and (not a.kind or r.startswith(a.kind + ":"))]
    if not matches and not a.kind:
        die(f"'{a.name}' is not a name in this run's plan; give --kind ({'|'.join(KINDS)}) to record it anyway", 2)
    if len(matches) > 1:
        die(f"'{a.name}' matches {', '.join(matches)}; give --kind", 2)
    own = matches[0] if matches else f"{a.kind}:{a.name}"
    try:
        put_id(ids, own, a.id, "manual")
    except Problems as e:
        die(e.items[0], 2)
    (run / "ids.json").write_text(json.dumps(ids, indent=2) + "\n")
    print(f"OK: {own} = {a.id}")
    print(refresh_plan_md(run, req, plan, ids), end="")


def put_id(ids: dict, own: str, ident: str, source: str):
    """The one way an ID enters ids.json: a different ID for a recorded name is refused."""
    prev = ids["items"].get(own, {})
    if prev.get("id") and prev["id"] != ident:
        raise Problems([f"{own} is already recorded with ID {prev['id']}; edit ids.json by hand only if that ID is wrong"])
    ids["items"][own] = {**prev, "name": own.split(":", 1)[1], "kind": own.split(":", 1)[0], "id": ident,
                         "status": prev.get("status") if prev.get("id") else "recorded",
                         "source": prev.get("source", source), "at": prev.get("at") or now_utc()}


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------- reconcile (what is already in CFT vs the form)

DIRS = ("gobiz_to_agency", "agency_to_gobiz")
DIR_LABEL = {"gobiz_to_agency": "GoBiz to agency", "agency_to_gobiz": "agency to GoBiz"}
DIR_JOB = {"gobiz_to_agency": "send", "agency_to_gobiz": "receive"}
AGENCY_END = {"gobiz_to_agency": "receiverApp", "agency_to_gobiz": "senderApp"}
GOBIZ_END = {"gobiz_to_agency": "senderApp", "agency_to_gobiz": "receiverApp"}
END_LABEL = {"receiverApp": "receiver app", "senderApp": "sender app"}
QUOTA = {"application": 100, "workflow": 50}          # per project, every env (Admin API spec 1.0.0)
SETTABLE = {"agency_app": "agency_app", "gobiz_to_agency": "gobiz_to_agency", "agency_to_gobiz": "agency_to_gobiz",
            "agency_key": "key_gobiz_to_agency_encrypt"}
NOT_IN_GUIDE = "not covered by the CFT guide; check it in the portal first"


def names_for(req: dict, rec=None) -> dict:
    """Guide names, with the new names chosen in reconcile (second app, new workflow, new key) applied."""
    n = dict(req["names"])
    n.update(((rec or {}).get("decisions") or {}).get("names") or {})
    return n


def load_rec(run: Path):
    p = run / "reconcile.json"
    return load_json(p) if p.exists() else None


def _norm(name) -> str:
    return re.sub(r"\s+", "", str(name or "")).lower()


def _app_id(end) -> str:
    v = end.get("appId") if isinstance(end, dict) else None
    return v if isinstance(v, str) and ULID.match(v) else None


def _key_id(pc: dict, field: str):
    v = (pc.get(field) or {}).get("keyId") if isinstance(pc.get(field), dict) else None
    return v if isinstance(v, str) and ULID.match(v) else None


def load_existing(run: Path):
    """Reads saved by `cft_call.py read-app|read-workflow` (DIR/existing/*.json): ({app id: fields}, {workflow id: fields})."""
    apps, wfs = {}, {}
    folder = run / "existing"
    for p in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        d = load_json(p)
        (apps if d.get("kind") == "app" else wfs if d.get("kind") == "workflow" else {})[d.get("id")] = d.get("fields") or {}
    return apps, wfs


def match_existing(n: dict, apps: dict, wfs: dict) -> dict:
    """Which existing item plays which part. Names first (spaces and case ignored: `gobiz(nea)` = `gobiz (nea)`),
    then the apps at both ends of a matched workflow, then workflows by their two apps."""
    by_name = {_norm(f.get("appName")): i for i, f in apps.items()}
    m = {"gobiz_app": by_name.get(_norm(n["gobiz_app"])), "agency_app": by_name.get(_norm(n["agency_app"]))}
    for d in DIRS:
        m[d] = next((i for i, f in wfs.items() if n[d] in (f.get("workflowName"), f.get("vanityId"))), None)
    for d in DIRS:
        f = wfs.get(m[d]) or {}
        m["gobiz_app"] = m["gobiz_app"] or _app_id(f.get(GOBIZ_END[d]))
        m["agency_app"] = m["agency_app"] or _app_id(f.get(AGENCY_END[d]))
    for d in DIRS:
        if not m[d] and m["gobiz_app"] and m["agency_app"]:
            m[d] = next((i for i, f in wfs.items() if i not in m.values()
                         and _app_id(f.get(GOBIZ_END[d])) == m["gobiz_app"]
                         and _app_id(f.get(AGENCY_END[d])) == m["agency_app"]), None)
    return m


def workflow_name(req: dict, d: str, slug: str):
    """Guide Step 7 name for `slug` (8-24 characters), `stg` when the env label makes it too long; None when none fits."""
    labels = [req["env_label"]] + (["stg"] if req["env"] == "staging" and req["env_label"] != "stg" else [])
    for label in labels:
        name = f"gobiz-to-{slug}-{label}" if d == "gobiz_to_agency" else f"{slug}-to-gobiz-{label}"
        if MIN_ID_LEN <= len(name) <= MAX_ID_LEN:
            return name
    return None


def channel_slug(req: dict) -> str:
    """Naming rule for a second item of the same agency (team): `<agency>[-<team>]-<channel>`, channel = protocol
    (`nea-https`). Names stay plain readable text: never a key ID, a date or a version number."""
    return f"{req['names']['slug']}-{req['protocol'].lower()}"


def key2_name(slug: str) -> str:
    """Guide Step 5a KEY 2 name (the agency's own public key) for `slug`."""
    return f"cft-uses-this-key-to-encrypt-files-from-gobiz-via-cft-to-{slug}"


def slots(env: str, what: str) -> str:
    return f"Uses 1 of the {QUOTA[what]} {what} slots in the {env} project"


def option(key, label, effects, recommended=False) -> dict:
    return {"key": key, "label": label, "side_effects": effects, "recommended": recommended}


def repo_check(repo: Path, ref: str, req: dict, n: dict, gobiz_id) -> dict:
    """Job settings already in the monorepo (names and presence only; no value is read out except the SFTP
    username, which is the GoBiz application ID)."""
    code, (yml, hcl) = req["agency"]["code"], JOB_ENV[req["env"]]
    v = job_vars(code)
    out = {"path": str(repo), "ref": ref or "working tree", "jobs": {}}

    def read(rel):
        if ref:
            r = subprocess.run(["git", "-C", str(repo), "show", f"{ref}:{rel}"], capture_output=True, text=True, timeout=30)
            return r.stdout if r.returncode == 0 else None
        p = repo / rel
        return p.read_text() if p.is_file() else None

    for d in DIRS:
        job = DIR_JOB[d]
        y, h = read(f"{JOB_ROOT}/{JOBS[job]}/src/main/resources/{yml}"), read(f"{JOB_ROOT}/{JOBS[job]}/{hcl}")
        info = {"yml_found": y is not None, "hcl_found": h is not None, "agency_block": False, "folders": [],
                "vars": {}, "username_is_gobiz_app": None}
        if y:
            lines = y.splitlines()
            start = next((i for i, ln in enumerate(lines) if re.fullmatch(rf"\s+{code}:\s*", ln)), None)
            if start is not None:
                info["agency_block"] = True
                indent = len(lines[start]) - len(lines[start].lstrip())
                fold = child = None                       # indent of upload-/download-folders, of its children
                for ln in lines[start + 1:]:
                    if not ln.strip() or ln.lstrip().startswith("#"):
                        continue
                    ind, key = len(ln) - len(ln.lstrip()), ln.strip().split(":", 1)[0]
                    if ind <= indent:
                        break
                    if key in ("upload-folders", "download-folders"):
                        fold, child = ind, None
                    elif fold is not None and ind <= fold:
                        fold = None
                    elif fold is not None and (child is None or ind == child):
                        child = ind
                        info["folders"].append(key)
        if h:
            pgp = "send_pgp" if job == "send" else "receive_pgp"
            for key in ("user", "password", "private_key", pgp):
                info["vars"][v[key]] = bool(re.search(rf"^\s*{v[key]}\s*=", h, re.M))
            u = re.search(rf'^\s*{v["user"]}\s*=\s*"([0-9A-Z]{{26}})"', h, re.M)
            info["username_is_gobiz_app"] = (u.group(1) == gobiz_id) if (u and gobiz_id) else None
        out["jobs"][job] = info
    return out


def reconcile_run(req: dict, ids: dict, apps: dict, wfs: dict, prev: dict, answers: dict, sets: dict, repo=None) -> dict:
    n0, env = req["names"], req["env"]
    answers = {k: v for k, v in {**(prev.get("answers") or {}), **answers}.items() if v}
    sets = {**(prev.get("sets") or {}), **sets}
    m = match_existing(n0, apps, wfs)
    rows, kinds, questions, warnings, checks, pending = [], [], [], [], [], []
    records, names, edits, deacts, stopped = {}, {}, [], [], None

    def ask(qid, text, opts):
        a = answers.get(qid)
        keys = [o["key"] for o in opts]
        if a and a not in keys:
            raise Problems([f"--answer {qid}={a}: options are {', '.join(keys)}"])
        questions.append({"id": qid, "ask": text, "options": opts, "answer": a})
        if not a:
            pending.append(qid)
        return a

    def label(i, f):
        return f"`{f.get('appName') or f.get('workflowName') or i}` (`{i}`)"

    # GoBiz application: one per agency (guide Step 3), always reused when it exists
    gid, g = m["gobiz_app"], apps.get(m["gobiz_app"]) if m["gobiz_app"] else None
    if gid:
        records[f"app:{n0['gobiz_app']}"] = gid
        have = f"{label(gid, g)} {g.get('appType')}, {g.get('appZone')}" if g else f"`{gid}` (not read)"
        rows.append(["GoBiz app", "SFTP Client, Internet", have, "✅ reuse"])
        if g and (g.get("appType"), g.get("appZone")) != ("SFTP Client", "Internet"):
            warnings.append(f"The GoBiz app {label(gid, g)} is {g.get('appType')}, {g.get('appZone')}; the guide "
                            "(Step 3) makes it SFTP Client, Internet — check it is the right app")
        have_key = " ".join(str(g.get("sftpClientSSH") or "").split()[:2]) if g else ""
        if have_key and req.get("gobiz_ssh_public_key") and have_key != req["gobiz_ssh_public_key"]:
            warnings.append(f"The GoBiz SSH key given to `check` is not the key on {label(gid, g)}: the jobs and the "
                            "Step 8 test use the existing key, so the new pair is not needed — delete it (both copies) "
                            "unless you mean to rotate the key in the portal")
    else:
        rows.append(["GoBiz app", "SFTP Client, Internet", "not given", "create (Step 3)"])

    # Agency application: one per team (guide Step 4). When the existing one is another protocol or zone, the agency
    # either replaces its channel (a person edits the app in the portal; same ID, so workflows and jobs stay) or keeps
    # both: the second channel is named like a team, <agency>[-<team>]-<protocol>, with its own workflows.
    aid, a = m["agency_app"], apps.get(m["agency_app"]) if m["agency_app"] else None
    want = (req["app_type"], req["zone"])
    mode, app_edit, chan = None, None, None      # mode: "replace" | "parallel"; chan: second channel {name, id}
    if not aid:
        rows.append(["Agency app", f"{want[0]}, {want[1]}", "not given",
                     f"create (Step {'4.1' if req['protocol'] == 'SFTP' else '4.2'})"])
    elif a is None:
        pending.append(f"read-app {aid}")
        rows.append(["Agency app", f"{want[0]}, {want[1]}", f"`{aid}` (not read)", "❓ read it first"])
    elif (a.get("appType"), a.get("appZone")) == want:
        records[f"app:{n0['agency_app']}"] = aid
        rows.append(["Agency app", f"{want[0]}, {want[1]}", f"{label(aid, a)} {a.get('appType')}, {a.get('appZone')}", "✅ reuse"])
    else:
        have = (a.get("appType"), a.get("appZone"))
        changes = ([f"type {have[0]} → {want[0]}"] if have[0] != want[0] else []) + \
                  ([f"zone {have[1]} → {want[1]}"] if have[1] != want[1] else [])
        if have[0] != want[0]:
            kinds.append(f"protocol switch {have[0].split()[0]} → {want[0].split()[0]}")
        if have[1] != want[1]:
            kinds.append(f"zone change {have[1]} → {want[1]}")
        chan_name = sets.get("agency_app") or channel_slug(req)
        cid = next((i for i, f in apps.items() if i != aid and _norm(f.get("appName")) == _norm(chan_name)), None)
        c = apps.get(cid) if cid else None
        old_row = ["Agency app (old channel)", "—", f"{label(aid, a)} {have[0]}, {have[1]}", "keep as is"]
        if c and (c.get("appType"), c.get("appZone")) == want:            # second channel already in CFT
            mode, chan = "parallel", {"name": chan_name, "id": cid}
            names["agency_app"] = chan_name
            records[f"app:{chan_name}"] = cid
            kinds.append(f"second channel already in CFT: {label(cid, c)}")
            rows += [old_row, ["Agency app", f"{want[0]}, {want[1]}", f"{label(cid, c)} {c.get('appType')}, "
                               f"{c.get('appZone')}", "✅ reuse (second channel)"]]
        else:
            old_proto = have[0].split()[0]
            g2a_on = req["directions"]["gobiz_to_agency"]["enabled"]
            wf_new = [workflow_name(req, d, chan_name) or f"<{d}: over {MAX_ID_LEN} characters, --set {d}=NAME>"
                      for d in DIRS if req["directions"][d]["enabled"]]
            creds = (f"The agency needs new {want[0]} credentials: " + (
                "client ID + client secret (guide Step 4.2)" if req["protocol"] == "HTTPS" else
                "SFTP username + password, and the agency's SSH key from the form (guide Step 4.1)")
                + "; hand them over in a password-protected zip (Step 10)")
            ans = ask("agency_app",
                      f"{label(aid, a)} is {have[0]}, {have[1]}; the form asks for {want[0]}, {want[1]}. Does the "
                      f"agency replace its {old_proto} channel, or keep both? Ask the agency if it is not clear. The "
                      "Admin API cannot change or delete an application.",
                      [option("replace", f"Replace: the agency moves to {want[0]} — you edit {label(aid, a)} in the "
                              f"CFT portal ({'; '.join(changes)})", [
                          "The Admin API has no update: a person makes this change in the portal (changing an "
                          f"application's type or zone is {NOT_IN_GUIDE})",
                          "Same application ID: the workflows and the job settings stay; no application slot used",
                          f"From the edit on, the agency's {old_proto} connection stops for every workflow of "
                          f"{label(aid, a)}: agree the switch date and time with the agency first", creds]),
                       option("parallel", f"Keep both: add a second channel — a new {want[0]} app `{chan_name}` in "
                              f"{want[1]} with its own workflows (🤖 after your portal check); {label(aid, a)} stays", [
                          slots(env, "application") + f", plus 1 workflow slot per direction ({', '.join(wf_new)})",
                          f"Named like a team of the agency: `{chan_name}`, workflows {', '.join(f'`{w}`' for w in wf_new)}"
                          + (f", webhook `{chan_name}-{env}-webhook`" if req["webhook"]["wanted"] else "")
                          + f"; the GoBiz app `{n0['gobiz_app']}` and the existing keys are reused (change the name "
                          "with --set agency_app=NAME)",
                          f"{label(aid, a)} and its workflows keep working as they are",
                          *([f"The send job copies every {req['agency']['code']} file into every folder under "
                             f"{req['agency']['code']}: the agency then gets each file on both channels — confirm "
                             "that with the agency"] if g2a_on else []),
                          "Step 9: add the new folder(s) next to the old ones in the job settings (merge request "
                          "and deploy)",
                          f"CFT shows the new app's one-time secret once; the run encrypts it into "
                          f"secrets.enc.json. {creds}"]),
                       option("keep", f"Keep {label(aid, a)} as {have[0]}, {have[1]}: the form is wrong", [
                           "Nothing changes in CFT", "Ask the agency to confirm the protocol and zone and send the "
                           "form again; the run stops here"])])
            if ans == "replace":
                mode = "replace"
                app_edit = {"app": label(aid, a), "id": aid, "changes": changes, "old": old_proto}
                records[f"app:{n0['agency_app']}"] = aid
            elif ans == "parallel":
                mode, chan = "parallel", {"name": chan_name, "id": None}
                names["agency_app"] = chan_name
            elif ans == "keep":
                stopped = f"agency app kept as {have[0]}, {have[1]}: confirm the protocol and zone with the agency"
            if ans == "parallel":
                rows += [old_row, ["Agency app", f"{want[0]}, {want[1]}", "—", f"create `{chan_name}` (second channel)"]]
            else:
                rows.append(["Agency app", f"{want[0]}, {want[1]}", f"{label(aid, a)} {have[0]}, {have[1]}",
                             {"replace": "edit in the portal (replace)", "keep": "keep — run stopped"}.get(
                                 ans, "❓ question `agency_app`")])
        if mode == "parallel" and req["webhook"]["wanted"]:
            names["webhook_agency"] = f"{chan_name}-{env}-webhook"
    upstream_open = bool(pending)

    def agency_key(wid, w, k2, enc_name, new_key, tag, effects):
        """KEY 2 holds the agency's own public key (guide Step 5a): the form's key is the same → reuse, else a new key."""
        known = (ids["items"].get(f"key:{enc_name}") or {}).get("id")
        kid = req.get("agency_pgp_key_id")
        new_key = sets.get("agency_key") or new_key
        form_key = (f"The form's PGP key has key ID `{kid}`. Open key `{k2}` in the portal (Keys): do its tags "
                    "include that key ID?" if kid else
                    f"The form's PGP key ID could not be read. Open key `{k2}` in the portal (Keys): is it the same "
                    "public key as the one in the form?")
        ans = "same" if known == k2 else ask(
            "agency_key", f"{label(wid, w)} encrypts files for the agency with CFT key `{k2}`. {form_key}",
            [option("same", f"Yes — same key: reuse `{k2}`", ["Nothing changes for the agency's decryption"]),
             option("new", f"No — the agency sent a new key: add it as `{new_key}`", [
                 f"The agent creates it through the Admin API after your yes (Receiver, PGP, the form's key, tags "
                 f"`{tag}` + `{kid or '<key ID>'}`; change the name with --set agency_key=NAME)", *effects])])
        if ans == "same":
            records[f"key:{enc_name}"] = k2
        elif ans == "new":
            names["key_gobiz_to_agency_encrypt"] = new_key
            names["key_tag_gobiz_to_slug"] = tag
        return ans, new_key

    def harvest_keys(d, pc):
        """GoBiz keys are one per agency (guide Step 5): KEY 1 (GoBiz to agency), KEY 3 + KEY 4 (agency to GoBiz)."""
        dec_key, enc_key = (("key_gobiz_to_agency_decrypt", "key_gobiz_to_agency_encrypt") if d == "gobiz_to_agency"
                            else ("key_agency_to_gobiz_decrypt", "key_agency_to_gobiz_encrypt"))
        if _key_id(pc, "senderDecrypt"):
            records[f"key:{n0[dec_key]}"] = _key_id(pc, "senderDecrypt")
        if d == "agency_to_gobiz" and _key_id(pc, "receiverEncrypt"):
            records[f"key:{n0[enc_key]}"] = _key_id(pc, "receiverEncrypt")      # KEY 4 is GoBiz's own key: reuse
        return _key_id(pc, "receiverEncrypt") if d == "gobiz_to_agency" else None   # KEY 2: the agency's key

    # Workflows, one per direction
    for d in DIRS:
        wd, name = req["directions"][d], n0[d]
        wid = m[d]
        w = wfs.get(wid) if wid else None
        job = f"{DIR_JOB[d]} job ({JOBS[DIR_JOB[d]]})"
        want_txt = (("PGP" if wd["encrypted"] else "no encryption") if wd["enabled"] else "not requested")
        if mode == "parallel":
            # Second channel: the old app's workflows stay as they are; this channel gets its own workflows
            if wid and w is None:
                pending.append(f"read-workflow {wid}")
                rows.append([f"Workflow {DIR_LABEL[d]} (old channel)", "—", f"`{wid}` (not read)", "❓ read it first"])
                continue
            k2 = None
            if w:
                pc = w.get("policyConfig") or {}
                if wd["enabled"] and wd["encrypted"]:
                    k2 = harvest_keys(d, pc)
                rows.append([f"Workflow {DIR_LABEL[d]} (old channel)", "—", f"{label(wid, w)} {w.get('status')}",
                             "keep as is (old channel)"])
            if not wd["enabled"]:
                continue
            new_wf = sets.get(d) or workflow_name(req, d, chan["name"])
            if not new_wf:
                raise Problems([f"{d}: no workflow name for `{chan['name']}` fits {MIN_ID_LEN}-{MAX_ID_LEN} characters; "
                                f"choose one with --set {d}=NAME"])
            names[d] = new_wf
            nid = next((i for i, f in wfs.items() if new_wf in (f.get("workflowName"), f.get("vanityId"))
                        or (chan["id"] and _app_id(f.get(AGENCY_END[d])) == chan["id"]
                            and _app_id(f.get(GOBIZ_END[d])) == gid)), None)
            if nid:
                records[f"workflow:{new_wf}"] = nid
                rows.append([f"Workflow {DIR_LABEL[d]}", want_txt, label(nid, wfs[nid]), "✅ reuse (second channel)"])
                continue
            if k2:
                ans, _ = agency_key(wid, w, k2, n0["key_gobiz_to_agency_encrypt"],
                                    key2_name(chan["name"]),
                                    f"gobiz-to-{chan['name']}",
                                    [f"Only the new workflow `{new_wf}` uses the new key; the old channel keeps "
                                     f"`{k2}`"])
                if not ans:
                    rows.append([f"Workflow {DIR_LABEL[d]}", want_txt, "—", "❓ after question `agency_key`"])
                    continue
            elif d == "gobiz_to_agency" and wd["encrypted"]:     # no key to reuse: KEY 2 named for the channel
                names["key_gobiz_to_agency_encrypt"] = key2_name(chan["name"])
                names["key_tag_gobiz_to_slug"] = f"gobiz-to-{chan['name']}"
            rows.append([f"Workflow {DIR_LABEL[d]}", want_txt, "—", f"create `{new_wf}` (Step 7, second channel)"])
            continue
        if not wid:
            if wd["enabled"]:
                rows.append([f"Workflow {DIR_LABEL[d]}", want_txt, "not given", f"create `{name}` (Step 7)"])
                if aid:
                    kinds.append(f"new direction {DIR_LABEL[d]}")
            continue
        if w is None:
            pending.append(f"read-workflow {wid}")
            rows.append([f"Workflow {DIR_LABEL[d]}", want_txt, f"`{wid}` (not read)", "❓ read it first"])
            continue
        wname = w.get("workflowName") or name
        if not wd["enabled"]:
            kinds.append(f"direction no longer requested: {DIR_LABEL[d]}")
            ans = ask(f"{d}_dropped",
                      f"{label(wid, w)} exists ({DIR_LABEL[d]}), but the form no longer asks for this direction. What "
                      "should happen to it?",
                      [option("keep", f"Leave {label(wid, w)} as it is", [
                          f"The {job} keeps its `{wname}` folder; nothing changes",
                          "Ask the agency whether they still use this direction"], recommended=True),
                       option("deactivate", f"Deactivate {label(wid, w)} in the portal", [
                           "A person does it in the portal (the API cannot change or delete workflows)",
                           f"Remove the `{wname}` folder from the {job} settings (Step 9): merge request and deploy",
                           f"Files {DIR_LABEL[d]} stop from then on"])])
            if ans == "deactivate":
                deacts.append({"workflow": wname, "id": wid, "job": job})
            rows.append([f"Workflow {DIR_LABEL[d]}", want_txt, f"{label(wid, w)} {w.get('status')}",
                         {"keep": "keep as is", "deactivate": "deactivate (portal)"}.get(ans, f"❓ question `{d}_dropped`")])
            continue
        if stopped or upstream_open:
            rows.append([f"Workflow {DIR_LABEL[d]}", want_txt, f"{label(wid, w)} {w.get('status')}",
                         "— run stopped" if stopped else "❓ after the questions above"])
            continue

        pc = w.get("policyConfig") or {}
        have_enc = bool(pc.get("senderDecrypt") or pc.get("receiverEncrypt"))
        diffs, fixes = [], []
        if w.get("status") and w["status"] != "Active":
            diffs.append(f"its status is {w['status']}")
            fixes.append("set it Active")
            kinds.append(f"workflow inactive: {wname}")
        gend = _app_id(w.get(GOBIZ_END[d]))
        if gid and gend and gend != gid:
            warnings.append(f"{label(wid, w)}: its {END_LABEL[GOBIZ_END[d]]} `{gend}` is not the GoBiz app `{gid}`")
        if wd["encrypted"] and not have_enc:
            diffs.append("it is not encrypted; the form asks for PGP encryption")
            fixes.append("add the PGP keys (guide Step 5 names)")
            kinds.append(f"encryption added: {DIR_LABEL[d]}")
        elif not wd["encrypted"] and have_enc:
            diffs.append("it is encrypted; the form says no encryption")
            fixes.append("remove the PGP keys")
            kinds.append(f"encryption removed: {DIR_LABEL[d]}")
        elif have_enc:
            k2 = harvest_keys(d, pc)
            if k2:
                ans, new_key = agency_key(
                    wid, w, k2, n0["key_gobiz_to_agency_encrypt"], key2_name(channel_slug(req)), n0["key_tag_gobiz_to_slug"],
                    [f"The old key name is taken, so the new one is named for the channel (`-{req['protocol'].lower()}`, "
                     "plain text); the PGP key ID goes in the tags, never in the name",
                     "From the switch on, files are encrypted with the new key: the agency must decrypt with the "
                     "new private key — agree the switch time with them",
                     "Keep the old key until the agency confirms the new one works"])
                if ans == "new":
                    diffs.append("the agency sent a new PGP key")
                    fixes.append(f"receiver encrypt key → `{new_key}`")
                    kinds.append("PGP key rotation")
                elif not ans:
                    rows.append([f"Workflow {DIR_LABEL[d]}", want_txt, f"{label(wid, w)} {w.get('status')}",
                                 "❓ after question `agency_key`"])
                    continue
        desired = workflow_step(req, names_for(req, {"decisions": {"names": names}}), d)["body"]
        dpc = desired.get("policyConfig", {})
        for f in ("allowedFileExt", "allowedFileSize"):
            if f in dpc and pc.get(f) != dpc[f]:
                diffs.append(f"{f} is {pc.get(f) or 'not set'}; the guide sets {dpc[f]}")
                fixes.append(f"{f} → {dpc[f]}")
        have_hooks, want_hooks = w.get("webhooks") or [], desired["webhooks"]
        if len(have_hooks) < len(want_hooks):
            diffs.append(f"it has {len(have_hooks)} webhook(s); the plan has {len(want_hooks)}")
            fixes.append("webhooks as in guide Step 7a (add the missing ones): " + ", ".join(
                f"`{h['webhookId']['$ref'].split(':', 1)[1]}` ({', '.join(h['eventSubs'])})" for h in want_hooks))
            kinds.append(f"webhook change: {DIR_LABEL[d]}")
        if req["webhook"]["wanted"]:
            checks.append(f"In {label(wid, w)}, check the agency webhook points to `{req['webhook']['url']}` (the "
                          "form's URL); if not, follow the guide's 'Updating agency's webhook'")
        if not diffs:
            records[f"workflow:{name}"] = wid
            rows.append([f"Workflow {DIR_LABEL[d]}", want_txt, f"{label(wid, w)} {w.get('status')}", "✅ reuse"])
            continue
        new_wf = sets.get(d) or workflow_name(req, d, channel_slug(req))
        timing = ([f"Do it at the switch time agreed with the agency, together with the application edit ({mode})"]
                  if mode == "replace" else [])
        opts = [option("edit", f"Edit {label(wid, w)} in the portal: {'; '.join(fixes)}", [
                    f"Folder `{wname}` stays, so the {job} settings and the deployed job stay as they are",
                    "The Admin API cannot update workflows: a person edits it (the guide's 'Updating agency's "
                    "webhook' shows the Edit flow)", *timing], recommended=True)]
        if new_wf:
            opts.append(option("new", f"Create a new workflow `{new_wf}` (🤖 after your portal check)", [
                slots(env, "workflow"),
                f"New folder: the {job} settings change from `{wname}` to `{new_wf}` (Step 9) — merge request and deploy",
                f"{label(wid, w)} stays active until someone deactivates it in the portal; both run side by side, so "
                "you can test before switching", "Change the name with --set "
                f"{d}=NAME (8-24 characters)"]))
        opts.append(option("keep", f"Leave {label(wid, w)} as it is", [
            "The differences stay: " + "; ".join(diffs)]))
        ans = ask(d, f"{label(wid, w)} differs from the form: " + "; ".join(diffs) + ". How should it change?", opts)
        if ans in ("edit", "keep"):
            records[f"workflow:{name}"] = wid
        if ans == "edit":
            edits.append({"workflow": wname, "id": wid, "fixes": fixes, "direction": d})
        elif ans == "new":
            names[d] = new_wf
        rows.append([f"Workflow {DIR_LABEL[d]}", want_txt, f"{label(wid, w)} {w.get('status')}",
                     {"edit": "edit in the portal", "new": f"create `{new_wf}`", "keep": "keep as is"}.get(
                         ans, f"❓ question `{d}`")])

    for i, f in list(apps.items()) + list(wfs.items()):
        if i not in m.values() and i not in records.values():
            rows.append(["Other", "—", label(i, f), "not part of this form; left as is"])
    for k in names:
        if k in ("gobiz_to_agency", "agency_to_gobiz") and not MIN_ID_LEN <= len(names[k]) <= MAX_ID_LEN:
            raise Problems([f"--set {k}={names[k]}: workflow names are {MIN_ID_LEN}-{MAX_ID_LEN} characters"])

    anything = bool(gid or aid or any(m[d] for d in DIRS))
    change = ("new-agency" if not anything else
              "new-team" if not aid and not any(m[d] for d in DIRS) and req["team"] else
              "update" if kinds or not aid else "already-onboarded")
    if anything and not aid and change == "update":
        kinds.append("new agency application")
    rec = {"schema": SCHEMA, "env": env, "at": now_utc(), "answers": answers, "sets": sets, "match": m,
           "change_type": change, "kinds": kinds, "rows": rows, "questions": questions, "pending": pending,
           "decisions": {"names": names, "records": records, "edits": edits, "deactivate": deacts, "stopped": stopped,
                         "channel": mode, "app_edit": app_edit, "old_app": label(aid, a) if mode else None},
           "warnings": warnings, "checks": checks}
    if repo:
        rec["repo"] = repo_check(Path(repo[0]), repo[1], req, names_for(req, rec), gid)
    rec["next"] = next_steps(req, rec)
    stale = sorted(set(answers) - {q["id"] for q in questions})
    rec["stale_answers"] = stale
    return rec


def next_steps(req: dict, rec: dict) -> list:
    """What to do next, in order, for the decisions so far."""
    dec, n = rec["decisions"], names_for(req, rec)
    out = []
    if rec["pending"]:
        out.append("Answer the open question(s): " + ", ".join(f"`{p}`" for p in rec["pending"]))
    if dec["stopped"]:
        return out + [f"Stopped: {dec['stopped']}; nothing else to do until then"]
    channel, code = dec.get("channel"), req["agency"]["code"]
    if channel == "replace":
        e = dec["app_edit"]
        out.append(f"Agree the switch date and time with the agency: their {e['old']} connection stops the moment "
                   f"{e['app']} is edited")
        out.append(f"Portal (you, at that time): edit application {e['app']}: {'; '.join(e['changes'])} (the Admin API "
                   "cannot update applications)")
    elif "PGP key rotation" in rec["kinds"]:
        out.append("Agree a switch time with the agency: the change takes effect the moment the workflow is edited")
    if channel == "parallel":
        if req["directions"]["gobiz_to_agency"]["enabled"]:
            out.append(f"Confirm with the agency that it keeps both channels: the send job copies every {code} file "
                       f"into every folder under {code}, so each file arrives on both")
        if f"app:{n['agency_app']}" not in dec["records"]:
            out.append(f"Create the second-channel app `{n['agency_app']}` (🤖, after your portal check); "
                       f"{dec['old_app']} stays as it is")
    if "key_gobiz_to_agency_encrypt" in dec["names"]:
        out.append(f"Portal: create the key `{n['key_gobiz_to_agency_encrypt']}` with the form's PGP key and record its ID")
    if req["webhook"]["wanted"]:
        out.append(f"Portal: make sure the agency webhook `{n['webhook_agency']}` exists with the form's URL; record its ID")
    for e in dec["edits"]:
        out.append(f"Portal: edit workflow `{e['workflow']}`: " + "; ".join(e["fixes"]))
    for d in DIRS:
        if d in dec["names"] and f"workflow:{n[d]}" not in dec["records"]:
            out.append(f"Create the new workflow `{n[d]}` (🤖, after your portal check)")
    for x in dec["deactivate"]:
        out.append(f"Portal: deactivate `{x['workflow']}`, then remove its folder from the {x['job']} settings")
    out.append("Step 8: test a file transfer for each direction on the new setup with the agency")
    repo = rec.get("repo", {}).get("jobs", {})
    for d in DIRS:
        if not req["directions"][d]["enabled"]:
            continue
        job, info = DIR_JOB[d], repo.get(DIR_JOB[d])
        if info and info["agency_block"] and n[d] in info["folders"]:
            out.append(f"Step 9: the {job} job already has `{n[d]}` in the repo ({rec['repo']['ref']}): no change")
        elif d in dec["names"] and channel == "parallel":
            out.append(f"Step 9: add `{n[d]}` under {code} in the {job} job settings next to the old channel's "
                       "folder(s), which stay (merge request + deploy)")
        elif d in dec["names"]:
            out.append(f"Step 9: change the {job} job folder to `{n[d]}` (merge request + deploy)")
        elif info:
            out.append(f"Step 9: add `{n[d]}` to the {job} job settings (cft_onboard.py config) and open the merge request")
        else:
            out.append(f"Step 9: check the {job} job settings for `{n[d]}` (run reconcile with --repo to check)")
    if channel == "replace" or (channel == "parallel" and f"app:{n['agency_app']}" not in dec["records"]):
        out.append(f"Step 10: hand the new {req['app_type']} credentials to the agency (password-protected zip)")
    for w in rec["warnings"]:
        if "SSH key given to `check`" in w:
            out.append("Delete the unused GoBiz SSH key pair made for this run (both copies)")
    return out


def reconcile_markdown(req: dict, rec: dict) -> str:
    lines = [f"# CFT existing setup vs form: {req['agency']['name']} ({req['agency']['code']}) on {req['env']}", "",
             f"**Change type: {rec['change_type']}**" + (f" — {', '.join(rec['kinds'])}" if rec["kinds"] else ""), "",
             "## What CFT has vs what the form asks", "", "| Item | Form asks | In CFT | Verdict |", "|---|---|---|---|"]
    lines += [f"| {' | '.join(r)} |" for r in rec["rows"]]
    if rec["questions"]:
        lines += ["", "## Questions", "",
                  "Answer with `cft_onboard.py reconcile <run> --answer ID=OPTION`; follow-up questions may appear."]
        for q in rec["questions"]:
            lines += ["", f"### `{q['id']}`" + (f" — answered: **{q['answer']}**" if q["answer"] else " — open"), "",
                      q["ask"], "", "| Option | What happens | Side effects |", "|---|---|---|"]
            for o in q["options"]:
                lines.append(f"| **{o['key']}**{' (recommended)' if o['recommended'] else ''} | {o['label']} | "
                             + "<br>".join(f"• {e}" for e in o["side_effects"]) + " |")
    for title, items in (("Warnings", rec["warnings"]), ("Checks for a person", rec["checks"])):
        if items:
            lines += ["", f"## {title}", ""] + [f"- {x}" for x in items]
    if rec.get("repo"):
        lines += ["", f"## Job settings in the repo ({rec['repo']['ref']})", "", "| Job | Agency block | Folders | "
                  "Terragrunt variables | Username = GoBiz app |", "|---|---|---|---|---|"]
        for job, info in rec["repo"]["jobs"].items():
            vars_ = ", ".join(f"{k} {'✅' if ok else '❌'}" for k, ok in info["vars"].items()) or "file not found"
            same = {True: "✅", False: "❌", None: "—"}[info["username_is_gobiz_app"]]
            lines.append(f"| {job} | {'✅' if info['agency_block'] else '❌'} | {', '.join(info['folders']) or '—'} | "
                         f"{vars_} | {same} |")
    lines += ["", "## Suggested next steps", ""] + [f"{i}. {s}" for i, s in enumerate(rec["next"], 1)]
    return "\n".join(lines) + "\n"


def cmd_reconcile(a):
    run = Path(a.run)
    req, _, ids = run_files(run)
    apps, wfs = load_existing(run)
    if not apps and not wfs:
        die(f"nothing in {run / 'existing'}: read each existing item first (cft_call.py read-app ID / read-workflow ID)")
    pairs = {}
    for flag, raw in [("--answer", x) for x in a.answer] + [("--set", x) for x in a.set]:
        if "=" not in raw:
            die(f"{flag} {raw!r}: use KEY=VALUE", 2)
        k, v = raw.split("=", 1)
        if flag == "--set" and k not in SETTABLE:
            die(f"--set {k}: one of {', '.join(SETTABLE)}", 2)
        pairs.setdefault(flag, {})[k.strip()] = v.strip()
    prev = load_rec(run) or {}
    try:
        rec = reconcile_run(req, ids, apps, wfs, prev, pairs.get("--answer", {}), pairs.get("--set", {}),
                            (a.repo, a.repo_ref) if a.repo else None)
        for own, ident in rec["decisions"]["records"].items():
            put_id(ids, own, ident, "existing")
    except Problems as e:
        for item in e.items:
            print(item, file=sys.stderr)
        sys.exit(2)
    (run / "ids.json").write_text(json.dumps(ids, indent=2) + "\n")
    (run / "reconcile.json").write_text(json.dumps(rec, indent=2) + "\n")
    (run / "reconcile.md").write_text(reconcile_markdown(req, rec))
    plan = build_plan(req, rec)
    (run / "run-plan.json").write_text(json.dumps(plan, indent=2) + "\n")
    (run / "run-plan.md").write_text(plan_markdown(req, plan, ids, rec, load_marks(run)))
    write_portal_files(run, req, rec)
    print(f"OK: {rec['change_type']}" + (f" ({', '.join(rec['kinds'])})" if rec["kinds"] else "")
          + f" -> {run / 'reconcile.md'}; plan updated")
    print(f"open questions: {', '.join(rec['pending'])}" if rec["pending"] else "no open questions")
    for s in rec["stale_answers"]:
        print(f"note: answer {s} no longer applies (an earlier answer changed)")


# ---------------------------------------------------------------- config (ready-to-paste job settings, guide Step 9)

JOBS = {"send": "molb-sftp-send-to-agency-job", "receive": "molb-sftp-receive-from-agency-job"}
JOB_ENV = {"staging": ("application-staging.yml", "deploy_fargate/staging/staging/terragrunt.hcl"),
           "prod": ("application-prod.yml", "deploy_fargate/production/production/terragrunt.hcl")}
JOB_ROOT = "jobs/gradle/springboot"
KMS_NOTE = "<KMS ciphertext: molb-util cft-onboarding `npm run generate-terragrunt-config`>"


def job_vars(code: str) -> dict:
    """Environment variable names the two jobs read today (application-<env>.yml, 2026-11)."""
    return {"user": f"MOLB_INTERNET_CFT_{code}_USER_NAME", "password": f"MOLB_INTERNET_CFT_{code}_PASSWORD",
            "private_key": f"MOLB_INTERNET_CFT_{code}_PRIVATE_KEY",
            "send_pgp": f"MOLB_PGP_FILE_ENCRYPTION_{code}_PUBLIC_KEY_BASE64",
            "receive_pgp": f"MOLB_SFTP_PGP_FILE_ENCRYPTION_{code}_RECEIVER_PRIVATE_KEY_BASE64"}


def folder_lines(job: str, folder: str, encrypted: bool, v: dict, indent: int) -> list:
    """One upload- (send) or download-folder (receive) entry at `indent` spaces."""
    sp, key = " " * indent, ("encryption-key", "send_pgp") if job == "send" else ("decryption-key", "receive_pgp")
    if not encrypted:
        return [f"{sp}{folder}: {{}}  # no {key[0].split('-')[0]}"]
    return [f"{sp}{folder}:", f"{sp}  {key[0]}: ${{{v[key[1]]}}}"]


def send_block(code: str, folder: str, encrypted: bool, v: dict) -> list:
    return [f"      {code}:", "        root:", "        upload-folders:", *folder_lines("send", folder, encrypted, v, 10),
            "        sftp-credentials:", f"          username: ${{{v['user']}}}",
            f"          password: ${{{v['password']}}}", f"          privateKey: ${{{v['private_key']}}}"]


def receive_block(code: str, folder: str, encrypted: bool, v: dict) -> list:
    return [f"        {code}:", f"          agencyCode: {code}", "          download-folders:",
            *folder_lines("receive", folder, encrypted, v, 12),
            "          sftp-credentials:", f"            username: ${{{v['user']}}}",
            f"            password: ${{{v['password']}}}", f"            privateKey: ${{{v['private_key']}}}",
            "            passphrase:"]


def config_files(req, ids, rec=None) -> tuple:
    """Return ({file name: text}, [missing items]) for the directions in the request."""
    code, env, n = req["agency"]["code"], req["env"], names_for(req, rec)
    have = ((rec or {}).get("decisions") or {}).get("records") or {}
    yml, hcl = JOB_ENV[env]
    v = job_vars(code)
    gobiz = ids["items"].get(f"app:{n['gobiz_app']}", {}).get("id")
    missing = [] if gobiz else [f"app:{n['gobiz_app']} (its clientId is the SFTP username)"]
    user_value = f'"{gobiz}"' if gobiz else '"<GoBiz application clientId: not recorded yet>"'
    files, tg = {}, [f"# Terragrunt values for {code} on {env} (guide Step 9). Sensitive values: {KMS_NOTE}.", ""]
    jobs = (("send", "gobiz_to_agency", "integration.cft.agency", send_block, "send_pgp"),
            ("receive", "agency_to_gobiz", "integration.sftp.cft.agency", receive_block, "receive_pgp"))
    for job, direction, parent, block, pgp in jobs:
        d = req["directions"][direction]
        if not d["enabled"]:
            continue
        folder = n[direction]
        path = f"{JOB_ROOT}/{JOBS[job]}/src/main/resources/{yml}"
        head = [f"# {path}", f"# Paste under `{parent}:`. If {code} is already there (another team or channel), add "
                f"only the folder line(s) under its {'upload' if job == 'send' else 'download'}-folders."]
        if job == "send":
            head.append(f"# Every folder under {code} gets every file the send job sends for {code} (no routing by "
                        "licence or team): a new folder here receives all of them")
        if ((rec or {}).get("decisions") or {}).get("channel") == "parallel" and f"workflow:{folder}" not in have:
            head.append(f"# Second channel: add `{folder}` next to the old channel's folder(s) under {code}; keep those")
        if len(folder) > MAX_ID_LEN:
            head.append(f"# WARNING: folder {folder} is {len(folder)} characters; CFT allows {MAX_ID_LEN}")
        if f"workflow:{folder}" in have:
            head.append(f"# `{folder}` is an existing CFT workflow (reconcile): if the repo already has this folder, "
                        "nothing changes here")
        files[f"{job}-to-agency-job.application-{env}.yml.txt" if job == "send"
              else f"{job}-from-agency-job.application-{env}.yml.txt"] = "\n".join(
            head + block(code, folder, d["encrypted"], v)) + "\n"
        sensitive = [v["password"], v["private_key"]] + ([v[pgp]] if d["encrypted"] else [])
        tg += [f"## {JOB_ROOT}/{JOBS[job]}/{hcl}", "### environment_variables_sensitive",
               *(f'{name} = "{KMS_NOTE}"' for name in sensitive), "### environment_variables_nonsensitive",
               f"{v['user']} = {user_value}", ""]
    tg += ["## Make the KMS values (never paste plain secrets here)",
           "cd molb-util/cft-onboarding && npm run generate-terragrunt-config",
           "# needs GOBIZ_SSH_USERNAME (= the clientId above) and GOBIZ_SSH_PASSWORD (from secrets.enc.json, see the run report)"]
    files[f"terragrunt-{env}.txt"] = "\n".join(tg) + "\n"
    return files, missing


def cmd_config(a):
    req, _, ids = run_files(Path(a.run))
    files, missing = config_files(req, ids, load_rec(Path(a.run)))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (out / name).write_text(text)
    print(f"OK: {len(files)} file(s) -> {out}: {', '.join(files)}")
    for m in missing:
        print(f"missing: {m}; placeholder written, re-run config after `record`")


# ---------------------------------------------------------------- apply (job settings into a monorepo worktree, Step 9)

YML_PARENT = {"send": "integration.cft.agency", "receive": "integration.sftp.cft.agency"}
FOLDERS_KEY = {"send": "upload-folders", "receive": "download-folders"}
BASE_BRANCHES = ("master", "main")
APPLY_FILE = "apply.json"
NOT_READY = 3            # apply: the settings are written but Terragrunt values are missing (not ready to commit)


def _ind(ln: str) -> int:
    return len(ln) - len(ln.lstrip())


def _is_key(ln: str) -> bool:
    s = ln.strip()
    return bool(s) and not s.startswith("#")


def yaml_children(lines: list, i: int) -> tuple:
    """Direct children of the mapping key on line i (-1 = top level), by indentation:
    ([(key, line)], the line after the block's last content line, the children's indent or None)."""
    base, kids, child, last = (-1 if i < 0 else _ind(lines[i])), [], None, i
    for j in range(i + 1, len(lines)):
        ln = lines[j]
        if not _is_key(ln):
            continue
        if _ind(ln) <= base:
            break
        last, child = j, _ind(ln) if child is None else child
        if _ind(ln) == child:
            kids.append((ln.strip().split(":", 1)[0], j))
    return kids, last + 1, child


def yaml_find(lines: list, path: str):
    """Line of the mapping key `a.b.c`, or None."""
    i = -1
    for part in path.split("."):
        i = dict(yaml_children(lines, i)[0]).get(part)
        if i is None:
            return None
    return i


def yaml_folders(text: str, job: str, code: str) -> list:
    lines = text.split("\n")
    i = yaml_find(lines, f"{YML_PARENT[job]}.{code}.{FOLDERS_KEY[job]}")
    return [] if i is None else [k for k, _ in yaml_children(lines, i)[0]]


def apply_job(text: str, job: str, code: str, folder: str, encrypted: bool, v: dict) -> tuple:
    """Add the agency's folder (or the whole agency block) to one job's application-<env>.yml text when missing;
    everything else stays byte for byte. Returns (text, what changed or None when the folder is already there)."""
    lines = text.split("\n")
    parent = yaml_find(lines, YML_PARENT[job])
    if parent is None:
        raise ValueError(f"no `{YML_PARENT[job]}:` in the file: edit it by hand")
    agencies, end, indent = yaml_children(lines, parent)
    at = dict(agencies).get(code)
    if at is None:
        block = (send_block if job == "send" else receive_block)(code, folder, encrypted, v)
        shift = (indent if indent is not None else _ind(lines[parent]) + 2) - _ind(block[0])
        new = [" " * shift + b if shift >= 0 else b[-shift:] for b in block]
        return "\n".join(lines[:end] + new + lines[end:]), f"added the {code} block with folder `{folder}`"
    fk = dict(yaml_children(lines, at)[0]).get(FOLDERS_KEY[job])
    if fk is None or lines[fk].split(":", 1)[1].split("#", 1)[0].strip():
        raise ValueError(f"the {code} block has no plain `{FOLDERS_KEY[job]}:` mapping: edit it by hand")
    folders, fend, find = yaml_children(lines, fk)
    if folder in dict(folders):
        return text, None
    new = folder_lines(job, folder, encrypted, v, find if find is not None else _ind(lines[fk]) + 2)
    beside = f" next to {', '.join(f'`{k}`' for k, _ in folders)}" if folders else ""
    return ("\n".join(lines[:fend] + new + lines[fend:]),
            f"added folder `{folder}` under {code} {FOLDERS_KEY[job]}{beside}")


def yaml_parses(path: Path) -> str:
    """`ok (…)`, `error: …` or `not checked: …` — PyYAML when installed, else Ruby's YAML (macOS)."""
    try:
        import yaml  # type: ignore
    except ImportError:
        yaml = None
    if yaml:
        try:
            yaml.safe_load(path.read_text())
            return "ok (PyYAML)"
        except yaml.YAMLError as e:
            return "error: " + str(e).splitlines()[0]
    try:
        r = subprocess.run(["ruby", "-ryaml", "-e", "YAML.load_file(ARGV[0])", str(path)],
                           capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return "not checked: no YAML parser (PyYAML or ruby)"
    return "ok (ruby)" if r.returncode == 0 else "error: " + ((r.stderr.strip().splitlines() or ["?"])[-1])


def git(repo: Path, *args) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=60)


def step_row(rows: list, guide: str):
    return next((r for r in rows if "manual" in r and r["manual"]["guide"] == guide), None)


def mr_text(req, rec, out: dict, rows: list, jira) -> tuple:
    """Draft commit message and merge request description (the agent reviews them before use)."""
    code, env, n = req["agency"]["code"], req["env"], names_for(req, rec)
    jobs = out["jobs"]
    subject = (f"[{jira}] " if jira else "") + f"Add CFT {env} job settings for {code}: " + ", ".join(
        i["folder"] for i in jobs.values())
    summary = [f"CFT onboarding of {code} on {env}" + (f" ({jira})" if jira else "")]
    if ((rec or {}).get("decisions") or {}).get("channel") == "parallel":
        summary.append(f"{code} keeps its existing channel and adds `{n['agency_app']}`: the old folder(s) stay")
    for job, i in jobs.items():
        summary.append(f"`{JOBS[job]}` {env}: " + (i["change"] or f"`{i['folder']}` already there, no change")
                       + (f"; the job sends every {code} file to every folder under {code}"
                          if job == "send" and i["change"] else ""))
    tg_changed = [i["terragrunt"]["file"] for i in jobs.values() if i["terragrunt"]["changed"]]
    summary.append(f"Terragrunt: KMS-encrypted values added in {', '.join(f'`{f}`' for f in tg_changed)}" if tg_changed
                   else "No Terragrunt change: every variable the jobs read is already set")
    summary.append(f"{env.capitalize()} only: the other environments are unchanged")
    checks = [f"`cft_onboard.py apply`: each folder is under {code} in the job file; YAML "
              + "; ".join(sorted({i['yaml'] for i in jobs.values()}))]
    test = step_row(rows, "Step 8")
    if test and test["state"] == "done":
        checks.append("CFT Step 8 test: " + (test.get("note") or "done"))
    tick = lambda xs: ", ".join(f"`{x}`" for x in xs)
    after = [f"Deploy {tick(JOBS[j] for j in jobs)} to {env}, then check the next run's logs for the transfer of "
             f"{tick(i['folder'] for i in jobs.values())}"]
    body = "\n".join(["## Summary", *(f"- {s}" for s in summary), "", "## Validation", *(f"- {c}" for c in checks),
                      "", "## After merge", *(f"- {s}" for s in after)]) + "\n"
    return subject, body


def cmd_apply(a):
    run, repo = Path(a.run), Path(a.repo)
    req, plan, ids = run_files(run)
    rec = load_rec(run)
    if git(repo, "rev-parse", "--is-inside-work-tree").stdout.strip() != "true":
        die(f"--repo {repo}: not a git checkout of molb-monorepo", 2)
    branch = git(repo, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    if branch in BASE_BRANCHES + ("HEAD",):
        die(f"--repo is on `{branch}`: make a fresh worktree on a new branch off the latest {a.base} first "
            f"(`git fetch origin master`, then `git worktree add -b <team>/chore/<card>-<agency app>-cft-<env> <path> "
            f"{a.base}`)", 2)
    code, env, n = req["agency"]["code"], req["env"], names_for(req, rec)
    yml, hcl = JOB_ENV[env]
    v = job_vars(code)
    targets = {DIR_JOB[d]: (d, f"{JOB_ROOT}/{JOBS[DIR_JOB[d]]}/src/main/resources/{yml}",
                            f"{JOB_ROOT}/{JOBS[DIR_JOB[d]]}/{hcl}") for d in DIRS if req["directions"][d]["enabled"]}
    allowed = {p for _, y, h in targets.values() for p in (y, h)}
    dirty = [ln[3:] for ln in git(repo, "status", "--porcelain").stdout.splitlines() if ln[3:] not in allowed]
    if dirty:
        die("the worktree has other changes (" + ", ".join(dirty[:5]) + "): apply needs a worktree with only the "
            "job settings changed", 2)
    if git(repo, "merge-base", "--is-ancestor", a.base, "HEAD").returncode != 0:
        print(f"warning: `{branch}` does not contain {a.base}: fetch, then branch off the latest {a.base}",
              file=sys.stderr)
    gobiz = ids["items"].get(f"app:{n['gobiz_app']}", {}).get("id")
    changed = set(git(repo, "diff", "--name-only", a.base).stdout.split())      # vs the base: committed or not
    prev = run / "job-config" / APPLY_FILE
    jira = a.jira or (load_json(prev).get("jira") if prev.is_file() else None)
    out = {"schema": SCHEMA, "at": now_utc(), "repo": str(repo), "branch": branch, "base": a.base, "jira": jira,
           "head": git(repo, "rev-parse", "--short", "HEAD").stdout.strip(), "jobs": {}}
    problems = []
    for job, (d, ypath, hpath) in targets.items():
        folder, enc, f = n[d], req["directions"][d]["encrypted"], repo / ypath
        if not f.is_file():
            die(f"{ypath}: not in {repo}", 2)
        base = git(repo, "show", f"{a.base}:{ypath}")
        try:
            text, edit = apply_job(f.read_text(), job, code, folder, enc, v)
            _, change = apply_job(base.stdout, job, code, folder, enc, v) if base.returncode == 0 else (None, edit)
        except ValueError as e:
            die(f"{ypath}: {e}", 2)
        if edit:
            f.write_text(text)
        info = {"file": ypath, "folder": folder, "change": change,
            "in_place": folder in yaml_folders(f.read_text(), job, code), "yaml": yaml_parses(f)}
        h = repo / hpath
        htext = h.read_text() if h.is_file() else ""
        names = [v["user"], v["password"], v["private_key"]] + ([v["send_pgp" if job == "send" else "receive_pgp"]]
                                                                 if enc else [])
        tg = {"file": hpath, "missing": [x for x in names if not re.search(rf"^\s*{x}\s*=", htext, re.M)],
              "changed": hpath in changed}
        u = re.search(rf'^\s*{v["user"]}\s*=\s*"([^"]*)"', htext, re.M)
        if u and gobiz and u.group(1) != gobiz:
            problems.append(f"{hpath}: {v['user']} is not the clientId of `{n['gobiz_app']}` ({gobiz})")
        if "<KMS ciphertext" in htext:
            problems.append(f"{hpath}: a `<KMS ciphertext …>` placeholder was pasted: put the real KMS value there")
        if not info["in_place"]:
            problems.append(f"{ypath}: `{folder}` is not under {code} {FOLDERS_KEY[job]} after the edit")
        if info["yaml"].startswith("error"):
            problems.append(f"{ypath}: YAML {info['yaml']}")
        info["terragrunt"] = tg
        out["jobs"][job] = info
    missing = {j: i["terragrunt"]["missing"] for j, i in out["jobs"].items() if i["terragrunt"]["missing"]}
    out["ready_to_commit"] = not problems and not missing
    marks = load_marks(run)
    subject, body = mr_text(req, rec, out, progress_rows(plan, ids, marks), jira)
    cfg = run / "job-config"
    cfg.mkdir(parents=True, exist_ok=True)
    (cfg / APPLY_FILE).write_text(json.dumps({**out, "problems": problems}, indent=2) + "\n")
    (cfg / "commit-message.txt").write_text(subject + "\n\n" + body)
    (cfg / "mr-description.md").write_text(body)
    for job, i in out["jobs"].items():
        print(f"{job}: {i['file']}: {i['change'] or 'no change (already there)'}; YAML {i['yaml']}; Terragrunt "
              + (f"missing {', '.join(i['terragrunt']['missing'])}" if i["terragrunt"]["missing"] else "all set"))
    stat = git(repo, "diff", "--stat", a.base).stdout.strip()
    print(stat or "no change in the worktree")
    print(f"draft: {cfg / 'commit-message.txt'}, {cfg / 'mr-description.md'}")
    if problems:
        for p in problems:
            print(f"problem: {p}", file=sys.stderr)
        sys.exit(2)
    if missing:
        print(f"not ready to commit: Terragrunt values missing ({'; '.join(f'{j}: ' + ', '.join(m) for j, m in missing.items())})"
              f": run molb-util `npm run generate-terragrunt-config` and paste the KMS values into the worktree's "
              f"{hcl} (never plain text), then re-run apply", file=sys.stderr)
        sys.exit(NOT_READY)
    files = sorted({i["file"] for i in out["jobs"].values() if i["change"]}
                   | {i["terragrunt"]["file"] for i in out["jobs"].values() if i["terragrunt"]["changed"]})
    if not stat:
        print(f"OK: nothing to change, {a.base} already has these settings (no merge request needed)")
    elif git(repo, "status", "--porcelain").stdout.strip():
        print("OK: ready to commit: " + " ".join(files))
    else:
        print(f"OK: already committed on `{branch}`: push it and open the merge request")


OTHER_CODE = 4           # deploy-check: the running image has code that is not on the base branch


def cmd_deploy_check(a):
    """Before a deploy of a job: is the image running in the env built from code on the base branch? Image tags end
    with the commit (`…-<pipeline>-<sha8>`). A commit not on the base is someone's branch: the deploy replaces it."""
    repo, tag = Path(a.repo), a.image.rsplit(":", 1)[-1]
    m = re.search(r"-([0-9a-f]{8,40})$", tag)
    if not m:
        die(f"--image {a.image}: no commit at the end of the tag (expected …-<sha8>)", 2)
    sha, path, via = m.group(1), f"{JOB_ROOT}/{JOBS[a.job]}", ""
    if git(repo, "cat-file", "-e", f"{sha}^{{commit}}").returncode != 0:
        # MR pipelines build merged-result commits that later vanish: find the branch the tag is named after
        slug = re.sub(r"-\d+-[0-9a-f]{8,40}$", "", tag).lower()
        heads = [ln.split("\t") for ln in git(repo, "ls-remote", "--heads", "origin").stdout.splitlines() if "\t" in ln]
        hit = [(h, r[len("refs/heads/"):]) for h, r in heads
               if re.sub(r"[^a-z0-9]+", "-", r[len("refs/heads/"):].lower()).strip("-") == slug]
        if not hit:
            die(f"commit {sha} of the running image is not in {repo} and no branch on origin matches `{slug}`: "
                f"`git -C {repo} fetch origin`, then run deploy-check again (or check the image by hand)", 2)
        head, branch = hit[0]
        if git(repo, "cat-file", "-e", f"{head}^{{commit}}").returncode != 0:
            die(f"the running image comes from branch `{branch}`: `git -C {repo} fetch origin {branch}`, then run "
                "deploy-check again", 2)
        sha, via = head, f" (image commit gone: a merged-result build of branch `{branch}`; compared its head)"
    if git(repo, "merge-base", "--is-ancestor", sha, a.base).returncode == 0:
        ahead = git(repo, "log", "--oneline", f"{sha}..{a.base}", "--", path).stdout.strip().splitlines()
        print(f"OK: the running image ({sha}) is on {a.base}; the deploy adds {len(ahead)} commit(s) of {JOBS[a.job]}"
              + "".join(f"\n  + {c}" for c in ahead))
        return
    branches = [b.strip() for b in git(repo, "branch", "-r", "--contains", sha).stdout.splitlines() if b.strip()]
    lost = git(repo, "log", "--oneline", f"{a.base}..{sha}", "--", path).stdout.strip().splitlines()
    stat = git(repo, "diff", "--stat", f"{a.base}...{sha}", "--", path).stdout.strip()
    print(f"WARNING: the running image ({tag}) is built from {sha}{via}, which is not on {a.base}"
          + (f" (branch {', '.join(branches)})" if branches else "") + f". Deploying {a.base} removes its "
          f"{JOBS[a.job]} changes from the env:" + "".join(f"\n  - {c}" for c in lost)
          + (f"\n{stat}" if stat else "\n  (no change to this job: other services only)"))
    sys.exit(OTHER_CODE if lost else 0)


def save_marks(run: Path, marks: dict):
    (run / PROGRESS).write_text(json.dumps({"schema": SCHEMA, "marks": marks}, indent=2) + "\n")


def cmd_mr(a):
    run = Path(a.run)
    req, plan, ids = run_files(run)
    marks = load_marks(run)
    r = step_row(progress_rows(plan, ids, marks), "Step 9")
    if r is None:
        die("the plan has no Step 9 (job settings) row", 2)
    if not re.fullmatch(r"https://[^\s/]+/\S+/-/merge_requests/\d+", a.url):
        die("--url: expected a GitLab merge request URL (https://…/-/merge_requests/N)", 2)
    marks[r["key"]] = {"state": "mr_open", "at": now_utc(), "mr": a.url,
                       **({"branch": a.branch} if a.branch else {}), **({"commit": a.commit} if a.commit else {})}
    save_marks(run, marks)
    print(f"OK: row {r['n']} {row_title(r)} -> merge request open: {a.url}")
    print(refresh_plan_md(run, req, plan, ids), end="")


# ---------------------------------------------------------------- report

def read_calls(run: Path) -> list:
    p = run / "calls.jsonl"
    if not p.exists():
        return []
    rows = []
    for line in p.read_text().splitlines():
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    return rows


def step_state(step, item) -> str:
    if item.get("id"):
        return {"manual": "✅ recorded", "existing": "✅ in CFT already"}.get(item.get("source"), "✅ created")
    if item.get("status") in (None, "") and step.get("blocked"):
        return "⛔ blocked: " + step["blocked"]
    return {None: "not run", "unknown": "⚠️ unknown outcome", "exists_in_cft": "⚠️ exists in CFT",
            "error": "❌ not sent"}.get(item.get("status"), f"❌ {item.get('status')}")


def secret_var(own: str, field: str, n: dict) -> str:
    """Shell variable for a decrypted one-time secret: what it is used for, not the CFT field name."""
    if own == f"app:{n['gobiz_app']}" and field == "sftpClientPassword":
        return "GOBIZ_SSH_PASSWORD"                       # molb-util generate-terragrunt-config input
    return "AGENCY_" + re.sub(r"[^A-Z0-9]+", "_", field.upper())   # handed to the agency (guide Step 10)


def evidence_lines(run: Path) -> list:
    """The run's verification log (cft_evidence.py), one row per screenshot / recording set."""
    log_path = run / "evidence" / "evidence.json"
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import cft_evidence  # noqa: E402  (imports cft_onboard lazily, so no cycle at load time)
    log = cft_evidence.load_log(run / "evidence")
    checks = ["", "### Step 8 checks (fully verified = every check ✅)", ""] + cft_evidence.checks_table(
        cft_evidence.check_status(run, log), cft_evidence.uncovered(log))
    if not log_path.is_file():
        return [f"- none recorded yet: `cft_evidence.py capture {run} …` (agent checks) or `blur` (a person's "
                "screenshots)"] + checks
    return cft_evidence.rows_table(json.loads(log_path.read_text())) + [
        "", "Files in `evidence/` (critical data blurred); unblurred originals in `evidence/raw/` are never attached."
    ] + checks


def report_markdown(run: Path, req, plan, ids, calls, config_dir, recon=None) -> str:
    n, items = names_for(req, recon), ids["items"]
    dirs = req["directions"]
    direction_text = ", ".join(
        f"{label} ({'encrypted' if dirs[k]['encrypted'] else 'not encrypted'})"
        for k, label in (("gobiz_to_agency", "GoBiz to agency"), ("agency_to_gobiz", "agency to GoBiz")) if dirs[k]["enabled"])
    lines = [f"# CFT onboarding run: {req['agency']['name']} ({req['agency']['code']}) on {req['env']}", "",
             "## Request", "", "| Item | Value |", "|---|---|",
             f"| Form response | `{req['source']['response_id']}` ({req['source']['timestamp']}) |",
             f"| Protocol, zone | {req['protocol']}, {req['zone']} ({req['zone_label']}) |",
             f"| Team | {req['team'] or '—'} |", f"| Directions | {direction_text} |",
             f"| Agency webhook | {'yes' if req['webhook']['wanted'] else 'no'} |",
             f"| IP allow-list | {len(req['ip_allow_list']['entries'])} entr(ies)"
             + (" — needed" if req["ip_allow_list"]["needed"] else "") + " |", ""]
    if recon:
        dec = recon["decisions"]
        lines += ["## Existing setup in CFT", "", f"- Change type: **{recon['change_type']}**"
                  + (f" ({', '.join(recon['kinds'])})" if recon["kinds"] else "")]
        lines += [f"- `{q['id']}`: " + (f"**{q['answer']}**" if q["answer"] else "open") for q in recon["questions"]]
        if dec.get("channel") == "replace":
            lines.append(f"- Channel: **replace** — portal edit of {dec['app_edit']['app']}: "
                         + "; ".join(dec["app_edit"]["changes"]))
        elif dec.get("channel") == "parallel":
            lines.append(f"- Channel: **parallel** — second channel `{n['agency_app']}`; {dec['old_app']} stays")
        lines += [f"- Portal edit: `{e['workflow']}` — {'; '.join(e['fixes'])}" for e in dec["edits"]]
        lines += [f"- Deactivate: `{x['workflow']}`" for x in dec["deactivate"]]
        lines += [f"- Stopped: {dec['stopped']}"] if dec.get("stopped") else []
        lines += ["- Details: `reconcile.md`", ""]
    marks = load_marks(run)
    lines += progress_markdown(plan, ids, marks) + [""]
    state = {r["mi"]: r["state"] for r in progress_rows(plan, ids, marks) if "manual" in r}
    lines += ["## CFT calls", "", "| # | Create | Name | Result | CFT code | ID |", "|---|---|---|---|---|---|"]
    for s in plan["steps"]:
        it = items.get(f"{s['kind']}:{s['name']}", {})
        lines.append(f"| {s['id']} | {s['kind']} | `{s['name']}` | {step_state(s, it)} | {it.get('code') or '—'} "
                     f"| {it.get('id') or '—'} |")
    lines += ["", f"Calls made by this run: {len(calls)} ("
              + ", ".join(f"{c['op']} {c['target']} → {c['status']}".replace("  ", " ") for c in calls) + ")."
              if calls else "Calls made by this run: none.", "", "## Steps for a person", ""]
    for i, m in enumerate(plan["manual"], 1):
        recs = m.get("record", [])
        left = [r for r in recs if not items.get(r, {}).get("id")]
        mark = {"skipped": "⏭"}.get(state.get(i - 1), "✅" if state.get(i - 1) in FINISHED else "⬜")
        vals = "; ".join(f"`{v}`" for v in m["values"])
        lines.append(f"{i}. {mark} **{m['guide']}** — {m['what']}" + (f": {vals}" if vals else ""))
        for r in left:
            lines.append(f"   - record: `cft_onboard.py record {run} --name \"{r.split(':', 1)[1]}\" --id <ID>`")
    lines += ["", "## Evidence (verification log)", ""] + evidence_lines(run)
    enc_path = run / "secrets.enc.json"
    lines += ["", "## Secrets", ""]
    if enc_path.exists():
        enc = json.loads(enc_path.read_text())
        for own, rec in enc.items():
            lines.append(f"- `{own}`: {', '.join(rec['fields'])} — RSA-OAEP ciphertext in `secrets.enc.json`, "
                         f"key `{rec['key']}` (this machine only)")
        lines += ["", "Decrypt into a variable, never onto the screen:", "", "```sh"]
        for own, rec in enc.items():
            for field in rec["fields"]:
                var = secret_var(own, field, n)
                lines.append(f"{var}=\"$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))[sys.argv[2]]"
                             f"[\"fields\"][sys.argv[3]])' {enc_path} '{own}' {field} | base64 -d | openssl pkeyutl "
                             f"-decrypt -inkey {rec['key']} -pkeyopt rsa_padding_mode:oaep)\"")
        lines.append("```")
    else:
        lines.append("- none received (no create returned a one-time secret)")
    if req["webhook"]["wanted"]:
        lines.append(f"- Agency webhook password: {WEBHOOK_PASSWORD_NOTE}.")
    lines += ["", "## Job settings", ""]
    written = sorted(p.name for p in config_dir.glob("*.txt")) if config_dir and config_dir.exists() else []
    lines += ([f"- `{config_dir.name}/{w}`" for w in written] if written
              else [f"- not written yet: `cft_onboard.py config {run} --out {run / 'job-config'}`"])
    lines += ["", "## Next actions", ""]
    nxt = []
    for s in plan["steps"]:
        it = items.get(f"{s['kind']}:{s['name']}", {})
        if it.get("id"):
            continue
        if it.get("status") == "unknown":
            nxt.append(f"Check the portal for `{s['name']}` (last create had an unknown outcome), then record its ID")
        elif it.get("status") == "exists_in_cft":
            nxt.append(f"Look up `{s['name']}` in the portal and record its ID")
        elif it.get("status") == 429:
            nxt.append(f"`{s['name']}`: CFT quota or rate limit ({it.get('code')}); ask the CFT team, then create again")
        elif s.get("blocked"):
            nxt.append(f"`{s['name']}`: {s['blocked']}")
        else:
            waits = [r for r in s["needs"] + s.get("after", []) if not items.get(r, {}).get("id")]
            nxt.append(f"`{s['name']}`: create or record {', '.join(f'`{w}`' for w in waits)} first" if waits
                       else f"Create `{s['name']}` (needs the developer's yes)")
    lines += [f"{i}. {t}" for i, t in enumerate(nxt, 1)] or ["1. All CFT calls done; finish the steps for a person"]
    if recon:
        lines += ["", "## Suggested next steps (reconcile)", ""] + [f"{i}. {t}" for i, t in enumerate(recon["next"], 1)]
    return "\n".join(lines) + "\n"


def cmd_report(a):
    run = Path(a.run)
    req, plan, ids = run_files(run)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report_markdown(run, req, plan, ids, read_calls(run), Path(a.config) if a.config else run / "job-config",
                                   load_rec(run)))
    print(f"OK: report -> {out}")


# ---------------------------------------------------------------- cli

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("check", help="check one form response -> request.json")
    p.add_argument("csv")
    p.add_argument("--env", required=True, help="staging | prod (must match the form)")
    p.add_argument("--out", required=True, help="run folder")
    p.add_argument("--team", help="team name for a multi-team agency (the form has no team field)")
    p.add_argument("--env-label", help="env part of the workflow names (default: --env), for example stg to stay within 24; webhook names keep --env")
    p.add_argument("--gobiz-ssh-pub", help="GoBiz SSH public key file from guide Step 2")
    p.add_argument("--gobiz-pgp-pub", help="GoBiz PGP public key file from guide Step 5b (KEY 4, agency to GoBiz "
                   "encryption): `gpg --armor --export <key ID>`")
    p.add_argument("--response-id", help="pick one response when the export holds several")
    p.add_argument("--allow-test", action="store_true", help="accept the TEST agency (proof of concept only)")
    p.set_defaults(fn=cmd_check)

    p = sub.add_parser("plan", help="request.json -> run-plan.json + run-plan.md")
    p.add_argument("request")
    p.add_argument("--out", required=True)
    p.set_defaults(fn=cmd_plan)

    p = sub.add_parser("record", help="record an ID made in the portal -> ids.json")
    p.add_argument("run")
    p.add_argument("--name", required=True)
    p.add_argument("--id", required=True)
    p.add_argument("--kind", choices=KINDS)
    p.set_defaults(fn=cmd_record)

    p = sub.add_parser("status", help="where the run is: done, now, next, waiting -> stdout + run-plan.md")
    p.add_argument("run")
    p.add_argument("--brief", action="store_true", help="summary + the forms to do now (no plan table)")
    p.set_defaults(fn=cmd_status)

    p = sub.add_parser("done", help="mark a person's step without an ID (test, merge request, hand-over) done")
    p.add_argument("run")
    p.add_argument("--row", type=int, required=True, help="row number from `status` / run-plan.md")
    p.add_argument("--skip", action="store_true", help="the step is not needed here (needs --note)")
    p.add_argument("--note", help="why (shown in the plan and the report)")
    p.add_argument("--undo", action="store_true", help="clear the mark")
    p.set_defaults(fn=cmd_done)

    p = sub.add_parser("reconcile", help="compare what is already in CFT (cft_call.py reads) with the form -> "
                       "reconcile.json + reconcile.md, questions with side effects, next steps; updates the plan")
    p.add_argument("run")
    p.add_argument("--answer", action="append", default=[], metavar="QUESTION=OPTION")
    p.add_argument("--set", action="append", default=[], metavar="NAME=VALUE",
                   help=f"choose a new name: {', '.join(SETTABLE)}")
    p.add_argument("--repo", help="monorepo checkout: check the job settings already there (names only)")
    p.add_argument("--repo-ref", default="origin/master", help='git ref to read (default origin/master; "" = working tree)')
    p.set_defaults(fn=cmd_reconcile)

    p = sub.add_parser("config", help="ready-to-paste job settings")
    p.add_argument("run")
    p.add_argument("--out", required=True)
    p.set_defaults(fn=cmd_config)

    p = sub.add_parser("apply", help="put the job settings into a molb-monorepo worktree (new branch) and check them")
    p.add_argument("run")
    p.add_argument("--repo", required=True, help="molb-monorepo worktree on a new branch off the latest origin/master")
    p.add_argument("--base", default="origin/master", help="ref the branch must contain (default origin/master)")
    p.add_argument("--jira", help="Jira key for the draft commit message and merge request")
    p.set_defaults(fn=cmd_apply)

    p = sub.add_parser("mr", help="record the job settings merge request on the Step 9 row")
    p.add_argument("run")
    p.add_argument("--url", required=True)
    p.add_argument("--branch")
    p.add_argument("--commit")
    p.set_defaults(fn=cmd_mr)

    p = sub.add_parser("deploy-check", help="before a deploy: is the image running in the env built from the base branch?")
    p.add_argument("--repo", required=True, help="molb-monorepo checkout (fetched)")
    p.add_argument("--image", required=True, help="image now in the env (aws-access: ecs describe-task-definition)")
    p.add_argument("--job", choices=sorted(JOBS), default="send")
    p.add_argument("--base", default="origin/master")
    p.set_defaults(fn=cmd_deploy_check)

    p = sub.add_parser("report", help="run report (Markdown)")
    p.add_argument("run")
    p.add_argument("--out", required=True)
    p.add_argument("--config", help="folder written by config (default: <run>/job-config)")
    p.set_defaults(fn=cmd_report)

    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
