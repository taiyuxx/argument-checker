# SPDX-License-Identifier: Zlib
"""Bind a group of before/after comparisons to an independently specified question.
Use only for explicit named groups and measurable changes; not a general language classifier.
"""

from __future__ import annotations

import ast
import re
import unicodedata
from collections import defaultdict
from decimal import Decimal

from .formal_alignment import incident, polarities, syntax
from .formal_basis import norm
from .formal_grounding import (
    changes,
    compact,
    direct_measurements,
    matches,
    measurement_unit,
    number_assignment,
    projection,
    slot,
)
from .formal_logic import desc, require

UP = ("提高", "提升", "增加", "增长", "上升", "升高", "上涨", "变多", "增多", "进步", "变高")
DOWN = ("下降", "降低", "下跌", "减少", "缩短", "回落", "变少", "下滑", "变低")
DIRECTIONS = {"up": UP, "down": DOWN}
ANY = (
    "至少有一个",
    "至少有一项",
    "至少一个",
    "至少一项",
    "至少一位",
    "至少一人",
    "至少一组",
    "有一个",
    "有一项",
    "有一组",
)
ALL = ("全部", "全都", "都", "均", "全体")
GROUP = "|".join(ALL + ANY)
MOVE = "|".join(UP + DOWN)
QUESTION = re.compile(
    r"(?P<names>[^?。；;！!:\n]{2,106}?)的(?P<metric>[\w]{1,20}?)(?:是否|是不是|有没有|是否有|有无|会不会|是否已经)?"
    r"(?P<group>"
    + GROUP
    + r")(?:有|已|有所|出现|会|在|已经)?(?P<verb>"
    + MOVE
    + r")(?:了|过|吗|呢|了吗|了么|了没)?$"
)


def clean_label(text):
    return re.sub(
        r"^(?:请问|请判断|请检验|请比较|那么|综上|问|判断|请核实|请回答|验证|所以|据此|考虑到|这样看|假设)\s*",
        "",
        text,
    ).strip(" ,，")


def cue(sentence):
    # Match the question, not measurement clauses preceding it on the same line.
    for s in reversed(re.split(r"[。！？!?:；;\n]", unicodedata.normalize("NFKC", sentence))):
        if not s.strip():
            continue
        for part in reversed(list(changes(s))):
            suffix = norm(s)[part[2].end() :]
            cut = suffix.find(",")
            if cut >= 0:
                # Preserve the user's casing; use the suffix comma count, not a normalized string index.
                s = ",".join(s.split(",")[-suffix.count(",") :])
            break
        s = re.sub(
            r"^(?:结合|根据|已知|按)(?:以上|这组|上述|下列|现场|现有)?(?:记录|材料|数据|原文|事实)\s*,\s*",
            "",
            s.strip(),
        )
        m = QUESTION.fullmatch(clean_label(s))
        if not m:
            continue
        names = re.split(r"[,、和与及]", m["names"])
        names = [clean_label(v) for v in names if v.strip()]
        if not 2 <= len(names) <= 16 or any(not re.fullmatch(r"[\w\- ]{1,24}", v) for v in names):
            continue
        if len(set(map(compact, names))) != len(names):
            continue
        return dict(
            members=names,
            metric=m["metric"],
            direction="up" if m["verb"] in UP else "down",
            quantifier="all" if m["group"] in ALL else "any",
            verb=m["verb"],
        )
    return None


def signature(cfg):
    return (
        frozenset(compact(t) for t in cfg["members"]),
        compact(cfg["metric"]),
        cfg["direction"],
        cfg["quantifier"],
    )


def plan(question, points, manual=None):
    """Freeze a checkable scope before reception of the evidence. Leave other topics unchanged."""
    if manual is None:
        manual = {}
    require(
        isinstance(manual, dict) and set(manual) <= set(points),
        "comparisons must refer to draft points",
    )
    raw = cue(question)
    info = {}
    for tag, point in points.items():
        inferred = cue(point)
        if raw and len(points) == 1:
            require(
                not inferred or signature(inferred) == signature(raw),
                "point changed group, measure or quantifier",
            )
            inferred = raw
        if tag in manual:
            cfg = manual[tag]
            require(
                isinstance(cfg, dict) and set(cfg) == {"members", "metric", "direction", "quantifier"},
                "comparison: members, metric, direction, quantifier",
            )
            require(
                isinstance(cfg["members"], list) and 2 <= len(cfg["members"]) <= 16,
                "comparison group of 2 to 16 named members",
            )
            words = [desc(s, "name or metric", 50) for s in [*cfg["members"], cfg["metric"]]]
            require(
                all(
                    re.fullmatch(r"[\w\- ]+", w)
                    and compact(w)
                    and compact(w) in compact(question + " " + point)
                    for w in words
                ),
                "comparison labels must appear in the requested scope",
            )
            require(len(set(map(compact, words[:-1]))) == len(words) - 1, "duplicate group member")
            require(
                cfg["quantifier"] in ("all", "any") and cfg["direction"] in ("up", "down"),
                "use all/any and up/down",
            )
            require(
                not inferred or signature(cfg) == signature(inferred),
                "comparison contradicts requested scope",
            )
            if not inferred:
                inferred = dict(cfg, verb="上升" if cfg["direction"] == "up" else "下降")
        if inferred:
            info[tag] = inferred
    if raw:
        require(
            any(signature(v) == signature(raw) for v in info.values()),
            "retain one point for the original group comparison",
        )
    return info


def binding(cfg, variables, goal):
    """This is a structural check, not just a test for the presence of a name."""
    symbols = {}
    wanted = {(compact(x), compact(cfg["metric"]), time) for x in cfg["members"] for time in (0, 1)}
    for sym, (kind, label) in variables.items():
        key = slot(label)
        if key in wanted:
            require(
                kind in ("Nat", "Int") and key not in symbols,
                "one numeric variable per person, measure and time",
            )
            symbols[key] = sym
    missing = sorted(wanted - set(symbols))
    require(
        not missing,
        "missing comparison variables: "
        + ", ".join(p + ("初测" if d == 0 else "复测") + m for p, m, d in missing),
    )
    pairs = []
    for x in cfg["members"]:
        key = (compact(x), compact(cfg["metric"]))
        p, q = (symbols[(*key, i)] for i in (0, 1))
        pairs.append((q, p) if cfg["direction"] == "up" else (p, q))
    node = syntax(goal)
    join = ast.And if cfg["quantifier"] == "all" else ast.Or

    def flatten(expr):
        if isinstance(expr, ast.BoolOp) and isinstance(expr.op, join):
            for el in expr.values:
                yield from flatten(el)
        else:
            yield expr

    seen = []
    for part in flatten(node):
        if not (
            isinstance(part, ast.Compare)
            and len(part.ops) == 1
            and isinstance(part.ops[0], (ast.Lt, ast.Gt))
            and isinstance(part.left, ast.Name)
            and isinstance(part.comparators[0], ast.Name)
        ):
            continue
        pair = (part.left.id, part.comparators[0].id)
        seen.append(pair if isinstance(part.ops[0], ast.Gt) else pair[::-1])
    require(
        len(list(flatten(node))) == len(pairs) and sorted(pairs) == sorted(seen),
        "wrong comparison scope or direction: expected "
        + (" and " if join is ast.And else " or ").join(x + " > " + y for x, y in pairs),
    )
    return symbols


def observations(s, tag, cfg, variables, symbols, pp):
    """Bind all observed pairs to original spans, including those outside a selected quotation."""
    assignments = defaultdict(list)
    for h in pp:
        pair = number_assignment(syntax(h["expr"]))
        require(
            pair and pair[0] in symbols.values() and h.get("locations"),
            "group comparison needs measurements with exact sources; add a gap for inaccessible data",
        )
        assignments[pair[0]].append((pair[1], h))
    fixed = {}
    for place, symbol in symbols.items():
        key = place.subject
        for value, h in assignments[symbol]:
            for eid, loc in h["locations"].items():
                ev = s["evidence"][eid]
                r = ev["reviews"][loc["index"] - 1]
                short = projection(s, tag, ev, place)
                measured = [
                    pair[place.time]
                    for ctx, pair, _ in changes(r["quote"])
                    if matches(ctx, place, short)
                ]
                if not measured:
                    measured = direct_measurements(variables[symbol][1], r["quote"])
                require(
                    set(measured) == {value},
                    "measurement lacks a matching subject/time: " + variables[symbol][1],
                )
        if assignments[symbol]:
            values = {v for v, _ in assignments[symbol]}
            require(len(values) == 1, "conflicting values for " + variables[symbol][1])
            fixed.setdefault(key, [None, None])[place.time] = next(iter(values))
    # The original question can itself contain observations. Do not rely on the submitted excerpts.
    texts = [("question", s["question"])]
    for eid, ev in s["evidence"].items():
        if not ev.get("usable") or ev.get("withdrawn"):
            continue
        if any(r["point"] == tag and r["role"] == "duplicate" for r in ev["reviews"]):
            continue
        if not any(r["point"] == tag for r in ev["reviews"]) and len(s["plans"][-1]["points"]) > 1:
            continue
        texts.append((eid, ev["text"]))
    for eid, text in texts:
        for context, vals, change in changes(text):
            ev = s["evidence"].get(eid)
            relevant = [
                p for p in symbols if p.time == 0 and matches(context, p, projection(s, tag, ev, p))
            ]
            if not relevant:
                continue
            # When subject names overlap, the longest literal name takes precedence.
            selected = max(relevant, key=lambda p: len(p.subject))
            subject = selected.subject
            measurement_unit(change)
            require(
                tuple(fixed.get(subject, ())) == vals,
                "unaccounted or conflicting before/after pair in " + eid + ": " + subject,
            )
            if eid != "question":
                short = projection(s, tag, ev, selected)
                require(
                    any(
                        r["point"] == tag
                        and r.get("quote")
                        and any(
                            matches(ctx, selected, short) and pair == vals
                            for ctx, pair, _ in changes(r["quote"])
                        )
                        for r in ev["reviews"]
                    ),
                    "missing measurement excerpt: " + eid + " " + subject,
                )
    return fixed


def attach(s, tag, row, variables, pp):
    latest = s["plans"][-1]
    if tag not in latest["points"]:
        return None
    registry = latest.get("comparisons")
    if registry is None:
        registry = plan(s["question"], latest["points"])
    cfg = registry.get(tag)
    if not cfg:
        return None
    g = row["goal"]
    require(g != "observation", "a quote alone cannot establish the group comparison")
    if g == "gap":
        return dict(cfg, values={})
    require(row.get("intent", "fact") == "fact", "use a factual comparison for a named group")
    symbols = binding(cfg, variables, g)
    natural = desc(row.get("back"), "back translation")
    back = cue(natural)
    if back:
        require(signature(back) == signature(cfg), "translation changed the comparison or quantifier")
    else:
        # Accept the original wording, verified equivalent, or a neutral question.
        require(
            key(natural) in equivalents(cfg, True)
            or (
                key(natural) in (key(latest["points"][tag]), key(s["question"]))
                and not re.search(
                    r"下降|降低|减少" if cfg["direction"] == "up" else r"上升|增加|增长", natural
                )
            ),
            "restate the original comparison, with its subjects, metric, direction and quantifier",
        )
    return dict(cfg, values=observations(s, tag, cfg, variables, symbols, pp))


def literal_group(s, tag, goal, variables, premises):
    """Check flat conjunctions and disjunctions of named positive propositions.
    The proof establishes a statement about the *set*, not every individual sign.
    """
    expr = syntax(goal)
    if not isinstance(expr, ast.BoolOp) or not all(isinstance(a, ast.Name) for a in expr.values):
        return
    keys = [a.id for a in expr.values]
    labels = [variables[x][1] for x in keys]
    if len({compact(t) for t in labels}) != len(labels):
        raise ValueError("different propositions need distinct meanings")
    declared = defaultdict(set)
    for p in premises:
        tree, sign = incident(syntax(p["expr"]))
        if isinstance(tree, ast.Name):
            for k in p["refs"]:
                declared[k, tree.id].add(sign)
    for k, e in s["evidence"].items():
        if not e.get("usable") or e.get("withdrawn"):
            continue
        active = [
            r
            for r in e["reviews"]
            if r["point"] == tag and r["role"] not in ("exclude", "gap", "duplicate")
        ]
        if not active:
            continue
        # Explicit direct observations only. Do not treat a conditional or a question as a premise.
        for sym, label in zip(keys, labels):
            signs = polarities(e["text"], label)
            if not signs:
                continue
            quoted = set().union(*(polarities(r.get("quote", ""), label) for r in active))
            require(signs <= quoted, "unreviewed statement about " + label + " in " + k)
            if declared[k, sym]:
                require(signs <= declared[k, sym], "resolve conflicting observations about " + label)
    return dict(labels=labels, join="all" if isinstance(expr.op, ast.And) else "any")


def literal_verdict(group, status, text, reading):
    if status not in ("refuted", "entailed"):
        return text
    terms = group["labels"]
    yes = status == "entailed"
    all_required = group["join"] == "all"
    descriptions = "、".join("“" + v + "”" for v in terms)
    if all_required:
        body = descriptions + ("都成立。" if yes else "并非都成立。")
    else:
        body = descriptions + ("中至少一项成立。" if yes else "都不成立。")
    if text == "{{结论}}":
        return body
    allowed = {key(body), key(reading if yes else "“" + reading + "”不成立")}
    for joint in ("且", "并且") if all_required else ("或", "或者"):
        phrase = joint.join(terms)
        if yes:
            allowed.add(key(phrase))
        elif len(terms) == 2:
            allowed.add(key("并非（" + phrase + "）"))
    require(key(text) in allowed, "compound verdict does not match its parts; use {{结论}}")
    return text


def form(cfg, truth):
    stem = "、".join(cfg["members"]) + "的" + cfg["metric"]
    if cfg["quantifier"] == "all":
        return stem + ("都" if truth else "并非都") + cfg["verb"] + "了。"
    return stem + ("中至少有一项" if truth else "中没有一项") + cfg["verb"] + "。"


def key(text):
    return re.sub(r"[\s、,，。.!！]+", "", norm(text))


def equivalents(cfg, truth):
    return _variants(
        tuple(cfg["members"]), cfg["metric"], cfg["quantifier"], cfg["direction"], cfg["verb"], truth
    )


def _variants(names, metric, quantifier, direction, verb, truth):
    cfg = dict(members=names, metric=metric, quantifier=quantifier, direction=direction, verb=verb)
    n = len(names)
    nouns = {"".join(names), "和".join(names), "与".join(names)}
    if n <= 10:
        nn = "零一两三四五六七八九十"[n]
        nouns.update(nn + x for x in ("人", "个人", "组", "个", "者", "项", "家", "地", "个对象"))
        nouns.update(str(n) + x for x in ("人", "个", "组", "项"))
    variants = {key(form(cfg, truth))}
    for noun in nouns:
        for metric in ("", "的" + cfg["metric"], cfg["metric"]):
            stem = noun + metric
            if cfg["quantifier"] == "all":
                for marker in ALL:
                    if truth:
                        heads = [stem + marker]
                    else:
                        heads = [
                            "并非" + stem + marker,
                            "不是" + stem + marker,
                            stem + "并非" + marker,
                            stem + "不" + marker,
                        ]
                    for head in heads:
                        for v in DIRECTIONS[cfg["direction"]]:
                            variants.add(key(head + v))
                            variants.add(key(head + v + "了"))
    return frozenset(variants)


def verdict(cfg, status, text):
    if status in ("gap", "open"):
        require(
            text in ("{{结论}}", "无法判断。", "暂时无法确定。", "现有材料不足。"),
            "use {{结论}} for an unresolved comparison",
        )
        return "现有材料还不能确定“" + form(cfg, True).rstrip("。") + "”是否成立。"
    truth = status == "entailed"
    if text == "{{结论}}":
        return form(cfg, truth)
    require(
        key(text) in equivalents(cfg, truth),
        "verdict differs from the checked comparison; use {{结论}}",
    )
    return text


def check_detail(cfg, status, sentence):
    """No new group verdict or reversed numerical finding in the attached caveats."""
    if not sentence:
        return
    valid = None
    for clause in re.split(r"[，,;；。！？!?\n]", norm(sentence)):
        clause = re.sub(r"^(?:所以|因此|因而|由此可见|这说明|故)", "", clause.strip())
        if not clause:
            continue
        if re.search(GROUP, clause) and re.search(MOVE, clause):
            if valid is None:
                valid = equivalents(cfg, status == "entailed")
            require(
                status in ("entailed", "refuted") and key(clause) in valid,
                "additional group verdict is not verified",
            )
        for name, values in cfg["values"].items():
            if not compact(clause).startswith(name) or None in values:
                continue
            x, y = values
            for _, pair, _ in changes(clause):
                require(pair == (x, y), "wrong values in explanation for " + name)
            if any(verb in clause for verb in UP):
                require(y > x, "unverified increase in explanation for " + name)
            if any(verb in clause for verb in DOWN):
                require(y < x, "unverified decrease in explanation for " + name)
            for v in re.finditer(
                r"(初测|复测)(?:成绩|数值|值)?(?:得|为|是)?\s*([-+]?\d+(?:\.\d+)?)", clause
            ):
                require(Decimal(v[2]) == values[int(v[1] == "复测")], "wrong time point in explanation")
