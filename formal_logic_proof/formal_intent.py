# SPDX-License-Identifier: Zlib
"""Bind the original, explicit question to its formal targets."""

import ast

from .formal_logic import desc, require
from .formal_seal import digest


def pin_plan(payload, points):
    # Optional when genuinely not known at drafting. Bind declared meanings before seeing results.
    pins = payload.get("targets", {})
    require(isinstance(pins, dict) and set(pins) <= set(points), "unknown target")
    saved = {}
    for tag, row in pins.items():
        require(
            isinstance(row, dict) and set(row) <= {"vars", "goal", "model", "intent"},
            "target: vars/goal/intent/model",
        )
        goal = desc(row.get("goal"), "target formula", 750)
        require(goal != "gap", "do not bind a gap as a theorem")
        vars = row.get("vars", {})
        require(
            row.get("intent", "fact") in ("fact", "entailment") and isinstance(vars, dict),
            "invalid goal intent or variables",
        )
        if row.get("model"):
            from .formal_domain import Model

            Model(vars, row["model"]).prop(goal)
        else:
            from .formal_logic import Language

            Language(vars).prop(goal)
        saved[tag] = dict(
            goal=goal, vars=vars, model=row.get("model") or {}, intent=row.get("intent", "fact")
        )
    return saved


def tree(expr):
    try:
        return ast.dump(ast.parse(expr.strip(), mode="eval"), include_attributes=False)
    except (SyntaxError, ValueError, RecursionError) as e:
        raise ValueError("invalid target") from e


def validate_pin(plan, tag, row, payload):
    target = plan.get("targets", {}).get(tag)
    if not target or row.get("goal") == "gap":
        return
    require(
        tree(target["goal"]) == tree(row["goal"]) and target["intent"] == row.get("intent", "fact"),
        "changed confirmed target " + tag,
    )
    require((payload.get("model") or {}) == target["model"], "changed confirmed scope " + tag)
    for var, meaning in target["vars"].items():
        require(payload.get("vars", {}).get(var) == meaning, "changed confirmed meaning " + var)


def dependency_fingerprint(s):
    return digest([s["question"], s["plans"][-1], s["evidence"], s.get("history"), s.get("requests")])
