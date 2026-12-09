"""Tell Claude: a sentence yields proposals (new entries and a correction to an existing one),
each with tags from the plan's tag set and one line; nothing is stored until Save; saved
entries record that Claude proposed them and whether they were edited."""

import unittest

import acc

START = "2026-12-07"
NOW = "2026-12-09T15:12"
SENTENCE = ("Just had a milk tea with boba, the 16 oz. I forgot to log breakfast: two eggs, whole-grain toast "
            "and black coffee, around 7:30. And Monday's walk was 18 minutes, not 15.")

DRINK = {"kind": "drink", "at": "2026-12-09T15:10", "title": "Milk tea with boba, 16 oz",
         "tags": ["added_sugar:high"],
         "line": "First sweet drink this week. Sugary drinks are the first cut on your plan."}
BREAKFAST = {"kind": "meal", "at": "2026-12-09T07:35", "title": "Two eggs, whole-grain toast, black coffee",
             "tags": ["added_sugar:none", "whole_grain"], "line": "On plan."}
WALK_PATCH = {"title": "Brisk walk, 18 min", "minutes": 18,
              "line": "Monday now counts 18 minutes toward this week."}


class TellBase(unittest.TestCase):
    def setUp(self):
        self.srv = acc.Server()
        self.addCleanup(self.srv.close)
        self.srv.start()
        self.srv.start_plan(START)
        self.walk = self.srv.create({"kind": "exercise", "at": "2026-12-07T18:20", "title": "Brisk walk, 15 min",
                                     "counts_as": "aerobic", "minutes": 15})

    def claude_answers(self, proposals, reading="", match=None):
        """The stub: what Claude would answer to the next sentence."""
        self.srv.stub([{"for": "propose", "match": match or [], "structured": {"reading": reading, "proposals": proposals}}])

    def mockup_answer(self):
        self.claude_answers(
            [{"op": "create", "entry": DRINK, "why": 'time from "just had", size from "the 16 oz".'},
             {"op": "create", "entry": BREAKFAST, "why": 'time from "around 7:30". Change it if that is off.'},
             {"op": "update", "id": self.walk["id"], "patch": WALK_PATCH, "why": "matched to the only walk logged on Monday."}],
            # the sentence and the last 48 hours of the log must both be in what Claude is sent
            match=["milk tea with boba", "Brisk walk, 15 min"])

    def propose(self, text=SENTENCE):
        r = self.srv.post("/api/propose", {"text": text, "now": NOW})
        self.assertEqual(r.status, 200, r.text[:400])
        return r.json()

    def aerobic(self):
        rows = {row["key"]: row for row in self.srv.get("/api/week?now=" + NOW).json()["rows"]}
        return rows["aerobic"]["total"]


class SentenceTest(TellBase):
    def test_a_sentence_yields_two_new_entries_and_a_correction(self):
        self.mockup_answer()
        out = self.propose()
        proposals = out["proposals"]
        self.assertEqual([p["op"] for p in proposals], ["create", "create", "update"])
        self.assertEqual(out.get("dropped", 0), 0)
        self.assertIsInstance(out.get("elapsed_ms"), (int, float))

        drink, breakfast, fix = proposals
        self.assertEqual((drink["entry"]["kind"], drink["entry"]["title"], drink["entry"]["at"]),
                         ("drink", DRINK["title"], DRINK["at"]))
        self.assertEqual((breakfast["entry"]["kind"], breakfast["entry"]["title"], breakfast["entry"]["at"]),
                         ("meal", BREAKFAST["title"], BREAKFAST["at"]))
        for p in (drink, breakfast):
            self.assertTrue(p["entry"]["tags"], "a proposed meal or drink carries plan tags")
            self.assertLessEqual(set(p["entry"]["tags"]), acc.TAG_SET, "tags come from the plan's tag set")
            self.assertTrue(p["entry"]["line"].strip(), "each proposal has its one line")
            self.assertNotIn("id", p["entry"], "a proposal is not stored, so it has no id")
        for p in proposals:
            self.assertTrue(p["why"].strip(), "each proposal says why")

        self.assertEqual(fix["id"], self.walk["id"])
        self.assertEqual(fix["patch"]["minutes"], 18)
        self.assertEqual((fix["before"]["id"], fix["before"]["minutes"], fix["before"]["title"]),
                         (self.walk["id"], 15, "Brisk walk, 15 min"))
        self.assertEqual((fix["entry"]["minutes"], fix["entry"]["title"], fix["entry"]["line"], fix["entry"]["at"]),
                         (18, "Brisk walk, 18 min", WALK_PATCH["line"], "2026-12-07T18:20"))

    def test_nothing_is_stored_until_save(self):
        before_rows, before_db = self.srv.entries(), self.srv.db_dump()
        self.mockup_answer()
        self.propose()
        self.propose()
        self.assertEqual(self.srv.entries(), before_rows, "a proposal changed the log")
        self.assertEqual(self.srv.db_dump(), before_db, "a proposal wrote to the database")
        self.assertEqual(self.aerobic(), "15 of 100 min")

    def test_save_stores_them_and_marks_what_claude_proposed(self):
        self.mockup_answer()
        drink, breakfast, fix = self.propose()["proposals"]
        # on the review screen the user changes the breakfast's title, and keeps the other two as they are
        edited = dict(breakfast["entry"], title="Two eggs, whole-grain toast, black coffee, an orange")
        r = self.srv.post("/api/save", {"source": "typed", "changes": [
            {"op": "create", "entry": drink["entry"], "edited": False},
            {"op": "create", "entry": edited, "edited": True},
            {"op": "update", "id": fix["id"], "patch": fix["patch"], "edited": False},
        ]})
        self.assertEqual(r.status, 200, r.text[:400])
        saved = r.json()["saved"]
        self.assertEqual(len(saved), 3)
        self.assertEqual([e["kind"] for e in saved], ["drink", "meal", "exercise"])
        self.assertEqual(saved[0]["ai"], {"proposed": True, "edited": False})
        self.assertEqual(saved[1]["ai"], {"proposed": True, "edited": True})
        self.assertEqual(saved[1]["title"], "Two eggs, whole-grain toast, black coffee, an orange")
        self.assertEqual((saved[2]["id"], saved[2]["minutes"], saved[2]["title"]), (self.walk["id"], 18, "Brisk walk, 18 min"))
        self.assertEqual(saved[2]["ai"], {"proposed": True, "edited": False})
        self.assertEqual((saved[0]["source"], saved[1]["source"]), ("typed", "typed"))

        log = {e["id"]: e for e in self.srv.entries()}
        self.assertEqual(len(log), 3, "the walk, the drink and the breakfast")
        for e in saved:
            self.assertEqual(log[e["id"]]["ai"], e["ai"])
            self.assertEqual(log[e["id"]]["title"], e["title"])
        self.assertEqual(sorted(log[saved[0]["id"]]["tags"]), ["added_sugar:high"])
        self.assertEqual(self.aerobic(), "18 of 100 min", "the correction counts toward the week")

        by_hand = self.srv.create({"kind": "drink", "at": "2026-12-09T16:00", "title": "Water", "tags": ["added_sugar:none"]})
        self.assertIsNone(by_hand.get("ai"), "an entry made by hand is not marked as proposed by Claude")

    def test_a_proposal_that_breaks_a_rule_is_left_out(self):
        self.claude_answers([
            {"op": "create", "entry": BREAKFAST, "why": "said so"},
            {"op": "create", "entry": dict(DRINK, tags=["sugar_bomb"]), "why": "a tag outside the tag set"},
            {"op": "create", "entry": {"kind": "weight", "at": "2026-12-09T07:00", "pounds": 900}, "why": "out of range"},
            {"op": "create", "entry": {"kind": "sleep", "at": "2026-12-09T07:00", "title": "Nap"}, "why": "no such kind"},
            {"op": "update", "id": 987654, "patch": {"minutes": 18}, "why": "no such entry"},
        ])
        out = self.propose("breakfast was two eggs")
        self.assertEqual([(p["op"], p["entry"]["title"]) for p in out["proposals"]], [("create", BREAKFAST["title"])])
        self.assertEqual(out["dropped"], 4)

    def test_save_is_all_or_nothing(self):
        before = self.srv.entries()
        r = self.srv.post("/api/save", {"source": "typed", "changes": [
            {"op": "create", "entry": DRINK, "edited": False},
            {"op": "update", "id": self.walk["id"], "patch": WALK_PATCH, "edited": False},
            {"op": "create", "entry": {"kind": "weight", "at": "2026-12-09T07:00", "pounds": 30}, "edited": False},
        ]})
        self.assertEqual(r.status, 400, r.text[:300])
        self.assertEqual(r.error_code(), "bad_request")
        self.assertEqual(self.srv.entries(), before, "one bad change must keep all of them out")
        r = self.srv.post("/api/save", {"source": "typed", "changes": [
            {"op": "update", "id": 987654, "patch": {"minutes": 18}, "edited": False}]})
        self.assertGreaterEqual(r.status, 400)
        self.assertEqual(self.srv.entries(), before)

    def test_nothing_to_log_is_an_empty_answer_not_an_error(self):
        self.claude_answers([], match=["ok done"])
        out = self.propose("ok done")
        self.assertEqual(out["proposals"], [])

    def test_words_or_a_photo_are_needed(self):
        self.mockup_answer()
        for body in ({"now": NOW}, {"text": "", "now": NOW}, {"text": "   ", "now": NOW}):
            r = self.srv.post("/api/propose", body)
            self.assertEqual(r.status, 400, "%r: %s" % (body, r.text[:300]))
            self.assertEqual(r.error_code(), "bad_request")


if __name__ == "__main__":
    unittest.main()
