# SPDX-License-Identifier: Zlib
"""Explicit actions only: local desktop, stdio, example or diagnostic."""

import argparse
import json
import os
import subprocess
import sys
import tempfile

from . import __version__


def display(v):
    if sys.stdout is not None:
        print(json.dumps(v, ensure_ascii=False, indent=2), flush=True)


def selftest():
    from io import BytesIO

    from . import examples, formal_word, service, store
    from . import formal_logic as logic

    results = []
    with tempfile.TemporaryDirectory(prefix="flp-selftest-") as temp:
        os.environ["FLP_HOME"] = temp
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        versions = {}
        for name, bin, args in [("z3", logic.Z3, ["-version"]), ("lean", logic.LEAN, ["--version"])]:
            p = subprocess.run(
                [str(bin), *args], capture_output=True, text=True, timeout=40, creationflags=flags
            )
            if p.returncode:
                raise RuntimeError(name + " is not available")
            versions[name] = p.stdout.strip().splitlines()[0][:170]
        for name, fixture in examples.datasets().items():
            v = examples.execute_example(name)
            x = store.load(v["case_id"])
            data, _ = service.artifact(x, "docx")
            if fixture["expected"] == "blocked":
                ok = (
                    not v.get("published")
                    and v["phase"] == "returned"
                    and "conflict" in v.get("reason", "")
                )
            else:
                ok = (
                    v.get("published")
                    and v["proof"]["logic"] == "passed"
                    and v["claims"]["P1"]["status"] == fixture["expected"]
                )
                if ok:
                    formal_word.verify_rendered(BytesIO(data), v["exact_reply"])
            if not ok:
                raise RuntimeError(
                    "unexpected result for " + name + ": " + str(v.get("reason", v["phase"]))
                )
            results.append(
                {
                    "case": name,
                    "status": v["phase"],
                    "expected": fixture["expected"],
                    "word_bytes": len(data),
                }
            )
        return dict(ok=True, version=__version__, tools=versions, examples=results)


def main():
    for fp in (sys.stdout, sys.stderr):
        if hasattr(fp, "reconfigure"):
            fp.reconfigure(encoding="utf8", errors="replace")
    ap = argparse.ArgumentParser(
        prog="formal-logic-proof", description="Local evidence and argument workbench"
    )
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--mcp", action="store_true", help="Run the stdio MCP server, no GUI")
    group.add_argument("--doctor", action="store_true", help="Print local capabilities")
    group.add_argument(
        "--self-test",
        action="store_true",
        help="Test all fixtures and Word output in a temporary folder",
    )
    group.add_argument(
        "--no-open",
        action="store_true",
        help="Start the local UI, print the private URL and do not open a browser",
    )
    group.add_argument(
        "--demo", choices=["records", "lecture", "aliases", "stations", "quantifiers", "switch"]
    )
    group.add_argument("--print-config", action="store_true")
    group.add_argument("--version", action="version", version="Formal Logic Proof " + __version__)
    p = ap.parse_args()
    try:
        if p.mcp:
            from .mcp_host import main as handle

            handle()
            return 0
        if p.self_test:
            display(selftest())
            return 0
        from . import examples, service, store
        from .desktop import Desk, desktop_command

        if p.doctor:
            display(dict(**service.capabilities(), workspace=str(store.home())))
            return 0
        if p.print_config:
            display({"mcpServers": {"formal_logic_proof": desktop_command()}})
            return 0
        if p.demo:
            result = examples.execute_example(p.demo)
            doc = service.export(store.load(result["case_id"]))
            display(
                {
                    **{
                        k: result[k]
                        for k in ("case_id", "phase", "title", "answer", "proof", "reason")
                        if k in result
                    },
                    **doc,
                }
            )
            return (
                0
                if result.get("published")
                or (p.demo == "aliases" and "conflict" in result.get("reason", ""))
                else 1
            )
        with Desk() as server:
            server.run(open_page=not p.no_open)
        return 0
    except KeyboardInterrupt:
        return 0
    except Exception as e:
        if sys.stderr is not None:
            print(type(e).__name__ + ": " + str(e)[:480], file=sys.stderr)
        return 1
