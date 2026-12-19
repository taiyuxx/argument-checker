# SPDX-License-Identifier: Zlib
"""Finite-world semantics, finite first- and monadic second-order expansion.
Optional second translation uses abstract Lean types instead of sampled domains.
Untrusted inputs are parsed as data; all generated identifiers are prefixed and typed.
"""

import ast
from itertools import product

from .formal_logic import NAME, Language, Term, desc, require

LEVELS = {
    "K": set(),
    "T": {"refl"},
    "D": {"serial"},
    "B": {"refl", "symm"},
    "K4": {"trans"},
    "KD45": {"serial", "trans", "euclid"},
    "S4": {"refl", "trans"},
    "S5": {"refl", "symm", "trans"},
    "ALL": {"all"},
}
WORDS = {
    "refl": "自反",
    "symm": "对称",
    "trans": "传递",
    "euclid": "欧几里得性",
    "serial": "每处至少一个后继",
    "all": "任意两世界可达",
}
OPS = set(
    "at box dia knows believes everywhere would forall exists allprop someprop same implies iff not and or True False".split()
)
TRUE = Term("Bool", "true", "True")
FALSE = Term("Bool", "false", "False")


def ident(k):
    require(
        isinstance(k, str) and NAME.fullmatch(k) and k not in OPS and not k.startswith("zzQ"),
        "use a distinct ASCII name, not an operator",
    )
    return k


def many(ts, all_):
    ts = list(ts)
    require(all(x.kind == "Bool" for x in ts), "expected propositions")
    master, other = (TRUE, FALSE) if all_ else (FALSE, TRUE)
    if other in ts:
        return other
    ts = [x for x in ts if x != master]
    if not ts:
        return master
    if len(ts) == 1:
        return ts[0]
    require(
        sum(len(a.z) for a in ts) <= 42000 and len(ts) <= 256, "split the domain or nested quantifiers"
    )
    return Term(
        "Bool",
        "(" + ("and " if all_ else "or ") + " ".join(x.z for x in ts) + ")",
        "(" + (" ∧ " if all_ else " ∨ ").join(x.lean for x in ts) + ")",
        frozenset().union(*(x.names for x in ts)),
    )


def neg(a):
    require(a.kind == "Bool", "not requires a proposition")
    if a in (TRUE, FALSE):
        return FALSE if a == TRUE else TRUE
    return Term("Bool", f"(not {a.z})", f"(¬ {a.lean})", a.names)


def implies(a, b):
    require(a.kind == b.kind == "Bool", "non-boolean implication")
    if a == TRUE:
        return b
    if a == FALSE or b == TRUE:
        return TRUE
    if b == FALSE:
        return neg(a)
    require(len(a.z) + len(b.z) < 42000, "split this conditional")
    return Term("Bool", f"(=> {a.z} {b.z})", f"({a.lean} → {b.lean})", a.names | b.names)


def named(n):
    require(isinstance(n, ast.Name), "expected a name or binder")
    return ident(n.id)


def label(k):
    return "G_" + k


class Model(Language):
    def __init__(self, variables, cfg):
        require(
            isinstance(cfg, dict)
            and not set(cfg)
            - {
                "domains",
                "predicates",
                "worlds",
                "actual",
                "relations",
                "rigid",
                "rank",
                "empty",
                "general",
            },
            "unsupported model options",
        )
        self.cfg = cfg
        self.vars = variables or {}
        self.v = {}
        self.serial = 0
        self.count = 0
        self.specs = {}
        self.symbols = {}
        self.dom = cfg.get("domains", {})
        self.pred = cfg.get("predicates", {})
        self.rels = cfg.get("relations", {})
        self.modal = "worlds" in cfg
        self.ws = cfg.get("worlds", ["here"])
        self.act = cfg.get("actual", self.ws[0] if self.ws else None)
        self.rank = cfg.get("rank", {})
        self.empty = cfg.get("empty")
        self.rigid = cfg.get("rigid", [])
        self.general = cfg.get("general", False)
        require(
            isinstance(self.general, bool) and isinstance(self.rigid, list),
            "general must be boolean; rigid must be a list",
        )
        require(
            isinstance(self.ws, list)
            and 0 < len(self.ws) <= 8
            and len(set(self.ws)) == len(self.ws)
            and self.act in self.ws,
            "specify 1..8 distinct worlds and an actual world",
        )
        require(
            all(isinstance(x, dict) for x in [self.vars, self.dom, self.pred, self.rels, self.rank]),
            "model fields must be objects",
        )
        require(self.modal or not (self.rels or self.rank or cfg.get("actual")), "name the worlds")
        require(self.dom or self.modal, "provide domains or worlds")
        self.used = set()
        self.const = {}

        def register(k):
            require(ident(k) not in self.used, "name collision: " + k)
            self.used.add(k)

        for k in self.ws:
            register(k)
        for k in self.vars:
            register(k)
            self.specs[k] = Language({k: self.vars[k]}).v[k]
        for d, values in self.dom.items():
            register(d)
            require(
                isinstance(values, list) and 1 <= len(values) <= 16,
                "each finite domain needs 1..16 names",
            )
            for k in values:
                register(k)
                self.const[k] = (d, k)
        for f, p in self.pred.items():
            register(f)
            require(
                isinstance(p, list)
                and len(p) == 2
                and isinstance(p[0], list)
                and 1 <= len(p[0]) <= 4
                and all(x in self.dom for x in p[0]),
                "declare predicate argument domains",
            )
            desc(p[1], "predicate meaning", 240)
        require(all(k in self.pred or k in self.vars for k in self.rigid), "unknown rigid name")
        for k, r in self.rels.items():
            register(k)
            require(
                isinstance(r, dict)
                and r.get("frame") in LEVELS
                and not set(r) - {"frame", "edges", "meaning"},
                "state a supported relation frame",
            )
            desc(r.get("meaning"), "relation meaning", 240)
            if "edges" in r:
                e = r["edges"]
                require(
                    not self.general
                    and set(e) == set(self.ws)
                    and all(isinstance(row, list) and set(row) <= set(self.ws) for row in e.values()),
                    "explicit edges require a fully specified finite frame",
                )
        if self.rank:
            require(
                not self.general
                and set(self.rank) == set(self.ws)
                and self.empty in ("vacuous", "false"),
                "provide a finite closest-first ranking and empty convention",
            )
            for levels in self.rank.values():
                require(
                    isinstance(levels, list) and all(isinstance(g, list) and g for g in levels),
                    "use ordered nonempty tiers",
                )
                require(
                    sorted(k for group in levels for k in group) == sorted(self.ws),
                    "partition worlds exactly once at each origin",
                )
        self.axioms = []
        self.generic = []
        self._frame()
        require(all(x != FALSE for x in self.axioms), "specified edges violate frame axioms")
        self.axioms = [x for x in self.axioms if x != TRUE]
        self.start_count = self.count

    def symbol(self, tag, kind="Bool"):
        if tag in self.symbols:
            return self.symbols[tag]
        require(len(self.symbols) < 400, "split the model into fewer predicates or worlds")
        key = "zzQ" + str(len(self.symbols) + 1)
        a = Term(kind, "v_" + key, "v_" + key, frozenset([key]))
        self.symbols[tag] = self.v[key] = a
        return a

    def _edge(self, r, w, u):
        d = self.rels[r].get("edges")
        if d is not None:
            return TRUE if u in d[w] else FALSE
        if self.rels[r]["frame"] == "ALL":
            return TRUE
        return self.symbol(r + "[" + w + " → " + u + "]")

    def _frame(self):
        for k, r in self.rels.items():
            rel = label(k)
            props = LEVELS[r["frame"]]

            def edge(a, b):
                return self._edge(k, a, b)

            def rule(form):
                self.generic.append(form)

            if "all" in props:
                rule(f"∀ x y, {rel} x y")
            if "refl" in props:
                rule(f"∀ x, {rel} x x")
                for w in self.ws:
                    self.axioms.append(edge(w, w))
            if "serial" in props:
                rule(f"∀ x, ∃ y, {rel} x y")
                for w in self.ws:
                    self.axioms.append(many((edge(w, u) for u in self.ws), False))
            if "symm" in props:
                rule(f"∀ x y, {rel} x y → {rel} y x")
                for x, y in product(self.ws, repeat=2):
                    if x != y:
                        self.axioms.append(implies(edge(x, y), edge(y, x)))
            for kind in ("trans", "euclid"):
                if kind not in props:
                    continue
                if kind == "trans":
                    rule(f"∀ x y z, {rel} x y → {rel} y z → {rel} x z")
                else:
                    rule(f"∀ x y z, {rel} x y → {rel} x z → {rel} y z")
                for x, y, z in product(self.ws, repeat=3):
                    a, b = (edge(y, z), edge(x, z)) if kind == "trans" else (edge(x, z), edge(y, z))
                    if b not in (a, edge(x, y)):
                        self.axioms.append(implies(many([edge(x, y), a], True), b))
        require(len(self.axioms) <= 220, "reduce the finite frame search size")

    def expr(self, src):
        try:
            expr = ast.parse(desc(src, "formula", 750), mode="eval").body
        except (SyntaxError, RecursionError) as e:
            raise ValueError("malformed expression") from e
        require(len(list(ast.walk(expr))) <= 170 and "#" not in src, "split this expression")
        return expr

    def prop(self, src):
        self.count = 0
        out = self.travel(self.expr(src), self.act, {}, False)
        require(out.kind == "Bool" and len(out.z) <= 35000, "expected a bounded proposition")
        return out

    def _generic(self, src):
        return self.travel(self.expr(src), "actual", {}, True).lean

    def travel(self, n, world, env, g):
        self.count += 1
        require(self.count <= 7200, "split this formula; finite expansion budget exceeded")

        def walk(x, w=world, e=env):
            return self.travel(x, w, e, g)

        def virtual(s):
            return Term("Bool", "~", "(" + s + ")")

        def obj(x):
            k = named(x)
            if k in env:
                require(env[k][0] == "obj", "object variable required")
                return env[k][1:]
            require(not self.general and k in self.const, "use a bound individual here")
            return self.const[k]

        if isinstance(n, ast.Name):
            k = n.id
            require(k in self.specs, "undeclared variable " + k)
            if self.specs[k].kind != "Bool":
                self.v[k] = self.specs[k]
                return self.specs[k]
            var = self.modal and k not in self.rigid
            if g:
                return virtual(label(k) + (" " + world if var else ""))
            return self.symbol(k + ("@" + world if var else ""))
        if (
            isinstance(n, (ast.Compare, ast.BinOp))
            or isinstance(n, ast.UnaryOp)
            and isinstance(n.op, ast.USub)
        ):
            require(
                not any(
                    isinstance(a, ast.Name)
                    and (a.id not in self.specs or self.specs[a.id].kind == "Bool")
                    for a in ast.walk(n)
                ),
                "numbers are rigid; comparisons need named integers",
            )
            self.v.update({k: v for k, v in self.specs.items() if v.kind != "Bool"})
            return Language.parse(self, n)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not):
            return neg(walk(n.operand))
        if isinstance(n, ast.BoolOp):
            return many([walk(a) for a in n.values], isinstance(n.op, ast.And))
        require(
            isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and not n.keywords,
            "unsupported expression",
        )
        op = n.func.id
        args = n.args
        if op in ("implies", "iff") and len(args) == 2:
            a, b = map(walk, args)
            if op == "implies":
                return implies(a, b)
            if g:
                return virtual(a.lean + " ↔ " + b.lean)
            return many([implies(a, b), implies(b, a)], True)
        if op in ("forall", "exists", "allprop", "someprop") and len(args) == 3:
            key, d = named(args[0]), named(args[1])
            require(
                key not in self.used and key not in env and d in self.dom,
                "quantifier needs a fresh binder and declared domain",
            )
            every = op in ("forall", "allprop")
            property_ = op.endswith("prop")
            if g:
                v = "b_" + key
                kind = "prop" if property_ else "obj"
                y = walk(args[2], world, {**env, key: (kind, d, v)})
                return virtual(
                    ("∀" if every else "∃")
                    + " ("
                    + v
                    + " : D_"
                    + d
                    + (" → Prop" if property_ else "")
                    + "), "
                    + y.lean
                )
            if not property_:
                return many(
                    (walk(args[2], world, {**env, key: ("obj", d, o)}) for o in self.dom[d]), every
                )
            require(
                len(self.dom[d]) <= 7, "allprop/someprop: reduce the witness set or split the claim"
            )
            parts = []
            for vals in product((FALSE, TRUE), repeat=len(self.dom[d])):
                mapping = dict(zip(self.dom[d], vals))
                parts.append(walk(args[2], world, {**env, key: ("prop", d, mapping)}))
            return many(parts, every)
        if op == "same" and len(args) == 2:
            a, b = map(obj, args)
            require(a[0] == b[0], "different domains")
            return virtual(a[1] + " = " + b[1]) if g else TRUE if a == b else FALSE
        if op in self.pred:
            terms = list(map(obj, args))
            require([p[0] for p in terms] == self.pred[op][0], "wrong predicate argument types")
            flex = self.modal and op not in self.rigid
            if g:
                return virtual(
                    " ".join([label(op)] + ([world] if flex else []) + [p[1] for p in terms])
                )
            return self.symbol(
                op + "(" + ",".join(p[1] for p in terms) + ")" + ("@" + world if flex else "")
            )
        if op in env and len(args) == 1:
            item = env[op]
            item2 = obj(args[0])
            require(item[0] == "prop" and item[1] == item2[0], "property applied outside its domain")
            return virtual(item[2] + " " + item2[1]) if g else item[2][item2[1]]
        require(self.modal, "specify worlds or use only declared predicates")
        if op == "at" and len(args) == 2:
            w = named(args[0])
            require(not self.general and w in self.ws, "at needs a fixed world")
            return walk(args[1], w)
        if op == "everywhere" and len(args) == 1:
            if not g:
                return many([walk(args[0], u) for u in self.ws], True)
            self.serial += 1
            v = "s" + str(self.serial)
            return virtual("∀ " + v + " : World, " + walk(args[0], v).lean)
        if op in ("box", "dia", "knows", "believes") and len(args) == 2:
            r = named(args[0])
            require(r in self.rels, "missing relation: " + r)
            frame = LEVELS[self.rels[r]["frame"]]
            if op == "knows":
                require(
                    frame & {"all", "refl"},
                    "knows requires factivity; otherwise use box with an explicit frame",
                )
            if op == "believes":
                require(
                    frame & {"all", "refl", "serial"},
                    "believes requires a serial relation; otherwise use box",
                )
            if g:
                self.serial += 1
                v = "s" + str(self.serial)
                body = walk(args[1], v).lean
                return virtual(
                    ("∃" if op == "dia" else "∀")
                    + " "
                    + v
                    + " : World, "
                    + label(r)
                    + " "
                    + world
                    + " "
                    + v
                    + (" ∧ " if op == "dia" else " → ")
                    + body
                )
            pieces = []
            for u in self.ws:
                accessible = self._edge(r, world, u)
                value = walk(args[1], u)
                pieces.append(
                    many([accessible, value], True) if op == "dia" else implies(accessible, value)
                )
            return many(pieces, op != "dia")
        if op == "would" and len(args) == 2:
            require(
                not g and self.rank, "would requires a complete ranking and explicit empty convention"
            )
            earlier = FALSE
            checks = []
            for level in self.rank[world]:
                hits = []
                for u in level:
                    here = walk(args[0], u)
                    hits.append(here)
                    checks.append(implies(many([neg(earlier), here], True), walk(args[1], u)))
                earlier = many([earlier, *hits], False)
            if self.empty == "false":
                checks.append(earlier)
            return many(checks, True)
        raise ValueError("unknown operator or arity " + op)

    def record(self, pre, goal, rr):
        if self.general:
            self.count = 0
            self.serial = 0
            args = []
            for d in self.dom:
                args += ["(D_" + d + " : Type)", "(nonempty_" + d + " : D_" + d + ")"]
            if self.modal:
                args += ["(World : Type)", "(actual : World)"]
            for k, t in self.specs.items():
                if t.kind != "Bool":
                    args.append("(" + t.lean + " : " + t.kind + ")")
                else:
                    args.append(
                        "("
                        + label(k)
                        + " : "
                        + ("World → " if self.modal and k not in self.rigid else "")
                        + "Prop)"
                    )
            for n, (kinds, _) in self.pred.items():
                args.append(
                    "("
                    + label(n)
                    + " : "
                    + ("World → " if self.modal and n not in self.rigid else "")
                    + " → ".join("D_" + d for d in kinds)
                    + " → Prop)"
                )
            for k in self.rels:
                args.append("(" + label(k) + " : World → World → Prop)")
            rr["universal"] = {
                "args": args,
                "hyps": self.generic + [self._generic(x) for x in pre],
                "target": self._generic(goal),
            }
        rr["legend"] = {
            next(iter(t.names)): tag
            for tag, t in self.symbols.items()
            if t.z + " " in rr.get("script", "")
        }
        return rr

    def describe(self):
        parts = []
        if self.general:
            parts.append("有限实例用于寻找反例；一般结论另由 Lean 在任意非空论域上验证")
        prefix = "测试范围" if self.general else "限定范围"
        for k, vals in self.dom.items():
            parts.append(prefix + " " + k + "：" + "、".join(vals))
        for k, v in self.pred.items():
            parts.append(k + "（" + "、".join(v[0]) + "）：" + v[1])
        if self.modal:
            parts.append(prefix + "：" + "、".join(self.ws) + "。起点 " + self.act)
            for k, d in self.rels.items():
                traits = "、".join(WORDS[n] for n in sorted(LEVELS[d["frame"]])) or "不预加可达条件"
                parts.append(k + " 表示" + d["meaning"] + "，" + d["frame"] + "：" + traits)
                if "edges" in d:
                    parts.extend(
                        "从 " + w + " 可到 " + ("、".join(v) if v else "无可达情形")
                        for w, v in d["edges"].items()
                    )
            if self.rank:
                parts.extend(
                    "从 " + k + " 看，由近到远：" + "；".join("、".join(g) for g in groups)
                    for k, groups in self.rank.items()
                )
                parts.append(
                    "没有前件成立的情形时，条件句按约定取" + ("真" if self.empty == "vacuous" else "假")
                )
            parts.append(
                "各情形采用同一对象范围，整数变量固定。额外固定：" + ("、".join(self.rigid) or "无")
            )
        return parts
