"""Unit tests of crew claude's modules: the stub switch, the read-only copy for Ask, and the
checks on Claude's proposals. Run from the repository root:

    python3 -m unittest discover -s tests/unit
"""

import json
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import ask_ai  # noqa: E402
import claude_ai  # noqa: E402
import entries  # noqa: E402
import propose_api  # noqa: E402


class StubTest(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        self.addCleanup(os.remove, self.path)
        old = os.environ.get(claude_ai.STUB_ENV)
        os.environ[claude_ai.STUB_ENV] = self.path
        self.addCleanup(lambda: os.environ.pop(claude_ai.STUB_ENV) if old is None
                        else os.environ.__setitem__(claude_ai.STUB_ENV, old))

    def replies(self, *replies):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"replies": list(replies)}, f)

    def test_first_reply_that_fits_wins(self):
        self.replies({"for": "ask", "answer": "wrong purpose"},
                     {"for": "propose", "match": ["absent"], "structured": {"reading": "no", "proposals": []}},
                     {"for": "propose", "photo": True, "structured": {"reading": "photo", "proposals": []}},
                     {"for": "propose", "match": ["oatmeal"], "structured": {"reading": "yes", "proposals": []}},
                     {"for": "propose", "structured": {"reading": "later", "proposals": []}})
        got = claude_ai.propose("system", "I had oatmeal", jpeg=None, schema={})
        self.assertEqual(got["reading"], "yes")
        got = claude_ai.propose("system", "I had oatmeal", jpeg=b"x", schema={})
        self.assertEqual(got["reading"], "photo")

    def test_match_sees_the_system_prompt_too(self):
        self.replies({"for": "ask", "match": ["SYSTEM-MARK", "user words"], "answer": "both"})
        self.assertEqual(claude_ai.ask("SYSTEM-MARK", "user words", run_sql=None), ("both", 0))

    def test_errors_map_to_their_codes(self):
        for error, code, status in (("auth", "claude_signed_out", 503), ("limit", "claude_usage_limit", 429),
                                    ("timeout", "claude_timeout", 504), ("weird", "claude_error", 502)):
            self.replies({"for": "ask", "error": error})
            with self.assertRaises(claude_ai.ClaudeError) as cm:
                claude_ai.ask("s", "u", run_sql=None)
            self.assertEqual((cm.exception.code, cm.exception.status), (code, status))
        self.replies()
        with self.assertRaises(claude_ai.ClaudeError) as cm:
            claude_ai.ask("s", "u", run_sql=None)
        self.assertEqual(cm.exception.code, "claude_error")
        self.assertIn("stub", cm.exception.message)

    def test_sql_results_fill_the_answer(self):
        self.replies({"for": "ask", "sql": ["one", "two"], "answer": "[{{sql:1}}] [{{sql:0}}]"})
        seen = []

        def run_sql(q):
            seen.append(q)
            return q.upper(), False
        self.assertEqual(claude_ai.ask("s", "u", run_sql=run_sql), ("[TWO] [ONE]", 2))
        self.assertEqual(seen, ["one", "two"])

    def test_a_delay_longer_than_the_limit_times_out(self):
        self.replies({"for": "propose", "delay_s": 5, "structured": {"reading": "", "proposals": []}})
        started = time.time()
        with self.assertRaises(claude_ai.ClaudeError) as cm:
            claude_ai.propose("s", "u", jpeg=None, schema={}, timeout_s=0.2)
        self.assertEqual(cm.exception.code, "claude_timeout")
        self.assertLess(time.time() - started, 2)

    def test_the_sdk_is_never_imported_with_the_stub(self):
        self.replies({"for": "propose", "structured": {"reading": "", "proposals": []}})
        claude_ai.propose("s", "u", jpeg=None, schema={})
        self.assertNotIn("claude_agent_sdk", sys.modules)


class ReadOnlyCopyTest(unittest.TestCase):
    def setUp(self):
        self.conn = ask_ai.build_copy([
            {"id": 1, "kind": "meal", "at": "2026-12-09T12:25", "title": "Salmon sashimi",
             "tags": ["fatty_fish", "refined_carbs:small"], "source": "typed", "ai": None},
            {"id": 2, "kind": "exercise", "at": "2026-12-07T18:20", "title": "Brisk walk, 18 min",
             "counts_as": "aerobic", "minutes": 18, "running": False, "source": "typed",
             "ai": {"proposed": True, "edited": True}},
        ], "2026-12-07")
        self.addCleanup(self.conn.close)

    def test_reads_work(self):
        text, err = ask_ai.run_sql(self.conn, "SELECT weekday, plan_week, ai_edited FROM entries WHERE id = 2")
        self.assertFalse(err)
        self.assertIn("Monday | 1 | 1", text)
        text, err = ask_ai.run_sql(self.conn, "SELECT count(*) FROM entry_tags WHERE tag = 'fatty_fish'")
        self.assertIn("\n1", text)

    def test_writes_are_refused(self):
        for q in ("DELETE FROM entries", "UPDATE entries SET title = 'x'", "DROP TABLE entries",
                  "INSERT INTO entries (id) VALUES (9)", "WITH a AS (SELECT 1) DELETE FROM entries",
                  "PRAGMA query_only = OFF", "ATTACH DATABASE 'x.db' AS x", "CREATE TABLE t (x)"):
            text, err = ask_ai.run_sql(self.conn, q)
            self.assertTrue(err, q)
        self.assertIn("\n2", ask_ai.run_sql(self.conn, "SELECT count(*) FROM entries")[0])


class ProposalCheckTest(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        entries.init_db(self.conn)
        self.walk = entries.create_entry(self.conn, {"kind": "exercise", "at": "2026-12-07T18:20",
                                                     "title": "Brisk walk, 15 min", "counts_as": "aerobic",
                                                     "minutes": 15})

    def check(self, proposals):
        return propose_api.check_answer(self.conn, {"reading": " r ", "proposals": proposals},
                                        default_at="2026-12-09T12:25", now="2026-12-09T12:31")

    def test_a_create_without_a_time_gets_the_default(self):
        out = self.check([{"op": "create", "entry": {"kind": "drink", "title": "Water", "tags": []}, "why": "w"}])
        self.assertEqual(out["proposals"][0]["entry"]["at"], "2026-12-09T12:25")
        self.assertEqual(out["reading"], "r")

    def test_an_update_shows_before_and_after_and_stores_nothing(self):
        out = self.check([{"op": "update", "id": self.walk["id"], "patch": {"minutes": 18}, "why": "w"}])
        p = out["proposals"][0]
        self.assertEqual((p["before"]["minutes"], p["entry"]["minutes"]), (15, 18))
        self.assertEqual(entries.get_entry(self.conn, self.walk["id"])["minutes"], 15)

    def test_rule_breakers_are_dropped(self):
        out = self.check([{"op": "delete", "id": self.walk["id"]},
                          {"op": "update", "id": self.walk["id"], "patch": {}},
                          {"op": "update", "id": "1", "patch": {"minutes": 2}},
                          {"op": "create", "entry": {"kind": "meal", "title": "x", "tags": ["added_sugar:none", "added_sugar:high"]}},
                          "nonsense"])
        self.assertEqual((out["dropped"], out["proposals"]), (5, []))

    def test_choice_guess_follows_its_option(self):
        entry = {"kind": "meal", "at": "2026-12-09T12:25", "title": "Rice", "tags": ["refined_carbs:small"]}
        opts = [{"label": "Bad", "patch": {"tags": ["nope"]}},
                {"label": "Small", "patch": {"tags": ["refined_carbs:small"]}},
                {"label": "Large", "patch": {"tags": ["refined_carbs:large"]}}]
        c = propose_api.check_choice({"question": "How much?", "guess": 1, "options": opts}, entry, "2026-12-09T12:31")
        self.assertEqual((c["guess"], [o["label"] for o in c["options"]]), (0, ["Small", "Large"]))
        self.assertIsNone(propose_api.check_choice({"question": "How much?", "guess": 0, "options": opts},
                                                   entry, "2026-12-09T12:31"))


if __name__ == "__main__":
    unittest.main()
