"""Claude unavailable (signed out, usage limit, timeout): each gives its own error while
entries added by hand still save."""

import time
import unittest

import acc

NOW = "2026-12-09T15:12"
CASES = [   # the stub's error, the code the server answers with, its status
    ("auth", "claude_signed_out", 503),
    ("limit", "claude_usage_limit", 429),
    ("timeout", "claude_timeout", 504),
]


class UnavailableTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = acc.Server()
        cls.addClassCleanup(cls.srv.close)
        cls.srv.start()

    def fail_with(self, error):
        self.srv.stub([{"for": "propose", "error": error}, {"for": "ask", "error": error}, {"for": "goals", "error": error}])

    def tell(self):
        return self.srv.post("/api/propose", {"text": "Oatmeal with walnuts at 8", "now": NOW})

    def ask(self):
        return self.srv.post("/api/ask", {"question": "How am I doing this week?", "history": [], "now": NOW})

    def suggest(self):
        return self.srv.post("/api/goals/suggest", {"notes": "Cut the sweet drinks and walk after dinner.", "now": NOW})

    def test_each_failure_has_its_own_error(self):
        messages = {}
        for error, code, status in CASES:
            self.fail_with(error)
            for name, call in (("propose", self.tell), ("ask", self.ask), ("suggest", self.suggest)):
                started = time.time()
                r = call()
                self.assertEqual(r.status, status, "%s with Claude failing as %r: %s" % (name, error, r.text[:300]))
                self.assertEqual(r.error_code(), code)
                self.assertLess(time.time() - started, 20, "the stub's %r needs no waiting" % error)
                messages[(error, name)] = r.error_message()
        for name in ("propose", "ask", "suggest"):
            three = [messages[(error, name)] for error, _, _ in CASES]
            self.assertEqual(len(set(three)), 3, "the three failures need three different messages: %r" % three)
            self.assertIn("claude auth login", messages[("auth", name)],
                          "the signed-out message names the command that fixes it")

    def test_entries_added_by_hand_still_save(self):
        for n, (error, code, _) in enumerate(CASES):
            self.fail_with(error)
            self.assertEqual(self.tell().error_code(), code)
            before = len(self.srv.entries())
            self.assertEqual(self.suggest().error_code(), code)
            goal = self.srv.goal({"name": "Oatmeal days %d" % n, "kind": "more", "target": 5, "unit": "days", "counts": "Oatmeal."})
            self.assertIn(goal["id"], [g["id"] for g in self.srv.goals()], "a goal written by hand still saves")
            meal = self.srv.create({"kind": "meal", "at": "2026-12-09T08:0%d" % n, "title": "Oatmeal with walnuts, bowl %d" % n,
                                    "goals": [acc.link(goal, 1)]})
            weight = self.srv.create({"kind": "weight", "at": "2026-12-09T07:0%d" % n, "pounds": 187.4})
            ids = [e["id"] for e in self.srv.entries()]
            self.assertIn(meal["id"], ids)
            self.assertIn(weight["id"], ids)
            self.assertEqual(len(ids), before + 2, "a failed proposal must store nothing of its own")
            r = self.srv.patch("/api/entries/%s" % meal["id"], {"title": "Oatmeal with walnuts and berries"})
            self.assertEqual(r.status, 200, r.text[:300])
            self.assertEqual(self.srv.get("/api/week?now=" + NOW).status, 200)
            self.assertEqual(self.srv.get("/api/today?now=" + NOW).status, 200)

    def test_a_call_no_stub_reply_fits_is_a_claude_error(self):
        self.srv.stub([{"for": "propose", "match": ["words that are not in the prompt 5XJ-9"], "structured": {"reading": "", "proposals": []}}])
        r = self.tell()
        self.assertEqual(r.status, 502, r.text[:300])
        self.assertEqual(r.error_code(), "claude_error")
        for call in (self.ask, self.suggest):      # the file has no reply for "ask" or for "goals" at all
            r = call()
            self.assertEqual(r.status, 502, r.text[:300])
            self.assertEqual(r.error_code(), "claude_error")

    def test_claude_works_again_once_it_is_back(self):
        self.fail_with("limit")
        self.assertEqual(self.tell().error_code(), "claude_usage_limit")
        self.srv.stub([{"for": "propose", "structured": {"reading": "", "proposals": [
            {"op": "create", "entry": {"kind": "meal", "at": "2026-12-09T08:00", "title": "Oatmeal with walnuts",
                                       "line": "Oatmeal counts toward your oatmeal days."},
             "why": "time from \"at 8\"."}]}}])
        r = self.tell()
        self.assertEqual(r.status, 200, r.text[:300])
        self.assertEqual(len(r.json()["proposals"]), 1)


if __name__ == "__main__":
    unittest.main()
