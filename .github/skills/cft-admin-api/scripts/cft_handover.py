#!/usr/bin/env python3
"""CFT guide Step 10: the agency's account details in a password-protected zip, attached to the Jira card.

  build <run> [--agency-key-file FILE] [--clipboard] [--force]
        Decrypts the agency app's one-time secret from <run>/secrets.enc.json with this run's key (only the machine
        that ran the create has it) in memory, writes the credentials file of the Step 10 form into a private temp
        folder (0700), zips it with `zip -e` (the password is typed through expect from an environment variable, never
        on a command line), checks the zip (every field there, opens with the password, a wrong one is refused) and
        deletes the temp folder -> <run>/handover/<zip> (0600) + <run>/handover/handover.json (no secrets).
        The password: 10 letters and digits -> <key folder>/zip-password.<zip without .zip>.txt (0600)
        [+ the clipboard]. A zip already there is kept unless --force (refused once it is attached to Jira).
        --agency-key-file: the public key the agency encrypts its files to GoBiz with (KEY 3), when the form asks for
        agency-to-GoBiz encryption; default <run>/keys/<KEY 3 name>.asc, saved by its create (cft_call.py).
  attach <run> --issue KEY [--update] [--accept-open REASON]
        Gate first (no network): every Step 8 check that can be done before the hand-over (cft_evidence.py `checks`:
        the GoBiz upload, the portal Logs) must be verified by evidence that covers it with verdict pass; one open
        or failed -> refused (exit 2) with how to close it, unless --accept-open REASON (the developer's explicit
        decision; the comment then lists them as not verified with the reason). Then uploads the zip to the Jira
        issue (one POST; jira_publish retries only an HTTP 429) and checks it is listed, then the blurred .png of each
        verified check the same way, then posts one comment that links the attachment, lists what is in it (file and
        field names, no values), says the password is sent separately (never on the card), shows each verified check
        with its screenshot(s) and asks the agency to confirm the checks that need these account details (webhook,
        download / upload). Same name and size already attached -> not uploaded again; same name, other size ->
        refused before any upload; the comment already there (its marker line) with the same text -> not posted
        again; with other text -> left as it is unless --update, which edits that comment in place (its old text
        kept in handover/comment-<id>.<UTC>.bak.json). -> handover.json.
  preview <run> [--accept-open REASON]
        The Step 8 checks (verified / open / after the hand-over, how to close each open one), whether `attach` would
        post, the files and the comment text (no network, no secret).
  password <run> [--clipboard]
        Prints the zip password (only when the developer asks for it in the chat), or copies it to the clipboard.

Secrets never go to stdout (except `password`), the workspace or a command line. Network: attach only.
Env for attach: JIRA_BASE_URL, JIRA_EMAIL, JIRA_TOKEN (source ~/.zshenv). Runs unsandboxed (key under ~, Jira TLS).
Exit: 0 OK · 1 error · 2 not possible here (secret made by a person, key not on this machine, zip changed, conflict).
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import secrets as rnd
import shutil
import string
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import cft_onboard as co  # noqa: E402

PW_LEN = 10
ALNUM = string.ascii_letters + string.digits
ISSUE = re.compile(r"^[A-Z][A-Z0-9]+-\d+$")
TEST_STEP = "Step 8"
CURL_GUIDE = "https://docs.developer.tech.gov.sg/docs/cft-user-guide/integrations/testing-with-curl"
EXPECT = """log_user 0
set timeout 30
spawn zip -e -X [lindex $argv 0] {*}[lrange $argv 1 end]
foreach prompt {"Enter password:" "Verify password:"} {
  expect {
    -exact $prompt { send -- "$env(CFT_ZIP_PW)\\r" }
    timeout { exit 3 }
    eof { exit 4 }
  }
}
expect eof
catch wait r
exit [lindex $r 3]
"""


def die(msg, code=1):
    co.die(msg, code)


def spec_of(run: Path):
    req, _plan, ids = co.run_files(run)
    rec = co.load_rec(run) if (run / "reconcile.json").exists() else None
    n = co.names_for(req, rec)
    return req, n, co.handover_spec(req, n), ids["items"]


def decrypt(run: Path, own: str, field: str):
    """The one-time secret (str) and the folder of this run's key; never written anywhere."""
    path = run / "secrets.enc.json"
    rec = (co.load_json(path) if path.exists() else {}).get(own) or {}
    if field not in rec.get("fields", {}):
        die(f"no `{field}` of `{own.split(':', 1)[1]}` in secrets.enc.json: a person created it, so its one-time "
            "secret stays with them; build the zip by hand (Step 10 form)", 2)
    key = Path(os.path.expanduser(rec["key"]))
    if rec.get("scheme") != "RSA-OAEP" or not key.is_file():
        die(f"this run's key {key} is not on this machine: only the machine that ran the create can decrypt", 2)
    r = subprocess.run(["openssl", "pkeyutl", "-decrypt", "-inkey", str(key), "-pkeyopt", "rsa_padding_mode:oaep"],
                       input=base64.b64decode(rec["fields"][field]), capture_output=True, timeout=30)
    if r.returncode or not r.stdout:
        die(f"decrypt of `{field}` failed: {r.stderr.decode(errors='replace')[:200]}")
    return r.stdout.decode().rstrip("\n"), key.parent


def pw_file(key_dir: Path, zip_name: str) -> Path:
    return key_dir / f"zip-password.{zip_name.removesuffix('.zip')}.txt"


def recorded_pw_file(run: Path, h: dict, spec) -> Path | None:
    """handover.json's password file, else the default one next to this run's key (no decrypt)."""
    if h.get("password_file"):
        return Path(h["password_file"])
    path = run / "secrets.enc.json"
    rec = (co.load_json(path) if path.exists() else {}).get(spec["secret"][0]) or {}
    return pw_file(Path(os.path.expanduser(rec["key"])).parent, spec["zip"]) if rec.get("key") else None


def write_private(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)


def clipboard(text: str):
    if not shutil.which("pbcopy"):
        die("no pbcopy on this machine: use `password <run>` instead")
    subprocess.run(["pbcopy"], input=text.encode(), check=True, timeout=10)


def credentials_text(spec, items, secret: str) -> str:
    def value(v):
        v = co.fill_ids(v, items)
        if v.startswith("<ID of"):
            die(f"{v[1:-1]}: record the ID first (`cft_onboard.py record`)", 2)
        return secret if v == co.SECRET else v
    return "".join(f"{k}: {value(v)}\n" for k, v in spec["fields"])


def check_zip(zp: Path, files, pw: str, must_hold: list) -> dict:
    with zipfile.ZipFile(zp) as z:
        names = z.namelist()
        if sorted(names) != sorted(files):
            raise SystemExit(f"ERROR: zip holds {names}, expected {files}")
        if not all(i.flag_bits & 0x1 for i in z.infolist()):
            raise SystemExit("ERROR: a file in the zip is not encrypted")
        body = z.read(files[0], pwd=pw.encode()).decode()
        missing = [i for i, s in enumerate(must_hold) if s not in body]
        if missing:
            raise SystemExit(f"ERROR: the credentials file lacks field(s) #{', #'.join(str(i + 1) for i in missing)}")
        wrong = "".join(rnd.choice(ALNUM) for _ in range(PW_LEN))
        try:
            z.read(files[0], pwd=wrong.encode())
            raise SystemExit("ERROR: the zip opened with a wrong password")
        except (RuntimeError, zipfile.BadZipFile, zlib.error):
            pass
    return {"files": len(names), "encrypted": True, "fields": len(must_hold), "wrong_password_refused": True}


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load_handover(run: Path) -> dict:
    p = run / "handover" / "handover.json"
    return co.load_json(p) if p.exists() else {}


def save_handover(run: Path, h: dict):
    (run / "handover" / "handover.json").write_text(json.dumps(h, indent=2) + "\n")


def cmd_build(a):
    run = Path(a.run)
    req, n, spec, items = spec_of(run)
    for tool in ("zip", "expect", "openssl"):
        if not shutil.which(tool):
            die(f"`{tool}` is not on PATH")
    out = run / "handover" / spec["zip"]
    h = load_handover(run)
    if h.get("attached") and h.get("zip") == spec["zip"]:
        die(f"{spec['zip']} is already attached to {h['attached']['issue']}: a new zip needs a new name; "
            "remove the attachment first if it must be replaced", 2)
    if out.exists() and not a.force:
        die(f"{out} is already there (password in {h.get('password_file', 'its password file')}); --force builds "
            "a new one with a new password", 2)
    key_src = None
    if spec["key_file"]:
        saved = run / "keys" / f"{n['key_agency_to_gobiz_decrypt']}.asc"       # cft_call.py create of KEY 3
        key_path = Path(a.agency_key_file) if a.agency_key_file else saved if saved.exists() else None
        if key_path is None:
            die(f"the zip needs {spec['key_file']} (KEY 3's public key, portal → Keys → "
                f"`{n['key_agency_to_gobiz_decrypt']}`; not in {saved}): give --agency-key-file", 2)
        key_src = key_path.read_bytes()
        if b"BEGIN PGP PUBLIC KEY BLOCK" not in key_src:
            die(f"{key_path} is not an ASCII-armoured PGP public key", 2)
    secret, key_dir = decrypt(run, *spec["secret"])
    text = credentials_text(spec, items, secret)
    pw = "".join(rnd.choice(ALNUM) for _ in range(PW_LEN))
    tmp = Path(tempfile.mkdtemp(prefix="cft-handover-"))
    try:
        os.chmod(tmp, 0o700)
        write_private(tmp / spec["cred"], text.encode())
        if key_src:
            write_private(tmp / spec["key_file"], key_src)
        (tmp / "zip.exp").write_text(EXPECT)
        zp = tmp / spec["zip"]
        r = subprocess.run(["expect", "-f", str(tmp / "zip.exp"), str(zp), *spec["files"]], cwd=tmp,
                           env={**os.environ, "CFT_ZIP_PW": pw}, capture_output=True, text=True, timeout=60)
        if r.returncode or not zp.exists():
            die(f"zip -e failed (exit {r.returncode})")
        checks = check_zip(zp, spec["files"], pw, [f"{k}: " for k, _ in spec["fields"]] + [secret])
        write_private(out, zp.read_bytes())
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    pf = pw_file(key_dir, spec["zip"])
    write_private(pf, pw.encode() + b"\n")
    if a.clipboard:
        clipboard(pw)
    h = {"schema": 1, "zip": spec["zip"], "path": str(out), "size": out.stat().st_size, "sha256": sha256(out),
         "files": spec["files"], "fields": [k for k, _ in spec["fields"]], "built_at": co.now_utc(),
         "password_file": str(pf), "checks": checks}
    save_handover(run, h)
    print(f"OK: {out} ({h['size']} B, {len(spec['files'])} file(s), fields: {', '.join(h['fields'])}); checks: "
          f"opens with the password, wrong password refused, every field there; temp folder deleted")
    print(f"password: {pf} (0600){' + clipboard' if a.clipboard else ''} — send it over Slack, never in Jira")


def marker(zip_name: str) -> str:
    return f"cft hand-over {zip_name}"


def jira_module():
    """qa-evidence-testing's jira_publish (REST calls, upload, wiki escaping); auth is set by `attach` only."""
    sys.path.insert(0, str(HERE.parents[1] / "qa-evidence-testing" / "scripts"))
    import jira_publish as jp
    return jp


def test_state(run: Path) -> dict:
    """Step 8 for the hand-over (cft_evidence.check_status): every check, the ones that block the hand-over (open or
    failed: nothing posted while one is left, unless the developer accepts it with a reason), and per verified check
    the blurred .png of the evidence that proves it (kept at the top of evidence/: never raw/, .mp4, .cast, .txt)."""
    import cft_evidence as ce
    log = ce.load_log(run / "evidence")
    status = ce.check_status(run, log)
    items = {it["id"]: it for it in log["items"]}
    for c in status:
        c["shots"] = [{"id": i, "file": f, "path": run / "evidence" / f, "caption": items[i].get("caption", "")}
                      for i in (c["by"] if c["state"] == "verified" else [])
                      for f in items[i]["files"] if f.endswith(".png") and (run / "evidence" / f).is_file()]
    shots = list({s["file"]: s for c in status for s in c["shots"]}.values())
    return {"status": status, "blocking": [c for c in status if c["state"] in ("open", "failed")], "shots": shots,
            "table": ce.checks_table(status, ce.uncovered(log))}


def wiki(text: str) -> str:
    """Free text for Jira wiki: escaped, `code` spans as {{monospace}}."""
    return re.sub(r"`([^`]+)`", lambda m: "{{" + m.group(1) + "}}", jira_module().esc(text))


def comment_body(req, n, spec, state=None, accepted=None) -> str:
    """Jira wiki markup: the attachment, what is in it (names only), that the password comes separately, then the
    Step 8 test: each check GoBiz verified before the hand-over with its blurred screenshot(s), any the developer
    accepted as open (with the reason), and the checks the agency is asked to confirm with these account details."""
    code, env, proto = req["agency"]["code"].upper(), req["env"], req["protocol"]
    lines = [f"h4. CFT {env} hand-over: {code} ({n['agency_app']}, {proto})",
             f"[^{spec['zip']}] — password-protected zip with {code}'s CFT {env} account details for {{{{{n['agency_app']}}}}}:",
             f"* {spec['cred']}: {', '.join(k for k, _ in spec['fields'])}"]
    if spec["key_file"]:
        lines.append(f"* {spec['key_file']}: {code}'s PGP public key for agency-to-GoBiz files")
    lines += ["", "The *zip password will be sent separately* (Slack), never on this card."]
    if proto == "HTTPS":
        lines.append(f"Test the endpoint with the CFT curl guide: {CURL_GUIDE}")
    status = (state or {}).get("status", [])
    done, shown = [c for c in status if c["state"] == "verified" and c["before_handover"]], set()
    if done:
        lines += ["", f"h5. Connection test ({TEST_STEP}): verified by GoBiz before this hand-over"]
        for c in done:
            lines.append(f"# *Verified* — {wiki(c['what'])}")
            for s in c["shots"]:
                if s["file"] not in shown:
                    shown.add(s["file"])
                    lines += [f"!{s['file']}|width=720!", f"_{wiki(s['caption'])}_"]
        lines += ["", "_Screenshots are blurred: secrets, keys and emails are removed before they are kept._"]
    if accepted:
        lines += ["", "h5. Not verified before this hand-over"]
        lines += [f"# {wiki(c['what'])}" for c in (state or {}).get("blocking", [])]
        lines += [f"_Reason: {wiki(accepted)}_"]
    ask = [c for c in status if c["state"] != "verified" and not c["before_handover"]]
    if ask:
        lines += ["", f"h5. Please confirm on this card ({code}, with the account details in the zip)"]
        lines += [f"# {wiki(c['what'])}" for c in ask]
        lines.append(f"_Reply here (a screenshot helps). The {env} onboarding is fully verified once these are "
                     "confirmed._")
    lines += ["", "{color:#97a0af}" + marker(spec["zip"]) + "{color}"]
    return "\n".join(lines)


def gate(state: dict, accepted) -> None:
    """The hand-over waits until Step 8 is verified as far as it can be before it (no `partly verified` post)."""
    if state["blocking"] and not accepted:
        die("Step 8 is not fully verified before the hand-over, so nothing is posted yet:\n"
            + "\n".join(state["table"]) + "\nClose the open check(s) above (then `preview` again), or, only on the "
            "developer's explicit decision, --accept-open REASON (the comment then lists them as not verified)", 2)


def same_text(a: str, b: str) -> bool:
    return a.replace("\r\n", "\n").strip() == b.replace("\r\n", "\n").strip()


def find_comment(jp, key: str, mark: str):
    start = 0
    while True:
        page = jp.api("GET", f"/rest/api/2/issue/{key}/comment?startAt={start}&maxResults=100") or {}
        for cm in page.get("comments", []):
            if mark in (cm.get("body") or ""):
                return cm
        start += len(page.get("comments", []))
        if start >= page.get("total", 0) or not page.get("comments"):
            return None


def cmd_attach(a):
    run = Path(a.run)
    if not ISSUE.match(a.issue):
        die(f"--issue {a.issue!r} is not a Jira key", 2)
    req, n, spec, _items = spec_of(run)
    zp = run / "handover" / spec["zip"]
    if not zp.is_file():
        die(f"{zp} is not there: run `build` first", 2)
    h = load_handover(run)
    if not h:
        print(f"WARNING: no handover.json: {spec['zip']} was not made by `build`, so its checks are not recorded",
              file=sys.stderr)
        h = {"schema": 1, "zip": spec["zip"], "path": str(zp), "size": zp.stat().st_size, "sha256": sha256(zp),
             "files": spec["files"], "built_at": None, "checks": None}
        pf = recorded_pw_file(run, {}, spec)
        if pf and pf.is_file():
            h["password_file"] = str(pf)
    elif h.get("sha256") != sha256(zp):
        die(f"{zp} changed since `build` (sha256 differs): build it again", 2)
    ts = test_state(run)
    gate(ts, a.accept_open)   # before any network call
    shots = ts["shots"]
    jp = jira_module()
    jp.BASE = jp.env("JIRA_BASE_URL").rstrip("/")
    jp.AUTH = "Basic " + base64.b64encode(f"{jp.env('JIRA_EMAIL')}:{jp.env('JIRA_TOKEN')}".encode()).decode()

    def listed():
        res = jp.api("GET", f"/rest/api/2/issue/{a.issue}?fields=attachment") or {}
        return {x["filename"]: x for x in (res.get("fields") or {}).get("attachment") or []}

    files = [(spec["zip"], zp)] + [(s["file"], s["path"]) for s in shots]
    have = listed()
    clash = [f"{name} ({have[name].get('size')} B there, this one {p.stat().st_size} B)" for name, p in files
             if name in have and int(have[name].get("size", -1)) != p.stat().st_size]
    if clash:   # checked before any upload, so nothing is half done
        die(f"{a.issue} already has {'; '.join(clash)}: remove it on the card first or keep that one", 2)
    att = {}
    for name, p in files:
        size, got = p.stat().st_size, have.get(name)
        if got:
            state = "already attached (same name and size), not uploaded again"
        else:
            jp.upload_file(a.issue, name, str(p))
            have = listed()
            got = have.get(name)
            if not got or int(got.get("size", -1)) != size:
                die(f"upload sent, but {a.issue} does not list {name} with {size} B: check the card before trying again")
            state = "attached"
        att[name] = str(got.get("id"))
        if name == spec["zip"]:
            h["attached"] = {"issue": a.issue, "id": att[name], "size": size, "at": co.now_utc(),
                             "url": f"{jp.BASE}/browse/{a.issue}"}
        save_handover(run, h)
        print(f"OK: {name} {state} on {a.issue} (attachment {att[name]}, {size} B)")
    h["evidence"] = [{"evidence": s["id"], "file": s["file"], "attachment": att[s["file"]]} for s in shots]
    h["test"] ={c["key"]: c["state"] for c in ts["status"]}
    if a.accept_open:
        h["accepted_open"] = {"checks": [c["key"] for c in ts["blocking"]], "reason": a.accept_open, "at": co.now_utc()}
    save_handover(run, h)
    body = comment_body(req, n, spec, ts, a.accept_open if ts["blocking"] else None)
    cm = find_comment(jp, a.issue, marker(spec["zip"]))
    current = True   # the comment on the card has this run's text (screenshots included)
    if not cm:
        cm = jp.api("POST", f"/rest/api/2/issue/{a.issue}/comment", body={"body": body}) or {}
        if not cm.get("id"):
            die(f"comment sent, but Jira returned no comment ID: check {a.issue} before trying again")
        cstate = "posted"
    elif same_text(cm.get("body") or "", body):
        cstate = "already there, not posted again"
    elif not a.update:
        current = False
        cstate = ("already there with other text, left as it is (`preview` shows the new text; --update edits it "
                  "in place)")
    else:
        bak = run / "handover" / f"comment-{cm['id']}.{co.now_utc().replace(':', '')}.bak.json"
        bak.write_text(json.dumps({"issue": a.issue, "id": str(cm["id"]), "body": cm.get("body")}, indent=2) + "\n")
        new = jp.api("PUT", f"/rest/api/2/issue/{a.issue}/comment/{cm['id']}", body={"body": body}) or {}
        if not same_text(new.get("body") or "", body):
            die(f"comment update sent, but Jira returned other text: check comment {cm['id']} on {a.issue} "
                f"(old text in {bak})")
        cstate = f"updated in place (old text in handover/{bak.name})"
        h.setdefault("comment", {})["updated_at"] = co.now_utc()
    old = h.get("comment", {})
    h["comment"] = {**old, "issue": a.issue, "id": str(cm.get("id")), "at": old.get("at") or co.now_utc(),
                    "url": f"{jp.BASE}/browse/{a.issue}?focusedCommentId={cm.get('id')}",
                    "evidence": [s["file"] for s in shots] if current else old.get("evidence", [])}
    save_handover(run, h)
    print(f"OK: comment {cstate} on {a.issue} (comment {cm.get('id')}: links the zip, "
          f"{len(shots)} {TEST_STEP} test screenshot(s), password sent separately)")


def cmd_preview(a):
    run = Path(a.run)
    req, n, spec, _items = spec_of(run)
    ts = test_state(run)
    zp = run / "handover" / spec["zip"]
    print(f"## {TEST_STEP} checks\n")
    print("\n".join(ts["table"]))
    ready = not ts["blocking"] or a.accept_open
    print(f"\nReady to post: {'yes' if not ts['blocking'] else 'only as accepted open' if ready else 'NO'}"
          + ("" if ready else f" — `attach` refuses until {', '.join(c['key'] for c in ts['blocking'])} "
             "is verified (or --accept-open REASON on the developer's explicit decision)"))
    print(f"Attach: {spec['zip']} ({zp.stat().st_size if zp.is_file() else 'not built yet'} B)"
          + "".join(f" · {s['file']} ({s['path'].stat().st_size} B)" for s in ts["shots"]))
    print("--- comment ---")
    print(comment_body(req, n, spec, ts, a.accept_open if ts["blocking"] else None))


def cmd_password(a):
    run = Path(a.run)
    _req, _n, spec, _items = spec_of(run)
    pf = recorded_pw_file(run, load_handover(run), spec)
    if not pf or not pf.is_file():
        die(f"no password file for {spec['zip']} ({pf or 'no key recorded in secrets.enc.json'}): run `build`", 2)
    pw = pf.read_text().strip()
    if a.clipboard:
        clipboard(pw)
        print(f"OK: password of {spec['zip']} copied to the clipboard")
    else:
        print(pw)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("run")
    b.add_argument("--agency-key-file")
    b.add_argument("--clipboard", action="store_true")
    b.add_argument("--force", action="store_true")
    t = sub.add_parser("attach")
    t.add_argument("run")
    t.add_argument("--issue", required=True)
    t.add_argument("--update", action="store_true", help="edit the hand-over comment in place when its text differs")
    v = sub.add_parser("preview")
    v.add_argument("run")
    for x in (t, v):
        x.add_argument("--accept-open", metavar="REASON",
                       help="post although Step 8 checks are open (only on the developer's explicit decision)")
    w = sub.add_parser("password")
    w.add_argument("run")
    w.add_argument("--clipboard", action="store_true")
    a = p.parse_args()
    {"build": cmd_build, "attach": cmd_attach, "preview": cmd_preview, "password": cmd_password}[a.cmd](a)


if __name__ == "__main__":
    main()
