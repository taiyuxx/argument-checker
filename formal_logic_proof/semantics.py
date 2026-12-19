# SPDX-License-Identifier: Zlib
"""Scoped, explicit entity aliases and decimal observations.

This layer asks whether a recorded observation is compatible with a proposed
verdict. A disagreement requests review; it never infers the source is false.
Aliases and measurement rules are declared, not invented from word overlap.
"""

import ast
import operator
import re
import unicodedata
from decimal import Decimal

from .formal_alignment import incident, syntax
from .formal_contract import different, project, sentences, when
from .formal_logic import desc, require

OPS = {
    ">=": operator.ge,
    "<=": operator.le,
    ">": operator.gt,
    "<": operator.lt,
    "==": operator.eq,
    "!=": operator.ne,
}
DIGITS = {
    "零": "0",
    "〇": "0",
    "一": "1",
    "二": "2",
    "三": "3",
    "四": "4",
    "五": "5",
    "六": "6",
    "七": "7",
    "八": "8",
    "九": "9",
}


def clean(t):
    return "".join(unicodedata.normalize("NFKC", t).casefold().split())


def definitions(raw, plan):
    require(
        isinstance(raw, list) and len(raw) <= 32, "semantics must be an array with at most 32 rules"
    )
    out = []
    for i, x in enumerate(raw, 1):
        require(
            isinstance(x, dict) and x.get("point") in plan["points"], "Rule needs an existing point"
        )
        names = x.get("names")
        require(
            isinstance(names, list) and 1 <= len(names) <= 20, "Declare the original name and aliases"
        )
        item = {"point": x["point"], "names": [desc(t, "name", 60) for t in names]}
        for k in ("metric", "predicate", "period"):
            item[k] = desc(x.get(k), k, 90)
        require(len(set(map(clean, item["names"]))) == len(names), "Duplicate alias")
        aliases = x.get("metric_aliases", [])
        require(
            isinstance(aliases, list) and len(aliases) <= 16, "Declare up to 16 alternate metric names"
        )
        item["metric_aliases"] = [desc(v, "metric alias", 75) for v in aliases]
        require(x.get("op") in OPS, "Unsupported threshold operator")
        require(
            re.fullmatch(r"-?\d{1,14}(?:\.\d{1,10})?", str(x.get("threshold"))),
            "Supply an exact decimal threshold",
        )
        item.update(op=x["op"], threshold=str(x["threshold"]), unit=str(x.get("unit", ""))[:30])
        require(
            item["names"][0] in item["predicate"], "The canonical name must be in the stated predicate"
        )
        out.append(item)
    return out


def inspect(s, round):
    findings = []
    for rule in s.get("semantics", []):
        tag = rule["point"]
        c = round["claims"][tag]
        if c["goal"] == "gap":
            continue
        root, pos = incident(syntax(c["goal"])) if c["goal"] != "observation" else (None, False)
        require(
            isinstance(root, ast.Name)
            and c["intent"] == "fact"
            and clean(round["vars"][root.id][1]) == clean(rule["predicate"]),
            "Scope rule must match a single factual predicate, or leave that point unresolved",
        )
        state = c["z"]["status"]
        if state not in ("entailed", "refuted"):
            continue
        target = pos == (state == "entailed")
        names = sorted(map(clean, rule["names"]), key=len, reverse=True)
        metrics = sorted(
            set(map(clean, [rule["metric"], *rule.get("metric_aliases", [])])),
            key=lambda x: (-len(x), x),
        )
        unit = clean(rule["unit"])
        op = OPS[rule["op"]]
        t = Decimal(rule["threshold"])
        for eid, ev in s["evidence"].items():
            if not ev.get("usable") or ev.get("withdrawn") or ev.get("kind") == "hypothetical":
                continue
            for clause in sentences(ev["text"]):
                if different(when(clause), when(rule["period"])):
                    continue
                raw = clean(clause)
                alias = next((v for v in names if v in raw), None)
                if not alias:
                    continue
                canon = raw.replace(alias, clean(rule["names"][0]))
                status, vals = project(canon, rule["predicate"], when(rule["period"]))
                if status in ("condition", "mention", "other"):
                    continue
                if any(m in raw for m in metrics):
                    if len([a for a in names if a in raw and a not in alias]) > 0:
                        findings.append((eid, tag, "ambiguous subject", clause))
                        continue
                    matches = list(
                        re.finditer(
                            "(?:"
                            + "|".join(map(re.escape, metrics))
                            + ")"
                            + r"(?:为|是|共|总计|等于|达到|记录为|[:=]|is|was|equals)?(-?\d+(?:\.\d+)?|[零〇一二三四五六七八九])(?![零〇一二三四五六七八九十百千万\d])",
                            raw,
                        )
                    )
                    if not matches:
                        findings.append((eid, tag, "value needs review", clause))
                        continue
                    for m in matches:
                        tail = raw[m.end() :]
                        if (unit and not tail.startswith(unit)) or (
                            not unit and tail.startswith(("%", "万", "千", "亿"))
                        ):
                            findings.append((eid, tag, "unit needs review", clause))
                            continue
                        vals.add(op(Decimal(DIGITS.get(m[1], m[1])), t))
                if (not target) in vals:
                    relation = (
                        rule["metric"] + " " + rule["op"] + " " + rule["threshold"] + rule["unit"]
                    )
                    findings.append(
                        (
                            eid,
                            tag,
                            "conflict",
                            clause + "  [" + rule["names"][0] + " = " + alias + "; " + relation + "]",
                        )
                    )
                elif vals and any(
                    r.get("role") == "exclude" and r["point"] == tag for r in ev["reviews"]
                ):
                    findings.append((eid, tag, "in-scope observation was excluded", clause))
    return [f"{tag} · {eid} · {reason}: {t[:280]}" for eid, tag, reason, t in findings]
