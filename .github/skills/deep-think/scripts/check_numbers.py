#!/usr/bin/env python3
"""Recompute the numbers in a spike / report / deck / Confluence page and report every mismatch.

  check_numbers.py FILE [FILE ...] [--tolerance 0.15]

Read-only. Exit 0 = every check passed (or nothing to check), 1 = mismatches, 2 = bad input.

Checks, for every Markdown table in each file:
  weighted  A table with a weight per row (a "Weight" column, or "(N)" at the end of the first
            cell) and a "Weighted total" row. Weights must sum to 100; each option column's total
            must equal sum(score x weight) / 5, where score = the first standalone 1-5 in the cell.
  effort    A table with a "Story points" / "SP" column and exactly one "Total" row (last).
            The total must equal the sum of the rows above it. Ranges ("1 to 2", "1-2", "1–2")
            are summed as low and high bounds. Non-numeric cells ("—", "+3") are skipped.
  chart     A Mermaid `bar [..]` line or a ```chart block's numeric values, when their count
            matches the totals of a weighted table in the same file, must equal those totals.
"""
from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass, field

SCORE = re.compile(r"(?<![\d.])([1-5])(?![\d.])")
NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
RANGE = re.compile(r"^(\d+(?:\.\d+)?)\s*(?:to|–|—|-)\s*(\d+(?:\.\d+)?)$")
SINGLE = re.compile(r"^(\d+(?:\.\d+)?)$")
TRAILING_WEIGHT = re.compile(r"\((\d+(?:\.\d+)?)\)\s*$")
EFFORT_HEADER = re.compile(r"story points|\bSP\b", re.I)


@dataclass
class Table:
    start: int                      # 1-based line number of the header
    header: list[str]
    rows: list[tuple[int, list[str]]] = field(default_factory=list)


def clean(cell: str) -> str:
    return cell.replace("**", "").replace("`", "").strip()


def split_row(line: str) -> list[str]:
    body = line.strip()
    if body.startswith("|"):
        body = body[1:]
    if body.endswith("|") and not body.endswith("\\|"):
        body = body[:-1]
    return [c.strip() for c in re.split(r"(?<!\\)\|", body)]


def tables(lines: list[str]) -> list[Table]:
    found, i, in_fence = [], 0, False
    while i < len(lines):
        line = lines[i]
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
        if (not in_fence and line.lstrip().startswith("|") and i + 1 < len(lines)
                and re.match(r"^\s*\|?\s*:?-{3,}", lines[i + 1])):
            t = Table(start=i + 1, header=[clean(c) for c in split_row(line)])
            i += 2
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                t.rows.append((i + 1, split_row(lines[i])))
                i += 1
            found.append(t)
            continue
        i += 1
    return found


def first_number(cell: str) -> float | None:
    m = NUMBER.search(clean(cell))
    return float(m.group()) if m else None


def bounds(cell: str) -> tuple[float, float] | None:
    text = clean(cell)
    if m := RANGE.match(text):
        return float(m.group(1)), float(m.group(2))
    if m := SINGLE.match(text):
        return float(m.group(1)), float(m.group(1))
    return None


def check_weighted(t: Table, tol: float, errors: list[str]) -> list[float] | None:
    total_rows = [r for r in t.rows if "weighted total" in clean(r[1][0]).lower()]
    if not total_rows:
        return None
    lower = [h.lower() for h in t.header]
    weight_col = lower.index("weight") if "weight" in lower else None
    first_option = (weight_col + 1) if weight_col is not None else 1
    options = t.header[first_option:]
    sums, weight_sum, weighted_rows, cell_errors = [0.0] * len(options), 0.0, 0, []
    for line_no, cells in t.rows:
        if (line_no, cells) in total_rows or "must pass" in clean(cells[0]).lower():
            continue
        if weight_col is not None:
            w = first_number(cells[weight_col]) if weight_col < len(cells) else None
        else:
            m = TRAILING_WEIGHT.search(clean(cells[0]))
            w = float(m.group(1)) if m else None
        if w is None:
            continue
        weight_sum += w
        weighted_rows += 1
        for k, cell in enumerate(cells[first_option:first_option + len(options)]):
            m = SCORE.search(clean(cell))
            if not m:
                cell_errors.append(f"line {line_no}: no 1-5 score in '{options[k]}' cell: {cell!r}")
                continue
            sums[k] += int(m.group(1)) * w
    if weighted_rows == 0:          # a "Weighted total" mention without weights (a glossary, say)
        return None
    errors.extend(cell_errors)
    if abs(weight_sum - 100) > 1e-6:
        errors.append(f"line {t.start}: weights sum to {weight_sum:g}, not 100")
    line_no, cells = total_rows[0]
    computed = [round(s / 5, 1) for s in sums]
    for k, name in enumerate(options):
        stated = first_number(cells[first_option + k]) if first_option + k < len(cells) else None
        if stated is None:
            errors.append(f"line {line_no}: no total for '{name}'")
        elif abs(stated - computed[k]) > tol:
            errors.append(f"line {line_no}: '{name}' total says {stated:g}, recomputed {computed[k]:g}")
    return computed


def check_effort(t: Table, errors: list[str]) -> bool:
    col = next((k for k, h in enumerate(t.header) if EFFORT_HEADER.search(h)), None)
    if col is None:
        return False
    totals = [r for r in t.rows if clean(r[1][0]).lower().startswith("total")
              or clean(r[1][0]).lower().endswith(" total")]
    if len(totals) != 1 or totals[0] is not t.rows[-1]:
        return False
    low = high = 0.0
    for line_no, cells in t.rows[:-1]:
        b = bounds(cells[col]) if col < len(cells) else None
        if b:
            low, high = low + b[0], high + b[1]
    line_no, cells = totals[0]
    stated = bounds(cells[col]) if col < len(cells) else None
    if stated is None:
        errors.append(f"line {line_no}: total cell is not a number or range: {cells[col]!r}")
    elif abs(stated[0] - low) > 1e-6 or abs(stated[1] - high) > 1e-6:
        want = f"{low:g}" if low == high else f"{low:g} to {high:g}"
        errors.append(f"line {line_no}: effort total says {clean(cells[col])}, rows sum to {want}")
    return True


def chart_series(lines: list[str]) -> list[tuple[int, list[float]]]:
    series, in_chart, values, start = [], False, [], 0
    for n, line in enumerate(lines, 1):
        if m := re.search(r"^\s*bar\s*\[([^\]]+)\]", line):
            series.append((n, [float(x) for x in NUMBER.findall(m.group(1))]))
        if line.strip().startswith("```chart"):
            in_chart, values, start = True, [], n
            continue
        if in_chart and line.strip().startswith("```"):
            in_chart = False
            if values:
                series.append((start, values))
            continue
        if in_chart and "|" in line:
            v = first_number(line.split("|")[-1])
            if v is not None:
                values.append(v)
    return series


def check_file(path: str, tol: float) -> tuple[list[str], dict[str, int]]:
    try:
        lines = open(path, encoding="utf-8").read().splitlines()
    except OSError as exc:
        raise SystemExit(f"Error: cannot read {path}: {exc}") from exc
    errors: list[str] = []
    counts = {"weighted": 0, "effort": 0, "chart": 0}
    weighted_totals: list[list[float]] = []
    for t in tables(lines):
        totals = check_weighted(t, tol, errors)
        if totals is not None:
            counts["weighted"] += 1
            weighted_totals.append(totals)
        elif check_effort(t, errors):
            counts["effort"] += 1
    for line_no, values in chart_series(lines):
        match = next((w for w in weighted_totals if len(w) == len(values)), None)
        if match is None:
            continue
        counts["chart"] += 1
        for got, want in zip(values, match):
            if abs(got - want) > tol:
                errors.append(f"line {line_no}: chart values {values} differ from table totals {match}")
                break
    return errors, counts


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+")
    ap.add_argument("--tolerance", type=float, default=0.15)
    args = ap.parse_args()
    failed = False
    for path in args.files:
        errors, counts = check_file(path, args.tolerance)
        summary = ", ".join(f"{v} {k}" for k, v in counts.items())
        if errors:
            failed = True
            print(f"FAIL {path} ({summary} checked)")
            for e in errors:
                print(f"  - {e}")
        else:
            print(f"OK   {path} ({summary} checked)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
