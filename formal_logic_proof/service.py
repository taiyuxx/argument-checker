# SPDX-License-Identifier: Zlib
"""Case transaction boundary. UI, CLI and MCP call the same functions."""

from __future__ import annotations

import copy
import hashlib
import json
import re
import secrets
import time

from . import __version__, reading, semantics, store
from . import formal_basis as basis
from . import formal_capture as capture
from . import formal_contract as contract
from . import formal_logic as logic
from . import formal_word as word
from . import research_formal as core
from .formal_capture import public
from .formal_logic import desc, require
from .formal_seal import digest

ACTIONS = "new list status evidence source review revise withdraw test verify publish return export fork".split()
FINAL = ("final", "closed")


def capabilities():
    return {
        "version": __version__,
        "api": 1,
        "workflow": "continuous",
        "actions": ACTIONS,
        "z3": logic.Z3.is_file(),
        "lean": logic.LEAN.is_file(),
        "network": False,
        "scope": "Explicit inputs only; no access to host conversations or credentials.",
    }


def one_line(t, n=120):
    return " ".join(desc(t, "title", max(n, 400)).split())[:n]


def plan(p, q):
    return core.getplan(
        {
            "scope": q[:3300],
            "points": {"P1": q[:780]},
            "route": "查找可能推翻判断的证据，逐项核实，再检查逻辑。",
            "criteria": "以同一对象、时点和定义下的原文为准。",
            **p,
        },
        q,
    )


def begin(p):
    q = desc(p.get("question"), "question", 12000)
    spec = plan(p, q)
    return dict(
        id=secrets.token_hex(12),
        topic=one_line(p.get("title") or q[:48]),
        question=q,
        phase="active",
        rev=0,
        plans=[spec],
        evidence={},
        turns={},
        history=[],
        rounds=[],
        created=int(time.time()),
        requests=[],
        flags=[],
        semantics=semantics.definitions(p.get("semantics", []), spec),
        example_only=bool(p.get("example", False)),
        schema=1,
    )


def mark_changed(s, reason):
    if s.get("receipt") or s.get("answer"):
        s["history"].append(reason)
    core.invalidate(s, reason)
    s.pop("tested_spec", None)
    s.pop("last_answers", None)
    s["flags"] = []


def add(s, record, *, trusted=False):
    require(len(s["evidence"]) < 150, "Use a focused selection of at most 150 records per case")
    kind = record.get("kind", "external" if record.get("url") else "pasted")
    if trusted:
        kind = "captured"
    require(
        kind in ("given", "pasted", "hypothetical", "external", "candidate", "captured"),
        "Unsupported source type",
    )
    require(trusted or kind != "captured", "Only a local file import can supply original bytes")
    text = desc(
        record.get("text") or (record.get("title", "") if kind == "candidate" else ""), "passage", 80000
    )
    if kind == "given":
        require(
            any(
                basis.intact(s["question"], text, z.start())
                for z in re.finditer(re.escape(text), s["question"])
            ),
            "Quoted premise must occur in the original question",
        )
    link = record.get("url", "")
    require(
        not link or (public(link) and link.startswith("https://")), "Use a clean public HTTPS reference"
    )
    require(kind != "external" or link, "External references need a public URL")
    title = one_line(record.get("title") or "Source " + str(1 + len(s["evidence"])), 380)
    label = {
        "given": "题设原句",
        "external": "手动提供的选段",
        "pasted": "粘贴材料，未自动核实",
        "captured": "本地文件选段",
        "hypothetical": "假设",
        "candidate": "待核对的线索，非正文",
    }[kind]
    r = dict(text=text, title=title, url=link)
    level = one_line(record.get("level") or "原文", 360)
    for eid, item in s["evidence"].items():
        if not item.get("withdrawn") and (
            item["url"],
            item["kind"],
            item["title"],
            item["text"],
            item["level"],
            item.get("raw_hash"),
        ) == (link, kind, title, core.scrub(text), level, record.get("raw_hash") if trusted else None):
            return eid, False
    k = core.evidence(s, r, kind, label, kind, level, kind != "candidate")
    if trusted:
        for f in ("raw_hash", "format", "start", "end", "total", "bytes"):
            if f in record:
                s["evidence"][k][f] = record[f]
    return k, True


def progress(s):
    cov = capture.coverage(s)
    return dict(
        waiting=[],
        outside=[],
        unreviewed=cov["needs_review"],
        uncovered=contract.coverage(s),
        gaps=[k for k, e in s["evidence"].items() if any(a["role"] == "gap" for a in e["reviews"])],
        adverse=[
            k
            for k, e in s["evidence"].items()
            if any(a["role"] in ("against", "limits", "alternative") for a in e["reviews"])
        ],
        flags=s.get("flags", []),
    )


def state(s, full=False):
    r = dict(
        ok=True,
        case_id=s["id"],
        revision=s["rev"],
        phase=s["phase"],
        title=s["topic"],
        question=s["question"],
        plan=s["plans"][-1],
        semantics=s["semantics"],
        progress=progress(s),
        history=s["history"][-25:],
        materials={
            k: dict(
                title=e["title"],
                url=e["url"],
                kind=e["kind"],
                level=e["level"],
                reviewed=bool(e["reviews"]),
                withdrawn=bool(e.get("withdrawn")),
            )
            for k, e in s["evidence"].items()
        },
    )
    if s["rounds"]:
        r["claims"] = core.summaries(s)
        r["claim_scope"] = (
            "rejected_trial"
            if s["phase"] == "returned"
            else "previous_trial"
            if s["phase"] == "active"
            else "checked_body"
            if s["phase"] in ("checked", "final", "closed")
            else "candidate"
        )
        if r["claim_scope"] in ("rejected_trial", "previous_trial"):
            for claim in r["claims"].values():
                claim["usable_as_conclusion"] = False
        if full:
            r["last_round"] = s["rounds"][-1]
    if full:
        r.update(
            evidence=s["evidence"],
            last_spec=s.get("last_spec"),
            last_answers=s.get("last_answers"),
            alignment=s.get("last_alignment", ""),
        )
    if s.get("proof"):
        r["proof"] = s["proof"]
    if s.get("receipt"):
        r["receipt"] = s["receipt"]
    if s.get("answer"):
        r["answer"] = s["answer"]
    if s["phase"] in FINAL:
        assert_locked(s)
        r.update(published=True, exact_reply=s["answer"])
    return r


def lock_payload(s):
    return {
        k: s.get(k)
        for k in (
            "id",
            "schema",
            "topic",
            "question",
            "plans",
            "semantics",
            "evidence",
            "rounds",
            "history",
            "answer",
            "proof",
            "disposition",
            "last_spec",
            "last_answers",
            "last_alignment",
        )
    }


def assert_locked(s):
    require(
        s.get("receipt") and secrets.compare_digest(s["receipt"], digest(lock_payload(s))),
        "The approved record has changed",
    )
    require(
        digest(s["answer"].encode()) == s["proof"]["body"] == s["rounds"][-1]["rendered"]["body"],
        "The answer differs from the measured text",
    )
    require(s["rounds"][-1]["contract"]["sources"] == digest(s["evidence"]), "Source was changed")
    require(not s["flags"] and not contract.coverage(s), "Unresolved review work")
    if s["proof"]["covered"]:
        require(
            s["proof"]["logic"] == "passed" and s["rounds"][-1]["lean"]["ok"],
            "Lean verification is required",
        )
    for e in s["evidence"].values():
        if e.get("raw_hash") and not e.get("withdrawn"):
            store.original(e["raw_hash"])


def spec_of(p):
    return {k: p[k] for k in ("change", "vars", "claims", "model") if k in p}


def check_round(s, p):
    spec = spec_of(p)
    require(len(json.dumps(spec)) <= 480000, "Model is too large")
    r, lang, solvers = core.parse_round(s, spec)
    issue = core.force_reasons(r)
    conflicts = [] if issue else semantics.inspect(s, r)
    r["semantics_digest"] = digest(s["semantics"])
    return r, lang, solvers, ([issue] if issue else conflicts)


def test(s, p):
    require(len(s["rounds"]) < 70, "Duplicate this case to start a new set of trials")
    mark_changed(s, "重新核对推导。")
    s["last_spec"] = spec_of(p)
    try:
        r, _, _, flags = check_round(s, p)
    except (
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        AttributeError,
        SyntaxError,
        RecursionError,
    ) as e:
        s["flags"] = [str(e)[:900] or "Check the model and evidence."]
        s["phase"] = "returned"
        s["history"].append("退回：" + s["flags"][0])
        return {"accepted": False, "reason": s["flags"][0], "route": "review_sources_or_model"}
    s["rounds"].append(r)
    if flags:
        s["flags"] = flags[:25]
        s["phase"] = "returned"
        r["problem"] = "；".join(s["flags"])
        return {"accepted": False, "reason": r["problem"], "route": "review_sources_or_model"}
    s["tested_spec"] = digest(spec_of(p))
    s["phase"] = "tested"
    return {"accepted": True, "route": "verify"}


def verify(s, p):
    require(
        s["phase"] == "tested" and s.get("tested_spec") == digest(spec_of(p)),
        "Test the exact same premises, model and goal first",
    )
    r, lang, solvers, flags = check_round(s, p)
    require(not flags and r == s["rounds"][-1], "Inputs changed; test again")
    r = s["rounds"][-1]
    s["last_answers"] = copy.deepcopy(p.get("answers"))
    s["last_alignment"] = p.get("alignment", "")
    core.prepare_text(s, p)
    body_hash = digest(s["answer"].encode("utf8"))
    require(body_hash == r["rendered"]["body"], "Changed after rendering")
    points = [k for k, v in r["claims"].items() if v["goal"] not in ("observation", "gap")]
    require([z.get("claim_id") for _, _, z in solvers] == points, "Solver targets differ")
    if solvers:
        if not logic.LEAN.is_file():
            s["phase"] = "preview"
            r["pending_lean"] = logic.lean_source(lang, solvers)[0]
            s["flags"] = ["Lean is not installed. This preview has not received a proof check."]
            return dict(accepted=False, route="install_lean_then_retest", reason=s["flags"][0])
        proof = logic.kernel(lang, solvers)
        r["lean"] = proof
        if not proof["ok"]:
            core.invalidate(s, "Lean 未通过。")
            s["phase"] = "returned"
            s["flags"] = ["Lean rejected this proof. Inspect the proof output and revise the model."]
            r["problem"] = s["flags"][0]
            return dict(accepted=False, reason=s["flags"][0], route="repair_model")
        names = list(
            dict.fromkeys(re.findall(r"(?m)^theorem ([PS][1-9][0-9]?)(?=[_ :])", proof["source"]))
        )
        require(names == points, "Lean IDs differ from tested IDs")
        proof["points"] = names
    require(body_hash == digest(s["answer"].encode()), "Text changed during verification")
    s["proof"] = dict(
        body=body_hash,
        points=points,
        covered=len(points),
        logic="passed" if points else "no_formal_claim",
        unproved=[tag for tag in r["claims"] if tag not in points],
        contract=digest(r["rendered"]),
    )
    word.document_bytes(s)
    s["phase"] = "checked"
    s["receipt"] = digest(lock_payload(s))
    return dict(accepted=True, route="publish")


def artifact(s, fmt):
    if s["phase"] in FINAL or s["phase"] == "checked":
        assert_locked(s)
    if fmt == "docx":
        return word.document_bytes(
            s
        ), "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    if fmt == "json":
        return json.dumps(s, ensure_ascii=False, indent=2).encode("utf8"), "application/json"
    require(s["rounds"], "No formal model yet")
    step = s["rounds"][-1]
    if fmt == "lean":
        v = step.get("lean", {}).get("source") or step.get("pending_lean", "")
        require(v, "No Lean proof in this trial")
        return v.encode(), "text/plain; charset=utf-8"
    if fmt == "smt2":
        v = "\n(reset)\n".join(
            x["z"]["script"] for x in step["claims"].values() if x["z"].get("script")
        )
        require(v, "No Z3 queries in this trial")
        return v.encode(), "text/plain; charset=utf-8"
    raise ValueError("Supported formats: docx, json, lean, smt2")


def export(s, fmt="docx"):
    data, _ = artifact(s, fmt)
    name = store.safe_name(s) + ("" if s["phase"] in FINAL else "-DRAFT") + "." + fmt
    path = store.report_root() / name
    if path.exists():
        if fmt == "docx" and s.get("answer"):
            try:
                from io import BytesIO

                word.verify_rendered(BytesIO(path.read_bytes()), s["answer"])
            except Exception:
                raise ValueError("The existing document differs. Preserve it and use a fresh case.")
        if path.read_bytes() != data:
            alt = path.with_name(path.stem + "-" + hashlib.sha256(data).hexdigest()[:10] + "." + fmt)
            path = alt
    store.atomic(path, data)
    return dict(path=str(path), sha256=hashlib.sha256(data).hexdigest(), format=fmt, bytes=len(data))


def mutate(s, action, p):
    extra = {}
    if action == "revise":
        newplan = plan(p, s["question"])
        newplan["direction"] = desc(p.get("direction"), "reason for revision")
        newsem = semantics.definitions(p.get("semantics", s["semantics"]), newplan)
        mark_changed(s, "用户调整研究范围。")
        s["plans"].append(newplan)
        s["semantics"] = newsem
        for e in s["evidence"].values():
            if e["reviews"]:
                s["history"].append(e["title"] + "：问题调整后重新审查。")
            e["reviews"] = []
    elif action in ("source", "import_local"):
        local = action == "import_local"
        items = [reading.extract(p["file"])] if local else p["records"]
        require(isinstance(items, list) and 1 <= len(items) <= 16, "Send 1–16 source records")
        added = {}
        for item in items:
            key, changed = add(s, item, trusted=local)
            if changed:
                mark_changed(s, "补充证据，重新判断。")
            added[key] = s["evidence"][key]
        extra["evidence"] = added
    elif action == "review":
        before = digest(s["evidence"])
        core.review(s, p["reviews"])
        if digest(s["evidence"]) != before:
            mark_changed(s, "材料判断更新。")
    elif action == "withdraw":
        reason = desc(p.get("reason"), "withdrawal basis")
        affected = basis.withdraw(s, p["id"], reason)
        for row in s["evidence"].values():
            if row.get("withdrawn") and row.get("affected"):
                row["affected"] = [k for k in row["affected"] if k in s["plans"][-1]["points"]] or list(
                    s["plans"][-1]["points"]
                )
        mark_changed(s, "原资料失效。")
        extra.update(affected=affected)
    elif action == "return":
        msg = desc(p.get("reason"), "reason")
        mark_changed(s, msg)
        s["phase"] = "returned"
        if s["rounds"]:
            s["rounds"][-1]["problem"] = msg
    elif action == "test":
        extra.update(test(s, p))
    elif action == "verify":
        extra.update(verify(s, p))
    elif action == "publish":
        require(
            set(p) == {"rev", "receipt"} and s["phase"] == "checked",
            "Publish only an existing verified receipt",
        )
        require(s["receipt"] == p["receipt"], "Wrong receipt")
        assert_locked(s)
        s["phase"] = s["disposition"]
        word.document_bytes(s)
    else:
        raise ValueError("Unknown case operation")
    return extra


def execute(action, case_id="", payload=None, full=False):
    p = payload or {}
    require(isinstance(p, dict), "Use a JSON object")
    if action == "help":
        return capabilities()
    if action == "list":
        return {"ok": True, "cases": store.recent(p.get("limit", 60))}
    if action == "new":
        s = begin(p)
        store.write(s)
        return state(s, full)
    s = store.load(case_id)
    if action == "status":
        return state(s, full)
    if action == "evidence":
        keys = p.get("ids", list(s["evidence"]))
        return dict(
            ok=True, case_id=s["id"], revision=s["rev"], evidence={k: s["evidence"][k] for k in keys}
        )
    if action == "export":
        return {"ok": True, **export(s, p.get("format", "docx"))}
    if action == "fork":
        fields = copy.deepcopy(s["plans"][-1])
        fields.pop("direction", None)
        for value in fields.get("comparisons", {}).values():
            value.pop("verb", None)
        copycase = begin(
            dict(
                **fields,
                question=s["question"],
                title=p.get("title") or s["topic"] + " · revision",
                semantics=s["semantics"],
            )
        )
        copycase.update(
            evidence=s["evidence"],
            history=s["history"] + ["From " + s["id"]],
            last_spec=s.get("last_spec"),
        )
        return state(store.write(copycase), full)
    require(s["phase"] not in FINAL, "Published cases are read-only; use fork for a new revision.")
    require(
        type(p.get("rev")) is int and p.get("rev") == s["rev"],
        "Stale revision. Reload the case before making changes.",
    )
    patch = mutate(s, action, p)
    store.write(s)
    return {**state(s, full), **patch}
