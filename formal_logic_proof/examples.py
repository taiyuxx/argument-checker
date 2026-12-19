# SPDX-License-Identifier: Zlib
"""Rerunnable fixtures. No canned verdicts: each run invokes the real checkers."""

from . import service
from .formal_logic import require


def premise(expr, reason, evidence):
    return dict(expr=expr, refs=[evidence], reason=reason)


def note(quote, where, why, role="supports", **extra):
    return dict(point="P1", role=role, quote=quote, where=where, why=why, **extra)


def records():
    finding = "最近15条记录中的匹配数为0。"
    question = finding + "能据此断定整个文献库里没有这篇论文吗？"
    target = "整个文献库中的匹配数为0。"
    variables = {
        "recent": ["Nat", "最近15条记录中的匹配数"],
        "earlier": ["Nat", "其余记录中的匹配数"],
    }
    goal = "recent + earlier == 0"
    return dict(
        label="没查到，就等于没有吗？",
        caption="如果这篇论文恰好排在第16条呢？",
        expected="open",
        plan=dict(
            title="没查到，就等于没有吗？",
            question=question,
            scope="以同一篇论文为准。把库里的记录分成最近15条和其余记录，两部分不重叠。",
            points={"P1": target},
            route="保持返回的15条记录不变，只改变更早的记录。",
            criteria="如果两种情况都符合查询结果，就不能断定整库没有。",
            targets={"P1": dict(vars=variables, goal=goal, intent="entailment")},
            example=True,
        ),
        records=[dict(kind="given", title="查询结果（模拟）", text=finding)],
        reviews={"E1": [note(finding, "题设首句", "这份结果只覆盖最近15条记录。")]},
        spec=dict(
            change="只采用已知的匹配数，不替其余记录填零。",
            vars=variables,
            claims={
                "P1": dict(
                    goal=goal,
                    intent="entailment",
                    back=target,
                    premises=[premise("recent == 0", finding, "E1")],
                )
            },
        ),
        answers={
            "P1": dict(
                status="open", text="推不出。假如这篇论文恰好排在第16条，最近15条里照样找不到它。"
            )
        },
        alignment="问的是整座文献库，已知的却只是其中15条。第16条是假设，不是查到的记录。",
    )


def station():
    question = "东站、西站的等候时间是否都缩短了？"
    data = ["东站的等候时间从9分钟变为7分钟。", "西站的等候时间从6分钟变为8分钟。"]
    variables = {}
    premises = []
    for token, place, values, key in [("a", "东站", [9, 7], "E1"), ("b", "西站", [6, 8], "E2")]:
        for idx, n in enumerate(values):
            name = token + str(idx)
            label = place + ("前测" if not idx else "后测") + "等候时间"
            variables[name] = ["Nat", label]
            premises.append(premise(name + " == " + str(n), label + "为" + str(n) + "分钟。", key))
    goal = "a1 < a0 and b1 < b0"
    return dict(
        label="两座车站",
        caption="一个反例足以推翻“全部缩短”",
        expected="refuted",
        plan=dict(
            title="两座车站的等候时间",
            question=question,
            scope="两站各自比较两次记录，单位为分钟。",
            points={"P1": question},
            route="检查两地是否各自缩短，而非只看平均值。",
            criteria="任何一站未缩短即可推翻“全部”。",
            targets={"P1": dict(vars=variables, goal=goal)},
            example=True,
        ),
        records=[
            dict(kind="pasted", title=place + " · 模拟记录", text=t)
            for place, t in zip(["东站", "西站"], data)
        ],
        reviews={
            "E1": [note(data[0], "东站记录，首句", "时间从9分钟降至7分钟。")],
            "E2": [
                note(
                    data[1],
                    "西站记录，首句",
                    "西站未缩短，能否定原全称命题。",
                    "against",
                    effect=data[1],
                )
            ],
        },
        spec=dict(
            change="逐站对比，寻找足以推翻原命题的记录。",
            vars=variables,
            claims={"P1": dict(goal=goal, back=question, premises=premises)},
        ),
        answers={"P1": dict(status="refuted", text="{{结论}}")},
        alignment="保留每个车站自己的两次读数；“并非全部”与“全部不”分别判断。",
    )


def hall(bad=True):
    first = "如果有讲座，甲馆就开馆。今天有讲座。"
    other = "今天青枫楼获准入内的普通读者人数为0。"
    scope = "甲馆又名青枫楼。当天获准入内的普通读者人数至少为1人才算开馆。"
    question = scope + first + ("另有记录：" + other if bad else "") + "今天甲馆开馆吗？"
    out = dict(
        label="别名与反例" if bad else "讲座与开馆",
        caption="识别被错分为无关的零人记录" if bad else "从明示规则和事实推出结论",
        expected="blocked" if bad else "entailed",
        plan=dict(
            title="同一场馆，两种名字" if bad else "讲座与开馆",
            question=question,
            scope=scope,
            route="把两个名字、时间和准入人数对齐。",
            criteria="同一场馆、同一天的相反记录必须先重审。",
            points={"P1": "今天甲馆开馆。"},
            example=True,
            semantics=[
                dict(
                    point="P1",
                    names=["甲馆", "青枫楼"],
                    period="今天",
                    predicate="甲馆开馆",
                    metric="获准入内的普通读者人数",
                    metric_aliases=["普通读者准入人数", "准入人数", "准入"],
                    op=">=",
                    threshold=1,
                )
            ],
        ),
        records=[dict(kind="given", title="讲座公告", text=first)],
        reviews={"E1": [note(first, "题设：公告", "规则和当日活动均明确。")]},
        spec=dict(
            change="检验公告的条件和开馆记录。",
            vars={"A": ["Bool", "有讲座"], "B": ["Bool", "甲馆开馆"]},
            claims={
                "P1": dict(
                    goal="B",
                    back="今天甲馆开馆。",
                    premises=[
                        premise("implies(A,B)", "有讲座则甲馆开馆。", "E1"),
                        premise("A", "今天有讲座。", "E1"),
                    ],
                )
            },
        ),
        answers={"P1": dict(status="entailed", text="今天甲馆开馆。")},
        alignment="只判断今天甲馆，别名指向同一场馆。",
    )
    if bad:
        out["records"].append(dict(kind="given", title="入馆人数 · 模拟误排", text=other))
        out["reviews"]["E2"] = [
            note(other, "题设：第二份资料", "故意引入的测试错误：当成了其他场馆的统计。", "exclude")
        ]
    return out


def quantifiers():
    q = "每位学生都学过一门语言。能推出所有人学过同一门语言吗？"
    text = "每位学生都学过一门语言。"
    return dict(
        label="同一门语言？",
        caption="检查量词顺序交换造成的含义变化",
        expected="open",
        plan=dict(
            title="每人一门，还是共同一门？",
            question=q,
            points={"P1": "存在同一门语言，每位学生都学过。"},
            scope="两名学生，两种语言。",
            example=True,
        ),
        records=[dict(kind="given", title="原问题", text=text)],
        reviews={"E1": [note(text, "题设第1句", "每位学生至少学过一种，可以不同。")]},
        spec=dict(
            change="交换两个量词，寻找一组使原结论不成立的实例。",
            vars={},
            model=dict(
                domains={"Student": ["Amy", "Bo"], "Language": ["French", "German"]},
                predicates={"studies": [["Student", "Language"], "学过"]},
                general=True,
            ),
            claims={
                "P1": dict(
                    goal="exists(z,Language,forall(u,Student,studies(u,z)))",
                    intent="entailment",
                    back="存在同一门语言，每位学生都学过。",
                    premises=[
                        premise(
                            "forall(u,Student,exists(z,Language,studies(u,z)))",
                            "每人至少学过一门，可以不同。",
                            "E1",
                        )
                    ],
                )
            },
        ),
        answers={
            "P1": dict(
                status="open",
                text="推不出。若甲只学过法语，乙只学过德语，两人各学过一门，却没有共同学过的语言。",
            )
        },
        alignment="每个人学过的语言可以不同。推不出大家学过同一门，也推不出大家没学过同一门。",
    )


def english():
    q = "If the switch closes, the lamp glows. The switch closes. Does the lamp glow?"
    text = "If the switch closes, the lamp glows. The switch closes."
    return dict(
        label="The switch",
        caption="Derive a result from a stated condition",
        expected="entailed",
        plan=dict(
            title="The switch and the lamp",
            question=q,
            scope="This one switch and lamp.",
            points={"P1": "The lamp glows."},
            route="Check both the rule and the observation.",
            criteria="Both earlier sentences must remain intact.",
            example=True,
        ),
        records=[dict(kind="given", title="Given rule and observation", text=text)],
        reviews={"E1": [note(text, "First two sentences", "Both inputs are explicit.")]},
        spec=dict(
            change="Check the implication and the antecedent.",
            vars={"A": ["Bool", "the switch closes"], "B": ["Bool", "the lamp glows"]},
            claims={
                "P1": dict(
                    goal="B",
                    back="The lamp glows.",
                    premises=[
                        premise("implies(A,B)", "If the switch closes, the lamp glows.", "E1"),
                        premise("A", "The switch closes.", "E1"),
                    ],
                )
            },
        ),
        answers={"P1": dict(status="entailed", text="The lamp glows.")},
        alignment="Only the specified lamp under the given rule.",
    )


def datasets():
    return {
        "records": records(),
        "stations": station(),
        "aliases": hall(),
        "lecture": hall(False),
        "quantifiers": quantifiers(),
        "switch": english(),
    }


def execute_example(key):
    rows = datasets()
    require(key in rows, "Unknown example")
    x = rows[key]
    s = service.execute("new", payload=x["plan"], full=True)

    def step(op, body):
        nonlocal s
        s = service.execute(op, s["case_id"], dict(body, rev=s["revision"]), full=True)

    step("source", dict(records=x["records"]))
    step("review", dict(reviews=x["reviews"]))
    step("test", x["spec"])
    if s.get("accepted"):
        step("verify", dict(x["spec"], answers=x["answers"], alignment=x["alignment"]))
    if s["phase"] == "checked":
        step("publish", {"receipt": s["receipt"]})
    return s
