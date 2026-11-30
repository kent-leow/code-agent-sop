#!/usr/bin/env python3
"""Build annotated-crop HTML pages (banner + highlight boxes) from raw screenshots.

Spec (JSON list), coordinates in source-image pixels:
  [{"out": "AFTER-v2-form-default-both-ticked",      # output name, no extension
    "src": "v2/raw-default.png",                     # relative to --art
    "kind": "after",                                 # before | after | reg | warn  (colour)
    "crop": [604, 204, 712, 672],                    # x, y, w, h  (e.g. the modal)
    "banner": "AFTER (MR): Email Notification section, both ticked by default",
    "boxes": [[618, 404, 684, 124, "Both boxes ticked by default"]]}]   # x, y, w, h, label

Writes <art>/annotated-html/<out>.html and prints "<html-path> <art>/<out>.png" per spec.
Render each with an element shot (not the viewport):
  ab open "file://<html-path>" && ab screenshot '#f' "<png-path>"
"""
import argparse
import html
import json
import sys
from pathlib import Path

COLOURS = {"before": "#DE350B", "after": "#00875A", "reg": "#0052CC", "warn": "#FF8B00"}
BANNER = 64


def die(msg: str) -> None:
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(1)


def page(src_uri: str, crop: list[int], banner: str, boxes: list, colour: str) -> str:
    cx, cy, cw, ch = crop
    overlays = "".join(
        f"<div class='box' style='left:{x - cx}px;top:{y - cy + BANNER}px;width:{w}px;height:{h}px;border-color:{colour}'>"
        f"<span style='background:{colour}'>{html.escape(t)}</span></div>"
        for x, y, w, h, t in boxes
    )
    return f"""<html><head><meta charset='utf-8'><style>
body{{margin:0;background:#fff}}
#f{{position:relative;width:{cw}px;height:{ch + BANNER}px;overflow:hidden}}
#b{{height:{BANNER}px;box-sizing:border-box;padding:10px 14px;background:{colour};color:#fff;font:600 17px -apple-system,Arial;display:flex;align-items:center}}
#i{{position:absolute;top:{BANNER}px;left:0;width:{cw}px;height:{ch}px;background:url('{src_uri}') -{cx}px -{cy}px no-repeat}}
.box{{position:absolute;border:4px solid;border-radius:6px;box-sizing:border-box}}
.box span{{position:absolute;right:8px;top:8px;color:#fff;font:600 13px -apple-system,Arial;padding:4px 8px;border-radius:4px;white-space:nowrap}}
</style></head><body><div id='f'><div id='b'>{html.escape(banner)}</div><div id='i'></div>{overlays}</div></body></html>"""


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--spec", required=True, help="JSON spec file (see docstring)")
    ap.add_argument("--art", required=True, help="<DOCS_DIR>/test-artifacts")
    a = ap.parse_args()
    art = Path(a.art).resolve()
    if not art.is_dir():
        die(f"--art not a directory: {art}")
    specs = json.loads(Path(a.spec).read_text())
    out_dir = art / "annotated-html"
    out_dir.mkdir(exist_ok=True)
    for s in specs:
        for k in ("out", "src", "kind", "crop", "banner", "boxes"):
            if k not in s:
                die(f"spec {s.get('out', '?')}: missing '{k}'")
        if s["kind"] not in COLOURS:
            die(f"spec {s['out']}: kind must be one of {sorted(COLOURS)}")
        src = art / s["src"]
        if not src.is_file():
            die(f"spec {s['out']}: source image not found: {src}")
        if len(s["crop"]) != 4 or any(len(b) != 5 for b in s["boxes"]):
            die(f"spec {s['out']}: crop = [x,y,w,h], boxes = [[x,y,w,h,label], ...]")
        if not s["boxes"]:
            die(f"spec {s['out']}: at least one box — an annotation must point at the claimed region")
        h = out_dir / f"{s['out']}.html"
        h.write_text(page(src.as_uri(), s["crop"], s["banner"], s["boxes"], COLOURS[s["kind"]]))
        print(h, art / f"{s['out']}.png")


if __name__ == "__main__":
    main()
