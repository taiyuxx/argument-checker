# SPDX-License-Identifier: Zlib
"""Build an auditable before/after case from user-entered integer measurements."""

import re

from . import service
from .formal_grounding import compact
from .formal_logic import desc, require


def text(v):
    v = desc(v, "short label", 20)
    require(re.fullmatch(r"[\w -]+", v) and compact(v), "Use a short, simple label")
    return v


def value(v):
    s = str(v).strip() if v is not None else ""
    if not s:
        return None
    require(re.fullmatch(r"-?[0-9]{1,12}", s), "Use integers or leave an entire pair empty")
    return int(s)


def prepare(data):
    upward = data["direction"] == "up"
    require(
        data["direction"] in ("up", "down") and data["quantifier"] in ("all", "any"),
        "Choose a direction and quantifier",
    )
    each = data["quantifier"] == "all"
    metric = text(data["metric"])
    unit = desc(data.get("unit") or "单位", "unit", 14)
    require(re.fullmatch(r"[A-Za-z\u3400-\u9fff% ]{1,14}", unit), "Use a common unit, e.g. minutes")
    rows = data["rows"]
    require(2 <= len(rows) <= 12, "Enter 2 to 12 rows")
    people = [text(r["name"]) for r in rows]
    require(len(set(map(compact, people))) == len(people), "Use distinct subject labels")
    goal = []
    vs = {}
    premises = []
    evidence = []
    reviews = {}
    unknown = []
    for i, (who, r) in enumerate(zip(people, rows)):
        x, y = value(r.get("before")), value(r.get("after"))
        require((x is None) == (y is None), "Provide both numbers or leave both empty")
        p, q = "b" + str(i), "a" + str(i)
        goal.append(q + (" > " if upward else " < ") + p)
        for symbol, label in [(p, "前测"), (q, "后测")]:
            vs[symbol] = ["Int", who + label + metric]
        if x is None:
            unknown.append(who)
            continue
        record = f"{who}的{metric}从{x}变为{y}。"
        evidence.append(
            dict(kind="pasted", title=who + " · " + unit, level="用户输入；单位：" + unit, text=record)
        )
        ref = "E" + str(len(evidence))
        reviews[ref] = [
            dict(
                point="P1",
                role="supports",
                where="本人录入 · " + who + " / " + unit,
                quote=record,
                why="这一判断的原始读数；同一对象的两个时点。",
            )
        ]
        for symbol, number in [(p, x), (q, y)]:
            expr = symbol + " == " + str(number)
            premises.append(
                dict(expr=expr, reason=vs[symbol][1] + "为" + str(number) + "。", refs=[ref])
            )
    question = (
        "、".join(people)
        + "的"
        + metric
        + "是否"
        + ("都" if each else "至少有一个")
        + ("上升" if upward else "下降")
        + "？"
    )
    expr = (" and " if each else " or ").join(goal)
    plan = dict(
        title=question,
        question=question,
        scope="同一指标，统一单位为" + unit + "。缺项保留未知。",
        route="先逐项比较，再核对整个判断。",
        criteria="严格比较，持平不算变化。",
        points={"P1": question},
        comparisons={
            "P1": dict(
                members=people,
                metric=metric,
                direction=data["direction"],
                quantifier=data["quantifier"],
            )
        },
        targets={"P1": dict(vars=vs, goal=expr)},
    )
    spec = dict(
        change="核对对应对象的前后两次读数。",
        vars=vs,
        claims={"P1": dict(goal=expr, back=question, premises=premises)},
    )
    return plan, evidence, reviews, spec, unknown


def run(data):
    p, items, reviews, spec, unknown = prepare(data)
    s = service.begin(p)
    if items:
        service.mutate(s, "source", {"records": items})
        service.mutate(s, "review", {"reviews": reviews})
    store = service.store
    extra = service.test(s, spec)
    if extra["accepted"]:
        status = s["rounds"][-1]["claims"]["P1"]["z"]["status"]
        ans = {"P1": dict(status=status, text="{{结论}}")}
        if status == "open":
            ans["P1"]["missing"] = "、".join(unknown) + "的两次读数。"
        extra = service.verify(
            s,
            {
                **spec,
                "answers": ans,
                "alignment": "按原始录入逐项比较。只对给定数据负责，不判断这些数值在现实中如何取得。",
            },
        )
    store.write(s)
    return {**service.state(s, True), **extra}
