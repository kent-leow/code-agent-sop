"""Offline tests for jira-ticket md_to_confluence.py (Confluence page dialect → storage XHTML)."""
from __future__ import annotations

import subprocess
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / ".github" / "skills" / "jira-ticket" / "scripts" / "md_to_confluence.py"
BASE = "https://example.atlassian.net"


def render(md: str, *extra: str) -> subprocess.CompletedProcess:
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as fh:
        fh.write(md)
    return subprocess.run([sys.executable, str(SCRIPT), fh.name, "--base-url", BASE, "--print-title", *extra],
                          capture_output=True, text=True)


def figures(diagrams: dict[str, str], width: int = 1200) -> str:
    """A figures folder as render_diagrams.py leaves it: name -> mermaid source."""
    d = tempfile.mkdtemp()
    entries = {}
    for name, src in diagrams.items():
        Path(d, f"{name}.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        entries[name] = {"sha256": hashlib.sha256(src.strip("\n").encode()).hexdigest(), "file": f"{name}.png",
                         "width": width, "height": 300, "scale": 2}
    Path(d, "manifest.json").write_text(json.dumps({"diagrams": entries}))
    return d


class ConfluenceRender(unittest.TestCase):
    def ok(self, md: str) -> str:
        r = render("# Page title\n\n" + md)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def refused(self, md: str, needle: str) -> None:
        r = render("# Page title\n\n" + md)
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn(needle, r.stderr)

    def test_title_is_not_emitted_and_is_reported(self):
        r = render("# The decision\n\n## 1. Summary\n\ntext\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("The decision", r.stdout)
        self.assertEqual(r.stderr.strip(), "The decision")
        self.assertIn("<h2>1. Summary</h2>", r.stdout)

    def test_missing_title_refused(self):
        r = render("## no title\n")
        self.assertEqual(r.returncode, 2)

    def test_panels_status_toc_jira(self):
        out = self.ok("[[toc]]\n\n> [!TIP] Recommended | Portal service setup\n> second line\n\n"
                      "Status [[status:green:DECIDED]] · [[jira:PROJ-12]]\n")
        self.assertIn('ac:name="toc"', out)
        self.assertIn('ac:name="tip"', out)
        self.assertIn('<ac:parameter ac:name="title">Recommended</ac:parameter>', out)
        self.assertIn("second line", out)
        self.assertIn('<ac:parameter ac:name="colour">Green</ac:parameter>', out)
        self.assertIn(f'href="{BASE}/browse/PROJ-12" data-card-appearance="inline"', out)

    def test_heatmap_cells_coloured(self):
        out = self.ok("| Aspect | A | B |\n|---|---|---|\n| Cost | 🟩 5 · cheap | 🟥 1 · costly |\n"
                      "| Plan | [[bg:blue]] Phase 1 | |\n")
        self.assertIn('<td data-highlight-colour="#e3fcef">🟩 5 · cheap</td>', out)
        self.assertIn('<td data-highlight-colour="#ffebe6">', out)
        self.assertIn('<td data-highlight-colour="#deebff">Phase 1</td>', out)
        self.assertIn("<th>Aspect</th>", out)

    def test_chart_macro(self):
        out = self.ok('```chart type=bar title="Weighted total" max=100\nOption | Total\nToday | 62.6\nPortal | 66.8\n```\n')
        self.assertIn('ac:name="chart"', out)
        self.assertIn('<ac:parameter ac:name="rangeAxisUpperBound">100</ac:parameter>', out)
        self.assertIn("<td>66.8</td>", out)

    def test_chart_rejects_non_numbers(self):
        self.refused("```chart type=bar\nOption | Total\nToday | high\n```\n", "not a number")

    def test_diagram_fences_refused_not_dropped(self):
        self.refused("```mermaid\nflowchart LR\n A-->B\n```\n", "render it to an image first")
        self.refused("```plantuml\n@startuml\n@enduml\n```\n", "does not render on Confluence")

    def test_raw_html_and_local_links_refused(self):
        self.refused("<script>alert(1)</script>\n", "raw HTML")
        self.refused("See [spike](./spike.md)\n", "not absolute")

    def test_text_is_escaped(self):
        out = self.ok("Cost < 5 & risk > 2 in `a<b>`\n")
        self.assertIn("Cost &lt; 5 &amp; risk &gt; 2", out)
        self.assertIn("<code>a&lt;b&gt;</code>", out)

    def test_expand_metadata_tasks_lists(self):
        out = self.ok(":::expand Full scoring\n| A | B |\n|---|---|\n| 1 | 2 |\n:::\n\n"
                      "```page-metadata\npage-type: spike\n```\n\n- [ ] PM: forecast\n- [x] CFT: allowlist\n\n"
                      "- one\n  - nested\n1. first\n")
        self.assertIn('<ac:parameter ac:name="title">Full scoring</ac:parameter>', out)
        self.assertIn('ac:macro-id="bizsg-page-metadata"', out)
        self.assertIn("<ac:task-status>incomplete</ac:task-status>", out)
        self.assertIn("<ac:task-status>complete</ac:task-status>", out)
        self.assertIn("<ul><li>one<ul><li>nested</li></ul></li></ul>", out)
        self.assertIn("<ol><li>first</li></ol>", out)

    def test_nested_expand_and_bad_table_refused(self):
        self.refused(":::expand A\n:::expand B\n:::\n:::\n", "cannot contain another expand")
        self.refused("| a | b |\n| c | d |\n", "separator row")
        self.refused("| a | b |\n|---|---|\n| only one |\n", "header has 2")


class ConfluenceDiagrams(unittest.TestCase):
    PAGE = ("# T\n\n## 1. Today\n\n```mermaid\nflowchart LR\n  A-->B\n```\n*Figure 1. Today's journey.*\n\n"
            "```mermaid name=options width=600\nflowchart LR\n  C-->D\n```\n")

    def test_mermaid_becomes_attachment_image_with_caption_alt(self):
        d = figures({"diagram-01": "flowchart LR\n  A-->B", "options": "flowchart LR\n  C-->D"})
        listed = Path(d, "attachments.txt")
        r = render(self.PAGE, "--figures", d, "--list-attachments", str(listed))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('<ac:image ac:align="center" ac:alt="Figure 1. Today&#x27;s journey." ac:width="800">'
                      '<ri:attachment ri:filename="diagram-01.png" /></ac:image>', r.stdout)
        self.assertIn('ac:width="600"><ri:attachment ri:filename="options.png" />', r.stdout)
        self.assertIn("<p><em>Figure 1. Today&#x27;s journey.</em></p>", r.stdout)
        self.assertEqual(listed.read_text().split(), ["diagram-01.png", "options.png"])

    def test_small_image_keeps_its_width(self):
        d = figures({"diagram-01": "flowchart LR\n  A-->B", "options": "flowchart LR\n  C-->D"}, width=420)
        r = render(self.PAGE, "--figures", d)
        self.assertIn('ac:width="420"><ri:attachment ri:filename="diagram-01.png"', r.stdout)

    def test_changed_source_is_refused_as_stale(self):
        d = figures({"diagram-01": "flowchart LR\n  A-->X", "options": "flowchart LR\n  C-->D"})
        r = render(self.PAGE, "--figures", d)
        self.assertEqual(r.returncode, 2)
        self.assertIn("changed since diagram-01.png was rendered", r.stderr)

    def test_missing_render_is_refused(self):
        d = figures({"options": "flowchart LR\n  C-->D"})
        r = render(self.PAGE, "--figures", d)
        self.assertEqual(r.returncode, 2)
        self.assertIn("diagram-01.png is not rendered yet", r.stderr)

    def test_no_manifest_is_refused(self):
        r = render(self.PAGE, "--figures", tempfile.mkdtemp())
        self.assertEqual(r.returncode, 2)
        self.assertIn("run render_diagrams.py on this page first", r.stderr)

    def test_local_preview_image_of_a_diagram_is_not_duplicated(self):
        d = figures({"diagram-01": "flowchart LR\n  A-->B", "options": "flowchart LR\n  C-->D"})
        listed = Path(d, "attachments.txt")
        page = self.PAGE.replace("*Figure 1. Today's journey.*\n",
                                 "*Figure 1. Today's journey.*\n\n![Figure 1. Today's journey.](figures/diagram-01.png)\n")
        r = render(page, "--figures", d, "--list-attachments", str(listed))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.count('ri:filename="diagram-01.png"'), 1)
        self.assertNotIn("!", r.stdout)
        self.assertEqual(listed.read_text().split(), ["diagram-01.png", "options.png"])
        tight = self.PAGE.replace("*Figure 1. Today's journey.*\n",
                                  "*Figure 1. Today's journey.*\n![Figure 1. Today's journey.](./figures/diagram-01.png)\n")
        r = render(tight, "--figures", d)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("<p><em>Figure 1. Today&#x27;s journey.</em></p>", r.stdout)

    def test_other_images_refused(self):
        d = figures({"diagram-01": "flowchart LR\n  A-->B", "options": "flowchart LR\n  C-->D"})
        for img in ("![x](figures/other.png)", "![x](https://example.com/a.png)", "See ![x](figures/options.png) here"):
            r = render(self.PAGE + "\n" + img + "\n", "--figures", d)
            self.assertEqual(r.returncode, 2, img)
            self.assertIn("local preview of a ```mermaid block", r.stderr)

    def test_bad_or_duplicate_names_refused(self):
        dup = "# T\n\n```mermaid name=a\nx\n```\n\n```mermaid name=a\ny\n```\n"
        r = render(dup, "--figures", tempfile.mkdtemp())
        self.assertIn("used twice", r.stderr)
        r = render("# T\n\n```mermaid name=Bad_Name\nx\n```\n", "--figures", tempfile.mkdtemp())
        self.assertIn("lowercase letters, digits and -", r.stderr)


if __name__ == "__main__":
    unittest.main()
