# SPDX-License-Identifier: Zlib
"""Shared formal pipeline: prepare a typed claim set and validate the rendered answer."""

import re
from pathlib import Path

from . import formal_alignment as align
from . import formal_basis as basis
from . import formal_capture as receipts
from . import formal_contract as contract
from . import formal_intent as gate
from . import formal_scope as scope
from . import formal_tables as tables
from . import formal_word as w
from .formal_capture import public
from .formal_contract import Part
from .formal_domain import Model
from .formal_logic import Language, desc, require, smt


def getplan(p, original=""):
    pl = {k: desc(p.get(k), k) for k in ("scope", "route", "criteria")}
    pts = p.get("points")
    require(isinstance(pts, dict) and 1 <= len(pts) <= 32, "use points object: P1, P2, ...")
    pl["points"] = {}
    for i, (key, value) in enumerate(pts.items(), 1):
        require(re.fullmatch("P[1-9][0-9]?", key), "use P1 etc.")
        pl["points"][key] = desc(value, "point", 800)
    if p.get("targets"):
        pl["targets"] = gate.pin_plan(p, pts)
    groups = scope.plan(original or p.get("question", ""), pts, p.get("comparisons"))
    for key, group in groups.items():
        pinned = pl.get("targets", {}).get(key)
        if pinned:
            scope.binding(group, pinned["vars"], pinned["goal"])
    pl["comparisons"] = groups
    return pl


def scrub(t):
    t = re.sub(r'https?://[^\s<>"]+', lambda m: public(m[0]) or "〔临时地址已省略〕", w.clean(t))
    return re.sub(
        r"(?i)(authorization|cookie|api[_-]?key|password|bearer)\s*[:= ]\s*[^\n]+", "〔凭据已省略〕", t
    )


def evidence(s, p, kind, label, origin, level, allow=True, req=""):
    k = "E" + str(len(s["evidence"]) + 1)
    t = scrub(p.get("text", "")).strip()
    require(len(t) <= 80000, "narrow source or submit in sections")
    item = dict(
        title=scrub(desc(p.get("title"), "source title", 800)),
        url=public(p.get("url")),
        text=t,
        kind=kind,
        label=label,
        origin=origin,
        level=level,
        arms=tables.column_names(t),
        usable=bool(allow and t),
        request=req,
        reviews=[],
    )
    item["signals"] = receipts.significant(t)
    if p.get("file"):
        item["file"] = scrub(p["file"])
    s["evidence"][k] = item
    return k


def invalidate(s, reason):
    if s["phase"] == "checked":
        s["rounds"][-1]["problem"] = reason
    s["phase"] = "active"
    for key in ("answer", "proof", "disposition", "receipt", "delivery_turn", "logic_state"):
        s.pop(key, None)


def review(s, items):
    require(isinstance(items, dict) and items, "supply reviews keyed by evidence ID")
    pts = s["plans"][-1]["points"]
    changed = False
    for key, rows in items.items():
        require(
            key in s["evidence"] and isinstance(rows, list) and rows, "invalid evidence id or reviews"
        )
        e = s["evidence"][key]
        clean = []
        for r in rows:
            point = r.get("point")
            role = r.get("role")
            require(point in pts and role in w.ROLE, "check point and role")
            require(e["usable"] or role in ("exclude", "gap", "duplicate"), "no usable text for " + key)
            data = {
                "point": point,
                "role": role,
                "where": desc(r.get("where"), "locator", 850),
                "why": desc(r.get("why"), "reason"),
            }
            if role not in ("gap", "exclude", "duplicate") or (
                role == "exclude" and e["usable"] and r.get("quote")
            ):
                q = desc(r.get("quote"), "literal quote", 1600)
                require(q in e["text"], "quote mismatch in " + key)
                data["quote"] = q
            if role in ("against", "alternative", "limits", "gap"):
                data["effect"] = desc(r.get("effect"), "explicit effect on conclusion")
            if e["arms"]:
                tables.check(e, r, data)
            if role == "duplicate":
                other = r.get("of")
                require(
                    other in s["evidence"] and other != key,
                    "duplicate: identify original E number in of",
                )
                basis.duplicate(e, s["evidence"][other])
                data["of"] = other
            contract.context(e, r, data)
            clean.append(data)
        if not e.get("withdrawn"):
            receipts.review_signals(e, rows, clean)
        basis.verify_reviews(e, clean)
        if e["reviews"] != clean:
            changed = True
            for r in e["reviews"]:
                s["history"].append(
                    key
                    + "　"
                    + r["point"]
                    + "　原判断："
                    + w.ROLE[r["role"]]
                    + "；"
                    + r["why"]
                    + "。"
                    + r.get("effect", "")
                )
            e["reviews"] = clean
    if changed:
        invalidate(s, "证据处理已改变，原判断需要重查。")


def parse_round(s, p):
    require(not s.get("pending"), "pending results; resume")
    missing = [k for k, e in s["evidence"].items() if not e["reviews"]]
    require(not missing, "unreviewed evidence: " + ", ".join(missing))
    require(not s.get("waiting"), "a registered source is still pending")
    for key, e in s["evidence"].items():
        for record in e["reviews"]:
            if record["role"] == "duplicate":
                original = s["evidence"][record["of"]]
                require(
                    any(z["role"] != "duplicate" for z in original["reviews"]),
                    "duplicates must have a reviewed original",
                )
    pts = s["plans"][-1]["points"]
    claims = p.get("claims", {})
    require(
        isinstance(claims, dict) and set(pts) <= set(claims) and len(claims) <= 40,
        "cover each confirmed point exactly once",
    )
    extra = [k for k in claims if k not in pts]
    require(
        all(re.fullmatch("S[1-9][0-9]?", k) and claims[k].get("parent") in pts for k in extra),
        "subclaims require S1 etc. and a confirmed parent",
    )
    lang = (
        Model(p.get("vars", {}), p["model"])
        if p.get("model")
        else Language(p["vars"])
        if p.get("vars")
        else None
    )
    out = dict(
        change=desc(p.get("change"), "change"),
        vars=p.get("vars", {}),
        claims={},
        basis=gate.dependency_fingerprint(s),
    )
    if isinstance(lang, Model):
        out.update(model=lang.cfg, interpretation=lang.describe())
    solvers = []
    for tag in extra + list(pts):
        row = claims[tag]
        parent = tag if tag in pts else row["parent"]
        gate.validate_pin(s["plans"][-1], tag, row, p)
        premise = row.get("premises", [])
        require(isinstance(premise, list) and len(premise) <= 40, "invalid premises")
        pp = []
        adverse = set()
        for h in premise:
            refs = h.get("refs", [])
            require(
                isinstance(refs, list) and (refs or h.get("assumption") is True),
                "cite linked evidence or mark assumption:true",
            )
            require(
                not (refs and h.get("assumption")),
                "state assumptions separately; do not overwrite their status with a citation",
            )
            require(len(set(refs)) == len(refs), "duplicate premise reference")
            for ref in refs:
                if ref in out["claims"]:
                    dep = out["claims"][ref]
                    result = dep["z"]["status"]
                    require(
                        result in ("entailed", "refuted"), "dependency must have a determinate result"
                    )
                    expected = dep["goal"] if result == "entailed" else "not (" + dep["goal"] + ")"
                    require(
                        align.signed(align.syntax(h["expr"])) == align.signed(align.syntax(expected)),
                        "use the proven direction of the dependency",
                    )
                else:
                    e = s["evidence"].get(ref)
                    roles = {v["role"] for v in e["reviews"] if v["point"] == parent} if e else set()
                    require(
                        e and e["usable"] and roles & {"supports", "against"},
                        "not linked to " + tag + ": " + str(ref),
                    )
                    if "supports" not in roles:
                        adverse.add(ref)
            pp.append(
                dict(
                    expr=desc(h["expr"]),
                    refs=refs,
                    reason=desc(h.get("reason"), "premise justification"),
                )
            )
            if "cite" in h:
                pp[-1]["cite"] = h["cite"]
            if h.get("source_phrase"):
                pp[-1]["source_phrase"] = desc(h["source_phrase"], "translation anchor", 420)
        g = desc(row.get("goal"), "goal")
        intent = row.get("intent", "fact")
        require(intent in ("fact", "entailment"), "intent: fact or entailment")
        reading = ""
        if g == "observation":
            require(not pp and tag == parent, "an observation is not a proof")
            chosen = row.get("observations", [])
            require(isinstance(chosen, list) and chosen, "supply direct evidence IDs")
            for eid in chosen:
                mat = s["evidence"].get(eid)
                require(
                    mat
                    and mat["usable"]
                    and mat["kind"] != "hypothetical"
                    and any(
                        r["point"] == parent and r.get("quote") and r["role"] == "supports"
                        for r in mat["reviews"]
                    ),
                    "unverified observation",
                )
            result = dict(status="observed", sources=list(chosen))
        elif g == "gap":
            require(not pp, "a gap has no proof premises")
            result = dict(status="gap")
        else:
            require(lang, "declare vars")
            pre = [lang.prop(h["expr"]) for h in pp]
            goal = lang.prop(g)
            reading = align.validate_goal(
                g,
                desc(row.get("back"), "translation"),
                pts.get(tag, ""),
                p.get("vars", {}),
                p.get("model"),
            )
            align.validate_basis(s, parent, g, pp, p.get("vars", {}), p.get("model"), intent)
            if isinstance(lang, Model):
                pre = lang.axioms + pre
            result = smt(lang, pre, goal)
            require(
                not adverse or result["status"] != "entailed",
                "an adverse result is not affirmative evidence for " + tag,
            )
            if isinstance(lang, Model):
                lang.record([h["expr"] for h in pp], g, result)
            solvers.append((pre, goal, dict(result, claim_id=tag)))
        out["claims"][tag] = dict(
            parent=parent,
            intent=intent,
            reading=reading,
            premises=pp,
            goal=g,
            back=desc(row["back"], "natural-language translation"),
            z=result,
        )
        comparison = scope.attach(s, tag, row, p.get("vars", {}), pp)
        if comparison:
            out["claims"][tag]["comparison"] = comparison
        elif g not in ("gap", "observation") and not isinstance(lang, Model) and tag == parent:
            literals = scope.literal_group(s, tag, g, p.get("vars", {}), pp)
            if literals:
                out["claims"][tag]["literals"] = literals
    if not force_reasons(out):
        contract.check_evidence(s, out)
    return out, lang, solvers


def force_reasons(obj):
    return ", ".join(
        k + " " + v["z"]["status"]
        for k, v in obj["claims"].items()
        if v["z"]["status"] in ("inconsistent", "unknown")
    )


def summaries(s):
    return {
        k: dict(
            status=e["z"]["status"],
            translated=e["back"],
            reading=e.get("reading", ""),
            citations=[
                {"expr": h["expr"], "locations": h["locations"]}
                for h in e["premises"]
                if h.get("locations")
            ],
            **{key: e["z"][key] for key in ("counterexample", "example", "legend") if key in e["z"]},
        )
        for k, e in s["rounds"][-1]["claims"].items()
    }


def prepare_text(s, p):
    require(not s.get("pending") and not s.get("waiting"), "wait for retrieval to settle")
    r = s["rounds"][-1]
    parts = p.get("answers")
    require(
        isinstance(parts, dict) and set(parts) == set(r["claims"]), "respond to each original point"
    )
    lines = []
    partial = False
    inherited = {}
    if r.get("model"):
        md = r["model"]
        scopes = [d + "：" + str(len(v)) + " 个对象" for d, v in md.get("domains", {}).items()]
        if md.get("worlds"):
            scopes.append(str(len(md["worlds"])) + " 个可能情形")
        if not md.get("general"):
            lines.append("以下推导限定在所列模型中（" + "，".join(scopes) + "）。")
        if md.get("relations"):
            info = []
            for k, o in md["relations"].items():
                info.append(o["meaning"] + "按 " + o["frame"] + " 解释")
            lines.append("；".join(info) + "。")
    blocks = [("", (Part("", "formula", line),)) for line in lines]
    for tag, c in r["claims"].items():
        x = parts[tag]
        status = c["z"]["status"]
        require(x.get("status") == status, "result changed: " + tag + " = " + status)
        text = desc(x.get("text"), "reasoned answer")
        require(
            not re.search(r"https?://|:codex-|<script|\u202e", text, re.I),
            "plain text only; the tool inserts approved source links",
        )
        grouping = c.get("comparison")
        if grouping:
            text = scope.verdict(grouping, status, text)
        elif c.get("literals") and status in ("refuted", "entailed"):
            text = scope.literal_verdict(c["literals"], status, text, c["reading"])
        elif text == "{{结论}}" and status in ("open", "gap"):
            text = (
                "不能从现有前提推出这一结论。"
                if c.get("intent") == "entailment"
                else "现有依据不足以判断。"
            )
        elif "{{结论}}" in text:
            require(status in ("entailed", "refuted"), "cannot insert an unverified result")
            text = text.replace(
                "{{结论}}", c["reading"] if status == "entailed" else "“" + c["reading"] + "”不成立"
            )
        if status == "observed":
            quotes = [
                a["quote"]
                for key in c["z"]["sources"]
                for a in s["evidence"][key]["reviews"]
                if a["point"] == tag and a["role"] == "supports"
            ]
            require(
                text == "{{原文}}" or text in quotes,
                "direct observation must be literal; use {{原文}} or test a separate inference",
            )
            if text == "{{原文}}":
                text = "；".join("“" + q + "”" for q in dict.fromkeys(quotes))
        settled_question = status == "open" and c.get("intent") == "entailment"
        if status == "gap" or (status == "open" and not settled_question):
            partial = True
        conditional = [
            h["reason"]
            for h in c["premises"]
            if not h["refs"]
            or any(s["evidence"].get(k, {}).get("kind") == "hypothetical" for k in h["refs"])
        ]
        conditional += [a for h in c["premises"] for k in h["refs"] for a in inherited.get(k, [])]
        inherited[tag] = conditional = list(dict.fromkeys(conditional))
        links = {}
        effects = {}
        for eid, e in s["evidence"].items():
            for a in e["reviews"]:
                if a["point"] != tag or a["role"] in ("exclude", "duplicate"):
                    continue
                if a.get("effect") and a["effect"] not in text:
                    effects.setdefault(a["effect"], eid)
                if (e["url"] or e["kind"] == "local") and a.get("quote"):
                    url = (
                        (Path(e["file"]).as_uri() if e["kind"] == "local" else e["url"])
                        .replace("(", "%28")
                        .replace(")", "%29")
                    )
                    locator = " ".join(a["where"].replace("[", "").replace("]", "").split())
                    link = "[" + locator + "](" + url + ")"
                    links.setdefault(link, (locator, url, eid))
        # Only typed, source-bound parts render. No later appending to an approved paragraph.
        block = []

        def emit(kind, value, origin=""):
            block.append(Part(tag, kind, value, origin))

        if status == "gap":
            emit("formula", "此项尚无充分证据。")
        if status == "open" and r.get("model", {}).get("general") and not settled_question:
            emit("formula", "在有限实例中已找到两种不同结果。")
        if conditional:
            emit("formula", "若")
            for i, condition in enumerate(conditional):
                if i:
                    emit("formula", "，且")
                emit("condition", condition.rstrip("。"))
            emit("formula", "，则")
        emit("verdict", text)
        for effect, eid in effects.items():
            emit("spacing", " ")
            emit("effect", effect, eid)
        for i, (locator, url, eid) in enumerate(links.values()):
            emit("spacing", " · " if i else " ")
            emit("citation", "[", eid)
            emit("locator", locator, eid)
            emit("citation", "](" + url + ")", eid)
        if status in ("open", "gap") and not settled_question:
            emit("formula", " 尚待核实：")
            emit("missing", desc(x.get("missing"), "what would resolve " + tag))
        blocks.append((tag, tuple(block)))
    body, checked = contract.compile_answer(s, r, blocks)
    allowed_local = {
        Path(e["file"]).as_uri()
        for e in s["evidence"].values()
        if e["kind"] == "local" and e.get("file") and e["usable"]
    }
    for line in body.splitlines():
        require(
            not re.search(r"[\u202a-\u202e\u2066-\u2069\u200b\ufeff]", line),
            "hidden directional controls in answer",
        )
        for path in re.findall(r"file:[^\s)]+", line, re.I):
            require(path in allowed_local, "only verified local audit records can be linked")
    r["alignment"] = desc(p.get("alignment"), "compare with the original question and quantifiers")
    s["answer"] = body
    r["rendered"] = checked
    require(
        len(s["answer"].encode("utf8")) <= 400000 and scrub(s["answer"]) == s["answer"],
        "check answer or locator for non-public text",
    )
    s["disposition"] = "closed" if partial else "final"
