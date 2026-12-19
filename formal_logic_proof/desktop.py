# SPDX-License-Identifier: Zlib
"""Local-only desk. One random capability per launch. No HTTP MCP endpoint."""

import json
import os
import secrets
import subprocess
import sys
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Thread, Timer
from urllib.parse import quote

from . import examples, service, store
from .formal_logic import require

STATIC = Path(__file__).resolve().parent / "ui"
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css"),
    "/desk.js": ("desk.js", "text/javascript; charset=utf-8"),
    "/contact": ("contact.txt", "text/plain; charset=utf-8"),
    "/logo.svg": ("logo.svg", "image/svg+xml"),
}
MAX = 35 * 1024 * 1024


def desktop_command():
    entry = Path(__file__).resolve().with_name("__main__.py")
    return {"command": sys.executable, "args": ["-I", "-B", str(entry), "--mcp"]}


def route(obj):
    mode = obj.get("mode", "case")
    if mode == "boot":
        templates = {
            k: dict(label=t["label"], caption=t["caption"], expected=t["expected"])
            for k, t in examples.datasets().items()
        }
        return {
            "templates": templates,
            "cases": store.recent(),
            "info": service.capabilities(),
            "config": {"mcpServers": {"formal_logic_proof": desktop_command()}},
        }
    if mode == "case":
        return service.execute(
            obj.get("action", "status"), obj.get("id", ""), obj.get("payload", {}), True
        )
    if mode == "example":
        return examples.execute_example(obj["key"])
    if mode == "template":
        return examples.datasets()[obj["key"]]
    if mode == "library":
        return {"items": store.find(obj.get("query", ""))}
    if mode == "comparison":
        from . import comparison

        return comparison.run(obj["data"])
    if mode == "model":
        # Load a declarative proposal through the very same case API; never accept a stored proof or receipt.
        x = obj["study"]
        require(
            isinstance(x, dict)
            and set(x)
            <= set(
                [
                    "plan",
                    "spec",
                    "records",
                    "reviews",
                    "answers",
                    "alignment",
                    "label",
                    "caption",
                    "expected",
                ]
            ),
            "Invalid study format",
        )
        require(
            len(x.get("records", [])) <= 16 and isinstance(x["plan"], dict), "Check imported sources"
        )
        s = service.begin(x["plan"])
        if x.get("records"):
            service.mutate(s, "source", {"records": x["records"]})
        if x.get("reviews"):
            service.mutate(s, "review", {"reviews": x["reviews"]})
        if x.get("spec"):
            s["last_spec"] = service.spec_of(x["spec"])
        if x.get("answers"):
            s["last_answers"] = x["answers"]
        return service.state(store.write(s), True)
    raise ValueError("Unknown operation")


class Handler(BaseHTTPRequestHandler):
    server_version = "FormalLogicProof"

    def setup(self):
        super().setup()
        self.connection.settimeout(45)

    def log_message(self, *args):
        pass

    def scope(self):
        return self.client_address[0] == "127.0.0.1" and self.headers.get("Host") == self.server.addr

    def respond(self, code, mime, raw, name=None):
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-DNS-Prefetch-Control", "off")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; connect-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        )
        if name:
            self.send_header(
                "Content-Disposition", "attachment; filename*=UTF-8''" + quote(name, safe="")
            )
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def send_json(self, v, status=200):
        self.respond(
            status,
            "application/json; charset=utf-8",
            json.dumps(v, ensure_ascii=False, allow_nan=False).encode("utf8"),
        )

    def do_GET(self):
        if not self.scope() or self.path not in ASSETS:
            self.respond(404, "text/plain", b"Not available")
            return
        f, mt = ASSETS[self.path]
        self.respond(200, mt, (STATIC / f).read_bytes())

    def do_POST(self):
        if (
            not self.scope()
            or self.path != "/api"
            or self.headers.get("Origin") != "http://" + self.server.addr
            or self.headers.get_content_type() != "application/json"
            or not secrets.compare_digest(
                self.headers.get("X-Trace-Key", "").encode(), self.server.token.encode()
            )
        ):
            return self.respond(403, "text/plain", b"Open the app from its launcher.")
        try:
            size = int(self.headers.get("Content-Length", "-1"))
            require(1 <= size <= MAX, "Size limit exceeded")
            obj = json.loads(self.rfile.read(size))
            require(isinstance(obj, dict), "JSON object expected")
            self.server.last = time.monotonic()
            if obj.get("mode") == "ping":
                return self.send_json({"ok": True})
            if obj.get("mode") == "quit":
                self.send_json({"ok": True})
                Thread(target=self.server.shutdown, daemon=True).start()
                return
            if obj.get("mode") == "download":
                s = store.load(obj["id"])
                fmt = obj["format"]
                require(s["rev"] == obj["rev"], "Refresh the report first.")
                raw, mime = service.artifact(s, fmt)
                name = (
                    store.safe_name(s) + ("" if s["phase"] in service.FINAL else "-DRAFT") + "." + fmt
                )
                return self.respond(200, mime, raw, name)
            if obj.get("mode") == "original":
                src = store.original(obj.get("hash", ""))
                name = "original-" + src["hash"][:10] + "." + src["kind"]
                return self.respond(200, "application/octet-stream", src["body"], name)
            self.send_json(route(obj))
        except (ConnectionError, BrokenPipeError):
            return
        except (TimeoutError, subprocess.TimeoutExpired):
            self.send_json(
                {"error": "Time limit reached. Check the local file or simplify the proof."}, 408
            )
        except (
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
            RecursionError,
            IndexError,
            SyntaxError,
            OverflowError,
        ) as ex:
            self.send_json({"error": str(ex)[:500] or "Invalid input"}, 400)
        except Exception as ex:
            self.send_json(
                {"error": type(ex).__name__ + ": check the case, file or local installation."},
                500,
            )


class Desk(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.addr = "127.0.0.1:" + str(self.server_address[1])
        self.token = secrets.token_urlsafe(33)
        self.last = time.monotonic()

    def run(self, open_page=True):
        link = "http://" + self.addr + "/#" + self.token
        store.recent(1)
        if not open_page:
            print(link, flush=True)
        else:

            def openui():
                if os.name == "nt":
                    os.startfile(link)
                else:
                    webbrowser.open(link, new=2)

            Timer(0.25, openui).start()

        def watch():
            while not done.wait(15):
                if time.monotonic() - self.last > 1200:
                    self.shutdown()
                    return

        done = Event()
        Thread(target=watch, daemon=True).start()
        try:
            self.serve_forever(poll_interval=0.35)
        finally:
            done.set()
