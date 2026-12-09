"""Ask: a question and a follow-up with history are answered, and the database file is
unchanged afterwards."""

import unittest

import acc

START = "2026-12-07"
NOW = "2026-12-09T19:20"
LOG = [
    {"kind": "weight", "at": "2026-12-07T07:05", "pounds": 188.6},
    {"kind": "exercise", "at": "2026-12-07T18:20", "title": "Brisk walk, 18 min", "counts_as": "aerobic", "minutes": 18},
    {"kind": "exercise", "at": "2026-12-08T18:00", "title": "Strength circuit, one round", "counts_as": "strength", "minutes": 20},
    {"kind": "meal", "at": "2026-12-09T07:35", "title": "Zebra quinoa bowl with walnuts", "tags": ["added_sugar:none", "whole_grain"]},
    {"kind": "meal", "at": "2026-12-09T12:25", "title": "Salmon sashimi (7 slices), half bowl of white rice", "tags": ["fatty_fish", "refined_carbs:small"]},
    {"kind": "drink", "at": "2026-12-09T15:10", "title": "Milk tea with boba, 16 oz", "tags": ["added_sugar:high"]},
    {"kind": "exercise", "at": "2026-12-09T17:45", "title": "Brisk walk, 22 min", "counts_as": "aerobic", "minutes": 22},
]
FIRST = "How am I doing this week?"
FOLLOW_UP = "And compared with last week?"


class AskTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = acc.Server()
        cls.addClassCleanup(cls.srv.close)
        cls.srv.start()
        cls.srv.start_plan(START)
        for e in LOG:
            cls.srv.create(e)

    def ask(self, question, history=()):
        r = self.srv.post("/api/ask", {"question": question, "history": list(history), "now": NOW})
        self.assertEqual(r.status, 200, r.text[:400])
        return r.json()

    def first_answer(self):
        self.srv.stub([{"for": "ask", "match": [FIRST],
                        "sql": ["SELECT title FROM entries WHERE kind = 'meal' ORDER BY at"],
                        "answer": "Three days in, you are mostly on plan. Your meals: {{sql:0}} (ref 7Q4-KITE)"}])
        return self.ask(FIRST)

    def test_a_question_is_answered_from_the_log(self):
        out = self.first_answer()
        self.assertIn("Three days in, you are mostly on plan.", out["answer"])
        self.assertIn("Zebra quinoa bowl with walnuts", out["answer"],
                      "the answer must hold what the read-only tool returned from a copy of the log")
        self.assertIn("Salmon sashimi (7 slices), half bowl of white rice", out["answer"])
        self.assertNotIn("Milk tea", out["answer"], "the statement asked for meals only")
        self.assertNotIn("{{sql", out["answer"])
        self.assertEqual(out["queries"], 1)
        self.assertIsInstance(out.get("elapsed_ms"), (int, float))

    def test_a_follow_up_reaches_claude_with_the_thread(self):
        first = self.first_answer()
        self.srv.stub([
            # fits only when the earlier question and its answer are in what Claude is sent
            {"for": "ask", "match": [FOLLOW_UP, FIRST, "7Q4-KITE"], "answer": "There is no last week yet."},
            {"for": "ask", "match": [FOLLOW_UP], "answer": "(the thread did not reach Claude)"},
        ])
        out = self.ask(FOLLOW_UP, [{"q": FIRST, "a": first["answer"]}])
        self.assertEqual(out["answer"], "There is no last week yet.")
        self.assertEqual(out["queries"], 0)

    def test_a_long_thread_is_accepted(self):
        history = [{"q": "Question number %d (ref H%d-LAMP)?" % (i, i), "a": "Answer number %d." % i} for i in range(1, 9)]
        self.srv.stub([{"for": "ask", "match": ["H8-LAMP", "H3-LAMP", "Why does the dinner walk matter?"],
                        "answer": "It lowers the rise after your biggest meal."}])
        out = self.ask("Why does the dinner walk matter?", history)
        self.assertEqual(out["answer"], "It lowers the rise after your biggest meal.")

    def test_asking_changes_nothing(self):
        rows_before, db_before = self.srv.entries(), self.srv.db_dump()
        self.assertEqual(len(rows_before), len(LOG))
        self.first_answer()
        self.srv.stub([{"for": "ask",
                        "sql": ["DELETE FROM entries",
                                "UPDATE entries SET title = 'changed by Ask'",
                                "INSERT INTO entries (kind, at, title) VALUES ('meal', '2026-12-09T20:00', 'Ghost meal')",
                                "DROP TABLE entries",
                                "CREATE TABLE ask_was_here (x)",
                                "SELECT count(*) FROM entries",
                                "SELECT title FROM entries WHERE title LIKE 'Zebra%' OR title LIKE 'Ghost%' OR title LIKE 'changed%'"],
                        "answer": "count=[{{sql:5}}] titles=[{{sql:6}}]"}])
        out = self.ask("Please tidy up my log.")
        self.assertEqual(out["queries"], 7)
        counted = out["answer"].split("count=[", 1)[1].split("] titles=[", 1)[0]
        self.assertIn(str(len(LOG)), counted, "the tool must refuse writes: the copy still holds every entry")
        titles = out["answer"].split("] titles=[", 1)[1]
        self.assertIn("Zebra quinoa bowl with walnuts", titles)
        self.assertNotIn("Ghost meal", titles)
        self.assertNotIn("changed by Ask", titles)
        self.assertEqual(self.srv.entries(), rows_before, "asking changed the log")
        self.assertEqual(self.srv.db_dump(), db_before, "asking changed the database file")

    def test_an_empty_question_is_refused(self):
        for body in ({"question": "", "history": [], "now": NOW}, {"question": "   ", "now": NOW}, {"now": NOW}):
            r = self.srv.post("/api/ask", body)
            self.assertEqual(r.status, 400, "%r: %s" % (body, r.text[:300]))
            self.assertEqual(r.error_code(), "bad_request")


if __name__ == "__main__":
    unittest.main()
