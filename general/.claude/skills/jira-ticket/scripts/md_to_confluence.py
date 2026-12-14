#!/usr/bin/env python3
"""Convert a Confluence-flavoured Markdown page (page.md) to Confluence storage format (XHTML).

  md_to_confluence.py IN.md [-o OUT.html] [--base-url URL] [--figures DIR [--list-attachments FILE]]

Every element maps to something Confluence Cloud renders natively (verified via
/wiki/rest/api/contentbody/convert/view). Unsupported input is refused, never dropped:
a ```plantuml block, raw HTML, or a ```mermaid block without rendered figures exits 2 with the line number.

Dialect (a superset of plain Markdown that still reads well in a Markdown preview):
  # Title                      first H1 is the page title: not emitted (printed with --print-title)
  ## / ### / ####              h2 / h3 / h4
  [[toc]]                      table of contents macro (levels 2-3)
  [[status:green:DECIDED]]     status lozenge: grey | green | yellow | red | blue | purple
  [[jira:PROJ-123]]            smart link to the Jira card (needs --base-url or JIRA_BASE_URL)
  > [!INFO] / [!TIP] / [!NOTE] / [!WARNING] text   panels (blue / green / yellow / red);
                               "> [!TIP] Title | body" sets a panel title. Continuation lines start with ">"
  > text                       plain quote
  :::expand Title  ...  :::    collapsible section (may contain anything except another expand)
  ```page-metadata ... ```     team "Page Metadata" yaml block (code macro, macro-id bizsg-page-metadata)
  ```chart type=bar title="T" orientation=horizontal max=100 colour=#1f4e79
  Label | Value                chart macro (bar | pie | line); first line = header row
  ```
  ```mermaid [name=x] [width=N]  diagram, shown as an image attachment. Needs --figures DIR holding the PNGs
                               and manifest.json from render_diagrams.py; refused if missing or stale. Default
                               name diagram-NN (NN = order on the page); alt text = the "*Figure N. ...*" caption
                               under it; width = the image's width, at most 800
  ![Figure N. ...](figures/<name>.png)   on its own line: local preview of the ```mermaid block <name> on this
                               page (shows the screenshot in a Markdown preview); skipped, since the block is
                               already the image. Any other Markdown image is refused
  ```lang ... ```              code macro
  | a | b |                    table; a cell starting with 🟩 🟨 🟧 🟥 ⬜ (or [[bg:green]] etc.) gets that
                               background colour, which turns a table into a heatmap or a native Gantt
  - item / 1. item             lists (nest with 2 spaces)
  - [ ] task / - [x] task      Confluence task list
  **b** *i* `c` [t](url)       inline marks; bare emoji are kept as text
  ---                          horizontal rule
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import sys
import xml.etree.ElementTree as ET

PANELS = {"INFO": "info", "TIP": "tip", "NOTE": "note", "WARNING": "warning"}
STATUS = {"grey": "Grey", "green": "Green", "yellow": "Yellow", "red": "Red", "blue": "Blue", "purple": "Purple"}
BG = {"green": "#e3fcef", "yellow": "#fffae6", "orange": "#ffe2bd", "red": "#ffebe6",
      "blue": "#deebff", "grey": "#f4f5f7", "purple": "#eae6ff"}
EMOJI_BG = {"🟩": "green", "🟨": "yellow", "🟧": "orange", "🟥": "red", "⬜": "grey", "🟦": "blue"}
REFUSED_FENCES = {"plantuml", "puml", "dot", "graphviz"}
DIAGRAM_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,60}$")
CAPTION = re.compile(r"^\*(Figure \d+\..*)\*$")
IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
PREVIEW = re.compile(r"^!\[[^\]]+\]\((?:\./)?figures/([a-z0-9][a-z0-9-]{0,60}\.png)\)$")
MAX_IMAGE_WIDTH = 800
MANIFEST = "manifest.json"


class PageError(Exception):
    def __init__(self, line: int, msg: str):
        super().__init__(f"line {line}: {msg}")


def esc(text: str) -> str:
    return html.escape(text, quote=True)


def macro(name: str, params: dict | None = None, body: str | None = None, plain: str | None = None,
          macro_id: str | None = None) -> str:
    mid = f' ac:macro-id="{esc(macro_id)}"' if macro_id else ""
    out = [f'<ac:structured-macro ac:name="{name}" ac:schema-version="1"{mid}>']
    for k, v in (params or {}).items():
        out.append(f'<ac:parameter ac:name="{esc(k)}">{esc(str(v))}</ac:parameter>')
    if body is not None:
        out.append(f"<ac:rich-text-body>{body}</ac:rich-text-body>")
    if plain is not None:
        out.append("<ac:plain-text-body><![CDATA[" + plain.replace("]]>", "]]]]><![CDATA[>") + "]]></ac:plain-text-body>")
    out.append("</ac:structured-macro>")
    return "".join(out)


def fence_options(head: str) -> dict[str, str]:
    return {k: v.strip('"') for k, v in re.findall(r'(\w+)=("[^"]*"|\S+)', head)}


def source_hash(body: str) -> str:
    return hashlib.sha256(body.strip("\n").encode("utf-8")).hexdigest()


def mermaid_blocks(md: str) -> list[dict]:
    """Every ```mermaid block in page order: name, source, sha256, line, caption (alt text).

    Scans fences exactly as Converter.fence() consumes them, so the numbering matches the page."""
    lines, found, i = md.split("\n"), [], 0
    while i < len(lines):
        s = lines[i].strip()
        if not s.startswith("```"):
            i += 1
            continue
        head = s[3:].strip()
        close = next((j for j in range(i + 1, len(lines)) if lines[j].strip() == "```"), None)
        if close is None:
            break                                  # the converter reports the unclosed fence
        if head.split()[:1] == ["mermaid"]:
            opts = fence_options(head)
            name = opts.get("name") or f"diagram-{len(found) + 1:02d}"
            body = "\n".join(lines[i + 1:close])
            after = next((lines[j].strip() for j in range(close + 1, len(lines)) if lines[j].strip()), "")
            cap = CAPTION.match(after)
            found.append({"name": name, "file": f"{name}.png", "source": body, "sha256": source_hash(body),
                          "line": i + 1, "width": opts.get("width"),
                          "alt": cap.group(1) if cap else f"Diagram {len(found) + 1}"})
        i = close + 1
    return found


class Converter:
    def __init__(self, base_url: str, figures: str | None = None):
        self.base_url = base_url.rstrip("/")
        self.title = ""
        self.task_id = 0
        self.figures = figures
        self.manifest: dict | None = None
        self.diagrams: list[dict] = []
        self.attachments: list[str] = []

    # ── inline ────────────────────────────────────────────────────────────────
    INLINE = re.compile(
        r"\[\[status:(?P<sc>[a-z]+):(?P<st>[^\]]+)\]\]"
        r"|\[\[jira:(?P<jk>[A-Z][A-Z0-9_]+-\d+)\]\]"
        r"|\[\[bg:[a-z]+\]\]"
        r"|`(?P<code>[^`]+)`"
        r"|\*\*(?P<b>.+?)\*\*"
        r"|(?<![\w*])\*(?P<i>[^*\s][^*]*?)\*(?![\w*])"
        r"|\[(?P<lt>[^\]]+)\]\((?P<lu>[^)\s]+)\)")

    def inline(self, text: str, ln: int) -> str:
        if re.search(r"</?[a-zA-Z][^>]*>", text) and not re.search(r"`[^`]*<[^`]*`", text):
            raise PageError(ln, "raw HTML is not allowed; use the dialect (see md_to_confluence.py)")
        if IMAGE.search(text):
            raise PageError(ln, "a Markdown image is allowed only as the local preview of a ```mermaid block on this "
                                "page, on its own line: ![<caption>](figures/<diagram name>.png)")
        out, pos = [], 0
        for m in self.INLINE.finditer(text):
            out.append(esc(text[pos:m.start()]))
            if m.group("sc"):
                colour = STATUS.get(m.group("sc"))
                if not colour:
                    raise PageError(ln, f"unknown status colour '{m.group('sc')}' (use {', '.join(STATUS)})")
                out.append(macro("status", {"colour": colour, "title": m.group("st").strip()}))
            elif m.group("jk"):
                if not self.base_url:
                    raise PageError(ln, "[[jira:KEY]] needs --base-url or JIRA_BASE_URL")
                url = f"{self.base_url}/browse/{m.group('jk')}"
                out.append(f'<a href="{esc(url)}" data-card-appearance="inline">{esc(url)}</a>')
            elif m.group("code") is not None:
                out.append(f"<code>{esc(m.group('code'))}</code>")
            elif m.group("b") is not None:
                out.append(f"<strong>{self.inline(m.group('b'), ln)}</strong>")
            elif m.group("i") is not None:
                out.append(f"<em>{self.inline(m.group('i'), ln)}</em>")
            elif m.group("lt") is not None:
                url = m.group("lu")
                if not re.match(r"^(https?://|mailto:|#)", url):
                    raise PageError(ln, f"link '{url}' is not absolute; a Confluence page cannot reach local files")
                out.append(f'<a href="{esc(url)}">{self.inline(m.group("lt"), ln)}</a>')
            # [[bg:...]] is consumed by the table cell and dropped here
            pos = m.end()
        out.append(esc(text[pos:]))
        return "".join(out)

    # ── blocks ────────────────────────────────────────────────────────────────
    def convert(self, md: str) -> str:
        self.diagrams = mermaid_blocks(md)
        names = [d["name"] for d in self.diagrams]
        for d in self.diagrams:
            if not DIAGRAM_NAME.match(d["name"]):
                raise PageError(d["line"], f"diagram name '{d['name']}' must be lowercase letters, digits and -")
            if names.count(d["name"]) > 1:
                raise PageError(d["line"], f"diagram name '{d['name']}' is used twice")
        if self.diagrams and self.figures:
            path = os.path.join(self.figures, MANIFEST)
            try:
                with open(path, encoding="utf-8") as fh:
                    self.manifest = json.load(fh).get("diagrams", {})
            except (OSError, ValueError) as exc:
                raise PageError(self.diagrams[0]["line"], f"cannot read {path} ({exc}); "
                                "run render_diagrams.py on this page first") from exc
        lines = md.split("\n")
        return self.blocks(lines, 0, len(lines), allow_expand=True)

    def diagram(self, ln: int) -> str:
        d = next((d for d in self.diagrams if d["line"] == ln), None)
        if d is None:
            raise PageError(ln, "```mermaid fence not found by the diagram scan (is it inside a quote or list?)")
        if not self.figures:
            raise PageError(ln, "```mermaid does not render on Confluence as code; render it to an image first: "
                                "render_diagrams.py page.md --out <figures dir>, then pass --figures <figures dir>")
        entry = (self.manifest or {}).get(d["name"])
        png = os.path.join(self.figures, d["file"])
        if not entry or not os.path.isfile(png):
            raise PageError(ln, f"{d['file']} is not rendered yet; run render_diagrams.py on this page")
        if entry.get("sha256") != d["sha256"]:
            raise PageError(ln, f"diagram '{d['name']}' changed since {d['file']} was rendered; "
                                "re-run render_diagrams.py")
        width = int(d["width"]) if d["width"] and d["width"].isdigit() else min(int(entry.get("width", MAX_IMAGE_WIDTH)),
                                                                                MAX_IMAGE_WIDTH)
        self.attachments.append(d["file"])
        return (f'<p><ac:image ac:align="center" ac:alt="{esc(d["alt"])}" ac:width="{width}">'
                f'<ri:attachment ri:filename="{esc(d["file"])}" /></ac:image></p>')

    def blocks(self, lines: list[str], start: int, end: int, allow_expand: bool) -> str:
        out, i = [], start
        while i < end:
            line, ln = lines[i], i + 1
            s = line.strip()
            if not s:
                i += 1
                continue
            if s.startswith("```"):
                i = self.fence(lines, i, end, out)
                continue
            if s.startswith(":::expand"):
                if not allow_expand:
                    raise PageError(ln, "an expand cannot contain another expand")
                close = next((j for j in range(i + 1, end) if lines[j].strip() == ":::"), None)
                if close is None:
                    raise PageError(ln, ":::expand has no closing :::")
                title = s[len(":::expand"):].strip() or "Details"
                body = self.blocks(lines, i + 1, close, allow_expand=False)
                out.append(macro("expand", {"title": title}, body=body))
                i = close + 1
                continue
            if s == ":::":
                raise PageError(ln, "stray ::: without an opening :::expand")
            if s == "[[toc]]":
                out.append(macro("toc", {"minLevel": "2", "maxLevel": "3"}))
                i += 1
                continue
            m = re.match(r"^(#{1,4})\s+(.*)$", s)
            if m:
                level, text = len(m.group(1)), m.group(2).strip()
                if level == 1:
                    if self.title:
                        raise PageError(ln, "only one H1 (the page title) is allowed")
                    self.title = text
                else:
                    out.append(f"<h{level}>{self.inline(text, ln)}</h{level}>")
                i += 1
                continue
            if re.match(r"^(-{3,}|\*{3,})$", s):
                out.append("<hr />")
                i += 1
                continue
            if s.startswith(">"):
                j = i
                while j < end and lines[j].strip().startswith(">"):
                    j += 1
                out.append(self.quote([re.sub(r"^\s*> ?", "", l) for l in lines[i:j]], ln))
                i = j
                continue
            if s.startswith("|"):
                j = i
                while j < end and lines[j].strip().startswith("|"):
                    j += 1
                out.append(self.table(lines[i:j], ln))
                i = j
                continue
            if re.match(r"^([-*]|\d+\.)\s", s):
                j = i
                while j < end and lines[j].strip() and (re.match(r"^\s*([-*]|\d+\.)\s", lines[j]) or lines[j].startswith("  ")):
                    j += 1
                out.append(self.list_block(lines[i:j], ln))
                i = j
                continue
            m = PREVIEW.match(s)
            if m and m.group(1) in {d["file"] for d in self.diagrams}:
                i += 1                             # local preview of a mermaid block: the block is the image
                continue
            j = i
            para = []
            while j < end and lines[j].strip() and not re.match(r"^\s*(```|:::|#{1,4}\s|>|\||[-*]\s|\d+\.\s|\[\[toc\]\])", lines[j]) \
                    and not (j > i and PREVIEW.match(lines[j].strip())):
                para.append(lines[j].strip())
                j += 1
            if not para:
                raise PageError(ln, f"cannot parse: {s[:60]}")
            out.append("<p>" + "<br />".join(self.inline(p, ln) for p in para) + "</p>")
            i = j
        return "".join(out)

    def fence(self, lines: list[str], i: int, end: int, out: list[str]) -> int:
        ln, head = i + 1, lines[i].strip()[3:].strip()
        close = next((j for j in range(i + 1, end) if lines[j].strip() == "```"), None)
        if close is None:
            raise PageError(ln, "code fence has no closing ```")
        body = "\n".join(lines[i + 1:close])
        lang = head.split()[0].lower() if head else ""
        if lang == "mermaid":
            out.append(self.diagram(ln))
            return close + 1
        if lang in REFUSED_FENCES:
            raise PageError(ln, f"```{lang} does not render on Confluence; write it as ```mermaid (rendered to an "
                                "image) or a native form, as described in presentation-deck confluence.md")
        if lang == "page-metadata":
            out.append(macro("code", {"language": "yaml", "title": "Page Metadata"}, plain=body,
                             macro_id="bizsg-page-metadata"))
        elif lang == "chart":
            out.append(self.chart(head, body, ln))
        else:
            params = {"language": lang} if lang else {}
            out.append(macro("code", params, plain=body))
        return close + 1

    def chart(self, head: str, body: str, ln: int) -> str:
        opts = fence_options(head)
        kind = opts.get("type", "bar")
        if kind not in ("bar", "pie", "line"):
            raise PageError(ln, f"chart type '{kind}' not supported (bar | pie | line)")
        rows = [[c.strip() for c in r.strip().strip("|").split("|")] for r in body.splitlines() if r.strip()]
        if len(rows) < 2 or any(len(r) != len(rows[0]) for r in rows):
            raise PageError(ln, "chart needs a header row and data rows with the same number of | columns")
        for r in rows[1:]:
            for v in r[1:]:
                if not re.match(r"^-?\d+(\.\d+)?$", v):
                    raise PageError(ln, f"chart value '{v}' is not a number")
        params = {"type": kind, "title": opts.get("title", ""), "legend": "false" if len(rows[0]) == 2 else "true",
                  "dataOrientation": "vertical", "width": opts.get("width", "640"), "height": opts.get("height", "300"),
                  "colors": opts.get("colour", "#1f4e79")}
        if kind == "bar":
            params["orientation"] = opts.get("orientation", "horizontal")
        if "max" in opts:
            params.update(rangeAxisLowerBound="0", rangeAxisUpperBound=opts["max"])
        table = "<table><tbody>" + "".join(
            "<tr>" + "".join((f"<th>{esc(c)}</th>" if n == 0 else f"<td>{esc(c)}</td>") for c in r) + "</tr>"
            for n, r in enumerate(rows)) + "</tbody></table>"
        return macro("chart", params, body=table)

    def quote(self, qlines: list[str], ln: int) -> str:
        m = re.match(r"^\[!(\w+)\]\s*(.*)$", qlines[0].strip())
        if m:
            kind = PANELS.get(m.group(1).upper())
            if not kind:
                raise PageError(ln, f"unknown panel [!{m.group(1)}] (use {', '.join(PANELS)})")
            first = m.group(2)
            params = {}
            if " | " in first:
                title, first = first.split(" | ", 1)
                params["title"] = title.strip()
            inner = [first] + qlines[1:] if first else qlines[1:]
            return macro(kind, params, body=self.blocks(inner, 0, len(inner), allow_expand=False))
        return "<blockquote>" + self.blocks(qlines, 0, len(qlines), allow_expand=False) + "</blockquote>"

    def table(self, rows: list[str], ln: int) -> str:
        cells = [[c.strip() for c in re.split(r"(?<!\\)\|", r.strip())[1:-1]] for r in rows]
        if len(cells) < 2 or not all(re.match(r"^:?-{3,}:?$", c) for c in cells[1]):
            raise PageError(ln, "a table needs a header row and a | --- | separator row")
        width = len(cells[0])
        out = ["<table><tbody>"]
        for n, row in enumerate([cells[0]] + cells[2:]):
            if len(row) != width:
                raise PageError(ln + n + (1 if n else 0), f"row has {len(row)} cells, header has {width}")
            tag = "th" if n == 0 else "td"
            out.append("<tr>")
            for c in row:
                c = c.replace("\\|", "|")
                colour = None
                bm = re.match(r"^\[\[bg:([a-z]+)\]\]\s*", c)
                if bm:
                    colour = BG.get(bm.group(1))
                    if not colour:
                        raise PageError(ln, f"unknown background '{bm.group(1)}' (use {', '.join(BG)})")
                    c = c[bm.end():]
                elif c[:1] in EMOJI_BG:
                    colour = BG[EMOJI_BG[c[:1]]]
                attr = f' data-highlight-colour="{colour}"' if colour else ""
                body = "<br />".join(self.inline(part.strip(), ln) for part in c.split("<br>")) if c else ""
                out.append(f"<{tag}{attr}>{body}</{tag}>")
            out.append("</tr>")
        out.append("</tbody></table>")
        return "".join(out)

    def list_block(self, items: list[str], ln: int) -> str:
        if all(re.match(r"^\s*[-*]\s\[[ xX]\]\s", it) for it in items if re.match(r"^\s*[-*]\s", it)) and \
                re.match(r"^\s*[-*]\s\[[ xX]\]\s", items[0]):
            out = ["<ac:task-list>"]
            for it in items:
                m = re.match(r"^\s*[-*]\s\[([ xX])\]\s(.*)$", it)
                if not m:
                    raise PageError(ln, "task lists cannot mix plain items or nesting")
                self.task_id += 1
                status = "complete" if m.group(1).lower() == "x" else "incomplete"
                out.append(f"<ac:task><ac:task-id>{self.task_id}</ac:task-id><ac:task-status>{status}</ac:task-status>"
                           f"<ac:task-body>{self.inline(m.group(2), ln)}</ac:task-body></ac:task>")
            return "".join(out) + "</ac:task-list>"
        out, idx = [], 0
        while idx < len(items):  # a bullet list followed by a numbered one = two lists
            html_list, idx = self._list(items, idx, ln)
            out.append(html_list)
        return "".join(out)

    def _list(self, items: list[str], idx: int, ln: int) -> tuple[str, int]:
        indent = len(items[idx]) - len(items[idx].lstrip())
        ordered = bool(re.match(r"^\s*\d+\.\s", items[idx]))
        tag = "ol" if ordered else "ul"
        out = [f"<{tag}>"]
        while idx < len(items):
            cur = len(items[idx]) - len(items[idx].lstrip())
            if cur < indent or (cur == indent and bool(re.match(r"^\s*\d+\.\s", items[idx])) != ordered):
                break
            m = re.match(r"^\s*(?:[-*]|\d+\.)\s(.*)$", items[idx])
            if not m:
                raise PageError(ln + idx, "list continuation lines are not supported; keep each item on one line")
            text = self.inline(m.group(1), ln + idx)
            idx += 1
            sub = ""
            if idx < len(items) and len(items[idx]) - len(items[idx].lstrip()) > indent:
                sub, idx = self._list(items, idx, ln)
            out.append(f"<li>{text}{sub}</li>")
        out.append(f"</{tag}>")
        return "".join(out), idx


def well_formed(storage: str) -> None:
    doc = ('<root xmlns:ac="http://atlassian.com/content" xmlns:ri="http://atlassian.com/resource/identifier">'
           f"{storage}</root>")
    ET.fromstring(doc)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input")
    ap.add_argument("-o", "--output")
    ap.add_argument("--base-url", default=os.environ.get("JIRA_BASE_URL", ""))
    ap.add_argument("--print-title", action="store_true", help="print the H1 page title to stderr")
    ap.add_argument("--figures", help="folder with render_diagrams.py output (PNGs + manifest.json)")
    ap.add_argument("--list-attachments", help="write the image file names the page uses, one per line")
    a = ap.parse_args()
    conv = Converter(a.base_url, a.figures)
    try:
        with open(a.input, encoding="utf-8") as fh:
            storage = conv.convert(fh.read())
        well_formed(storage)
    except PageError as e:
        print(f"Error: {a.input} {e}", file=sys.stderr)
        return 2
    except ET.ParseError as e:
        print(f"Error: generated storage is not well-formed XML ({e})", file=sys.stderr)
        return 2
    if not conv.title:
        print(f"Error: {a.input} has no '# Title' line (the page title)", file=sys.stderr)
        return 2
    if a.list_attachments:
        with open(a.list_attachments, "w", encoding="utf-8") as fh:
            fh.write("".join(f"{n}\n" for n in conv.attachments))
    if a.output:
        with open(a.output, "w", encoding="utf-8") as fh:
            fh.write(storage)
    else:
        sys.stdout.write(storage)
    if a.print_title:
        print(conv.title, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
