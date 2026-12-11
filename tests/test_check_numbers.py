"""Offline tests for deep-think check_numbers.py (recomputes weighted totals, effort sums, chart values)."""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / ".github" / "skills" / "deep-think" / "scripts" / "check_numbers.py"

DECK_TABLE = """\
| Perspective | Aspect | Best looks like | Weight | Keep today's way | Option one | Option two |
|---|---|---|---:|---|---|---|
| Security | Secret handling | Never leaves the store | 60 | 🟨 3 · by hand | 🟥 1 · held in cloud | 🟩 5 · secret store |
| Business | Build cost | Fewest story points | 40 | 🟩 5 · 0 | 🟩 4 · 5 | 🟥 1 · 13 |
| **Must pass** | | | | ✅ | ⏳ pending | ✅ |
| **Weighted total out of 100** | | | **100** | **{a}** | **{b}** | **{c}** |
"""


def run(md: str) -> subprocess.CompletedProcess:
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as fh:
        fh.write(md)
    return subprocess.run([sys.executable, str(SCRIPT), fh.name], capture_output=True, text=True)


class CheckNumbers(unittest.TestCase):
    def test_weighted_totals_match(self):
        # today 3*60+5*40=380 -> 76 · one 1*60+4*40=220 -> 44 · two 5*60+1*40=340 -> 68
        r = run(DECK_TABLE.format(a="76.0", b="44.0", c="68.0"))
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("1 weighted", r.stdout)

    def test_wrong_total_reported_with_recomputed_value(self):
        r = run(DECK_TABLE.format(a="76.0", b="45.0", c="68.0"))
        self.assertEqual(r.returncode, 1)
        self.assertIn("'Option one' total says 45, recomputed 44", r.stdout)

    def test_weights_must_sum_to_100(self):
        r = run(DECK_TABLE.replace("| 40 |", "| 30 |").format(a="70.0", b="36.0", c="66.0"))
        self.assertEqual(r.returncode, 1)
        self.assertIn("weights sum to 90, not 100", r.stdout)

    def test_weight_in_first_cell_spike_style(self):
        md = ("| Criterion (weight) | O0 | O1 |\n|---|---|---|\n"
              "| Security (60) | 3 manual | 5 vault |\n| Cost (40) | 5 none | 2 new infra |\n"
              "| **Weighted total /100** | 76 | 76 |\n")
        r = run(md)
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_glossary_mention_is_not_a_scoring_table(self):
        md = "| Term | Plain meaning |\n|---|---|\n| Weighted total | Scores times importance, out of 100 |\n"
        self.assertEqual(run(md).returncode, 0)

    def test_effort_sum_with_ranges(self):
        md = ("| Work | Story points |\n|---|---:|\n| Skill | 1 to 2 |\n| Network | 2 |\n| Review | — |\n"
              "| **Total** | **3 to 4** |\n")
        r = run(md)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("1 effort", r.stdout)

    def test_effort_total_mismatch(self):
        md = "| Work | Story points |\n|---|---:|\n| Skill | 4 |\n| Network | 1 |\n| **Total** | **6** |\n"
        r = run(md)
        self.assertEqual(r.returncode, 1)
        self.assertIn("effort total says 6, rows sum to 5", r.stdout)

    def test_table_with_several_totals_is_skipped(self):
        md = ("| Item | SP |\n|---|---|\n| A | 2 |\n| **A total** | **2** |\n| B | 3 |\n"
              "| **B total** | **9** |\n")
        r = run(md)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("0 effort", r.stdout)

    def test_bar_chart_must_match_table_totals(self):
        table = DECK_TABLE.format(a="76.0", b="44.0", c="68.0")
        good = table + "\n```mermaid\nxychart-beta\n  bar [76.0, 44.0, 68.0]\n```\n"
        bad = table + "\n```mermaid\nxychart-beta\n  bar [76.0, 54.0, 68.0]\n```\n"
        self.assertEqual(run(good).returncode, 0)
        r = run(bad)
        self.assertEqual(r.returncode, 1)
        self.assertIn("chart values", r.stdout)

    def test_confluence_chart_block_checked(self):
        table = DECK_TABLE.format(a="76.0", b="44.0", c="68.0")
        chart = "\n```chart type=bar max=100\nOption | Total\nToday | 76\nOne | 44\nTwo | 60\n```\n"
        r = run(table + chart)
        self.assertEqual(r.returncode, 1)
        self.assertIn("chart values", r.stdout)

    def test_tables_inside_code_fences_ignored(self):
        md = "```md\n| Work | Story points |\n|---|---|\n| A | 1 |\n| Total | 9 |\n```\n"
        self.assertEqual(run(md).returncode, 0)


if __name__ == "__main__":
    unittest.main()
