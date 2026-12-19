# SPDX-License-Identifier: Zlib
"""Numerical premises select individual source spans, not bags of numbers.
A silent match is only made when the subject, measurement and location are unambiguous.
"""

from __future__ import annotations

import ast
import re
from decimal import Decimal
from typing import NamedTuple

from .formal_basis import norm
from .formal_logic import require

EARLY = r"初测|前测|基线|首次测量|第一次测量|第一次|期初|初始|改造前|实施前|干预前|调整前|治疗前|测试前|训练前|优化前|起始|原始|\b(?:before|baseline|pretest|initial)\b"
LATE = r"复测|后测|随访|第二次测量|第二次|期末|末次|最终|改造后|实施后|干预后|调整后|治疗后|测试后|训练后|优化后|结束|\b(?:after|follow[- ]?up|posttest|final)\b"
STAGE = re.compile("(" + EARLY + ")|(" + LATE + ")", re.I)
NUM = r"[-+]?\d+(?:\.\d+)?"
WHOLE = re.compile(r"(?<![.\d\-+])(" + NUM + r")(?![\d]|[.]\d)")
UNITS = r"(?:个百分点|小时|分钟|秒钟|%|‰|(?:千|百|万|毫|公|厘)?(?:元|人|米|克|吨|升|秒|分|项|次|个|件|张|台|名|套|家|处|页|本|天|月|年|位|度|箱|份|条|例|倍|岁)|kwh|ms|mg|kg|km|cm|°c|[a-z]{1,12}(?:/[a-z]{1,6})?)"
# Restrict extraction to explicit changes. A range such as “8–10” alone is not a change.
CHANGE = re.compile(
    r"(?:从|由|\bfrom\s+)\s*(?P<before>" + NUM + r")"
    r"\s*(?P<units>" + UNITS + r")??\s*"
    r"(?:增长|增加|上升|提高|提升|下降|减少|降低|减小|缩短|延长|变动|变更|变为|变|升高|降为|涨|增|升|降|减|跌|变成|回落|回升|调整)?"
    r"(?:到|至|为|成|→|\bto\b)\s*(?P<after>" + NUM + r")(?!\d|[.]\d)",
    re.I,
)


def compact(v):
    return re.sub(r"[\s的_()（）\[\]‘’'\-:：]", "", norm(v))


class Slot(NamedTuple):
    subject: str
    metric: str
    time: int


def slot(label):
    parts = list(STAGE.finditer(norm(label)))
    if len(parts) != 1:
        return None
    m = parts[0]
    left = compact(norm(label)[: m.start()])
    right = compact(norm(label)[m.end() :])
    if not left and not right:
        return None
    return Slot(left or right, right if left else "", 0 if m[1] else 1)


def number_assignment(n):
    if not (isinstance(n, ast.Compare) and len(n.ops) == 1 and isinstance(n.ops[0], ast.Eq)):
        return

    def val(t):
        if isinstance(t, ast.Constant) and type(t.value) is int:
            return t.value
        if (
            isinstance(t, ast.UnaryOp)
            and isinstance(t.op, ast.USub)
            and isinstance(t.operand, ast.Constant)
            and type(t.operand.value) is int
        ):
            return -t.operand.value

    a, b = n.left, n.comparators[0]
    if isinstance(b, ast.Name):
        a, b = b, a
    if isinstance(a, ast.Name) and (v := val(b)) is not None:
        return a.id, v


def changes(text):
    """Retain the subject and measurement literally; never infer a change from a comma."""
    source = norm(text)
    for m in CHANGE.finditer(source):
        context = re.split(r"[。；;!?！？，,:\n]|[.]\s+", source[max(0, m.start() - 135) : m.start()])[
            -1
        ]
        yield compact(context), (Decimal(m["before"]), Decimal(m["after"])), m


UNIT = re.compile(UNITS)


def measurement_unit(m):
    pre = (m.group("units") or "").strip()
    new = UNIT.match(m.string[m.end() :].lstrip())
    post = new[0] if new else ""
    if pre and post:
        require(pre == post, "time points use different units; verify the conversion first")
    return pre or post


def matches(context, place, short=False):
    # Prefix can include a connective or other introductory words.
    if short and re.fullmatch(
        r"(?:然而|但是|而|但|同时|另有|其中|更正后|则)?" + re.escape(place.subject), context
    ):
        return True
    anchor = place.subject + place.metric
    where = context.rfind(anchor)
    return (
        where >= 0
        and re.fullmatch(
            r"(?:则|已|也|又|共|将|从|是|为|数量|值|记录|was|rose|fell|changed|increased|decreased|went|grew|dropped|moved)*",
            context[where + len(anchor) :],
        )
        is not None
    )


def projection(s, point, ev, place):
    # Only infer an omitted metric in an explicitly named, single-metric comparison.
    if not place:
        return False
    plans = s["plans"][-1].get("comparisons", {})
    scope = plans.get(point)
    if not scope or compact(scope["metric"]) != place.metric:
        return False
    metrics = {
        compact(c["metric"]) for c in plans.values() if place.subject in map(compact, c["members"])
    }
    if metrics != {place.metric}:
        return False
    return ev is None or ev.get("kind") == "given" or place.metric in compact(ev.get("title", ""))


def source_values(text, position, short=False):
    return [(context, pair) for context, pair, _ in changes(text) if matches(context, position, short)]


def direct_measurements(label, text):
    # Handle e.g. “向左次数为 7，向右次数为 1” without borrowing the other measure.
    words = norm(label).replace(" ", "")
    if not words:
        return []
    return [
        Decimal(z[1])
        for z in re.finditer(
            re.escape(words) + r"(?:是|为|有|=|:|约为|共|is|was)?(" + NUM + r")(?!\d|\.\d)",
            norm(text).replace(" ", ""),
        )
    ]


def bind(s, point, premise, node, variables, linked):
    """Resolve optional cite={E1:2} against the stored, one-based review order."""
    cite = premise.get("cite", {})
    keys = [k for k in premise["refs"] if k in s["evidence"]]
    require(
        isinstance(cite, dict)
        and set(cite) <= set(keys)
        and all(type(n) is int and n > 0 for n in cite.values()),
        "cite must specify a positive review number per cited source",
    )
    item = number_assignment(node)
    if not keys or not (item or cite):
        return linked
    selected = []
    where = {}
    for key in keys:
        ev = s["evidence"][key]
        rows = [
            (i, r)
            for i, r in enumerate(ev["reviews"], 1)
            if r["point"] == point and r.get("quote") and r["role"] in ("supports", "against")
        ]
        if key in cite:
            rows = [(i, r) for i, r in rows if i == cite[key]]
        require(rows, "no corresponding quote at " + key)
        if item:
            symbol, value = item
            label = variables[symbol][1]
            pos = slot(label)
            reason = premise["reason"]
            described = direct_measurements(label, reason)
            if described:
                require(
                    set(described) == {value},
                    "numeric premise disagrees with its description: " + label,
                )
            if pos:
                stated = source_values(reason, pos)
                if stated:
                    require(
                        all(pair[pos.time] == value for _, pair in stated),
                        "time point differs from its description",
                    )
                times = slot(reason)
                if times and pos.subject and compact(reason).startswith(pos.subject):
                    require(times.time == pos.time, "description refers to a different time point")
                    nearby = [Decimal(z[1]) for z in WHOLE.finditer(norm(reason))] if not stated else []
                    if len(nearby) == 1:
                        require(nearby[0] == value, "different numerical value in the explanation")
            ranked = []
            for i, r in rows:
                q = r["quote"]
                data = source_values(q, pos, projection(s, point, ev, pos)) if pos else []
                ent = direct_measurements(label, q)
                if data:
                    require(
                        len(set(pair[pos.time] for _, pair in data)) == 1,
                        "conflicting measurements; isolate the source condition",
                    )
                    score = 4 if data[0][1][pos.time] == value else 0
                elif ent:
                    score = 3 if value in ent else 0
                elif pos and any(changes(q)):
                    score = 0
                elif any(
                    k != symbol
                    and compact(other) != compact(label)
                    and valtype in ("Int", "Nat")
                    and value in direct_measurements(other, q)
                    for k, (valtype, other) in variables.items()
                ):
                    score = 0
                else:
                    values = {Decimal(z[1]) for z in WHOLE.finditer(norm(q))}
                    score = (2 if compact(label) in compact(q) else 1) if value in values else 0
                if score:
                    ranked.append((score, i, r))
            require(ranked, "no matching value for " + label + " in the cited excerpt of " + key)
            best = max(v for v, _, _ in ranked)
            rows = [(i, r) for v, i, r in ranked if v == best]
            locs = {(r.get("anchor", {}).get("offset"), r["quote"]) for i, r in rows}
            require(len(locs) == 1, "ambiguous value in " + key + "; bind cite to the matching review")
        for i, r in rows:
            selected.append((ev, r))
        if len(rows) == 1:
            i, r = rows[0]
            where[key] = {"index": i, "where": r["where"], "offset": r.get("anchor", {}).get("offset")}
    if where:
        premise["locations"] = where
    return selected
