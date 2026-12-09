"""Statement `propose`, beyond the acceptance suite: the open question a proposal may carry
(spec/api.md, "choice"; the mockup's board 4: "How much rice was in the bowl?"), and the
stub's delay (spec/claude-stub.md)."""

import time
import unittest

from st import Server, acc

NOW = "2026-12-09T12:31"
BASE = "Salmon sashimi (7 slices), seaweed salad, miso soup, "
MEAL = {"kind": "meal", "at": "2026-12-09T12:25", "title": BASE + "half bowl of white rice",
        "tags": ["fatty_fish", "refined_carbs:small"],
        "line": "Seven slices is about one fish serving, your first of two this week. The rice stayed at half a bowl."}
FEW = {"label": "A few bites", "patch": {"title": BASE + "a few bites of white rice", "tags": ["fatty_fish", "refined_carbs:minimal"],
                                         "line": "Seven slices is about one fish serving. Almost no rice: on plan."}}
HALF = {"label": "Half a bowl", "patch": {"title": BASE + "half bowl of white rice", "tags": ["fatty_fish", "refined_carbs:small"],
                                          "line": MEAL["line"]}}
FULL = {"label": "A full bowl", "patch": {"title": BASE + "full bowl of white rice", "tags": ["fatty_fish", "refined_carbs:large"],
                                          "line": "A full bowl of white rice is the part to halve next time."}}
QUESTION = "How much rice was in the bowl?"


class ChoiceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = Server()
        cls.addClassCleanup(cls.srv.close)
        cls.srv.start()
        cls.srv.start_plan("2026-12-07")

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
        self.assertEqual(c["options"][2]["patch"]["tags"], ["fatty_fish", "refined_carbs:large"])
        self.assertEqual(c["options"][0]["patch"]["title"], BASE + "a few bites of white rice")
        self.assertEqual(p["entry"]["title"], MEAL["title"], "the guess is already applied to the entry")
        # the user picks "A full bowl" on the review screen: its patch over the entry, saved as edited
        picked = dict(p["entry"], **c["options"][2]["patch"])
        r = self.srv.post("/api/save", {"source": "photo", "changes": [{"op": "create", "entry": picked, "edited": True}]})
        self.assertEqual(r.status, 200, r.text[:400])
        saved = r.json()["saved"][0]
        self.assertEqual((saved["title"], sorted(saved["tags"]), saved["ai"], saved["source"]),
                         (BASE + "full bowl of white rice", ["fatty_fish", "refined_carbs:large"],
                          {"proposed": True, "edited": True}, "photo"))

    def test_an_option_that_breaks_a_rule_is_left_out(self):
        bad = {"label": "A mountain", "patch": {"tags": ["fatty_fish", "rice_mountain"]}}
        c = self.propose({"question": QUESTION, "guess": 1, "options": [FEW, HALF, bad, FULL]})["choice"]
        self.assertEqual([o["label"] for o in c["options"]], ["A few bites", "Half a bowl", "A full bowl"])
        self.assertEqual(c["options"][c["guess"]]["label"], "Half a bowl", "the guess still points at the same option")

    def test_a_choice_with_fewer_than_two_good_options_is_dropped(self):
        bad = {"label": "A mountain", "patch": {"tags": ["rice_mountain"]}}
        self.assertIsNone(self.propose({"question": QUESTION, "guess": 0, "options": [HALF, bad]})["choice"])
        self.assertIsNone(self.propose({"question": QUESTION, "guess": 0, "options": [HALF]})["choice"])
        self.assertIsNone(self.propose({"question": QUESTION, "guess": 5, "options": [FEW, HALF, FULL]})["choice"])

    def test_the_stub_can_wait(self):
        started = time.time()
        self.propose(None, delay_s=1.5)
        self.assertGreaterEqual(time.time() - started, 1.4, "delay_s must hold the reply back")


if __name__ == "__main__":
    unittest.main()
