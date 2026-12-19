# SPDX-License-Identifier: Zlib
"""Conservative independent checks on bindings and polarity, not a universal language judge."""

import ast
import re

from . import formal_grounding as grounding
from .formal_basis import norm
from .formal_logic import require


def canon(text):
    return re.sub(r"[\s“”「」《》‘’、，,。．.？！?！:：;；]+", "", norm(text))


def syntax(src):
    return ast.parse(src.strip(), mode="eval").body


def name(node):
    return node.func.id if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) else ""


def incident(t):
    polarity = True
    while isinstance(t, ast.UnaryOp) and isinstance(t.op, ast.Not):
        polarity = not polarity
        t = t.operand
    return t, polarity


def signed(t):
    n, sign = incident(t)
    return ast.dump(n, include_attributes=False), sign


def positive(text):
    return not re.search(r"(?:不|无|未|没有|不是|并非|否认|不可能|不成立|不为真|为假)", text)


NEG = r"(?:并没有|尚未|还没有|仍未|未被|没有被|不会被|并非|没有|不会|并未|并不|并无|并没|不是|未曾|不曾|没能|未能|不能|不|未|没|非)"
MOD = r"(?:就会|就能|才会|才能|方可|已经|现已|将被|已经被|会被|必然|将会|正在|确实|肯定|就|才|都|已|会|将|也|便|仍然|能|要|了)?"


def variants(key):
    yield key
    if len(key) > 2 and re.match(r"^(?:取消|暂停|延迟|结束|终止|通过|举行|启动|开启|关闭)", key):
        yield key[2:] + key[:2]


def forms(key, negative):
    yield (NEG if negative else "") + re.escape(key)
    for i in range(1, len(key)):
        yield re.escape(key[:i]) + (NEG if negative else MOD) + re.escape(key[i:])


def locate(text, label):
    key = canon(label)
    for k in variants(key):
        if k in text:
            return text.index(k)
        for part in forms(k, False):
            match = re.search(part, text)
            if match:
                return match.start()
    return -1


def conditional_clause(t):
    return re.search(
        r"如果|若|只要|只有|假如|一旦|除非|前提下|蕴含|则|⇒|→|假设|倘若|若是|provided that|\bif\b|\bonly when\b",
        t,
        re.I,
    )


def polarities(text, label):
    """Match a scoped assertion, not mentions within a conditional, uncertainty or a question."""
    vals = set()
    key = canon(label)
    if not key or len(key) > 100:
        return vals
    for item in re.split(r"[。；;！？!?\n]", text):
        if conditional_clause(item) or re.search(
            r"无法|能否|是否|不能断言|不代表|不能说明|并非必然|未必|即使|可能|未知|尚未证明|无法判断|没有证据|不能说|没有找到|未发现",
            item,
        ):
            continue
        plain = norm(item)
        item = canon(item)
        if not item:
            continue
        if len(key) == 1:
            if re.fullmatch(
                "(?:故|所以|因此|可知|由此可知|可得)?" + re.escape(key) + "(?:成立|为真|是真|是对的)?",
                item,
            ):
                vals.add(True)
            elif re.fullmatch(
                "(?:故|所以|因此|可知|由此可知|可得)?(?:非"
                + re.escape(key)
                + "|"
                + re.escape(key)
                + "(?:不成立|为假|错误))",
                item,
            ):
                vals.add(False)
            continue
        if not positive(key):
            if key in item:
                vals.add(True)
            continue
        for k in variants(key):
            if any(re.search(p, item) for p in forms(k, True)) or re.search(
                re.escape(k) + r"(?:为假|不成立|错误|不属实)", item
            ):
                vals.add(False)
            elif re.search(r"\b(?:not|never|no)\s+" + re.escape(norm(label)) + r"\b", plain):
                vals.add(False)
            elif locate(item, k) >= 0:
                vals.add(True)
    return vals


def relationship(text, left, right):
    """Recognize direct sufficient/necessary condition constructions with known labels."""
    lhs, rhs = canon(left), canon(right)
    if not lhs or not rhs or lhs == rhs or lhs in rhs or rhs in lhs:
        return set()
    found = set()
    for clause in re.split(r"[。；;！？!?\n]", norm(text)):
        u = canon(clause)
        if re.search(r"不是|并非|未必|不意味着|不代表|不一定|不能|无法", u):
            continue
        for first, second, value in ((lhs, rhs, True), (rhs, lhs, False)):
            a = locate(u, first)
            b = locate(u, second)
            if not 0 <= a < b:
                continue
            start = u[:a]
            mid = u[a + len(first) : b]
            if ("只有" in start or "唯有" in start) and re.search("才|方可", u[a + len(first) :]):
                found.add(not value)
            elif re.search(r"(?:onlyif|需要|取决于|以.+为前提|requires)", mid):
                found.add(value)
            elif mid.endswith("if") or start.endswith("onlyif"):
                found.add(not value)
            elif start.endswith("if") or "只要" in start:
                found.add(value)
            elif "必要条件" in u[b + len(second) :] and "充分" not in u:
                found.add(not value)
            elif (
                any(z in start for z in ("若", "如果", "假如", "只要"))
                or any(z in mid for z in ("蕴含", "推出", "那么", "则", "就", "→"))
                or "充分条件" in u[b + len(second) :]
            ):
                found.add(value)
    return found


def quant_order(node, text):
    order = name(node)
    if order not in ("forall", "exists") or len(node.args) != 3:
        return
    inner = node.args[2]
    if (order, name(inner)) not in (("forall", "exists"), ("exists", "forall")):
        return
    # Only for the canonical relation shape R(x,y) with a single positive statement.
    if len(inner.args) != 3 or not isinstance(inner.args[2], ast.Call) or len(inner.args[2].args) != 2:
        return
    if re.search("能否|是否|如果|并非|无法|不一定|不意味着|不是|推不出|不能|若|不代表", text):
        return
    z = canon(text)
    # The shared-witness cue does not depend on the classifier for a book, course, route, etc.
    shared = bool(
        re.search(
            r"(?:同一(?!性)|共同的?一|所有人共同|大家共同|同样的一|同一个|同一位|相同的|每人共有|共同拥有|所有.+共有)",
            z,
        )
        or re.search(
            r"\b(?:the same|one shared|one common|one and the same|a single shared)\b", text, re.I
        )
    )
    individual = bool(
        re.search(
            r"(?:各自|分别|可以不同|可以因人而异|未必相同|不必相同|无须相同|不要求相同|不要求是同一|不必是同一|各有|各有各的|不需要是同一|各不相同|不一定相同)",
            z,
        )
        or re.search(
            r"\b(?:may differ|need not be the same|possibly different|their own)\b", text, re.I
        )
    )
    require(
        not (order == "forall" and shared and not individual),
        "shared witness substituted for individual witnesses",
    )
    require(
        not (order == "exists" and individual and not shared),
        "individual witnesses substituted for a shared witness",
    )


def numeric_order(t, vars, text, *, also=()):
    if not (
        isinstance(t, ast.Compare)
        and isinstance(t.left, ast.Name)
        and isinstance(t.comparators[0], ast.Constant)
    ):
        return
    k = t.left.id
    if k not in vars or re.search("若|假如|能否|是否|无法|不代表|未必|不一定", text):
        return
    label = canon(vars[k][1])
    number = t.comparators[0].value
    if not label:
        return
    operators = {
        "至少": ">=",
        "不少于": ">=",
        "至多": "<=",
        "最多": "<=",
        "不超过": "<=",
        "超过": ">",
        "大于": ">",
        "低于": "<",
        "小于": "<",
        "等于": "==",
        "为": "==",
        "是": "==",
    }
    expected = {ast.GtE: ">=", ast.Gt: ">", ast.Eq: "==", ast.Lt: "<", ast.LtE: "<=", ast.NotEq: "!="}[
        type(t.ops[0])
    ]
    for m in re.finditer(
        re.escape(label)
        + r"(?:应|将|一定|必然)?(至少|不少于|至多|最多|不超过|超过|大于|低于|小于|等于|为|是)(?:为|有)?(\d+)%?(?![\d.])",
        norm(text).replace(" ", ""),
    ):
        present = (operators[m[1]], int(m[2]))
        accepted = {(expected, number)}
        for h in also:
            n = syntax(h["expr"])
            if (
                isinstance(n, ast.Compare)
                and isinstance(n.left, ast.Name)
                and n.left.id == k
                and isinstance(n.comparators[0], ast.Constant)
            ):
                accepted.add(
                    (
                        {
                            ast.GtE: ">=",
                            ast.Gt: ">",
                            ast.Eq: "==",
                            ast.Lt: "<",
                            ast.LtE: "<=",
                            ast.NotEq: "!=",
                        }[type(n.ops[0])],
                        n.comparators[0].value,
                    )
                )
        require(present in accepted, "number or comparison changed for " + label)


def describe(src, vars, cfg):
    """Mechanical reading separate from the author's wording."""

    def go(t):
        if isinstance(t, ast.Name):
            return str(vars[t.id][1]) if t.id in vars else t.id
        if isinstance(t, ast.Constant):
            return str(t.value)
        if isinstance(t, ast.UnaryOp):
            return ("并非" if isinstance(t.op, ast.Not) else "负") + "（" + go(t.operand) + "）"
        if isinstance(t, ast.BoolOp):
            return (
                "（"
                + (" 且 " if isinstance(t.op, ast.And) else " 或 ").join(go(a) for a in t.values)
                + "）"
            )
        if isinstance(t, ast.Compare):
            return (
                go(t.left)
                + {
                    ast.Eq: "等于",
                    ast.NotEq: "不等于",
                    ast.Lt: "小于",
                    ast.Gt: "大于",
                    ast.GtE: "不少于",
                    ast.LtE: "不超过",
                }[type(t.ops[0])]
                + go(t.comparators[0])
            )
        if isinstance(t, ast.BinOp):
            return (
                "（"
                + go(t.left)
                + {ast.Sub: "减", ast.Add: "加", ast.Mult: "乘"}[type(t.op)]
                + go(t.right)
                + "）"
            )
        op = name(t)
        args = [go(x) for x in t.args]
        if op == "implies":
            return "如果（" + args[0] + "），那么（" + args[1] + "）"
        if op == "iff":
            return "（" + args[0] + "）当且仅当（" + args[1] + "）"
        if op == "same":
            return args[0] + "与" + args[1] + "是同一对象"
        if op in ("allprop", "someprop", "forall", "exists"):
            verb = {
                "allprop": "对每种性质",
                "someprop": "存在一种性质",
                "forall": "对每个",
                "exists": "存在一个",
            }[op]
            return verb + args[0] + "（" + args[1] + "），" + args[2]
        if op == "would":
            return "在最接近且满足（" + args[0] + "）的情形中，（" + args[1] + "）成立"
        if op in ("at", "box", "dia", "knows", "believes"):
            return (
                {"at": "在", "box": "必然", "dia": "可能", "knows": "知道", "believes": "相信"}[op]
                + "〔"
                + args[0]
                + "〕（"
                + args[1]
                + "）"
            )
        if op == "everywhere":
            return "所有情形中（" + args[0] + "）"
        label = cfg.get("predicates", {}).get(op, [None, op])[1]
        return label + "（" + "，".join(args) + "）"

    return go(syntax(src))


def operator_scope(node, text, variables):
    """Where ordinary wording commits to a scope, compare both operator and negation."""
    inner, outer_sign = incident(node)
    typ = name(inner)
    if typ not in ("knows", "believes", "dia", "box") or len(inner.args) != 2:
        return
    claim, inside = incident(inner.args[1])
    if not isinstance(claim, ast.Name):
        return
    label = variables[claim.id][1]
    clause = norm(text)
    if re.search(r"是否|能否|而不是|未必|不一定|并非所有|[?？]|如果|假设|假如|除非", clause):
        return
    if typ in ("knows", "believes"):
        found = list(re.finditer(r"(不|未|并不|并非|没有)?(知道|相信|确信|知晓)", clause))
        if len(found) != 1:
            return
        m = found[0]
        expected = "knows" if m[2] in ("知道", "知晓") else "believes"
        require(typ == expected, "knowledge and belief were exchanged")
        require(outer_sign == (not bool(m[1])), "negation moved across knowledge or belief")
        require(
            (not inside) not in polarities(clause[m.end() :], label),
            "polarity of the embedded proposition changed",
        )
    elif outer_sign:
        if re.search(r"不可能|无可能|不是必然|并非必然|未必能|不必然", clause):
            return
        nec = bool(re.search(r"必然|必定|一定会|所有可能|每个可能|\bnecessarily\b", clause))
        poss = bool(re.search(r"可能|或许|也许|\bpossibly\b", clause)) and not re.search(
            "所有可能|每个可能", clause
        )
        if nec != poss:
            require((typ == "box") == nec, "possibility and necessity were exchanged")


def validate_goal(goal, back, point, variables, model):
    node = syntax(goal)
    atom, pos = incident(node)
    operator_scope(node, back, variables)
    if isinstance(atom, ast.Name):
        label = variables[atom.id][1]
        for source in (back, point):
            if not source or re.search("如果|假如|则|但|条件下|推出|若|是否|能否|可能|假设", source):
                continue
            require(
                (not pos) not in polarities(source, label),
                "goal disagrees with the confirmed sentence or translation",
            )
    if name(atom) == "implies" and pos and all(isinstance(t, ast.Name) for t in atom.args):
        a, b = [variables[t.id][1] for t in atom.args]
        for item in (back, point):
            require(
                relationship(item, a, b) != {False}, "necessary and sufficient conditions interchanged"
            )
    if pos:
        quant_order(atom, back)
        numeric_order(atom, variables, back)
    return describe(goal, variables, model or {})


def validate_basis(s, tag, goal, premises, variables, model, intent):
    target = syntax(goal)
    for h in premises:
        n = syntax(h["expr"])
        ref = h["refs"]
        if any(k.startswith("P") or k.startswith("S") for k in ref):
            require(len(ref) == 1, "do not mix a derived step with fresh sources")
        # An answer cannot be offered as an unproved input to its own proof.
        require(
            signed(n)[0] != signed(target)[0] or (intent == "entailment" and not ref),
            "target or its negation supplied as a premise; use direct evidence or a genuinely different premise",
        )
        linked = [
            (s["evidence"][k], r)
            for k in ref
            if k in s["evidence"]
            for r in s["evidence"][k]["reviews"]
            if r["point"] == tag and r["role"] in ("supports", "against")
        ]
        linked = grounding.bind(s, tag, h, n, variables, linked)
        if name(n) == "implies" and all(isinstance(x, ast.Name) for x in n.args):
            a, b = (variables[t.id][1] for t in n.args)
            for _, r in linked:
                require(
                    relationship(r["quote"], a, b) != {False},
                    "conditional direction reversed in evidence",
                )
            require(
                relationship(h["reason"], a, b) != {False}, "conditional direction reversed in premise"
            )
        operator_scope(n, h["reason"], variables)
        root, pos = incident(n)
        if isinstance(root, ast.Name):
            label = variables[root.id][1]
            require(
                polarities(h["reason"], label) != {not pos},
                "assumed direction and stated reason disagree",
            )
            if linked:
                phrases = [v["quote"] for _, v in linked]
                term = h.get("source_phrase", label)
                require(
                    any(locate(canon(q), term) >= 0 or pos in polarities(q, term) for q in phrases),
                    "missing source anchor for "
                    + label
                    + "; check the quote or give exact source_phrase for translation",
                )
        if h.get("source_phrase"):
            require(
                any(h["source_phrase"] in v["quote"] for _, v in linked),
                "cross-language anchor absent from quoted evidence",
            )
        for e, r in linked:
            quote = r["quote"]
            if isinstance(root, ast.Name):
                meaning = variables[root.id][1]
                spans = [k for k in re.split(r"[。；;!?！？\n]|(?<=\.)\s+", quote) if k.strip()]
                if spans and all(conditional_clause(k) for k in spans):
                    require(
                        not (
                            len(canon(meaning)) > 1
                            and locate(canon(quote), meaning) >= 0
                            and not conditional_clause(meaning)
                        ),
                        "a conditional alone does not assert its antecedent or consequent",
                    )
                require(
                    polarities(quote, meaning) != {not pos}, "premise polarity conflicts with source"
                )
                if re.search(
                    r"未找到|没有找到|查不到|没有证据|缺少证据|未能证明|尚未证明|no evidence|insufficient evidence",
                    quote,
                    re.I,
                ):
                    require(
                        re.search(r"证据|未找到|检索|尚未|无法|evidence|unknown", meaning, re.I),
                        "absence of evidence is not a negative fact",
                    )
            if pos:
                quant_order(root, quote)
                numeric_order(root, variables, quote)
        h["reading"] = describe(h["expr"], variables, model or {})


# Open or missing evidence supports an uncertainty statement, not an arbitrary
# affirmative sentence decorated with "pending" by the presentation layer.
UNRESOLVED = re.compile(
    r"无法|不知道|不清楚|不一定|尚不能|证据不够|不能确定|判定不了|没法|不得而知|未必|未知|难以|不确定|尚未|不能|未必|不必然|不能够|未能|不可|不一定|推不出|不足|难以|未知|缺少|缺乏|未决|仍需|不清楚|未给|还需|缺失|待查|尚无|还不[能清]|不明确|未说明|不蕴含|不意味着|没有足够|未提供|不代表|还不知道|无法确认|\b(?:unknown|cannot|can.not|not enough|not established|insufficient|unclear|inconclusive|does not follow|undetermined|can.t conclude)\b",
    re.I,
)
ASSERT = re.compile(
    r"(?:(?:可以|足以|可|能|已经|显然|由此|据此|因此|所以|必然|肯定)(?:推断|推出|认定|断言|断定|确认|确定|证实|证明|得出)|必然为真|一定能|足以表明|已经成立|证实了|证明了|therefore (?:it |we )?(?:can|must|is)|we (?:conclude|can conclude))",
    re.I,
)


def exact_statements(text, label):
    """Exact assertions only. Exclude questions, quotations, other times, and conditionals."""
    k = canon(label)
    if not 2 <= len(k) <= 48 or not positive(k) or conditional_clause(k):
        return set()
    literals = set()
    for raw in re.split(r"[。！!；;\n]|[.](?=\s|$)", text):
        if not raw.strip() or len(raw) > 140 or re.search(r'[?"“”「」？]', raw):
            continue
        val = re.sub(
            r"^(?:今天|当天|现在|当前|实际观察|现场记录|实测结果|实际情况|实际|观察结果|现场|结果显示|依据是|目前|最终|事实是|结果为)+",
            "",
            canon(raw),
        )
        if not val or len(val) > len(k) + 6:
            continue
        for term in variants(k):
            if any(re.fullmatch(pattern, val) for pattern in forms(term, True)):
                literals.add(False)
            elif any(re.fullmatch(pattern, val) for pattern in forms(term, False)):
                literals.add(True)
    return literals


def check_comparative(c, text):
    """Direction of ordinary explicit comparatives, relative to the stated subject."""
    back = norm(c["back"])
    match = re.fullmatch(
        r"(.{1,32}?)比(.{1,32}?)(?:还|更加|更|要|较)?(快|慢|长|短|多|少|大|小|高|低|早|晚)[了。.!！ ]*",
        back,
    )
    if not match:
        return
    left, right, word = match.groups()
    pairs = {"快": "慢", "长": "短", "多": "少", "大": "小", "高": "低", "早": "晚"}
    invert = {**pairs, **{b: a for a, b in pairs.items()}}
    for sentence in re.split(r"[，,。！!；;\n]", norm(text)):
        if conditional_clause(sentence) or re.search(r"是否|可能|未必|不一定|[?？]", sentence):
            continue
        for subject, opponent, normal in [(left, right, True), (right, left, False)]:
            pattern = (
                re.escape(subject)
                + r"(?:的)?(用时|耗时|时长)?(?:比"
                + re.escape(opponent)
                + r")?(没有|并未|并没有|不是|并非|未|不)?(?:反而|其实|确实|才是|还|要|较|更|更加|了)*(快|慢|长|短|多|少|大|小|高|低|早|晚)"
            )
            for m in re.finditer(pattern, sentence):
                term = m[3]
                if m[1] and word in ("快", "慢") and term in ("长", "短"):
                    term = "慢" if term == "长" else "快"
                if term not in (word, invert[word]):
                    continue
                same = (term == word) == normal
                if m[2] and not same:
                    continue  # "not slower" might mean equality
                if m[2]:
                    same = not same
                require(
                    same == (c["z"]["status"] == "entailed"),
                    "comparative direction disagrees with proof",
                )


def check_unresolved(c, variables, text, *, main=True):
    if main:
        require(
            UNRESOLVED.search(text) is not None,
            "use a clear unresolved answer or {{结论}}; do not imply an outcome",
        )
    label = canon(c.get("back", "")).rstrip("?")
    for part in re.split(r"[。！？!?；;，,\n]", norm(text)):
        clause = part.strip()
        if not clause:
            continue
        for m in ASSERT.finditer(clause):
            pre = clause[: m.start()]
            require(
                bool(
                    re.search(
                        r"不|未|无法|并非|没有|无从|缺少|不足|难以|尚无|不可|是否|反例|not |cannot ",
                        pre[-14:],
                        re.I,
                    )
                )
                or bool(re.search(r"无法|未必|不能|不足|不一定", clause[m.end() : m.end() + 6])),
                "unsupported assertion despite missing or open evidence",
            )
        if (
            UNRESOLVED.search(clause)
            or conditional_clause(clause)
            or re.search(r"假设|比如|例如|是否|可能|可以是|符合|反例", clause)
        ):
            continue
        simple = re.sub(
            r"^(?:所以|因此|然而|但是|故|据此|结论是|由此可见|可见|于是|但|事实上|实际)+",
            "",
            canon(clause),
        )
        require(not (label and simple == label), "the unresolved proposition was stated as a fact")
        if c.get("goal") not in ("gap", "observation", None):
            n, _ = incident(syntax(c["goal"]))
            if isinstance(n, ast.Name) and n.id in variables:
                known = polarities(simple, variables[n.id][1])
                require(not known, "positive or negative fact asserted for an unresolved proposition")
        if re.match(
            r"^(?:所以|因此|故|可见|由此可见|结论是|答案是|综上|进而|据此)", clause
        ) and re.search(r"已|是|为|必|能|会|成立|仅有|可以", clause):
            raise ValueError("conclusion exceeds the available evidence")


def text_check(c, variables, text):
    status = c["z"]["status"]
    g = c["goal"]
    if status in ("open", "gap"):
        check_unresolved(c, variables, text)
        for part in re.split(r"[。！？!?；;\n]", text):
            for hit in re.finditer(
                r"已(?:经)?(?:被)?证明|(?:必然|一定|肯定|绝对)(?:成立|没有|不会|不是|发生|不存在|是|为真)|证明了这一结论|事实证明|足以证明|definitely true|necessarily true",
                part,
                re.I,
            ):
                prefix = part[: hit.start()].split("，")[-1]
                require(
                    re.search(
                        r"(无法|并非|不是|未能|不足以|并不|不能|尚未|未必|不表示|不等于|不代表|没有|并没有|不意味着|还不能|不够|缺乏|并无|难以|不足|未|不)(?:[\u4e00-\u9fff]{0,14})$",
                        prefix,
                    ),
                    "unresolved item asserted as a certainty",
                )
            require(
                not re.search(
                    r"(?:所以|由此可见|因此|可断定|证明了|说明)(?!不能|无法|并不能|还不能)(?:[^。！？；，\n]{0,14})(?:不存在|一定没|确实没|肯定不|从未|必定)",
                    part,
                ),
                "absence of evidence is not proof of absence",
            )
        return
    node = syntax(g)
    atom, pos = incident(node)
    truth = pos == (status == "entailed")
    if isinstance(atom, ast.Compare):
        check_comparative(c, text)
    if status == "refuted":
        original = canon(c.get("back", ""))
        for part in re.split(r"[。！？!?\n;；]", text):
            if not part.strip() or conditional_clause(part):
                continue
            raw = re.sub(
                r"^(?:可以确认|因此|所以|可见|故|由此可见|结论是|确实|事实上)+", "", canon(part)
            )
            require(not original or raw != original, "refuted target restated as true")
    if isinstance(atom, ast.Name):
        label = variables[atom.id][1]
        known = polarities(text, label)
        require((not truth) not in known, "answer reverses the checked polarity of " + label)
        require(
            truth in known
            or (truth and canon(label) == canon(text))
            or (not truth and canon(text) == canon(label) + "不成立"),
            "cannot align atomic verdict; use the declared predicate or {{结论}}",
        )
    if truth and name(atom) == "implies" and all(isinstance(x, ast.Name) for x in atom.args):
        a, b = (variables[t.id][1] for t in atom.args)
        require(relationship(text, a, b) != {False}, "answer reverses the conditional")
        require(not (len(canon(b)) > 1 and canon(text) == canon(b)), "condition dropped")
    if status == "entailed":
        operator_scope(node, text.split("。")[0], variables)
    if truth:
        numeric_order(atom, variables, text, also=c["premises"])
        if name(atom) in ("forall", "exists"):
            quant_order(atom, text.split("。")[0])
