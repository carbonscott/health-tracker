"""Statement `propose`, beyond the acceptance suite: the open question a proposal may carry
(spec/api.md, "choice"; the mockup's board 4: "How much rice was in the bowl?"), and the
stub's delay (spec/claude-stub.md)."""

import time
import unittest

from st import Server, acc

NOW = "2026-12-09T12:31"
BASE = "Salmon sashimi (7 slices), seaweed salad, miso soup, "
FISH, CARBS = 1, 2           # the ids of the two goals made in setUpClass, in that order
MEAL = {"kind": "meal", "at": "2026-12-09T12:25", "title": BASE + "half bowl of white rice",
        "goals": [{"id": FISH, "amount": 1}],
        "line": "Seven slices is about one serving, so Fish is 1 of 2 this week. Half a bowl is not a big portion."}
FEW = {"label": "A few bites", "patch": {"title": BASE + "a few bites of white rice", "goals": [{"id": FISH, "amount": 1}],
                                         "line": "Seven slices is about one serving, so Fish is 1 of 2 this week."}}
HALF = {"label": "Half a bowl", "patch": {"title": BASE + "half bowl of white rice", "goals": [{"id": FISH, "amount": 1}],
                                          "line": MEAL["line"]}}
FULL = {"label": "A full bowl", "patch": {"title": BASE + "full bowl of white rice",
                                          "goals": [{"id": FISH, "amount": 1}, {"id": CARBS, "amount": 1}],
                                          "line": "A full bowl counts toward Refined carbs: 1 of 3 this week."}}
QUESTION = "How much rice was in the bowl?"


class ChoiceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = Server()
        cls.addClassCleanup(cls.srv.close)
        cls.srv.start()
        made = [cls.srv.goal("fish", now="2026-12-07T06:00"),
                cls.srv.goal({"name": "Refined carbs", "kind": "less", "target": 3, "unit": "big portions",
                              "counts": "A full bowl of white rice, white bread or noodles."}, now="2026-12-07T06:00")]
        assert [g["id"] for g in made] == [FISH, CARBS], made

    def propose(self, choice, **reply):
        proposal = {"op": "create", "entry": MEAL, "why": "the rice bowl is half covered by the soup lid"}
        if choice is not None:
            proposal["choice"] = choice
        self.srv.stub([dict({"for": "propose", "structured": {"reading": "Lunch: a salmon sashimi set.", "proposals": [proposal]}}, **reply)])
        r = self.srv.post("/api/propose", {"photo": acc.b64(acc.png_bytes()), "photo_time": "2026-12-09T12:25", "now": NOW})
        self.assertEqual(r.status, 200, r.text[:400])
        out = r.json()
        self.assertEqual(len(out["proposals"]), 1, "the proposal itself stays, whatever happens to its choice")
        return out["proposals"][0]

    def test_a_proposal_without_a_choice(self):
        self.assertIsNone(self.propose(None).get("choice"))

    def test_the_rice_question_comes_through(self):
        p = self.propose({"question": QUESTION, "guess": 1, "options": [FEW, HALF, FULL]})
        c = p["choice"]
        self.assertEqual((c["question"], c["guess"]), (QUESTION, 1))
        self.assertEqual([o["label"] for o in c["options"]], ["A few bites", "Half a bowl", "A full bowl"])
        self.assertEqual(c["options"][2]["patch"]["goals"], [{"id": FISH, "amount": 1}, {"id": CARBS, "amount": 1}])
        self.assertEqual(c["options"][0]["patch"]["title"], BASE + "a few bites of white rice")
        self.assertEqual(p["entry"]["title"], MEAL["title"], "the guess is already applied to the entry")
        # the user picks "A full bowl" on the review screen: its patch over the entry, saved as edited
        picked = dict(p["entry"], **c["options"][2]["patch"])
        r = self.srv.post("/api/save", {"source": "photo", "changes": [{"op": "create", "entry": picked, "edited": True}]})
        self.assertEqual(r.status, 200, r.text[:400])
        saved = r.json()["saved"][0]
        self.assertEqual((saved["title"], acc.links(saved), saved["ai"], saved["source"]),
                         (BASE + "full bowl of white rice", [("Fish", 1), ("Refined carbs", 1)],
                          {"proposed": True, "edited": True}, "photo"))

    def test_an_option_that_breaks_a_rule_is_left_out(self):
        bad = {"label": "A mountain", "patch": {"title": ""}}
        c = self.propose({"question": QUESTION, "guess": 1, "options": [FEW, HALF, bad, FULL]})["choice"]
        self.assertEqual([o["label"] for o in c["options"]], ["A few bites", "Half a bowl", "A full bowl"])
        self.assertEqual(c["options"][c["guess"]]["label"], "Half a bowl", "the guess still points at the same option")

    def test_a_choice_with_fewer_than_two_good_options_is_dropped(self):
        bad = {"label": "A mountain", "patch": {"kind": "sleep"}}
        self.assertIsNone(self.propose({"question": QUESTION, "guess": 0, "options": [HALF, bad]})["choice"])
        self.assertIsNone(self.propose({"question": QUESTION, "guess": 0, "options": [HALF]})["choice"])
        self.assertIsNone(self.propose({"question": QUESTION, "guess": 5, "options": [FEW, HALF, FULL]})["choice"])

    def test_the_stub_can_wait(self):
        started = time.time()
        self.propose(None, delay_s=1.5)
        self.assertGreaterEqual(time.time() - started, 1.4, "delay_s must hold the reply back")


if __name__ == "__main__":
    unittest.main()
