#!/usr/bin/env python3
"""CFT onboarding evidence: every verification of a run (the agent's terminal checks, a person's portal screenshots
and screen recordings) kept as screenshots + recordings with critical data blurred, like qa-evidence-testing.

Layout: <run>/evidence/  evidence.json (the log) · <id>.cast + <id>.txt (redacted capture) · <id>.png · <id>.mp4 ·
        html/<id>.html + html/<id>-replay.html · raw/ (a person's unblurred originals; never attached)

Subcommands (exit 0 ok · 1 usage/IO error · 2 refused; a capture exits with the command's code):
  capture <run> --row N --id ID --title T [--secret-file F]... [--mask REGEX]... -- CMD...
        Runs CMD in a pseudo-terminal and keeps ONLY its redacted output, with real timing: <id>.cast
        (asciicast v2) + <id>.txt; the same redacted output is printed. Critical data (private keys, passwords,
        tokens, client secrets, KMS ciphertexts, PGP / SSH key blobs, emails, NRIC, the exact values in each
        --secret-file, each --mask match) becomes ‹redacted:<kind>›. Refused (both files deleted, exit 2) when a
        --secret-file value is still in the whole transcript.
  import <run> --row N --id ID --title T --from FILE [--secret-file F]... [--mask REGEX]...
        Same for output captured earlier (no timing: screenshot only, no recording).
  render <run> --id ID --verdict pass|fail|partial --caption TEXT [--highlight REGEX] [--covers K,..] [--from OLD]
        html/<id>.html (still) and, for a capture, html/<id>-replay.html (replays the captured output at its own
        timing, pauses over 0.8 s shortened). Redacted spans show as blurred chips that hold no data.
        Screenshot / record them with evidence.sh: `ev_shot <id>`, `ev_record <id>`.
        --covers: the Step 8 checks it proves (`checks`; verdict pass or fail, never partial). --from OLD: the
        capture OLD shown again under the new --id (e.g. a new verdict / covers), OLD stays as it is.
  blur <run> --row N --id ID --title T --caption TEXT --src FILE --verdict V (--box X,Y,W,H[,T0-T1]... | --none WHY)
        [--covers K,..]
        A person's portal screenshot / screen recording: strong box blur over each box (source pixels; T0-T1 =
        seconds, video only) with ffmpeg -> <id>.png | <id>.mp4; the source is moved to raw/.
  checks <run>                          the Step 8 checks (what fully verified means): ✅ verified / 👉 open before
                                        the hand-over / ⏳ after it (agency), with how to close each open one
  attach <run> --id ID --file FILE      registers a file made from the entry (ev_shot / ev_record call it)
  list <run>                            the evidence log as a table
  jira <run> --issue KEY --out FILE     qa-evidence-comment manifest (one section per plan row, phase CHECK) for
                                        its audit gate and publish; only .png / .mp4 files are referenced
  clean-raw <run>                       deletes raw/ (unblurred originals) once every blurred file exists

ffmpeg: $FFMPEG, else ~/.agent-browser/tools/bin/ffmpeg, else PATH.
"""
from __future__ import annotations

import argparse
import codecs
import html
import json
import os
import re
import select
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,79}$")
VERDICTS = {"pass": ("#00875A", "VERIFIED"), "fail": ("#DE350B", "FAILED"), "partial": ("#FF8B00", "PARTLY VERIFIED")}
MARK = "‹redacted:{}›"
MARK_RE = re.compile(r"‹redacted:([a-z0-9-]+)›")
ULID = r"[0-9A-HJKMNP-TV-Z]{26}"
# (kind, pattern, group to replace or 0 = whole match). Order matters: specific before generic.
RULES = [
    ("private-key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----.*?(?:-----END [A-Z ]*PRIVATE KEY(?: BLOCK)?-----|$)"), 0),
    ("pgp-key", re.compile(r"-----BEGIN PGP [A-Z ]+-----.*?(?:-----END PGP [A-Z ]+-----|$)"), 0),
    ("ssh-key", re.compile(r"\b(?:ssh-rsa|ssh-ed25519|ecdsa-sha2-[a-z0-9]+) AAAA[0-9A-Za-z+/=]+"), 0),
    ("token", re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{8,}"), 0),
    ("token", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"), 0),
    ("aws-key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), 0),
    ("kms-ciphertext", re.compile(r"\bAQIC[A-Za-z0-9+/]{40,}={0,2}"), 0),
    ("secret", re.compile(r"(?i)\b(?:password|passwd|passphrase|client_?secret|secret|token|api_?key|authorization)"
                          r"[\"']?\s*[:=]\s*[\"']?(?!‹)([^\s\"',}‹]{4,})"), 1),
    ("email", re.compile(rf"(?<![\w.+-])(?!{ULID}@)[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{{2,}}"), 0),
    ("nric", re.compile(r"\b[STFGM]\d{7}[A-Z]\b"), 0),
    ("base64-blob", re.compile(r"[A-Za-z0-9+/]{80,}={0,2}"), 0),
]
BLOCK_BEGIN = re.compile(r"-----BEGIN ([A-Z ]*PRIVATE KEY(?: BLOCK)?|PGP [A-Z ]+)-----")
BLOCK_END = re.compile(r"-----END [A-Z ]+-----")
ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[()][A-Z0-9]|\x1b[=>]")
IDLE_CAP, HOLD, FLUSH_IDLE = 0.8, 1.5, 0.3


def die(msg: str, code: int = 1) -> None:
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(code)


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------- redaction

class Redactor:
    """Line-wise redaction with state for multi-line key blocks; exact secret values first."""

    def __init__(self, secret_files=(), masks=()):
        self.values = []
        for f in secret_files:
            p = Path(f)
            if not p.is_file():
                die(f"--secret-file not found: {f}")
            text = p.read_text(errors="replace")
            vals = {text.strip()} | {ln.strip() for ln in text.splitlines()}
            self.values += [v for v in vals if len(v) >= 6]
        self.values.sort(key=len, reverse=True)
        self.masks = [re.compile(m) for m in masks]
        self.in_block = None
        self.counts: dict[str, int] = {}

    def _hit(self, kind: str) -> str:
        self.counts[kind] = self.counts.get(kind, 0) + 1
        return MARK.format(kind)

    def line(self, s: str) -> str:
        if self.in_block:
            if BLOCK_END.search(s):
                self.in_block = None
            return self._hit("key-block-line") if s.strip() else s
        for v in self.values:
            if v in s:
                s = s.replace(v, self._hit("secret-file"))
        for m in self.masks:
            s = m.sub(lambda _: self._hit("masked"), s)
        b = BLOCK_BEGIN.search(s)
        if b and not BLOCK_END.search(s, b.end()):
            self.in_block = b.group(1)
            return s[:b.start()] + self._hit("private-key" if "PRIVATE" in b.group(1) else "pgp-key")
        for kind, rx, g in RULES:
            if g:
                s = rx.sub(lambda m: m.group(0)[:m.start(g) - m.start()] + self._hit(kind) + m.group(0)[m.end(g) - m.start():], s)
            else:
                s = rx.sub(lambda _: self._hit(kind), s)
        return s

    def text(self, chunk: str) -> str:
        return "".join(self.line(p) if p not in ("\n", "\r\n") else p for p in re.split(r"(\r?\n)", chunk))

    def leaked(self, text: str) -> bool:
        return any(v in text for v in self.values)


# ---------------------------------------------------------------- evidence log

def ev_dir(run: Path) -> Path:
    if not (run / "run-plan.json").is_file():
        die(f"not a run folder (no run-plan.json): {run}")
    d = run / "evidence"
    (d / "html").mkdir(parents=True, exist_ok=True)
    return d


def load_log(d: Path) -> dict:
    p = d / "evidence.json"
    return json.loads(p.read_text()) if p.is_file() else {"schema": 1, "items": []}


def save_log(d: Path, log: dict) -> None:
    (d / "evidence.json").write_text(json.dumps(log, indent=2, ensure_ascii=False) + "\n")


def find(log: dict, eid: str) -> dict:
    for it in log["items"]:
        if it["id"] == eid:
            return it
    die(f"no evidence '{eid}' (see `list`)")


def onboard():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import cft_onboard as ob  # noqa: E402  (lazy: cft_onboard imports this module for the report)
    return ob


# ---------------------------------------------------------------- Step 8 checks (what "fully verified" means)

STATE = {"verified": "✅ verified", "failed": "❌ failed", "open": "👉 open — do it before the hand-over",
         "after": "⏳ after the hand-over (agency)"}


def parse_covers(run: Path, s: str | None) -> list:
    if not s:
        return []
    keys = [k.strip() for k in s.split(",") if k.strip()]
    known = [c["key"] for c in onboard().run_checks(run)]
    bad = [k for k in keys if k not in known]
    if bad:
        die(f"--covers {', '.join(bad)}: this run's checks are {', '.join(known) or 'none (no Step 8)'} (`checks`)")
    return keys


def check_status(run: Path, log: dict | None = None) -> list:
    """Each Step 8 check (cft_onboard.test_checks) with the evidence that covers it. verified = an item with verdict
    pass and a kept .png / .mp4 covers it; failed = only failed items cover it; open = nothing yet and it can be done
    before the hand-over; after = nothing yet and it needs the agency's account details from the hand-over."""
    log = log if log is not None else load_log(run / "evidence")
    out = []
    for c in onboard().run_checks(run):
        cov = [it for it in log["items"] if c["key"] in it.get("covers", [])
               and any(f.endswith((".png", ".mp4")) for f in it["files"])]
        ok = [it["id"] for it in cov if it.get("verdict") == "pass"]
        state = ("verified" if ok else "failed" if cov else "open" if c["before_handover"] else "after")
        out.append({**c, "state": state, "by": ok or [it["id"] for it in cov]})
    return out


def uncovered(log: dict) -> list:
    """Step 8 evidence that names no check (logged before --covers): it proves nothing for `checks` yet."""
    return [it for it in log["items"] if str(it.get("step", "")).startswith("Step 8") and not it.get("covers")]


def checks_table(status: list, loose: list = ()) -> list[str]:
    if not status:
        return ["- no Step 8 checks (no direction enabled)"]
    out = ["| Check | What | Who | Status | Evidence |", "|---|---|---|---|---|"]
    out += [f"| `{c['key']}` | {c['what']} | {c['who']} | {STATE[c['state']]} | "
            f"{', '.join(f'`{i}`' for i in c['by']) or '—'} |" for c in status]
    todo = [c for c in status if c["state"] in ("open", "failed")]
    if todo:
        out += ["", "**To verify it fully before the hand-over**", ""]
        out += [f"{i}. `{c['key']}` ({c['who']}): {c['how']}" for i, c in enumerate(todo, 1)]
    for it in loose:
        how = (f"`render <run> --from {it['id']} --id {it['id']}-v2 --covers <checks it proves> --verdict pass "
               "--caption …` → `ev_shot`" if it.get("kind") == "terminal" else
               f"`blur … --id {it['id']}-v2 --covers <checks it proves>` from `evidence/raw/`")
        out.append(f"- `{it['id']}` ({it.get('verdict') or 'no verdict'}) names no check yet: if it proves one, "
                   f"show it again with what it proves: {how}")
    later = [c for c in status if c["state"] == "after"]
    if later:
        out += ["", "**After the hand-over** (the hand-over comment asks the agency for these)", ""]
        out += [f"- `{c['key']}`: {c['what']}" for c in later]
    return out


def cmd_checks(a):
    run = Path(a.run)
    log = load_log(ev_dir(run))
    print("\n".join(checks_table(check_status(run, log), uncovered(log))))


def plan_row(run: Path, row: int) -> str:
    """The row's title exactly as the progress view shows it (cft_onboard.row_title)."""
    ob = onboard()
    plan = json.loads((run / "run-plan.json").read_text())
    ids_p = run / "ids.json"
    rows = ob.progress_rows(plan, json.loads(ids_p.read_text()) if ids_p.is_file() else {}, ob.load_marks(run))
    if not 1 <= row <= len(rows):
        die(f"--row {row}: the plan has rows 1..{len(rows)}")
    return ob.row_title(rows[row - 1])


def new_item(d: Path, log: dict, a, kind: str) -> dict:
    if not ID_RE.match(a.id):
        die(f"--id '{a.id}': letters, digits, . _ - only (e.g. V7-sftp-upload)")
    if any(it["id"] == a.id for it in log["items"]):
        die(f"evidence '{a.id}' exists — use a new id (e.g. {a.id}-v2); evidence is never overwritten", 2)
    it = {"id": a.id, "row": a.row, "step": plan_row(Path(a.run), a.row), "title": a.title, "kind": kind,
          "files": [], "redacted": {}}
    log["items"].append(it)
    return it


def add_file(it: dict, name: str) -> None:
    if name not in it["files"]:
        it["files"].append(name)


# ---------------------------------------------------------------- capture / import

def run_pty(cmd: list[str], red: Redactor):
    import pty  # noqa: F401  (POSIX only; imported here so `list` works anywhere)
    try:
        master, slave = os.openpty()
    except OSError as e:
        die(f"no pseudo-terminal ({e}) — run capture unsandboxed")
    try:
        proc = subprocess.Popen(cmd, stdin=slave, stdout=slave, stderr=slave, close_fds=True, start_new_session=True)
    except OSError as e:
        die(f"cannot run {cmd[0]}: {e}")
    os.close(slave)
    dec, events, buf, t0, last = codecs.getincrementaldecoder("utf-8")("replace"), [], "", time.monotonic(), time.monotonic()

    def emit(text: str):
        if text:
            r = red.text(text)
            events.append([round(time.monotonic() - t0, 3), r])
            sys.stdout.write(r)
            sys.stdout.flush()

    while True:
        ready, _, _ = select.select([master], [], [], FLUSH_IDLE)
        if ready:
            try:
                data = os.read(master, 65536)
            except OSError:
                data = b""
            if not data:
                break
            buf += dec.decode(data)
            last = time.monotonic()
            if "\n" in buf:
                head, buf = buf.rsplit("\n", 1)
                emit(head + "\n")
        elif buf and time.monotonic() - last >= FLUSH_IDLE:
            emit(buf)
            buf = ""
        if proc.poll() is not None and not ready:
            break
    emit(buf + dec.decode(b"", final=True))
    os.close(master)
    return proc.wait(), events


def write_capture(d: Path, it: dict, events: list, red: Redactor, header: dict) -> None:
    full = "".join(e[1] for e in events)
    if red.leaked(full):
        die("a --secret-file value is still in the transcript (split across output chunks) — nothing kept", 2)
    cast = d / f"{it['id']}.cast"
    cast.write_text(json.dumps(header) + "\n" + "".join(json.dumps([e[0], "o", e[1]], ensure_ascii=False) + "\n" for e in events))
    (d / f"{it['id']}.txt").write_text(screen_text(full))
    add_file(it, cast.name)
    add_file(it, f"{it['id']}.txt")
    it["redacted"] = red.counts


def cmd_capture(a):
    if not a.cmd:
        die("give the command after --")
    cmd = a.cmd
    run, red = Path(a.run), Redactor(a.secret_file, a.mask)
    d = ev_dir(run)
    log = load_log(d)
    it = new_item(d, log, a, "terminal")
    shown = " ".join(red.line(c) for c in cmd)
    for f in a.secret_file:
        shown = shown.replace(f, Path(f).name)
    it.update({"command": shown, "start": now(), "timed": True})
    code, events = run_pty(cmd, red)  # the entry is saved only once the capture is complete
    it.update({"end": now(), "exit": code})
    write_capture(d, it, events, red, {"version": 2, "width": 120, "height": 40, "timestamp": int(time.time()),
                                       "title": it["title"]})
    save_log(d, log)
    print(f"\nOK: evidence {it['id']} captured (exit {code}; redacted {red.counts or 'nothing'})", file=sys.stderr)
    sys.exit(code)


def cmd_import(a):
    src = Path(getattr(a, "from"))
    if not src.is_file():
        die(f"--from not found: {src}")
    run, red = Path(a.run), Redactor(a.secret_file, a.mask)
    d = ev_dir(run)
    log = load_log(d)
    it = new_item(d, log, a, "terminal")
    it.update({"command": f"(imported from {src.name})", "start": a.at or "", "end": a.at or "", "timed": False})
    write_capture(d, it, [[0, red.text(src.read_text(errors="replace"))]], red,
                  {"version": 2, "width": 120, "height": 40, "title": it["title"]})
    save_log(d, log)
    print(f"OK: evidence {it['id']} imported (redacted {red.counts or 'nothing'}; no timing: screenshot only)")


# ---------------------------------------------------------------- terminal model + render

class Screen:
    """Enough of a terminal for sftp/ssh/aws output: ANSI stripped, \\r returns to column 0, \\b steps back."""

    def __init__(self):
        self.lines, self.col = [""], 0

    def write(self, s: str):
        s = ANSI.sub("", s).replace("\r\n", "\n")
        for ch in s:
            cur = self.lines[-1]
            if ch == "\n":
                self.lines.append("")
                self.col = 0
            elif ch == "\r":
                self.col = 0
            elif ch == "\b":
                self.col = max(0, self.col - 1)
            elif ch == "\t":
                self.write(" " * (8 - self.col % 8))
            elif ch >= " ":
                self.lines[-1] = cur[:self.col].ljust(self.col) + ch + cur[self.col + 1:]
                self.col += 1
        return self

    def text(self) -> str:
        return "\n".join(self.lines).rstrip("\n") + "\n"


def screen_text(raw: str) -> str:
    return Screen().write(raw).text()


def chip(kind: str) -> str:
    return (f"<span class='r' title='redacted: {kind}'><span class='rb'>{'x' * 10}</span>"
            f"<span class='rk'>{html.escape(kind)}</span></span>")


def line_html(line: str, hl) -> str:
    out = MARK_RE.sub(lambda m: "\0" + m.group(1) + "\0", line)
    parts = out.split("\0")
    body = "".join(chip(p) if i % 2 else html.escape(p) for i, p in enumerate(parts))
    cls = " class='hl'" if hl and hl.search(MARK_RE.sub("", line)) else ""
    return f"<div{cls}>{body or '&nbsp;'}</div>"


STYLE = """body{margin:0;background:#fff;font-family:-apple-system,Helvetica,Arial,sans-serif}
#f{width:1200px;box-sizing:border-box;padding:0 0 16px;background:#fff}
#b{padding:14px 18px;color:#fff;font:600 19px -apple-system,Arial}
#m{padding:10px 18px;color:#333;font-size:13px;line-height:1.5;border-bottom:1px solid #ddd}
#m b{color:#000} #c{padding:10px 18px;font-size:14px;color:#172B4D}
#t{margin:0 18px;background:#1e1e1e;color:#e6e6e6;border-radius:8px;padding:12px 14px;
   font:13px/1.45 Menlo,'SF Mono',monospace;white-space:pre-wrap;word-break:break-all;min-height:120px}
#t .hl{background:#5c4b00;color:#fff3b0;font-weight:600}
.r{display:inline-flex;align-items:center;gap:4px;vertical-align:middle}
.rb{filter:blur(4px);background:#9aa0a6;color:#9aa0a6;border-radius:3px;padding:0 2px}
.rk{font:10px -apple-system,Arial;color:#ffb3b3;border:1px solid #ff8080;border-radius:3px;padding:0 3px}
#e{margin:10px 18px 0;font-size:12px;color:#666}"""


def page(it: dict, verdict: str, caption: str, body: str, foot: str, script: str = "", proves: str = "") -> str:
    colour, word = VERDICTS[verdict]
    meta = (f"<b>Plan row #{it['row']}</b> · {html.escape(it['step'])}<br>"
            + (f"<b>When</b> {html.escape(it.get('start', ''))} → {html.escape(it.get('end', ''))} UTC · " if it.get("start") else "")
            + (f"<b>Exit</b> {it['exit']} · " if "exit" in it else "")
            + f"<b>Command</b> <code>{html.escape(it.get('command', ''))}</code>" + proves)
    return (f"<html><head><meta charset='utf-8'><title>{html.escape(it['id'])}</title><style>{STYLE}</style></head><body>"
            f"<div id='f'><div id='b' style='background:{colour}'>{word} · {html.escape(it['title'])}</div>"
            f"<div id='m'>{meta}</div><div id='c'>{html.escape(caption)}</div><div id='t'>{body}</div>"
            f"<div id='e'>{foot}</div></div>{script}</body></html>")


def foot_text(it: dict, hl, n_hl: int, replay: bool) -> str:
    red = ", ".join(f"{k} ×{v}" for k, v in sorted(it.get("redacted", {}).items())) or "none found"
    parts = [f"Evidence <b>{html.escape(it['id'])}</b>", f"critical data blurred: {html.escape(red)}"]
    if hl:
        parts.append(f"highlighted lines (/{html.escape(hl.pattern)}/): {n_hl}")
    if replay:
        parts.append("replay of the captured output at its own timing (pauses over 0.8 s shortened); nothing added")
    return " · ".join(parts)


def covers_for(run: Path, a) -> list:
    """--covers of render / blur: the Step 8 checks the evidence proves; only with verdict pass (it proves them) or
    fail (they failed). What an item does not prove belongs to another check, not to a `partial` verdict."""
    keys = parse_covers(run, a.covers)
    if keys and a.verdict == "partial":
        die("--covers needs --verdict pass (it proves those checks) or fail: list only the checks it proves; "
            "what it does not prove stays open on its own check (`checks`)", 2)
    return keys


def proves_html(run: Path, keys: list) -> str:
    what = {c["key"]: c["what"] for c in onboard().run_checks(run)} if keys else {}
    return "".join(f"<br><b>Proves</b> <code>{html.escape(k)}</code> {html.escape(what.get(k, ''))}" for k in keys)


def cmd_render(a):
    run = Path(a.run)
    d = ev_dir(run)
    log = load_log(d)
    covers = covers_for(run, a)
    if a.src_id:   # the same capture shown again under a new id (a new verdict / covers): evidence is never overwritten
        if not ID_RE.match(a.id) or any(x["id"] == a.id for x in log["items"]):
            die(f"--id '{a.id}': a new id is needed with --from (letters, digits, . _ -; not in `list`)", 2)
        old = find(log, a.src_id)
        if old["kind"] != "terminal":
            die(f"{a.src_id} is a {old['kind']} — `render --from` is for capture / import")
        it = {k: v for k, v in old.items() if k not in ("files", "verdict", "caption", "highlight", "covers")}
        it.update({"id": a.id, "files": [], "rendered_from": a.src_id})
        for ext in (".cast", ".txt"):
            if (d / f"{a.src_id}{ext}").is_file():
                shutil.copy2(d / f"{a.src_id}{ext}", d / f"{a.id}{ext}")
                add_file(it, f"{a.id}{ext}")
        log["items"].append(it)
    else:
        it = find(log, a.id)
    if it["kind"] != "terminal":
        die(f"{a.id} is a {it['kind']} — `render` is for capture / import")
    it["covers"] = covers
    proves = proves_html(run, covers)
    hl = re.compile(a.highlight) if a.highlight else None
    cast = d / f"{a.id}.cast"
    if not cast.is_file():
        die(f"{cast} missing — capture / import again under a new id")
    rec = [json.loads(ln) for ln in cast.read_text().splitlines()[1:]]
    times, events = [r[0] for r in rec], [r[2] for r in rec]
    lines = screen_text("".join(events)).rstrip("\n").split("\n")
    n_hl = sum(1 for ln in lines if hl and hl.search(MARK_RE.sub("", ln)))
    still = d / "html" / f"{a.id}.html"
    still.write_text(page(it, a.verdict, a.caption, "".join(line_html(ln, hl) for ln in lines),
                          foot_text(it, hl, n_hl, False), proves=proves))
    it.update({"verdict": a.verdict, "caption": a.caption, "highlight": a.highlight or ""})
    out = [still]
    if it.get("timed") and len(events) > 1:
        scr, frames, prev = Screen(), [], 0.0
        for t, e in zip(times, events):
            scr.write(e)
            gap = min(t - prev, IDLE_CAP)
            prev = t
            frames.append([int(gap * 1000), "".join(line_html(ln, hl) for ln in scr.text().rstrip("\n").split("\n")[-38:])])
        js = ("<script>const F=" + json.dumps(frames) + f";function start(){{let i=0;const t=document.getElementById('t');"
              "(function n(){if(i>=F.length){setTimeout(()=>{document.getElementById('e').insertAdjacentHTML('beforeend',"
              f"' · <b>end of capture</b>')}},{int(HOLD * 1000)});return}}const f=F[i++];setTimeout(()=>{{t.innerHTML=f[1];n()}},f[0])}})()}}"
              "</script>")
        rp = d / "html" / f"{a.id}-replay.html"
        rp.write_text(page(it, a.verdict, a.caption, "&nbsp;", foot_text(it, hl, n_hl, True), js, proves))
        out.append(rp)
    save_log(d, log)
    for p in out:
        print(p)


# ---------------------------------------------------------------- blur (a person's screenshots / recordings)

def ffmpeg() -> str:
    for c in (os.environ.get("FFMPEG"), str(Path.home() / ".agent-browser/tools/bin/ffmpeg"), shutil.which("ffmpeg")):
        if c and Path(c).exists():
            return c
    die("ffmpeg not found (set $FFMPEG or run qa-evidence-testing install.sh)")


def parse_box(s: str):
    m = re.fullmatch(r"(\d+),(\d+),(\d+),(\d+)(?:,(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?))?", s)
    if not m:
        die(f"--box '{s}': X,Y,W,H or X,Y,W,H,T0-T1")
    x, y, w, h = (int(v) for v in m.groups()[:4])
    if w < 4 or h < 4:
        die(f"--box '{s}': at least 4x4 pixels")
    return x, y, w, h, (float(m.group(5)), float(m.group(6))) if m.group(5) else None


def blur_filter(boxes, video: bool) -> str:
    n, parts, base = len(boxes), [f"[0:v]split={len(boxes) + 1}[s0]" + "".join(f"[c{i}]" for i in range(len(boxes)))], "s0"
    for i, (x, y, w, h, win) in enumerate(boxes):
        r = max(2, min(w, h) // 2 - 1)
        parts.append(f"[c{i}]crop={w}:{h}:{x}:{y},format=yuv444p,boxblur={r}:4:{r}:4[b{i}]")
        en = f":enable='between(t,{win[0]},{win[1]})'" if (video and win) else ""
        nxt = f"o{i}" if i + 1 < n else "out"
        parts.append(f"[{base}][b{i}]overlay={x}:{y}{en}[{nxt}]")
        base = nxt
    return ";".join(parts)


def cmd_blur(a):
    run, src = Path(a.run), Path(a.src).resolve()
    if not src.is_file():
        die(f"--src not found: {src}")
    ext = src.suffix.lower()
    if ext not in (".png", ".jpg", ".jpeg", ".mp4", ".mov", ".webm"):
        die("--src must be a .png/.jpg screenshot or a .mp4/.mov/.webm recording")
    if not a.box and not a.none:
        die("give each region to blur (--box X,Y,W,H) or say why nothing is critical (--none WHY)")
    video = ext in (".mp4", ".mov", ".webm")
    d = ev_dir(run)
    covers = covers_for(run, a)
    log = load_log(d)
    it = new_item(d, log, a, "recording" if video else "screenshot")
    it["covers"] = covers
    raw = d / "raw"
    raw.mkdir(exist_ok=True)
    kept = raw / f"{a.id}{ext}"
    shutil.copy2(src, kept)
    out = d / f"{a.id}{'.mp4' if video else '.png'}"
    boxes = [parse_box(b) for b in a.box]
    cmd = [ffmpeg(), "-nostdin", "-y", "-loglevel", "error", "-i", str(kept)]
    if boxes:
        cmd += ["-filter_complex", blur_filter(boxes, video), "-map", "[out]"]
    if video:
        cmd += ["-map", "0:a?", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20"]
    else:
        cmd += ["-frames:v", "1", "-update", "1"]
    r = subprocess.run(cmd + [str(out)], capture_output=True, text=True)
    if r.returncode != 0 or not out.is_file():
        log["items"].remove(it)
        save_log(d, log)
        die(f"ffmpeg failed: {r.stderr.strip()[-400:]}")
    if src.parent != raw:
        src.unlink()  # the unblurred original lives only under raw/
    it.update({"verdict": a.verdict, "caption": a.caption, "start": now(), "source": "person",
               "blurred": [list(b[:4]) + ([list(b[4])] if b[4] else []) for b in boxes], "no_blur_reason": a.none or ""})
    add_file(it, out.name)
    save_log(d, log)
    print(f"OK: {out} ({len(boxes)} region(s) blurred; original moved to raw/ — never attach it)")


# ---------------------------------------------------------------- attach / list / jira / clean-raw

def cmd_attach(a):
    run = Path(a.run)
    d = ev_dir(run)
    log = load_log(d)
    it = find(log, a.id)
    f = Path(a.file).resolve()
    if not f.is_file():
        die(f"--file not found: {f}")
    if f.parent != d.resolve():
        die(f"--file must be in {d} (evidence files live there)")
    add_file(it, f.name)
    save_log(d, log)
    print(f"OK: {a.id} + {f.name}")


def rows_table(log: dict) -> list[str]:
    out = ["| Row | Evidence | What it shows | Verdict | Files |", "|---|---|---|---|---|"]
    for it in sorted(log["items"], key=lambda x: (x["row"], x["id"])):
        word = VERDICTS.get(it.get("verdict", ""), ("", "not rendered"))[1].lower()
        files = ", ".join(f"`{f}`" for f in it["files"] if f.endswith((".png", ".mp4"))) or "—"
        out.append(f"| #{it['row']} | `{it['id']}` {it['title']} | {it.get('caption', '—')} | {word} | {files} |")
    return out


def cmd_list(a):
    d = ev_dir(Path(a.run))
    log = load_log(d)
    if not log["items"]:
        print("no evidence yet")
        return
    print("\n".join(rows_table(log)))


def cmd_jira(a):
    run = Path(a.run)
    d = ev_dir(run)
    log = load_log(d)
    media = [it for it in log["items"] if any(f.endswith((".png", ".mp4")) for f in it["files"])]
    if not media:
        die("no screenshot or recording yet (ev_shot / ev_record / blur)", 2)
    bad = [it["id"] for it in media if it.get("verdict") not in VERDICTS]
    if bad:
        die(f"no verdict yet (render / blur): {', '.join(bad)}", 2)
    rows: dict[int, list] = {}
    for it in media:
        rows.setdefault(it["row"], []).append(it)
    # qa-evidence-comment results: what was checked passed (PASS) or not (FAIL); a partial check is a PASS for the
    # part shown, and the verdict note names the rows only partly verified (the caption says what is still open)
    res = {"pass": "PASS", "fail": "FAIL", "partial": "PASS"}

    def row_result(items):
        return "FAIL" if any(i["verdict"] == "fail" for i in items) else "PASS"

    acs = []

    def plain(s: str) -> str:  # Jira wiki has no `code` spans
        return s.replace("`", "")

    def ev_caption(i: dict, f: str) -> str:
        how = (" (replay of the captured terminal output)" if i["kind"] == "terminal" else "") if f.endswith(".mp4") else ""
        return f"{i.get('caption', '')}{how} — critical data blurred"

    for row, items in sorted(rows.items()):
        cases = [{"phase": "CHECK", "title": i["title"], "setup": plain(i.get("command", "portal (a person)")),
                  "expected": plain(i["step"]), "observed": [i.get("caption", "")], "result": res[i["verdict"]],
                  "evidence": [{"file": f, "caption": ev_caption(i, f)} for f in i["files"] if f.endswith((".png", ".mp4"))]}
                 for i in items]
        acs.append({"id": f"Row {row}", "title": plain(items[0]["step"]), "result": row_result(items),
                    "criterion": plain(items[0]["step"]), "source": "run-plan.md", "cases": cases,
                    "why": "; ".join(i.get("caption", "") for i in items)})
    overall = "FAIL" if any(x["result"] == "FAIL" for x in acs) else "PASS"
    partly = [f"row {it['row']} ({it['caption']})" for it in media if it["verdict"] == "partial"]
    req = json.loads((run / "request.json").read_text()) if (run / "request.json").is_file() else {}
    env = req.get("env", "")
    m = {"issue_key": a.issue, "run_id": f"{a.issue}-cft-{env}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M')}",
         "title": f"CFT onboarding verification — {env.upper()} — {req.get('agency', {}).get('code', '')}",
         "header": [["Env", env], ["Run", run.name]], "verdict": overall,
         "verdict_note": f"{sum(x['result'] == 'PASS' for x in acs)} of {len(acs)} checked rows passed"
                         + (f"; partly verified: {'; '.join(partly)}" if partly else ""),
         "summary": [{"ac": x["id"], "what": x["title"], "cases": f"{len(x['cases'])} check(s)", "result": x["result"]} for x in acs],
         "acs": acs, "regression": [], "observations": [], "footer": "Full log: run-report.md → Evidence"}
    Path(a.out).write_text(json.dumps(m, indent=2, ensure_ascii=False) + "\n")
    print(f"OK: {a.out} ({len(acs)} row(s)) — next: evidence_comment.py audit-init --manifest {a.out} --art {d}")


def cmd_clean_raw(a):
    d = ev_dir(Path(a.run))
    log = load_log(d)
    raw = d / "raw"
    missing = [it["id"] for it in log["items"] if it.get("source") == "person" and not any((d / f).is_file() for f in it["files"])]
    if missing:
        die(f"blurred file missing for: {', '.join(missing)} — raw/ kept", 2)
    if raw.is_dir():
        shutil.rmtree(raw)
    print("OK: raw/ deleted (unblurred originals)")


# ---------------------------------------------------------------- cli

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd_name", required=True)

    def entry(p, verdict=False):
        p.add_argument("run")
        p.add_argument("--row", type=int, required=True, help="plan row the evidence verifies (status / run-plan.md)")
        p.add_argument("--id", required=True, help="evidence id, e.g. V7-sftp-upload")
        p.add_argument("--title", required=True)
        if verdict:
            p.add_argument("--verdict", required=True, choices=sorted(VERDICTS))
            p.add_argument("--caption", required=True, help="what is on screen and what it proves")

    p = sub.add_parser("capture", help="run a command, keep its redacted output with timing")
    entry(p)
    p.add_argument("--secret-file", action="append", default=[], help="file whose values must never appear")
    p.add_argument("--mask", action="append", default=[], help="extra regex to redact")
    p.set_defaults(fn=cmd_capture)

    p = sub.add_parser("import", help="redact output captured earlier (screenshot only)")
    entry(p)
    p.add_argument("--from", required=True)
    p.add_argument("--at", help="when it ran (UTC)")
    p.add_argument("--secret-file", action="append", default=[])
    p.add_argument("--mask", action="append", default=[])
    p.set_defaults(fn=cmd_import)

    p = sub.add_parser("render", help="still + replay HTML for a capture")
    p.add_argument("run")
    p.add_argument("--id", required=True)
    p.add_argument("--verdict", required=True, choices=sorted(VERDICTS))
    p.add_argument("--caption", required=True)
    p.add_argument("--highlight")
    p.add_argument("--covers", help="Step 8 checks it proves, comma-separated (`checks`)")
    p.add_argument("--from", dest="src_id", help="render this capture again under the new --id")
    p.set_defaults(fn=cmd_render)

    p = sub.add_parser("blur", help="blur regions of a person's screenshot / recording")
    entry(p, verdict=True)
    p.add_argument("--covers", help="Step 8 checks it proves, comma-separated (`checks`)")
    p.add_argument("--src", required=True)
    p.add_argument("--box", action="append", default=[])
    p.add_argument("--none", help="why nothing on it is critical")
    p.set_defaults(fn=cmd_blur)

    p = sub.add_parser("attach")
    p.add_argument("run")
    p.add_argument("--id", required=True)
    p.add_argument("--file", required=True)
    p.set_defaults(fn=cmd_attach)

    p = sub.add_parser("list")
    p.add_argument("run")
    p.set_defaults(fn=cmd_list)

    p = sub.add_parser("checks", help="the Step 8 checks: verified / open / after the hand-over, and how to close each")
    p.add_argument("run")
    p.set_defaults(fn=cmd_checks)

    p = sub.add_parser("jira", help="qa-evidence-comment manifest")
    p.add_argument("run")
    p.add_argument("--issue", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(fn=cmd_jira)

    p = sub.add_parser("clean-raw")
    p.add_argument("run")
    p.set_defaults(fn=cmd_clean_raw)

    argv = list(sys.argv[1:] if argv is None else argv)
    cut = argv.index("--") if "--" in argv else len(argv)
    a = ap.parse_args(argv[:cut])
    a.cmd = argv[cut + 1:]
    a.fn(a)


if __name__ == "__main__":
    main()
