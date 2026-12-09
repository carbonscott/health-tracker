"""Suggest from notes: notes in, proposed goals out from the stubbed Claude, each with the
phrase it came from; nothing is stored, the notes included, until the user adds a goal."""

import os
import unittest

import acc

NOW = "2026-12-09T09:00"
NOTES = ("From the visit (ref ZX41-KOALA): cut the sweet drinks, eat more fish, less white rice, "
         "and walk after dinner. Come back in three months.")
DRINKS = {"name": "Sugary drinks", "kind": "less", "target": 0, "unit": "drinks",
          "counts": "Soda, juice, milk tea, sweetened coffee.", "from": "cut the sweet drinks"}
FISH = {"name": "Fish", "kind": "more", "target": 2, "unit": "servings",
        "counts": "Salmon, sardines, mackerel or trout.", "from": "eat more fish"}
WALK = {"name": "Dinner walk", "kind": "more", "target": 7, "unit": "days",
        "counts": "A walk of 10 minutes or more after dinner.", "from": "walk after dinner"}
BROKEN = [
    {"name": "", "kind": "more", "target": 1, "unit": "times", "from": "Come back in three months"},          # no name
    {"name": "White rice", "kind": "less", "target": 2.5, "unit": "bowls", "from": "less white rice"},          # not a whole number
    {"name": "Sleep", "kind": "habit", "target": 7, "unit": "nights", "from": "walk after dinner"},             # no such kind
    {"name": "Vegetables", "kind": "more", "target": 5, "unit": "servings"},                                    # no phrase it came from
]


class SuggestTest(unittest.TestCase):
    def setUp(self):
        self.srv = acc.Server()
        self.addCleanup(self.srv.close)
        self.srv.start()

    def claude_suggests(self, goals, match=None):
        """The stub: the goals Claude would suggest for the next notes. A prompt that holds a word
        of v2's plan gets another answer, which says so."""
        self.srv.stub(acc.plan_word_replies("goals") + [
            {"for": "goals", "match": match if match is not None else ["ZX41-KOALA"], "structured": {"goals": goals}}])

    def suggest(self, notes=NOTES):
        r = self.srv.post("/api/goals/suggest", {"notes": notes, "now": NOW})
        self.assertEqual(r.status, 200, r.text[:400])
        return r.json()

    def test_notes_in_goals_out_each_with_its_phrase(self):
        self.claude_suggests([DRINKS, FISH, WALK])
        out = self.suggest()
        got = out["suggestions"]
        self.assertEqual([s["name"] for s in got], ["Sugary drinks", "Fish", "Dinner walk"],
                         "the notes did not reach Claude, or the prompt held a word of v2's built-in plan")
        self.assertEqual([s["from"] for s in got], ["cut the sweet drinks", "eat more fish", "walk after dinner"],
                         "each suggestion says which phrase of the notes it came from")
        self.assertEqual([(s["kind"], s["target"], s["unit"], s["direction"], s["counts"]) for s in got],
                         [("less", 0, "drinks", None, DRINKS["counts"]), ("more", 2, "servings", None, FISH["counts"]),
                          ("more", 7, "days", None, WALK["counts"])])
        self.assertEqual([s["rule"] for s in got],
                         ["None: 0 drinks a week", "At least 2 servings a week", "At least 7 days a week"])
        for s in got:
            self.assertIs(s["added"], False)
            self.assertNotIn("id", s, "a suggestion is not a goal, so it has no id")
        self.assertEqual(out.get("dropped", 0), 0)
        self.assertIsInstance(out.get("elapsed_ms"), (int, float))

    def test_nothing_is_stored_not_even_the_notes(self):
        self.srv.create({"kind": "weight", "at": "2026-12-09T07:10", "pounds": 187.4})
        before = self.srv.db_dump()
        self.claude_suggests([DRINKS, FISH, WALK])
        self.suggest()
        self.suggest()
        self.assertEqual(self.srv.goals(), [], "a suggestion became a goal before the user added it")
        self.assertEqual(self.srv.week(NOW)["rows"], [])
        self.assertEqual(self.srv.get("/api/reminders").json()["reminders"], [])
        self.assertEqual(self.srv.db_dump(), before, "suggesting goals wrote to the database")
        self.srv.stop()          # let everything settle on disk before the folder is read
        self.addCleanup(self.srv.start)
        seen = []
        for base, _dirs, files in os.walk(self.srv.tmp):
            for name in files:
                path = os.path.join(base, name)
                if os.path.abspath(path) == os.path.abspath(self.srv.stub_path):
                    continue
                seen.append(os.path.relpath(path, self.srv.tmp))
                with open(path, "rb") as f:
                    content = f.read()
                for needle in (b"ZX41-KOALA", b"cut the sweet drinks", b"Come back in three months"):
                    self.assertNotIn(needle, content, "the notes were kept, in %s" % path)
        self.assertIn(os.path.join("data", "health.db"), seen, "the data folder was read, and holds the database")
        self.assertIn("server.log", seen, "the server's own output was read too")

    def test_a_goal_exists_only_once_the_user_adds_it(self):
        self.claude_suggests([DRINKS, FISH, WALK])
        fish = self.suggest()["suggestions"][1]
        made = self.srv.goal({k: fish[k] for k in ("name", "kind", "target", "unit", "counts")}, now=NOW)
        self.assertEqual((made["name"], made["target"], made["unit"], made["counts"]), ("Fish", 2, "servings", FISH["counts"]))
        self.assertEqual([g["name"] for g in self.srv.goals()], ["Fish"], "one suggestion was added, and only that one")
        # asked again, the goals that exist are in what Claude is sent, and the one that is there says so
        self.claude_suggests([DRINKS, FISH, WALK], match=["ZX41-KOALA", "Fish", "Salmon, sardines, mackerel or trout."])
        again = self.suggest()["suggestions"]
        self.assertEqual([(s["name"], s["added"]) for s in again], [("Sugary drinks", False), ("Fish", True), ("Dinner walk", False)])
        self.assertEqual([g["name"] for g in self.srv.goals()], ["Fish"])

    def test_a_suggestion_that_breaks_a_rule_is_left_out(self):
        self.claude_suggests(BROKEN[:2] + [FISH] + BROKEN[2:])
        out = self.suggest()
        self.assertEqual([s["name"] for s in out["suggestions"]], ["Fish"])
        self.assertEqual(out["dropped"], 4)

    def test_no_goal_in_the_notes_is_an_empty_answer_not_an_error(self):
        self.claude_suggests([], match=["the weather was fine"])
        out = self.suggest("the weather was fine")
        self.assertEqual(out["suggestions"], [])

    def test_notes_are_needed(self):
        self.claude_suggests([FISH], match=[])
        for body in ({"now": NOW}, {"notes": "", "now": NOW}, {"notes": "   ", "now": NOW}, {"notes": 12, "now": NOW}):
            r = self.srv.post("/api/goals/suggest", body)
            self.assertEqual(r.status, 400, "%r: %s" % (body, r.text[:300]))
            self.assertEqual(r.error_code(), "bad_request")


if __name__ == "__main__":
    unittest.main()
