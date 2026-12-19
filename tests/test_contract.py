# SPDX-License-Identifier: Zlib
"""Synthetic fixtures only; no existing history, user secrets or public API calls."""

import os
import tempfile
import unittest
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from formal_logic_proof import examples, formal_logic, formal_word, store
from formal_logic_proof import service as app
from formal_logic_proof.formal_seal import digest


class ContractTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        env = patch.dict(os.environ, {"FLP_HOME": self.temp.name})
        env.start()
        self.addCleanup(env.stop)

    def start(self, x, review=True):
        self.x = deepcopy(x)
        self.v = app.execute("new", payload=self.x["plan"], full=True)
        self.act("source", records=self.x["records"])
        if review:
            self.act("review", reviews=self.x["reviews"])

    def act(self, op, **data):
        self.v = app.execute(op, self.v["case_id"], dict({"rev": self.v["revision"]}, **data), True)
        return self.v

    def test_offline_examples(self):
        for k, x in examples.datasets().items():
            with self.subTest(study=k):
                v = examples.execute_example(k)
                s = store.load(v["case_id"])
                doc, _ = app.artifact(s, "docx")
                with ZipFile(BytesIO(doc)) as z:
                    self.assertIsNone(z.testzip())
                    body = z.read("word/document.xml").decode("utf8")
                    self.assertIn("666666", body)
                    self.assertIn("Trebuchet MS", body)
                    self.assertIn("Source Han Serif SC", body)
                if x["expected"] == "blocked":
                    self.assertEqual(v["phase"], "returned")
                    self.assertIn("conflict", v["reason"])
                    self.assertIn("局部推导，未通过整体验证", body)
                    self.assertFalse(v["claims"]["P1"]["usable_as_conclusion"])
                    self.assertNotIn("proof", s)
                else:
                    self.assertTrue(v["published"])
                    self.assertEqual(v["claims"]["P1"]["status"], x["expected"])
                    self.assertEqual(v["proof"]["points"], ["P1"])
                    self.assertEqual(digest(v["exact_reply"].encode()), v["proof"]["body"])
                    formal_word.verify_rendered(BytesIO(doc), v["exact_reply"])
                    self.assertEqual(app.execute("status", s["id"])["exact_reply"], s["answer"])

    def test_revision_and_order(self):
        self.start(examples.hall(False), False)
        with self.assertRaisesRegex(ValueError, "Stale"):
            self.act("review", rev=1, reviews=self.x["reviews"])
        self.assertFalse(self.act("test", **self.x["spec"])["accepted"])
        self.assertIn("unreviewed", self.v["reason"])
        self.act("review", reviews=self.x["reviews"])
        self.assertTrue(self.act("test", **self.x["spec"])["accepted"])
        with self.assertRaisesRegex(ValueError, "same premises"):
            self.act("verify", **dict(self.x["spec"], change="changed"))
        self.act("verify", **self.x["spec"], answers=self.x["answers"], alignment=self.x["alignment"])
        before = self.v["receipt"]
        with self.assertRaises(ValueError):
            self.act("publish", receipt=before, text="new content")
        self.act("source", records=[dict(kind="pasted", title="Correction", text="今天甲馆没有开馆。")])
        self.assertEqual(self.v["progress"]["unreviewed"], ["E2"])
        with self.assertRaises(ValueError):
            self.act("publish", receipt=before)
        self.act(
            "review",
            reviews={
                "E2": [
                    examples.note(
                        "今天甲馆没有开馆。", "Correction", "Assumed to be a different city.", "exclude"
                    )
                ]
            },
        )
        self.assertFalse(self.act("test", **self.x["spec"])["accepted"])

    def test_bad_citation(self):
        x = examples.hall(False)
        quote = "今天有讲座。报纸加印。"
        x["records"] = [dict(kind="pasted", title="News", text=quote)]
        x["reviews"]["E1"][0]["quote"] = quote
        self.start(x)
        r = self.act("test", **x["spec"])
        self.assertFalse(r["accepted"])
        self.assertIn("conditional", r["reason"])

    def test_second_field_does_not_bypass_check(self):
        x = examples.hall(False)
        x["reviews"]["E1"].append(
            examples.note(
                "今天有讲座。",
                "Announcement",
                "Limit to the same day.",
                "limits",
                effect="今天甲馆没有开馆。",
            )
        )
        self.start(x)
        self.assertTrue(self.act("test", **x["spec"])["accepted"])
        with self.assertRaisesRegex(ValueError, "conflicts"):
            self.act("verify", **x["spec"], answers=x["answers"], alignment=x["alignment"])

    def test_uncovered_material(self):
        x = examples.hall(False)
        x["records"][0]["kind"] = "pasted"
        x["records"][0]["text"] += "\n另一项关键观察。"
        self.start(x)
        self.assertIn("E1", self.v["progress"]["uncovered"])
        self.assertFalse(self.act("test", **x["spec"])["accepted"])

    def test_missing_kernel_never_publishes(self):
        self.start(examples.hall(False))
        self.act("test", **self.x["spec"])
        with patch.object(formal_logic, "LEAN", Path(self.temp.name) / "missing"):
            self.act(
                "verify", **self.x["spec"], answers=self.x["answers"], alignment=self.x["alignment"]
            )
        self.assertEqual(self.v["phase"], "preview")
        self.assertNotIn("receipt", self.v)
        with self.assertRaises(ValueError):
            self.act("publish", receipt="forged")

    def test_ambiguous_alias_conflict(self):
        for data, state in [
            ("今天青枫楼获准入内的普通读者人数为0。", "returned"),
            ("昨天青枫楼获准入内的普通读者人数为0。", "tested"),
            ("今天白桦楼获准入内的普通读者人数为0。", "tested"),
            ("今天青枫楼获准入内的普通读者人数为零。", "returned"),
            ("青枫楼当天准入零人。", "returned"),
            ("昨天青枫楼准入零人。", "tested"),
        ]:
            with self.subTest(record=data):
                x = examples.hall()
                x["records"][1].update(text=data, kind="pasted")
                x["reviews"]["E2"][0]["quote"] = data
                self.start(x)
                res = self.act("test", **x["spec"])
                self.assertEqual(res["phase"], state, res.get("reason"))

    def test_observation_is_not_a_theorem(self):
        x = examples.hall(False)
        x["plan"].pop("semantics")
        x["plan"]["points"]["P1"] = "公告的逐字表述"
        self.start(x)
        v = dict(
            change="Use exact observation",
            vars={},
            claims={
                "P1": dict(goal="observation", back="The passage", observations=["E1"], premises=[])
            },
        )
        self.assertTrue(self.act("test", **v)["accepted"])
        with self.assertRaisesRegex(ValueError, "literal"):
            self.act(
                "verify",
                **v,
                answers={"P1": dict(status="observed", text="Something else")},
                alignment="same",
            )
        self.act(
            "verify",
            **v,
            answers={"P1": dict(status="observed", text="{{原文}}")},
            alignment="Literal text only",
        )
        self.assertEqual(self.v["proof"]["logic"], "no_formal_claim")

    def test_no_code_is_evaluated(self):
        lang = formal_logic.Language({"X": ["Bool", "X"]})
        for expr in ("X.__class__", 'exec("pass")', "(lambda: 1)()", 'X or __import__("os")', "X[0]"):
            with self.assertRaises(ValueError):
                lang.prop(expr)

    def test_reference_is_just_a_citation(self):
        self.v = app.execute("new", payload={"question": "What does the text say?"})
        with (
            patch("socket.getaddrinfo", side_effect=AssertionError("unexpected DNS lookup")),
            patch("socket.socket.connect", side_effect=AssertionError("unexpected connection")),
        ):
            for url in (
                "http://example.org/a",
                "https://127.0.0.1/a",
                "https://user:pw@example.org/",
                "https://example.org/?access_token=r",
                "file:///tmp/x",
                "https://localhost/",
            ):
                with self.subTest(url=url), self.assertRaises(ValueError):
                    self.act("source", records=[dict(url=url, text="This is the supplied passage.")])
            url = "https://example.org/citation"
            with self.assertRaises(ValueError):
                self.act("source", records=[dict(url=url)])
            value = self.act("source", records=[dict(url=url, text="Supplied text.")])
            self.assertEqual(value["evidence"]["E1"]["url"], url)
            self.assertEqual(value["evidence"]["E1"]["text"], "Supplied text.")
            self.assertNotIn("raw_hash", value["evidence"]["E1"])
            self.assertEqual(store.find(), [])

    def test_receipt_cannot_be_replayed(self):
        v = examples.execute_example("lecture")
        with self.assertRaisesRegex(ValueError, "read-only"):
            app.execute("publish", v["case_id"], dict(rev=v["revision"], receipt=v["receipt"]))
        f = app.execute("fork", v["case_id"])
        self.assertNotEqual(f["case_id"], v["case_id"])
        self.assertNotIn("receipt", f)
        s = store.load(v["case_id"])
        s["answer"] = "Changed"
        with self.assertRaises(ValueError):
            app.assert_locked(s)

    def test_partial_list_is_not_the_whole_library(self):
        result = examples.execute_example("records")
        run = result["last_round"]
        proof = run["claims"]["P1"]["z"]
        self.assertEqual(proof["status"], "open")
        self.assertEqual(int(proof["example"]["recent"]), 0)
        self.assertEqual(int(proof["example"]["earlier"]), 0)
        self.assertEqual(int(proof["counterexample"]["recent"]), 0)
        self.assertGreater(int(proof["counterexample"]["earlier"]), 0)
        self.assertTrue(run["lean"]["ok"])
        self.assertIn("theorem P1_counterexample", run["lean"]["source"])
        self.assertIn("推不出", result["exact_reply"])

    def test_overclaim_cannot_be_the_verified_answer(self):
        self.start(examples.records())
        self.assertTrue(self.act("test", **self.x["spec"])["accepted"])
        self.x["answers"]["P1"]["text"] = "因此可以断定整个文献库里没有这篇论文。"
        with self.assertRaises(ValueError):
            self.act(
                "verify", **self.x["spec"], answers=self.x["answers"], alignment=self.x["alignment"]
            )
        self.assertNotIn("receipt", store.load(self.v["case_id"]))


if __name__ == "__main__":
    unittest.main()
