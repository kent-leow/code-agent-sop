#!/usr/bin/env python3
"""Render every ```mermaid block in a page.md to a PNG for upload as a Confluence attachment.

  render_diagrams.py page.md --out FIGURES_DIR [--scale 2] [--force]

Writes FIGURES_DIR/<name>.png and FIGURES_DIR/manifest.json ({"diagrams": {name: {sha256, file, width,
height, scale}}}). Names and order match md_to_confluence.py (default diagram-NN, or ```mermaid name=x).
A diagram whose source is unchanged since its last render is skipped (--force renders all).

Rendering is local: Mermaid CLI drives a headless browser on this machine; no diagram text is sent to any
service. Renderer, first found wins:
  1. $MMDC                      path to an mmdc executable
  2. mmdc on PATH
  3. npx (PATH, else the newest ~/.nvm Node) running the pinned packages below (Node.js >= 22.13)
Browser: $PUPPETEER_EXECUTABLE_PATH, else an installed Chrome / Chromium / Edge; none found -> Puppeteer's
own browser (install once: npx puppeteer browsers install chrome-headless-shell).
The Claude Code command sandbox stops the browser from starting: run this command outside it.

Exit 0 = every diagram rendered or unchanged, 1 = a render failed, 2 = bad input or no renderer.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from md_to_confluence import MANIFEST, mermaid_blocks  # noqa: E402  (one scan rule for both scripts)

MERMAID_CLI = "@mermaid-js/mermaid-cli@12.2.0"   # pinned; npm audit clean on 2026-12-11
PUPPETEER = "puppeteer@25.19.0"                  # mermaid-cli peer dependency (^25)
BROWSERS = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/usr/bin/google-chrome", "/usr/bin/google-chrome-stable", "/usr/bin/chromium", "/usr/bin/chromium-browser",
]
SANDBOX_HINTS = ("already running for", "Failed to launch the browser", "Operation not permitted")


def renderer() -> tuple[list[str], dict[str, str]]:
    env = dict(os.environ)
    if os.environ.get("MMDC"):
        return [os.environ["MMDC"]], env
    if shutil.which("mmdc"):
        return [shutil.which("mmdc")], env
    npx = shutil.which("npx")
    if not npx:
        nvm = sorted(glob.glob(os.path.expanduser("~/.nvm/versions/node/v*/bin/npx")),
                     key=lambda p: [int(x) for x in p.split("/v")[-1].split("/")[0].split(".")])
        npx = nvm[-1] if nvm else None
        if npx:
            env["PATH"] = os.path.dirname(npx) + os.pathsep + env.get("PATH", "")
    if not npx:
        raise SystemExit("Error: no Mermaid renderer: install Node.js >= 22.13 (npx), or set MMDC to an mmdc path")
    return [npx, "--yes", "-p", MERMAID_CLI, "-p", PUPPETEER, "mmdc"], env


def browser_config(work: str, env: dict[str, str]) -> list[str]:
    exe = os.environ.get("PUPPETEER_EXECUTABLE_PATH") or next((b for b in BROWSERS if os.path.isfile(b)), None)
    if not exe:
        return []
    env["PUPPETEER_SKIP_DOWNLOAD"] = "1"
    path = os.path.join(work, "puppeteer.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"executablePath": exe, "headless": "shell"}, fh)
    return ["-p", path]


def png_size(path: str) -> tuple[int, int]:
    with open(path, "rb") as fh:
        head = fh.read(24)
    if head[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"{path} is not a PNG")
    return struct.unpack(">II", head[16:24])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("page")
    ap.add_argument("--out", required=True, help="figures folder (created if missing)")
    ap.add_argument("--scale", type=int, default=2, help="pixel density; 2 = sharp on high-resolution screens")
    ap.add_argument("--force", action="store_true", help="render every diagram, even unchanged ones")
    a = ap.parse_args()
    if not 1 <= a.scale <= 4:
        print("Error: --scale must be 1 to 4", file=sys.stderr)
        return 2
    try:
        blocks = mermaid_blocks(open(a.page, encoding="utf-8").read())
    except OSError as exc:
        print(f"Error: cannot read {a.page}: {exc}", file=sys.stderr)
        return 2
    os.makedirs(a.out, exist_ok=True)
    manifest_path = os.path.join(a.out, MANIFEST)
    try:
        old = json.load(open(manifest_path, encoding="utf-8")).get("diagrams", {})
    except (OSError, ValueError):
        old = {}
    if not blocks:
        print(f"OK: {a.page} has no ```mermaid blocks; nothing to render")
        return 0

    todo = [b for b in blocks if a.force or old.get(b["name"], {}).get("sha256") != b["sha256"]
            or not os.path.isfile(os.path.join(a.out, b["file"]))]
    new = {b["name"]: old[b["name"]] for b in blocks if b not in todo}
    failed = []
    if todo:
        cmd, env = renderer()
        with tempfile.TemporaryDirectory(prefix="mermaid_") as work:
            extra = browser_config(work, env)
            for b in todo:
                src, png = os.path.join(work, f"{b['name']}.mmd"), os.path.join(a.out, b["file"])
                with open(src, "w", encoding="utf-8") as fh:
                    fh.write(b["source"].strip("\n") + "\n")
                run = subprocess.run(cmd + ["-i", src, "-o", png, "-b", "white", "-s", str(a.scale), "-q"] + extra,
                                     capture_output=True, text=True, env=env, timeout=300)
                if run.returncode != 0 or not os.path.isfile(png):
                    msg = (run.stderr or run.stdout).strip().splitlines()[-3:]
                    hint = (" (the browser could not start: run outside the command sandbox)"
                            if any(h in (run.stderr or "") for h in SANDBOX_HINTS) else "")
                    failed.append(f"{b['file']} (page line {b['line']}): {' / '.join(msg)}{hint}")
                    continue
                w, h = png_size(png)
                new[b["name"]] = {"sha256": b["sha256"], "file": b["file"], "width": round(w / a.scale),
                                  "height": round(h / a.scale), "scale": a.scale}
                print(f"rendered  {b['file']}  {round(w / a.scale)}x{round(h / a.scale)}  ({b['alt'][:60]})")
    for b in blocks:
        if b not in todo:
            print(f"unchanged {b['file']}")
    with open(manifest_path, "w", encoding="utf-8") as fh:
        json.dump({"page": os.path.basename(a.page), "diagrams": new}, fh, indent=2)
        fh.write("\n")
    used = {b["file"] for b in blocks} | {MANIFEST}
    stale = sorted(f for f in os.listdir(a.out) if f.endswith(".png") and f not in used)
    if stale:
        print(f"note: not used by the page (left in place, never uploaded): {', '.join(stale)}")
    if failed:
        print("Error: render failed for:\n  - " + "\n  - ".join(failed), file=sys.stderr)
        return 1
    print(f"OK: {len(blocks)} diagram(s) in {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
