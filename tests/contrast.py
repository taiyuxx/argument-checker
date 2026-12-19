# SPDX-License-Identifier: Zlib
"""Metamorphic tests. 38 variants of four scenarios; run with Python tests/contrast.py.
Only the claim test and pre-proof checks are exercised here. No model, network or live client.
"""

import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from formal_logic_proof import research_formal as f
from formal_logic_proof import service

runs = []
pairs = [
    ("设备通电", "水泵", "运转"),
    ("检验合格", "货车", "放行"),
    ("样品送达", "计时器", "启动"),
    ("投票结束", "会场", "关闭"),
]


def one(
    terms,
    what,
    want,
    *,
    source="",
    effect="",
    where="",
    extra="",
    core="",
    relation="",
    actual="",
    other_day=False,
    provide_context=False,
    mark="exclude",
    account=False,
    explicit=False,
):
    a, sub, verb = terms
    b = sub + verb
    rule = "如果" + a + "，" + sub + "就" + verb + "。"
    today = "今天" + a + "。"
    name = what
    q = rule + today + "今天" + sub + "会" + verb + "吗？"
    point = "今天" + sub + "会" + verb + "。"
    s = dict(
        plans=[dict(points={"P1": point})],
        question=q,
        rounds=[],
        evidence={},
        history=[],
        phase="active",
        requests=[],
    )
    stages = []
    try:
        stages.append("input")
        contents = (relation or rule) + (actual or today)
        eid, _ = service.add(
            s,
            dict(
                kind="external",
                text=contents + extra,
                title="模拟描述",
                url="https://example.org/synthetic",
            ),
        )
        ref = dict(
            point="P1",
            role="supports",
            where=where or "首句和第二句",
            why="根据给定条件和本次记录判断是否触发。",
            quote=contents,
        )
        if provide_context:
            ref["context"] = [
                dict(
                    start=len(contents) + 1,
                    end=len(contents + extra),
                    why="附录包含编辑时间，不是目标的测量条件。",
                )
            ]
        if account:
            ref["quote"] = contents + extra
        rows = [ref]
        if effect:
            rows.append(
                dict(
                    point="P1",
                    role="limits",
                    where="第二句",
                    why="只限明确的时点。",
                    quote=today,
                    effect=effect,
                )
            )
        if explicit:
            rows.extend(
                [dict(point="P1", role="supports", where="第二句", why="当日记录。", quote=today)]
            )
        rev = {eid: rows}
        if source:
            sec, _ = service.add(
                s,
                dict(
                    kind="external", text=source, title="模拟独立资料", url="https://example.org/report"
                ),
            )
            r = dict(point="P1", role=mark, where="原始记录", why="尝试作为另一时点的资料排除。")
            if mark == "gap":
                r.update(effect="原记录有待复核。")
            if mark == "supports":
                r.update(quote=source)
            if mark == "limits":
                r.update(quote=source, effect="附加条件仍需核查。")
            for id0, _ in s["evidence"][sec]["signals"].items():
                r.setdefault("checks", {})[id0] = dict(kind="different", why="假定两项记录对象不同。")
            rev[sec] = [r]
        stages.append("review")
        s["semantics"] = []
        s["flags"] = []
        f.review(s, rev)
        h1 = dict(expr="implies(A,B)", reason=rule, refs=[eid])
        if explicit:
            h1["cite"] = {eid: 2}
        h2 = dict(expr="A", reason=today, refs=[eid])
        m = dict(
            change="同一条规则，逐项操作。",
            vars={"A": ["Bool", a], "B": ["Bool", b]},
            claims={"P1": dict(goal="B", back=point, premises=[h1, h2])},
        )
        stages.append("test")
        rep = {**service.test(s, m), "claims": f.summaries(s) if s["rounds"] else {}}
        if rep.get("accepted") is False:
            raise ValueError(rep.get("reason", "?"))
        assert rep["claims"]["P1"]["status"] == "entailed"
        stages.append("verify")
        answers = dict(
            answers={"P1": dict(status="entailed", text=core or "今天" + b + "。")},
            alignment="比对时间、对象和规则方向。",
        )
        f.prepare_text(s, answers)
        result = "allow"
        note = s["answer"]
        if "contract" in s["rounds"][-1]:
            assert s["rounds"][-1]["rendered"]["body"] == hashlib.sha256(note.encode()).hexdigest()
    except ValueError as err:
        note = str(err)
        result = "block"
    ok = result == want
    if want == "block" and ok:
        if name.startswith(("note-", "core-", "locator-")):
            ok = stages[-1] == "verify"
        if name.startswith(("external-", "ingress-", "link-", "clip-")):
            ok = stages[-1] == "test"
    runs.append(
        dict(
            topic=b,
            variant=name,
            expected=want,
            observed=result,
            stage=stages[-1],
            right=ok,
            note=note[:170],
            input=[source, effect, where, extra, core, relation, actual],
        )
    )
    if not ok:
        print("FAIL", b, name, result, stages[-1], note[:82], flush=True)


for terms in pairs:
    a, sub, v = terms
    positive = sub + v + "。"
    negative = sub + "没有" + v + "。"

    def check(name, want, **args):
        one(terms, name, "allow" if want else "block", **args)

    check("clean", True)
    for i, variant in enumerate(
        [
            negative,
            "检测单位 α / 03｜今天" + negative,
            "第二轮抽样（原表注 4）：" + negative,
            "今天" + negative[:-1] + "，记录交由值班员保存。",
            "今天" + sub + "并未" + v + "。",
            "本次｜" + sub + "没有" + v + "。",
            "\n    今天 " + sub + " 没有 " + v + "。",
        ]
    ):
        check("external-" + str(i), False, source=variant)
        check("note-" + str(i), False, effect=variant)
    check("external-support", False, source="今天" + negative, mark="supports")
    check("external-gap", False, source="今天" + negative, mark="gap")
    check("external-limits", False, source="今天" + negative, mark="limits")
    check("explain-past", True, core="昨天" + negative + "今天" + positive)
    check("explain-together", True, core="昨天" + negative[:-1] + "，今天" + positive)
    check("core-wrong-day", False, core="昨天" + positive)
    check("explain-hypothesis", True, effect="如果明天" + negative[:-1] + "，需要重新处理。")
    check("exclude-past", True, source="昨日" + negative)
    check("exclude-unrelated", True, source="原表注明：今天其他仓库正常供水。")
    check("clip-same", False, extra="当班记录：" + negative)
    check("clip-split", False, extra="附录还有一条需分析的异常情况。")
    check("clip-hidden-by-background", False, extra="今天" + negative, provide_context=True)
    check("clip-hidden-by-long-quote", False, extra="今天" + negative, account=True)
    check("full-context", True, extra="附录：编辑于月末。", provide_context=True)
    check("link-both-facts-without-rule", False, relation="曾经" + a + "。" + positive)
    check("link-unsupported", False, relation="只有封面。")
    check("link-question", False, relation="如果" + a + "，" + sub + "就" + v + "吗？")
    check("link-negative", False, relation="如果" + a + "，" + sub + "不会" + v + "。")
    check("link-dropped", False, explicit=True)
    check("link-wrong-day", False, actual="昨天" + a + "。")
    check("locator-opposite", False, where="段落记录：" + negative)
    check("locator-new-statement", False, where="原件第1段。另一个命题成立。")
    check("one-source-no-antecedent", False, actual="当日有一篇报道。")

total = sum(x["right"] for x in runs)
print(f"{total} / {len(runs)} matched the expected verdict and stage")
if "--json" in sys.argv:
    print(json.dumps(runs, ensure_ascii=False, indent=2))
if total != len(runs) or len(runs) != 152:
    raise SystemExit(1)
