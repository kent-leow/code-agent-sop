"""Offline tests for jira-ticket render_diagrams.py (```mermaid → PNG + manifest), with a stub mmdc."""
from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / ".github" / "skills" / "jira-ticket" / "scripts"
SCRIPT = SCRIPTS / "render_diagrams.py"
CONVERTER = SCRIPTS / "md_to_confluence.py"

# Stub mmdc: writes a (200*scale) x (100*scale) PNG to -o and logs each call; fails on a source containing FAIL.
STUB = f'''#!{sys.executable}
import os, struct, sys, zlib
a = sys.argv[1:]
src, out, scale = a[a.index("-i") + 1], a[a.index("-o") + 1], int(a[a.index("-s") + 1])
with open(os.environ["STUB_LOG"], "a") as fh:
    fh.write(os.path.basename(src) + "\\n")
if "FAIL" in open(src).read():
    sys.stderr.write("Parse error on line 2\\n"); sys.exit(1)
w, h = 200 * scale, 100 * scale
def chunk(t, d): return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
raw = b"".join(b"\\x00" + b"\\xff" * (w * 3) for _ in range(h))
png = b"\\x89PNG\\r\\n\\x1a\\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) \\
      + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
open(out, "wb").write(png)
'''

PAGE = ("# T\n\n```mermaid\nflowchart LR\n  A-->B\n```\n*Figure 1. First.*\n\n"
        "```chart type=pie\nKind | N\nA | 1\n```\n\n```mermaid name=flow\nflowchart LR\n  C-->D\n```\n")


class RenderDiagrams(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        stub = self.dir / "mmdc"
        stub.write_text(STUB)
        stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
        self.log = self.dir / "calls.log"
        self.env = {**os.environ, "MMDC": str(stub), "STUB_LOG": str(self.log)}
        self.page = self.dir / "page.md"
        self.page.write_text(PAGE)
        self.out = self.dir / "figures"

    def run_render(self, *extra: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(SCRIPT), str(self.page), "--out", str(self.out), *extra],
                              capture_output=True, text=True, env=self.env)

    def calls(self) -> list[str]:
        return self.log.read_text().split() if self.log.exists() else []

    def test_renders_every_block_and_writes_manifest(self):
        r = self.run_render()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.calls(), ["diagram-01.mmd", "flow.mmd"])
        m = json.loads((self.out / "manifest.json").read_text())["diagrams"]
        self.assertEqual(sorted(m), ["diagram-01", "flow"])
        self.assertEqual((m["flow"]["width"], m["flow"]["height"], m["flow"]["scale"]), (200, 100, 2))
        self.assertTrue((self.out / "diagram-01.png").is_file())

    def test_unchanged_diagrams_are_skipped(self):
        self.run_render()
        self.page.write_text(PAGE.replace("C-->D", "C-->E"))
        r = self.run_render()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.calls(), ["diagram-01.mmd", "flow.mmd", "flow.mmd"])
        self.assertIn("unchanged diagram-01.png", r.stdout)
        self.run_render("--force")
        self.assertEqual(len(self.calls()), 5)

    def test_output_feeds_the_converter(self):
        self.run_render()
        r = subprocess.run([sys.executable, str(CONVERTER), str(self.page), "--figures", str(self.out)],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('ac:alt="Figure 1. First." ac:width="200"', r.stdout)
        self.assertIn('ri:filename="flow.png"', r.stdout)

    def test_failed_render_reported_and_others_kept(self):
        self.page.write_text(PAGE.replace("C-->D", "FAIL"))
        r = self.run_render()
        self.assertEqual(r.returncode, 1)
        self.assertIn("flow.png (page line", r.stderr)
        self.assertIn("Parse error on line 2", r.stderr)
        m = json.loads((self.out / "manifest.json").read_text())["diagrams"]
        self.assertEqual(sorted(m), ["diagram-01"])

    def test_page_without_diagrams_needs_no_renderer(self):
        self.page.write_text("# T\n\ntext\n")
        env = {k: v for k, v in self.env.items() if k != "MMDC"}
        r = subprocess.run([sys.executable, str(SCRIPT), str(self.page), "--out", str(self.out)],
                           capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("nothing to render", r.stdout)


if __name__ == "__main__":
    unittest.main()
