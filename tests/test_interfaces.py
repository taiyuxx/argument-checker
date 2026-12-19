# SPDX-License-Identifier: Zlib
"""Interface checks: private test folder, no real users, network or original documents."""

import base64
import json
import os
import tempfile
import unittest
from http.client import HTTPConnection
from io import BytesIO
from threading import Thread
from unittest.mock import patch

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from formal_logic_proof import comparison, desktop, mcp_host, reading, service, store


def fixture():
    out = BytesIO()
    pdf = PdfWriter()
    for data in (b"First page of the sample", b"Second page of the sample"):
        page = pdf.add_blank_page(612, 792)
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
        line = DecodedStreamObject()
        line.set_data(b"BT /F1 12 Tf 72 745 Td (" + data + b") Tj ET")
        page[NameObject("/Contents")] = pdf._add_object(line)
    pdf.write(out)
    return out.getvalue()


class InterfaceTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        p = patch.dict(os.environ, {"FLP_HOME": d.name})
        p.start()
        self.addCleanup(p.stop)

    def test_pages_and_retention(self):
        raw = fixture()
        r = reading.extract(
            {"title": "Synthetic PDF", "data": base64.b64encode(raw).decode("ascii"), "start": 2}
        )
        self.assertEqual(r["total"], 2)
        self.assertIn("Second page", r["text"])
        self.assertNotIn("First page", r["text"])
        self.assertEqual(store.original(r["raw_hash"])["body"], raw)
        first = reading.extract({"hash": r["raw_hash"], "start": 1})
        self.assertIn("First page", first["text"])
        self.assertEqual(len(store.find()), 1)
        self.assertRaises(
            ValueError,
            reading.extract,
            {"data": base64.b64encode(b"%PDF-1.7\nThis is truncated.").decode()},
        )

    def test_only_local_files(self):
        text = "第一行\n第二行\n第三行".encode()
        item = dict(title="记录", data=base64.b64encode(text).decode(), start=2, end=2)
        case = service.execute("new", payload={"question": "哪些行可以支持判断？"})
        v = desktop.route(
            dict(
                mode="case",
                action="import_local",
                id=case["case_id"],
                payload=dict(rev=case["revision"], file=item),
            )
        )
        e = v["evidence"]["E1"]
        self.assertEqual(e["text"], "第二行")
        self.assertEqual(e["url"], "")
        self.assertEqual(store.original(e["raw_hash"])["body"], text)
        self.assertEqual(reading.extract(dict(hash=e["raw_hash"], start=1, end=1))["text"], "第一行")
        for extra in (
            dict(url="https://example.org"),
            dict(identifier="10.1010/sample"),
            dict(path="other-file"),
            dict(hash=e["raw_hash"]),
            dict(data=""),
        ):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                reading.extract({**item, **extra})

    def test_no_online_actions(self):
        listed = mcp_host.message({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"][
            "tools"
        ]
        self.assertEqual({t["name"] for t in listed}, {"research_formal", "research_example"})
        self.assertTrue(all(not t["annotations"]["openWorldHint"] for t in listed))
        with (
            patch("socket.getaddrinfo", side_effect=AssertionError("unexpected DNS lookup")),
            patch("socket.socket.connect", side_effect=AssertionError("unexpected connection")),
        ):
            self.assertFalse(service.capabilities()["network"])
            self.assertNotIn("fetch", service.capabilities()["actions"])
            case = service.execute("new", payload={"question": "How far does the evidence go?"})
            for name in ("academic_search", "research_batch", "research_collect"):
                result = mcp_host.message(
                    dict(jsonrpc="2.0", id=2, method="tools/call", params=dict(name=name, arguments={}))
                )
                self.assertTrue(result["result"]["isError"])
            with self.assertRaises(ValueError):
                mcp_host.dispatch("research_formal", dict(action="import_local"))
            with self.assertRaises(ValueError):
                mcp_host.dispatch("research_formal", dict(action="fetch"))
            with self.assertRaises(ValueError):
                desktop.route(dict(mode="search", query="example"))
            with self.assertRaises(ValueError):
                desktop.route(
                    dict(
                        mode="case",
                        action="fetch",
                        id=case["case_id"],
                        payload={
                            "rev": case["revision"],
                            "tasks": [{"identifier": "https://example.org"}],
                        },
                    )
                )
            self.assertEqual(store.load(case["case_id"])["evidence"], {})
            self.assertEqual(store.find(), [])

    def test_contact_not_on_other_screens(self):
        contact = (desktop.STATIC / "contact.txt").read_text("utf8").strip().splitlines()
        self.assertEqual(len(contact), 2)
        self.assertIn("@", contact[1])
        for filename, _ in desktop.ASSETS.values():
            if filename != "contact.txt":
                text = (desktop.STATIC / filename).read_text("utf8")
                for token in contact:
                    self.assertNotIn(token, text)

    def test_server(self):
        with desktop.Desk() as http:
            t = Thread(target=http.serve_forever, daemon=True)
            t.start()
            try:
                addr = http.addr

                def send(token, site, host):
                    c = HTTPConnection(addr, timeout=3)
                    try:
                        c.request(
                            "POST",
                            "/api",
                            b'{"mode":"boot"}',
                            headers={
                                "Content-Type": "application/json",
                                "Origin": site,
                                "X-Trace-Key": token,
                                "Host": host,
                            },
                        )
                        r = c.getresponse()
                        return r.status, r.read()
                    finally:
                        c.close()

                self.assertEqual(send("bad", "http://" + addr, addr)[0], 403)
                self.assertEqual(send(http.token, "https://other.example", addr)[0], 403)
                self.assertEqual(send(http.token, "http://" + addr, "other.example")[0], 403)
                status, raw = send(http.token, "http://" + addr, addr)
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(raw)["cases"], [])
            finally:
                http.shutdown()
                t.join(3)

    def test_mcp(self):
        m = {"jsonrpc": "2.0", "id": 2}
        res = mcp_host.message(
            {**m, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}
        )
        self.assertEqual(res["result"]["protocolVersion"], "2025-06-18")
        self.assertIsNone(mcp_host.message({"method": "notifications/initialized", "jsonrpc": "2.0"}))
        for args in [{"action": "none"}, {"action": "new", "rawPath": "test"}]:
            result = mcp_host.message(
                {**m, "method": "tools/call", "params": {"name": "research_formal", "arguments": args}}
            )
            self.assertTrue(result["result"]["isError"])

    def test_unknown_vs_counterexample(self):
        def calc(a, b):
            r = comparison.run(
                dict(
                    direction="down",
                    quantifier="all",
                    metric="用时",
                    unit="分钟",
                    rows=[dict(name="甲组", before=a, after=b), dict(name="乙组")],
                )
            )
            self.assertTrue(r["accepted"])
            return r["claims"]["P1"]["status"]

        self.assertEqual(calc(7, 5), "open")
        self.assertEqual(calc(7, 8), "refuted")

    def test_comparison_fork(self):
        r = comparison.run(
            dict(
                direction="up",
                quantifier="any",
                metric="件数",
                unit="件",
                rows=[dict(name="A", before=1, after=0), dict(name="B", before=0, after=1)],
            )
        )
        self.assertEqual(r["phase"], "checked")
        s = service.execute("fork", r["case_id"])
        self.assertEqual(s["plan"]["comparisons"], r["plan"]["comparisons"])
        self.assertNotIn("receipt", s)

    def test_case_conflict(self):
        case = service.execute("new", payload={"question": "Conflict of edits?"})
        old = store.load(case["case_id"])
        fresh = store.load(case["case_id"])
        fresh["topic"] = "new title"
        store.write(fresh)
        with self.assertRaisesRegex(ValueError, "Stale"):
            store.write(old)
        self.assertEqual(store.load(case["case_id"])["topic"], "new title")


if __name__ == "__main__":
    unittest.main()
