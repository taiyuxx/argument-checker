# SPDX-License-Identifier: Zlib
"""One typed language for solver and kernel. Never evaluate supplied code."""

import ast
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path


def solver(name):
    """Use a configured executable or one on PATH. No installation or shell commands."""
    filename = name + (".exe" if os.name == "nt" else "")
    root = Path(__file__).resolve().parents[1]
    specific = os.getenv("FLP_" + name.upper())
    if specific:
        p = Path(specific).expanduser()
        return p.resolve() if p.is_absolute() else root / "invalid-relative-path" / filename
    path = shutil.which(filename)
    if path and Path(path).resolve().parent != Path.cwd():
        return Path(path).resolve()
    return root / "missing-solver" / filename


LEAN = solver("lean")
Z3 = solver("z3")
NAME = re.compile(r"[a-zA-Z][a-zA-Z0-9_]{0,39}")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def desc(x, label="text", n=3500):
    require(
        isinstance(x, str)
        and 0 < len(x.strip()) <= n
        and not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", x),
        label + " required, invalid or too long",
    )
    return x.strip()


@dataclass(frozen=True)
class Term:
    kind: str
    z: str
    lean: str
    names: frozenset = frozenset()


class Language:
    def __init__(self, variables):
        require(isinstance(variables, dict) and 1 <= len(variables) <= 60, "declare 1..60 variables")
        self.v = {}
        for k, x in variables.items():
            require(
                NAME.fullmatch(k)
                and k not in ("and", "or", "not", "implies", "iff", "True", "False")
                and isinstance(x, list)
                and len(x) == 2
                and x[0] in ("Int", "Nat", "Bool"),
                "bad variable declaration",
            )
            desc(x[1], "meaning", 500)
            self.v[k] = Term(x[0], "v_" + k, "v_" + k, frozenset([k]))

    def prop(self, code):
        code = desc(code, "formula", 700)
        try:
            n = ast.parse(code, mode="eval")
        except (SyntaxError, RecursionError) as e:
            raise ValueError("invalid formula") from e
        require(len(list(ast.walk(n))) <= 150 and "#" not in code, "simplify formula")
        p = self.parse(n.body)
        require(p.kind == "Bool" and p.names, "expected a proposition referencing a variable")
        return p

    def parse(self, n):
        if isinstance(n, ast.Name):
            require(n.id in self.v, "undeclared variable: " + n.id)
            return self.v[n.id]
        if isinstance(n, ast.Constant) and type(n.value) is int and 0 <= n.value < 10**14:
            t = str(n.value)
            return Term("num", t, t)
        if isinstance(n, ast.UnaryOp):
            x = self.parse(n.operand)
            if isinstance(n.op, ast.Not) and x.kind == "Bool":
                return Term("Bool", f"(not {x.z})", f"(¬ {x.lean})", x.names)
            if isinstance(n.op, ast.USub) and x.kind in ("num", "Int"):
                return Term("Int", f"(- {x.z})", f"(-{x.lean})", x.names)
        if isinstance(n, ast.BoolOp):
            xs = [self.parse(e) for e in n.values]
            op = "and" if isinstance(n.op, ast.And) else "or"
            require(all(t.kind == "Bool" for t in xs), "and/or requires propositions")
            return Term(
                "Bool",
                "(" + op + " " + " ".join(t.z for t in xs) + ")",
                "(" + (" ∧ " if op == "and" else " ∨ ").join(t.lean for t in xs) + ")",
                frozenset().union(*(x.names for x in xs)),
            )
        if (
            isinstance(n, ast.Call)
            and isinstance(n.func, ast.Name)
            and n.func.id in ("implies", "iff")
            and len(n.args) == 2
            and not n.keywords
        ):
            a, b = map(self.parse, n.args)
            require(a.kind == b.kind == "Bool", "implication needs propositions")
            zop, lop = ("=>", "→") if n.func.id == "implies" else ("=", "↔")
            return Term("Bool", f"({zop} {a.z} {b.z})", f"({a.lean} {lop} {b.lean})", a.names | b.names)
        if isinstance(n, ast.BinOp) or (isinstance(n, ast.Compare) and len(n.ops) == 1):
            cmp = isinstance(n, ast.Compare)
            a, b = self.parse(n.left), self.parse(n.comparators[0] if cmp else n.right)
            op = type(n.ops[0] if cmp else n.op)
            syms = {
                ast.Add: ("+", "+"),
                ast.Sub: ("-", "-"),
                ast.Mult: ("*", "*"),
                ast.Eq: ("=", "="),
                ast.NotEq: ("distinct", "≠"),
                ast.Gt: (">", ">"),
                ast.Lt: ("<", "<"),
                ast.GtE: (">=", "≥"),
                ast.LtE: ("<=", "≤"),
            }
            require(
                op in syms and "Bool" not in (a.kind, b.kind),
                "numeric comparison expected; use iff for propositions",
            )
            kinds = {a.kind, b.kind} - {"num"}
            require(len(kinds) <= 1, "cannot mix Nat and Int")
            kind = next(iter(kinds), "num")
            # Nat subtraction is truncated in Lean but not in SMT.
            require(op != ast.Sub or kind == "Int", "use Int for subtraction")
            require(op != ast.Mult or not (a.names and b.names), "only linear arithmetic")
            require(not cmp or bool(a.names | b.names), "constant comparison")
            zop, lop = syms[op]
            return Term(
                "Bool" if cmp else kind,
                f"({zop} {a.z} {b.z})",
                f"({a.lean} {lop} {b.lean})",
                a.names | b.names,
            )
        raise ValueError(
            "unsupported syntax; use names, linear arithmetic, comparisons, and/or/not/implies/iff"
        )


def exchange(exe, params, env, script, timeout):
    """One scoped solver. Only generated SMT commands cross the pipe."""
    from threading import Timer

    with (
        tempfile.TemporaryDirectory(prefix="formal-smt-") as wd,
        subprocess.Popen(
            [str(exe), *params],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf8",
            cwd=wd,
            env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ) as p,
    ):
        watchdog = Timer(timeout, p.kill)
        watchdog.daemon = True
        watchdog.start()
        try:

            def send(code, model=False):
                p.stdin.write(code + '\n(echo "END")\n')
                p.stdin.flush()
                lines = []
                while True:
                    raw = p.stdout.readline()
                    if not raw:
                        raise ValueError("solver ended before returning a complete check")
                    line = raw.strip()
                    if line == "END":
                        break
                    if line.startswith("(error") or line == "timeout":
                        raise ValueError("solver rejected a query: " + line[:160])
                    lines.append(line)
                return "\n".join(lines)

            results = script(send)
            p.stdin.write("(exit)\n")
            p.stdin.flush()
            p.stdin.close()
            require(p.wait(timeout=3) == 0, "solver failure")
            return results
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError("solver communication failure") from exc
        finally:
            watchdog.cancel()
            if p.poll() is None:
                p.kill()


def run(exe, params, src, timeout):
    require(exe.is_file(), "tool missing: " + exe.name)
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        in (
            "PATH",
            "SYSTEMROOT",
            "USERPROFILE",
            "TEMP",
            "TMP",
            "WINDIR",
            "LOCALAPPDATA",
            "HOMEDRIVE",
            "HOMEPATH",
            "HOME",
            "LANG",
            "ELAN_HOME",
            "XDG_CACHE_HOME",
            "LD_LIBRARY_PATH",
        )
    }
    if exe == LEAN:
        env["LEAN_NUM_THREADS"] = "1"
    if callable(src):
        return exchange(exe, params, env, src, timeout)
    with tempfile.TemporaryDirectory(prefix="formal-run-") as td:
        try:
            p = subprocess.run(
                [str(exe), *params],
                input=src.encode(),
                capture_output=True,
                env=env,
                cwd=td,
                timeout=timeout,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired:
            return False, "timeout: " + exe.name
    return p.returncode == 0, (p.stdout + p.stderr).decode("utf8", "replace").replace("\r", "").strip()[
        :32768
    ]


def smt(lang, pre, goal):
    symbols = sorted(set(goal.names).union(*(x.names for x in pre)))
    lines = ["(set-logic QF_LIA)", "(set-option :timeout 4000)"]
    for key in symbols:
        a = lang.v[key]
        lines.append(f"(declare-const {a.z} {'Bool' if a.kind == 'Bool' else 'Int'})")
        if a.kind == "Nat":
            lines.append(f"(assert (>= {a.z} 0))")
    lines += ["(assert " + x.z + ")" for x in pre]
    values = "(get-value (" + " ".join(lang.v[k].z for k in symbols) + "))"

    def evaluate(send):
        commands = []

        def request(expr):
            commands.append(expr)
            return send(expr)

        def check_result(state):
            require(state in ("sat", "unsat", "unknown"), "unexpected Z3 response: " + state[:180])
            return state

        base = check_result(request("\n".join(lines + ["(check-sat)"])))
        if base != "sat":
            return dict(
                status="inconsistent" if base == "unsat" else "unknown", script=commands[0] + "\n"
            )
        result = {}
        checks = [base]
        for tag, extra in [("example", goal.z), ("counterexample", f"(not {goal.z})")]:
            status = check_result(request("(push)\n(assert " + extra + ")\n(check-sat)"))
            checks.append(status)
            if status == "sat":
                out = request(values) if symbols else ""
                pairs = re.findall(r"\(v_([A-Za-z0-9_]+)\s+(true|false|\d+|\(-\s+\d+\))\)", out)
                require(
                    len(pairs) == len(symbols) and set(k for k, v in pairs) == set(symbols),
                    "incomplete Z3 model",
                )
                result[tag] = {k: v if v[0] != "(" else "-" + re.sub(r"\D", "", v) for k, v in pairs}
            require(request("(pop)") == "", "unexpected solver diagnostics")
        result.update(
            status={
                ("sat", "unsat"): "entailed",
                ("unsat", "sat"): "refuted",
                ("sat", "sat"): "open",
            }.get(tuple(checks[1:]), "unknown"),
            script="\n".join(commands) + "\n",
            checks=checks,
        )
        return result

    return run(Z3, ["-T:18", "-in", "-smt2"], evaluate, 22)


def lean_source(lang, claims):
    code = [
        "-- Checked from the same typed expressions as Z3.",
        "set_option maxHeartbeats 650000",
        "set_option linter.unusedVariables false",
    ]
    names = []
    for i, (pre, g, res) in enumerate(claims, 1):
        require(res["status"] in ("entailed", "refuted", "open"), "unsettled logic")
        # Keep the original claim identity through filtering. A proof is not
        # necessarily the nth user-visible point (observations, gaps, subgoals).
        proof_name = res.get("claim_id", "p" + str(i))
        require(
            isinstance(proof_name, str)
            and re.fullmatch(r"(?:[PS][1-9][0-9]?|p[1-9][0-9]*)", proof_name),
            "invalid proof label",
        )
        syms = sorted(set(g.names).union(*(p.names for p in pre)))

        def theorem(n, bind, target, tactic):
            require(n not in names, "duplicate proof label")
            names.append(n)
            code.extend(
                [
                    "",
                    "theorem " + n + bind + " :",
                    "    " + target + " := by",
                    "  " + tactic,
                    "#print axioms " + n,
                ]
            )

        # Check satisfiability witnesses independently, even when the theorem follows
        # deterministically. This guards against accepting an implication only vacuously.
        if res["status"] == "open" or pre:
            for tag in ("example", "counterexample"):
                if tag not in res:
                    continue
                model = res[tag]
                phi = " ∧ ".join(
                    [x.lean for x in pre] + [g.lean if tag == "example" else "(¬ " + g.lean + ")"]
                )
                for k in syms:
                    val = model[k]
                    if lang.v[k].kind == "Bool":
                        require(val in ("true", "false"), "bad model")
                        val = val.title()
                    else:
                        require(re.fullmatch(r"-?[0-9]+", val), "bad number")
                        val = "(" + val + " : " + lang.v[k].kind + ")"
                    phi = re.sub(r"\bv_" + re.escape(k) + r"\b", val, phi)
                theorem(proof_name + "_" + tag, "", phi, "decide")
        if res["status"] == "open":
            continue
        if res.get("universal"):
            abstract = res["universal"]
            binds = abstract["args"] + [
                "(h" + str(j) + " : " + h + ")" for j, h in enumerate(abstract["hyps"])
            ]
            goal = abstract["target"]
            if res["status"] == "refuted":
                goal = "(¬ " + goal + ")"
            destruct = "".join(
                "obtain ⟨elt" + str(j) + ", he" + str(j) + "⟩ := h" + str(j) + "; "
                for j, h in enumerate(abstract["hyps"])
                if h.lstrip("(").startswith("∃")
            )
            step = (
                "first | assumption | (intros; "
                + destruct
                + "solve_by_elim [Exists.intro, And.intro]) | grind | (intro; grind)"
            )
            theorem(proof_name + "_general", "".join("\n    " + t for t in binds), goal, step)
        else:
            args = "".join(
                " ("
                + lang.v[k].lean
                + " : "
                + ("Prop" if lang.v[k].kind == "Bool" else lang.v[k].kind)
                + ")"
                for k in syms
            )
            args += "".join("\n    (h" + str(j) + " : " + x.lean + ")" for j, x in enumerate(pre))
            theorem(
                proof_name,
                args,
                g.lean if res["status"] == "entailed" else "(¬ " + g.lean + ")",
                "first | decide | omega | grind",
            )
    return "\n".join(code) + "\n", names


def kernel(lang, claims):
    code, names = lean_source(lang, claims)
    ok, out = run(LEAN, ["-j1", "--stdin"], code, 60)
    ok = (
        ok
        and not re.search("sorryAx|uses .sorry.|error:", out)
        and all("'" + name + "'" in out for name in names)
    )
    return {"ok": ok, "source": code, "output": out}
