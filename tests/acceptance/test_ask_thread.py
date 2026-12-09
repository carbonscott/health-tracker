"""Ask: a question and a follow-up with history are answered with the user's goals as
context, and the database file is unchanged afterwards."""

import unittest

import acc

MONDAY = "2026-12-07T06:00"
NOW = "2026-12-09T19:20"
# each entry, and the goal it counts toward (name, amount), if any
LOG = [
    ({"kind": "weight", "at": "2026-12-07T07:05", "pounds": 188.6}, None),
    ({"kind": "exercise", "at": "2026-12-07T18:20", "title": "Brisk walk, 18 min", "minutes": 18}, ("Brisk walking", 18)),
    ({"kind": "exercise", "at": "2026-12-08T18:00", "title": "Strength circuit, one round", "minutes": 20}, None),
    ({"kind": "meal", "at": "2026-12-09T07:35", "title": "Zebra quinoa bowl with walnuts"}, None),
    ({"kind": "meal", "at": "2026-12-09T12:25", "title": "Salmon sashimi (7 slices), half bowl of white rice"}, ("Fish", 1)),
    ({"kind": "drink", "at": "2026-12-09T15:10", "title": "Milk tea with boba, 16 oz"}, None),
    ({"kind": "exercise", "at": "2026-12-09T17:45", "title": "Brisk walk, 22 min", "minutes": 22}, ("Brisk walking", 22)),
]
FIRST = "How am I doing this week?"
FOLLOW_UP = "And compared with last week?"


class AskTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = acc.Server()
        cls.addClassCleanup(cls.srv.close)
        cls.srv.start()
        cls.goals = {g["name"]: g for g in (cls.srv.goal("brisk", now=MONDAY), cls.srv.goal("fish", now=MONDAY))}
        for e, counts in LOG:
            cls.srv.create(dict(e, goals=[acc.link(cls.goals[counts[0]], counts[1])]) if counts else e)

    def ask(self, question, history=()):
        r = self.srv.post("/api/ask", {"question": question, "history": list(history), "now": NOW})
        self.assertEqual(r.status, 200, r.text[:400])
        return r.json()

    def first_answer(self):
        self.srv.stub(acc.plan_word_replies("ask") + [
            {"for": "ask", "match": [FIRST],
             "sql": ["SELECT title FROM entries WHERE kind = 'meal' ORDER BY at"],
             "answer": "Three days in, most of your goals are on track. Your meals: {{sql:0}} (ref 7Q4-KITE)"}])
        return self.ask(FIRST)

    def test_a_question_is_answered_from_the_log(self):
        out = self.first_answer()
        self.assertIn("Three days in, most of your goals are on track.", out["answer"],
                      "the question did not reach Claude, or its prompt held a word of v2's built-in plan")
        self.assertIn("Zebra quinoa bowl with walnuts", out["answer"],
                      "the answer must hold what the read-only tool returned from a copy of the log")
        self.assertIn("Salmon sashimi (7 slices), half bowl of white rice", out["answer"])
        self.assertNotIn("Milk tea", out["answer"], "the statement asked for meals only")
        self.assertNotIn("{{sql", out["answer"])
        self.assertEqual(out["queries"], 1)
        self.assertIsInstance(out.get("elapsed_ms"), (int, float))

    def test_the_goals_reach_claude_and_its_tool(self):
        self.srv.stub([
            # fits only when the user's goals, with their words for what counts, are in what Claude is sent
            {"for": "ask", "match": [FIRST, "Brisk walking", "Brisk walks, cycling, swimming. Not easy strolls.",
                                     "Fish", "Salmon, sardines, mackerel or trout."],
             "sql": ["SELECT name || ' ' || kind || ' ' || target || ' ' || unit FROM goals ORDER BY id",
                     "SELECT g.name, sum(x.amount) FROM entry_goals x JOIN goals g ON g.id = x.goal_id "
                     "JOIN entries e ON e.id = x.entry_id WHERE e.at >= '2026-12-07' GROUP BY g.name ORDER BY g.name",
                     "SELECT count(*) FROM goals WHERE counts LIKE '%mackerel%'"],
             "answer": "goals=[{{sql:0}}] totals=[{{sql:1}}] fishy=[{{sql:2}}]"},
            {"for": "ask", "match": [FIRST], "answer": "(the goals did not reach Claude)"},
        ])
        out = self.ask(FIRST)
        self.assertNotEqual(out["answer"], "(the goals did not reach Claude)")
        self.assertEqual(out["queries"], 3)
        goals = out["answer"].split("goals=[", 1)[1].split("] totals=[", 1)[0]
        self.assertIn("Brisk walking more 150 min", goals, "the copy needs a table goals with name, kind, target and unit")
        self.assertIn("Fish more 2 servings", goals)
        totals = out["answer"].split("] totals=[", 1)[1].split("] fishy=[", 1)[0]
        self.assertIn("Brisk walking", totals)
        self.assertIn("40", totals, "the copy needs a table entry_goals with one row for each link: 18 + 22 brisk minutes")
        self.assertIn("1", out["answer"].split("] fishy=[", 1)[1])

    def test_a_follow_up_reaches_claude_with_the_thread(self):
        first = self.first_answer()
        self.srv.stub([
            # fits only when the earlier question, its answer and the goals are in what Claude is sent
            {"for": "ask", "match": [FOLLOW_UP, FIRST, "7Q4-KITE", "Brisk walking"], "answer": "There is no last week yet."},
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
