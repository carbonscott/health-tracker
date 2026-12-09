"""Tell Claude: Claude is given the user's goals and no built-in plan; a sentence yields
proposals (new entries and a correction to an existing one), linked only to goals that exist,
each with one line; with no goals they carry no links and no verdict; nothing is stored until
Save; saved entries record that Claude proposed them and whether they were edited."""

import unittest

import acc

MONDAY = "2026-12-07T06:00"
NOW = "2026-12-09T15:12"
SENTENCE = ("Just had a milk tea with boba, the 16 oz. I forgot to log breakfast: two eggs, whole-grain toast "
            "and black coffee, around 7:30. And Monday's walk was 18 minutes, not 15.")

DRINK = {"kind": "drink", "at": "2026-12-09T15:10", "title": "Milk tea with boba, 16 oz",
         "line": "Your first sugary drink this week. Your goal for these is none."}
BREAKFAST = {"kind": "meal", "at": "2026-12-09T07:35", "title": "Two eggs, whole-grain toast, black coffee",
             "line": "None of your goals covers this meal, so nothing is counted."}
WALK_PATCH = {"title": "Brisk walk, 18 min", "minutes": 18,
              "line": "Monday now counts 18 minutes toward Brisk walking."}


class TellBase(unittest.TestCase):
    def setUp(self):
        self.srv = acc.Server()
        self.addCleanup(self.srv.close)
        self.srv.start()
        self.brisk = self.srv.goal("brisk", now=MONDAY)
        self.sugary = self.srv.goal("drinks", now=MONDAY)
        self.walk = self.srv.create({"kind": "exercise", "at": "2026-12-07T18:20", "title": "Brisk walk, 15 min",
                                     "minutes": 15, "goals": [acc.link(self.brisk, 15)]})
        self.drink = dict(DRINK, goals=[acc.link(self.sugary, 1)])
        self.walk_patch = dict(WALK_PATCH, goals=[acc.link(self.brisk, 18)])

    def claude_answers(self, proposals, reading="", match=None):
        """The stub: what Claude would answer to the next sentence. A prompt that still holds a
        word of v2's plan gets another answer, which says so."""
        self.srv.stub(acc.plan_word_replies("propose") + [
            {"for": "propose", "match": match or [], "structured": {"reading": reading, "proposals": proposals}}])

    def mockup_answer(self):
        self.claude_answers(
            [{"op": "create", "entry": self.drink, "why": 'time from "just had", size from "the 16 oz".'},
             {"op": "create", "entry": BREAKFAST, "why": 'time from "around 7:30". Change it if that is off.'},
             {"op": "update", "id": self.walk["id"], "patch": self.walk_patch, "why": "matched to the only walk logged on Monday."}],
            # the sentence, the last 48 hours of the log and the user's goals, with their words for
            # what counts, must all be in what Claude is sent
            match=["milk tea with boba", "Brisk walk, 15 min", "Brisk walking", "Sugary drinks",
                   "Brisk walks, cycling, swimming. Not easy strolls.", "Soda, juice, milk tea, sweetened coffee."])

    def propose(self, text=SENTENCE):
        r = self.srv.post("/api/propose", {"text": text, "now": NOW})
        self.assertEqual(r.status, 200, r.text[:400])
        return r.json()

    def brisk_total(self):
        return self.srv.rows(NOW)["Brisk walking"]["total"]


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
        self.assertEqual(out["reading"], "", "the prompt held a word of v2's built-in plan")
        for p in (drink, breakfast):
            self.assertTrue(p["entry"]["line"].strip(), "each proposal has its one line")
            self.assertNotIn("id", p["entry"], "a proposal is not stored, so it has no id")
        # the drink counts toward the goal it was linked to, and would be the week's first
        self.assertEqual(len(drink["entry"]["goals"]), 1)
        tag = drink["entry"]["goals"][0]
        self.assertEqual((tag["id"], tag["amount"], tag["name"], tag["kind"], tag["target"], tag["unit"], tag["week_total"]),
                         (self.sugary["id"], 1, "Sugary drinks", "less", 0, "drinks", 1))
        self.assertEqual(breakfast["entry"]["goals"], [], "no goal covers the breakfast, so it is linked to none")
        for p in proposals:
            self.assertTrue(p["why"].strip(), "each proposal says why")

        self.assertEqual(fix["id"], self.walk["id"])
        self.assertEqual(fix["patch"]["minutes"], 18)
        self.assertEqual((fix["before"]["id"], fix["before"]["minutes"], fix["before"]["title"]),
                         (self.walk["id"], 15, "Brisk walk, 15 min"))
        self.assertEqual((fix["entry"]["minutes"], fix["entry"]["title"], fix["entry"]["line"], fix["entry"]["at"]),
                         (18, "Brisk walk, 18 min", WALK_PATCH["line"], "2026-12-07T18:20"))
        self.assertEqual([(l["name"], l["amount"], l["week_total"]) for l in fix["entry"]["goals"]], [("Brisk walking", 18, 18)],
                         "the corrected walk would count 18 minutes, in place of its 15")
        self.assertEqual(acc.links(fix["before"]), [("Brisk walking", 15)])

    def test_nothing_is_stored_until_save(self):
        before_rows, before_db = self.srv.entries(), self.srv.db_dump()
        self.mockup_answer()
        self.propose()
        self.propose()
        self.assertEqual(self.srv.entries(), before_rows, "a proposal changed the log")
        self.assertEqual(self.srv.db_dump(), before_db, "a proposal wrote to the database")
        self.assertEqual(self.brisk_total(), "15 of 150 min")
        self.assertEqual(self.srv.rows(NOW)["Sugary drinks"]["total"], "0, limit 0")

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
        self.assertEqual(acc.links(log[saved[0]["id"]]), [("Sugary drinks", 1)])
        self.assertEqual(acc.links(log[saved[1]["id"]]), [])
        self.assertEqual(self.brisk_total(), "18 of 150 min", "the correction counts toward the week")
        self.assertEqual(self.srv.rows(NOW)["Sugary drinks"]["total"], "1, limit 0")

        by_hand = self.srv.create({"kind": "drink", "at": "2026-12-09T16:00", "title": "Water"})
        self.assertIsNone(by_hand.get("ai"), "an entry made by hand is not marked as proposed by Claude")

    def test_a_proposal_that_breaks_a_rule_is_left_out(self):
        weight_goal = self.srv.goal("weight", now=MONDAY)
        self.claude_answers([
            {"op": "create", "entry": BREAKFAST, "why": "said so"},
            {"op": "create", "entry": {"kind": "weight", "at": "2026-12-09T07:00", "pounds": 900}, "why": "out of range"},
            {"op": "create", "entry": {"kind": "sleep", "at": "2026-12-09T07:00", "title": "Nap"}, "why": "no such kind"},
            {"op": "update", "id": 987654, "patch": {"minutes": 18}, "why": "no such entry"},
            # links that cannot stand are taken off, and their proposals stay: a goal that does not
            # exist, a goal that is a number, a second link to one goal, an amount below zero
            {"op": "create", "entry": dict(DRINK, goals=[{"id": 987654, "amount": 1}, acc.link(self.sugary, 1),
                                                         acc.link(self.sugary, 2), acc.link(weight_goal, 1)]),
             "why": "four links, one of them good"},
            {"op": "create", "entry": dict(DRINK, title="Cola, one can", goals=[acc.link(self.sugary, -3)]), "why": "a bad amount"},
        ])
        out = self.propose("breakfast was two eggs")
        self.assertEqual([(p["op"], p["entry"]["title"]) for p in out["proposals"]],
                         [("create", BREAKFAST["title"]), ("create", DRINK["title"]), ("create", "Cola, one can")])
        self.assertEqual(out["dropped"], 3)
        self.assertEqual(acc.links(out["proposals"][1]["entry"]), [("Sugary drinks", 1)])
        self.assertEqual(acc.links(out["proposals"][2]["entry"]), [])

    def test_save_is_all_or_nothing(self):
        before = self.srv.entries()
        r = self.srv.post("/api/save", {"source": "typed", "changes": [
            {"op": "create", "entry": self.drink, "edited": False},
            {"op": "update", "id": self.walk["id"], "patch": self.walk_patch, "edited": False},
            {"op": "create", "entry": {"kind": "weight", "at": "2026-12-09T07:00", "pounds": 30}, "edited": False},
        ]})
        self.assertEqual(r.status, 400, r.text[:300])
        self.assertEqual(r.error_code(), "bad_request")
        self.assertEqual(self.srv.entries(), before, "one bad change must keep all of them out")
        # Save checks a link like a hand-made entry: a goal that is gone refuses the whole save
        r = self.srv.post("/api/save", {"source": "typed", "changes": [
            {"op": "create", "entry": BREAKFAST, "edited": False},
            {"op": "create", "entry": dict(DRINK, goals=[{"id": 987654, "amount": 1}]), "edited": False}]})
        self.assertEqual(r.status, 400, r.text[:300])
        self.assertEqual(self.srv.entries(), before)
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


class NoGoalsTest(unittest.TestCase):
    """With no goals Claude describes what was logged and judges nothing."""

    def setUp(self):
        self.srv = acc.Server()
        self.addCleanup(self.srv.close)
        self.srv.start()

    def test_with_no_goals_a_proposal_has_no_links_and_no_verdict(self):
        self.assertEqual(self.srv.goals(), [])
        oatmeal = {"kind": "meal", "at": "2026-12-09T08:00", "title": "Oatmeal with walnuts and blueberries",
                   "line": "A good start: whole grains and no added sugar.", "goals": [{"id": 1, "amount": 1}]}
        self.srv.stub(acc.plan_word_replies("propose") + [{"for": "propose", "match": ["oatmeal with walnuts"], "structured": {
            "reading": "", "proposals": [{"op": "create", "entry": oatmeal, "why": 'time from "at 8".'}]}}])
        r = self.srv.post("/api/propose", {"text": "Had oatmeal with walnuts and blueberries at 8", "now": NOW})
        self.assertEqual(r.status, 200, r.text[:400])
        out = r.json()
        self.assertEqual(out["reading"], "", "with no goals the prompt still held a word of v2's built-in plan")
        self.assertEqual([p["entry"]["title"] for p in out["proposals"]], ["Oatmeal with walnuts and blueberries"],
                         "the meal itself is still proposed")
        entry = out["proposals"][0]["entry"]
        self.assertEqual(entry["goals"], [], "there are no goals, so there is nothing to link to")
        self.assertEqual(entry["line"], "", "with no goals Claude judges nothing: the line is empty")
        self.assertFalse(entry.get("tags"), "v2's plan tags are gone")
        self.assertIn(entry.get("counts_as"), (None, "none"))

        r = self.srv.post("/api/save", {"source": "typed", "changes": [{"op": "create", "entry": entry, "edited": False}]})
        self.assertEqual(r.status, 200, r.text[:400])
        saved = r.json()["saved"][0]
        self.assertEqual((saved["title"], saved["line"], saved["goals"]), ("Oatmeal with walnuts and blueberries", "", []))
        self.assertEqual(self.srv.week(NOW)["rows"], [])

    def test_the_line_comes_back_once_there_is_a_goal(self):
        fish = self.srv.goal("fish", now=MONDAY)
        lunch = {"kind": "meal", "at": "2026-12-09T12:25", "title": "Grilled mackerel with rice",
                 "line": "Mackerel is on your Fish list: 1 of 2 this week.", "goals": [acc.link(fish, 1)]}
        self.srv.stub(acc.plan_word_replies("propose") + [
            {"for": "propose", "match": ["grilled mackerel", "Salmon, sardines, mackerel or trout."],
             "structured": {"reading": "", "proposals": [{"op": "create", "entry": lunch, "why": "said so"}]}}])
        r = self.srv.post("/api/propose", {"text": "grilled mackerel with rice for lunch", "now": NOW})
        self.assertEqual(r.status, 200, r.text[:400])
        entry = r.json()["proposals"][0]["entry"]
        self.assertEqual(entry["line"], lunch["line"])
        self.assertEqual([(l["name"], l["amount"], l["week_total"]) for l in entry["goals"]], [("Fish", 1, 1)])


if __name__ == "__main__":
    unittest.main()
