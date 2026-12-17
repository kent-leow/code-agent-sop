#!/usr/bin/env python3
"""Render, audit, post/update and verify a structured QA evidence comment on a Jira issue (REST v2 wiki).

Layout: header bullets → verdict → AC summary table → legend → per AC: h2 + quoted criterion → one bordered
panel PER CASE (grey BEFORE / green AFTER / blue regression), each holding Setup → Expected → Observed →
numbered typed Evidence → Case result → then "Why this proves it". ACs are separated by a horizontal rule.

  audit-init --manifest M --art DIR                 write/refresh M.audit.json (one row per image / recording to check)
  render     --manifest M --art DIR [--out F]       validate (files, captions, audit) → wiki markup
  preview    --manifest M --art DIR                 render + read-only issue check (uploads, conflicts)
  publish    --manifest M --art DIR --confirmed     upload missing files, POST one new comment
  update     --manifest M --art DIR --comment-id N --confirmed
                                                    back up the live body, upload missing files, PUT new body
  verify     --manifest M --art DIR --comment-id N  read-only: rendered body has every panel + attachment,
                                                    no render errors

Audit gate (non-negotiable): every image AND recording referenced must have an entry in M.audit.json with
verdict "ok", a non-empty "shows" (what the reviewer actually saw), and the file's sha256 at audit time.
Changing a file after its audit invalidates it. The audit is filled by the agent after VIEWING each image /
a frame sheet of each annotated recording (one mid-window frame per annotated step).

Manifest (JSON):
{
  "issue_key": "MOLBLT-7864", "run_id": "MOLBLT-7864-qa-20261130T1605",
  "title": "QA evidence — QA env — MR 1405 — <feature>",
  "header": [["MR", "[MR 1405|https://...]"], ["Env", "QA — app1, app2"]],      # values kept raw (links ok)
  "verdict": "PASS", "verdict_note": "4 of 4 ACs proven ...",
  "summary": [{"ac": "AC1", "what": "...", "cases": "1 BEFORE, 1 AFTER", "result": "PASS"}],
  "acs": [{"id": "AC1", "title": "Per-owner email choice", "result": "PASS",
           "criterion": "Given ..., when ..., then ...", "source": "Jira + plan.md",
           "cases": [{"phase": "BEFORE", "title": "open the OT modal", "setup": "...", "expected": "...",
                      "observed": ["..."], "result": "OLD",
                      "evidence": [{"file": "AC1-BEFORE-ot-modal.mp4", "caption": "...", "type": "Recording"}]}],
           "why": "..."}],
  "regression": [{"title": "...", "before": "...", "after": "...", "result": "PASS", "why": "...",
                  "evidence": [...]}],
  "observations": ["Minor: ..."], "footer": "Full report: <path>"
}
Evidence "type" is optional: inferred from the file (image → Screenshot / Log screenshot (-logs) /
DB screenshot (-db); video → Recording; PDF → Document, INBOX-*.pdf → Inbox email (PDF)).

Env: JIRA_BASE_URL, JIRA_EMAIL, JIRA_TOKEN (source ~/.zshenv). HTTP helpers come from
qa-evidence-testing/scripts/jira_publish.py (credentials never printed; POST/PUT never retried).
"""
from __future__ import annotations

import argparse, base64, hashlib, html, json, os, re, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "qa-evidence-testing" / "scripts"))
import jira_publish as jp  # noqa: E402  (api, esc, upload_file, env, die)

IMG = (".png", ".jpg", ".jpeg", ".gif", ".webp")
VIDEO = (".mp4", ".webm", ".mov")
AUDITED = IMG + VIDEO  # every file a viewer looks at passes the audit gate
PHASE = {  # titleBGColor, borderColor, label
    "BEFORE": ("#DFE1E6", "#6B778C", "BEFORE (default branch)"),
    "AFTER": ("#E3FCEF", "#36B37E", "AFTER (MR)"),
    "REG": ("#DEEBFF", "#4C9AFF", "Regression"),
    "CHECK": ("#E3FCEF", "#36B37E", "Verification"),  # one-off checks with no BEFORE (cft-admin-api evidence)
}
RESULT = {"PASS": "(/) PASS", "FAIL": "(x) FAIL", "OLD": "(i) old behaviour confirmed",
          "REPRODUCED": "(i) bug reproduced", "NA": "(i) N/A", "BLOCKED": "(!) BLOCKED"}
esc, die = jp.esc, jp.die


def sha(path: str) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def ev_type(ev: dict) -> str:
    if ev.get("type"):
        return ev["type"]
    f = ev["file"].lower()
    if f.endswith(IMG):
        return "Log screenshot" if "-logs" in f else "DB screenshot" if "-db" in f else "Screenshot"
    if f.endswith(VIDEO):
        return "Recording"
    if f.endswith(".pdf"):
        return "Inbox email (PDF)" if Path(f).name.startswith("inbox-") else "Document"
    return "Attachment"


def all_evidence(m: dict):
    """(where, evidence) for every evidence item in manifest order."""
    for a in m.get("acs", []):
        for c in a.get("cases", []):
            for ev in c.get("evidence", []):
                yield f"{a.get('id')} · {c.get('phase')} · {c.get('title')}", ev
    for r in m.get("regression", []):
        for ev in r.get("evidence", []):
            yield f"Regression · {r.get('title')}", ev


def load(manifest: str, art: str) -> dict:
    m = json.load(open(manifest))
    for k in ("issue_key", "run_id", "title", "verdict", "acs"):
        if not m.get(k):
            die(f"manifest missing '{k}'")
    if not re.fullmatch(r"[A-Z][A-Z0-9_]+-\d+", m["issue_key"]):
        die(f"invalid issue_key {m['issue_key']}")
    if m["verdict"].upper() not in ("PASS", "FAIL", "BLOCKED"):
        die("verdict must be PASS|FAIL|BLOCKED")
    for a in m["acs"]:
        if not a.get("criterion") or not a.get("cases"):
            die(f"{a.get('id')}: needs 'criterion' and at least one case")
        if a.get("result", "").upper() in ("PASS", "FAIL") and not a.get("why"):
            die(f"{a.get('id')}: missing 'why' — say why the evidence proves (or disproves) the AC")
        for c in a["cases"]:
            if c.get("phase") not in ("BEFORE", "AFTER", "CHECK"):
                die(f"{a.get('id')}: case phase must be BEFORE|AFTER|CHECK")
            for k in ("title", "setup", "expected", "observed", "result"):
                if not c.get(k):
                    die(f"{a.get('id')} · {c.get('title')}: case missing '{k}'")
            if c["result"].upper() not in RESULT:
                die(f"{a.get('id')} · {c['title']}: result must be one of {', '.join(RESULT)}")
            if c["result"].upper() == "PASS" and not c.get("evidence"):
                die(f"{a.get('id')} · {c['title']}: PASS case needs evidence")
    files, seen = [], set()
    for where, ev in all_evidence(m):
        if not ev.get("caption"):
            die(f"{where}: {ev.get('file')} has no caption — say what is on screen and what it proves")
        p = os.path.join(art, ev["file"])
        if not os.path.isfile(p):
            die(f"evidence file not found: {p}")
        if ev["file"] not in seen:
            seen.add(ev["file"])
            files.append((ev["file"], p, os.path.getsize(p)))
    m["_files"] = files
    return m


def audit_path(manifest: str) -> str:
    return manifest + ".audit.json"


def audit_init(m: dict, manifest: str) -> None:
    path, old = audit_path(manifest), {}
    if os.path.exists(path):
        old = {r["file"]: r for r in json.load(open(path))}
    claims: dict[str, list[str]] = {}
    for where, ev in all_evidence(m):
        if ev["file"].lower().endswith(AUDITED):
            claims.setdefault(ev["file"], []).append(f"{where}: {ev['caption']}")
    rows = []
    for name, p, _ in m["_files"]:
        if name not in claims:
            continue
        r = old.get(name, {})
        fresh = r.get("sha256") == sha(p)
        rows.append({"file": name, "claims": claims[name],
                     "shows": r.get("shows", "") if fresh else "",
                     "verdict": r.get("verdict", "todo") if fresh else "todo",
                     "sha256": sha(p)})
    json.dump(rows, open(path, "w"), indent=2, ensure_ascii=False)
    todo = [r["file"] for r in rows if r["verdict"] != "ok"]
    print(f"{path}: {len(rows)} images/recordings, {len(todo)} to audit")
    for f in todo:
        print(f"  todo {f}")


def audit_gate(m: dict, manifest: str) -> None:
    path = audit_path(manifest)
    if not os.path.exists(path):
        die(f"no audit file {path} — run audit-init, VIEW every image / recording frame sheet, fill 'shows' + verdict 'ok'")
    rows = {r["file"]: r for r in json.load(open(path))}
    bad = []
    for name, p, _ in m["_files"]:
        if not name.lower().endswith(AUDITED):
            continue
        r = rows.get(name)
        if not r:
            bad.append(f"{name}: not audited")
        elif r.get("sha256") != sha(p):
            bad.append(f"{name}: changed since audit — view it again")
        elif r.get("verdict") != "ok" or not r.get("shows", "").strip():
            bad.append(f"{name}: verdict '{r.get('verdict')}' — fix or replace the file, it must show what the caption claims")
    if bad:
        die("evidence audit not passed:\n  " + "\n  ".join(bad))


def evidence_block(items: list[dict]) -> list[str]:
    out = ["*Evidence*"]
    for i, ev in enumerate(items, 1):
        f, kind = ev["file"], ev_type(ev)
        if f.lower().endswith(IMG):
            out.append(f"{i}. *{kind}* — {esc(ev['caption'])}\n!{f}|width=600!")
        elif kind == "Recording":
            out.append(f"{i}. *Recording* (open to play) — {esc(ev['caption'])}  [^{f}]")
        else:
            out.append(f"{i}. *{kind}* — {esc(ev['caption'])}  [^{f}]")
    return out


def panel(kind: str, title: str, body: list[str]) -> str:
    bg, border, _ = PHASE[kind]
    head = (f"{{panel:title={esc(title)}|borderStyle=solid|borderWidth=2px|borderColor={border}"
            f"|titleBGColor={bg}|bgColor=#FFFFFF}}")
    return "\n".join([head, *body, "{panel}"])


def render(m: dict) -> str:
    out = [f"h3. {esc(m['title'])}"]
    out += [f"* *{esc(k)}:* {v}" for k, v in m.get("header", [])]
    out.append(f"\n*Verdict:* {RESULT[m['verdict'].upper()] if m['verdict'].upper() in RESULT else m['verdict']}"
               f" — {esc(m.get('verdict_note', ''))}\n")
    if m.get("summary"):
        out.append("||AC||What must be true||Cases tested||Result||")
        out += [f"|{esc(s['ac'])}|{esc(s['what'])}|{esc(s['cases'])}|{RESULT[s['result'].upper()]}|"
                for s in m["summary"]]
    out.append("\n_How to read: each case is one box. Grey = BEFORE (default branch). Green = AFTER (MR). "
               "Blue = regression check. Every box: Setup → Expected → Observed → Evidence → Case result._")
    for a in m["acs"]:
        out.append(f"\n----\nh2. {esc(a['id'])} — {esc(a.get('title', ''))} — {RESULT[a['result'].upper()]}")
        src = f" _({esc(a['source'])})_" if a.get("source") else ""
        out.append(f"bq. {esc(a['criterion'])}{src}")
        for c in a["cases"]:
            body = [f"*Setup:* {esc(c['setup'])}", f"*Expected:* {esc(c['expected'])}", "*Observed:*"]
            body += [f"* {esc(o)}" for o in c["observed"]]
            body.append("")
            body += evidence_block(c.get("evidence", []))
            body.append(f"\n*Case result:* {RESULT[c['result'].upper()]}")
            out.append(panel(c["phase"], f"{a['id']} · {PHASE[c['phase']][2]} · {c['title']}", body))
        if a.get("why"):
            out.append(f"*Why this proves it:* {esc(a['why'])}")
    if m.get("regression"):
        res = "FAIL" if any(r["result"].upper() == "FAIL" for r in m["regression"]) else "PASS"
        out.append(f"\n----\nh2. No regression — {RESULT[res]}")
        for r in m["regression"]:
            body = [f"*BEFORE (default branch):* {esc(r['before'])}", f"*AFTER (MR):* {esc(r['after'])}", ""]
            body += evidence_block(r["evidence"]) if r.get("evidence") else []
            body.append(f"\n*Case result:* {RESULT[r['result'].upper()]} — {esc(r.get('why', ''))}")
            out.append(panel("REG", f"Regression · {r['title']}", body))
    if m.get("observations"):
        out.append("\n----\nh2. Observations")
        out += [f"* {esc(o)}" for o in m["observations"]]
    if m.get("footer"):
        out.append(f"\n{esc(m['footer'])}")
    out.append(f"\n{{color:#999999}}qa-evidence-testing run {m['run_id']}{{color}}")
    return "\n".join(out)


def connect() -> None:
    jp.BASE = jp.env("JIRA_BASE_URL").rstrip("/")
    jp.AUTH = "Basic " + base64.b64encode(f"{jp.env('JIRA_EMAIL')}:{jp.env('JIRA_TOKEN')}".encode()).decode()


def attachments(key: str) -> dict:
    f = jp.api("GET", f"/rest/api/2/issue/{key}?fields=attachment,summary")["fields"]
    return {a["filename"]: a for a in f.get("attachment", [])}


def upload_plan(m: dict, attached: dict) -> tuple[list, list]:
    upload, conflicts = [], []
    for name, path, size in m["_files"]:
        a = attached.get(name)
        if a is None:
            upload.append((name, path, size))
        elif int(a.get("size", -1)) != size:
            conflicts.append(f"{name}: attached with a different size ({a.get('size')} vs {size}) — "
                             f"save the new version under a new name (e.g. -v2)")
    return upload, conflicts


def upload_all(key: str, upload: list) -> list:
    done = []
    for name, path, _ in upload:  # sequential; POST never retried
        att = jp.upload_file(key, name, path)
        done.append({"filename": name, "id": att.get("id")})
        print(f"attached {name}", file=sys.stderr)
    return done


def verify(m: dict, key: str, cid: str) -> dict:
    h = jp.api("GET", f"/rest/api/2/issue/{key}/comment/{cid}?expand=renderedBody")["renderedBody"]
    att = attachments(key)
    want_panels = sum(len(a["cases"]) for a in m["acs"]) + len(m.get("regression", []))
    missing = [n for n, _, _ in m["_files"]
               if n not in att or f"/attachment/content/{att[n]['id']}" not in h]
    errors = [html.unescape(re.sub(r"<[^>]+>", "", e))[:200]
              for e in re.findall(r'<span class="error">.*?</span>', h, re.S)]
    rep = {"comment_id": cid, "panels": h.count('class="panel"'), "panels_expected": want_panels,
           "files_referenced": len(m["_files"]), "files_missing_in_render": missing, "render_errors": errors}
    rep["ok"] = rep["panels"] == want_panels and not missing and not errors
    return rep


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("cmd", choices=["audit-init", "render", "preview", "publish", "update", "verify"])
    p.add_argument("--manifest", required=True)
    p.add_argument("--art", required=True, help="directory the manifest's file names are relative to")
    p.add_argument("--out", help="render: write wiki markup here (default stdout)")
    p.add_argument("--comment-id", help="update/verify: existing comment id")
    p.add_argument("--confirmed", action="store_true", help="publish/update: the user approved the preview")
    a = p.parse_args()
    m = load(a.manifest, a.art)
    key = m["issue_key"]

    if a.cmd == "audit-init":
        return audit_init(m, a.manifest)
    if a.cmd in ("render", "preview", "publish", "update"):
        audit_gate(m, a.manifest)
    body = render(m)
    if a.cmd == "render":
        if a.out:
            Path(a.out).write_text(body)
            print(f"{a.out}: {len(body)} chars, {len(m['_files'])} files")
        else:
            print(body)
        return

    connect()
    if a.cmd == "verify":
        if not a.comment_id:
            die("verify needs --comment-id")
        rep = verify(m, key, a.comment_id)
        print(json.dumps(rep, indent=2, ensure_ascii=False))
        sys.exit(0 if rep["ok"] else 1)

    attached = attachments(key)
    upload, conflicts = upload_plan(m, attached)
    if a.cmd == "preview":
        print(json.dumps({"issue": key, "files": len(m["_files"]), "to_upload": [n for n, _, _ in upload],
                          "conflicts": conflicts, "chars": len(body)}, indent=2, ensure_ascii=False))
        print("\n----- comment (Jira wiki markup) -----\n" + body)
        return
    if not a.confirmed:
        die(f"{a.cmd} requires --confirmed (show the preview to the user and get approval first)")
    if conflicts:
        die("; ".join(conflicts))
    journal = a.manifest + ".published.json"
    if a.cmd == "update":
        if not a.comment_id:
            die("update needs --comment-id")
        live = jp.api("GET", f"/rest/api/2/issue/{key}/comment/{a.comment_id}")["body"]
        bak = Path(a.manifest).parent / "jira-comment" / f"comment-{a.comment_id}-{time.strftime('%Y%m%dT%H%M%S')}.wiki"
        bak.parent.mkdir(parents=True, exist_ok=True)
        bak.write_text(live)
        print(f"backed up live body → {bak}", file=sys.stderr)
        done = upload_all(key, upload)
        jp.api("PUT", f"/rest/api/2/issue/{key}/comment/{a.comment_id}", body={"body": body})
        cid = a.comment_id
    else:
        if os.path.exists(journal):
            die(f"{journal} exists — this run was already posted; use update --comment-id")
        done = upload_all(key, upload)
        cid = jp.api("POST", f"/rest/api/2/issue/{key}/comment", body={"body": body}).get("id")
    rec = {"issue": key, "run_id": m["run_id"], "comment_id": cid, "uploaded": done,
           "comment_url": f"{jp.BASE}/browse/{key}?focusedCommentId={cid}"}
    json.dump(rec, open(journal, "w"), indent=2)
    print(json.dumps({**rec, "verify": verify(m, key, cid)}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
