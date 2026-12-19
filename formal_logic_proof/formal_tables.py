# SPDX-License-Identifier: Zlib
"""Recover literal columns of Markdown, TSV and archived HTML tables, including blank corners."""

import re
from decimal import Decimal

from .formal_logic import desc, require


def grids(text):
    rows = []
    names = []
    sep = ""
    for number, ln in enumerate(text.splitlines(), 1):
        if not ln.strip():
            continue
        delim = "|" if ln.count("|") >= 2 else "\t" if ln.count("\t") >= 2 else ""
        if not delim:
            names = []
            sep = ""
            continue
        raw = ln.strip(" \r")
        if delim == "|" and raw.startswith("|") and raw.endswith("|"):
            raw = raw[1:-1]
        cells = [x.strip().strip("*") for x in raw.split(delim)]
        if all(not x or re.fullmatch(r"[:\- ]+", x) for x in cells):
            continue
        if not names or sep != delim or len(cells) != len(names):
            names = cells
            sep = delim
            continue
        if len(names) > 44 or any(len(x) > 135 for x in names):
            continue
        start = 0 if names[0] and re.fullmatch(r"-?\d+(?:\.\d+)?%?", cells[0]) else 1
        values = {}
        for k, v in zip(names[start:], cells[start:]):
            if k and not re.fullmatch(r"[-:\s0-9.,%]+", k):
                values[k] = v
        if values:
            rows.append({"line": number, "metric": cells[0] if start else "", "values": values})
    return rows


def column_names(text):
    return list(dict.fromkeys(name for row in grids(text) for name in row["values"]))


def exact_number(x):
    m = re.fullmatch(
        r"([-+]?\d+(?:\.\d+)?)(%?)(?:\s*(?:个|次|人|件|例|项|张|只|份|条|分|篇|秒|runs?))?",
        x.strip(),
        re.I,
    )
    return (Decimal(m[1]), m[2]) if m else None


def check(e, r, record):
    cols = r.get("arms", {})
    require(
        isinstance(cols, dict) and set(cols) == set(e["arms"]),
        "cover all original columns: " + ", ".join(e["arms"]),
    )
    record["arms"] = {k: desc(cols[k], "column result", 1300) for k in e["arms"]}
    rows = grids(e["text"])
    lines = e["text"].splitlines()
    quote = r.get("quote", "")
    chosen = [row for row in rows if quote and quote in lines[row["line"] - 1]]
    if r.get("row") is not None:
        chosen = [row for row in rows if row["line"] == r["row"]]
        require(len(chosen) == 1, "row must be the one-based line number in this source")
        actual = lines[chosen[0]["line"] - 1].strip()
        require(not quote or quote in actual or actual in quote, "selected row and quotation disagree")
    if chosen:
        record["selected"] = [item["line"] for item in chosen]
    for k, val in record["arms"].items():
        n = exact_number(val)
        if n is None:
            continue
        local = [x["values"][k] for x in chosen if k in x["values"]]
        numbers = [exact_number(v) for v in local or [x["values"][k] for x in rows if k in x["values"]]]
        nums = set(numbers) - {None}
        if nums:
            require(n in nums, "numeric mismatch: " + k + " ≠ " + val)
        if local and not nums:
            require(
                any(re.match(r"^" + re.escape(str(n[0])) + r"(?![\d.])", v) for v in local),
                "use a literal cell or check units: " + k,
            )


def check_text(s, tag, text):
    # Refuse explicit contradictory values for a uniquely identified group/metric.
    # Never infer the meaning of unrelated numbers elsewhere in a paragraph.
    for k, ev in s["evidence"].items():
        if not ev.get("arms"):
            continue
        for r in ev["reviews"]:
            if (
                r["point"] != tag
                or not r.get("selected")
                or r["role"] in ("exclude", "duplicate", "gap")
            ):
                continue
            selected = [row for row in grids(ev["text"]) if row["line"] in r["selected"]]
            for col in ev["arms"]:
                cells = [x["values"][col] for x in selected if col in x["values"]]
                nums = {exact_number(v) for v in cells}
                if len(nums) != 1 or None in nums:
                    continue
                ref = next(iter(nums))
                for a in re.finditer(
                    re.escape(col)
                    + r"\s*(?:=|:|：|是|为|有|启动了?|共|is|was|had)\s*([-+]?\d+(?:\.\d+)?%?)",
                    text,
                    re.I,
                ):
                    require(exact_number(a[1]) == ref, "body conflicts with " + k + " column " + col)
