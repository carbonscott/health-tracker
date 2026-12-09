"""Entries: create, list, edit and delete a meal, a drink, an exercise (with minutes, still
running, and no duration) and a weight; an entry counts toward the user's goals through its
links; bad input is refused (unknown kind, weight outside 80 to 500 lb, a link to no goal)."""

import unittest

import acc

MEAL = {"kind": "meal", "at": "2026-12-09T12:25",
        "title": "Salmon sashimi (7 slices), seaweed salad, miso soup, half bowl of white rice",
        "line": "Seven slices is about one fish serving. The rice stayed at half a bowl."}
DRINK = {"kind": "drink", "at": "2026-12-09T15:10", "title": "Milk tea with boba, 16 oz",
         "line": "First sweet drink this week."}
WALK = {"kind": "exercise", "at": "2026-12-09T17:45", "title": "Brisk walk, 22 min",
        "minutes": 22}
TIMER = {"kind": "exercise", "at": "2026-12-09T17:23", "title": "Walk, outdoors",
         "running": True}
NO_DURATION = {"kind": "exercise", "at": "2026-12-08T18:00", "title": "Walk, outdoors"}
WEIGHT = {"kind": "weight", "at": "2026-12-09T07:10", "pounds": 187.4}


class EntriesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = acc.Server()
        cls.addClassCleanup(cls.srv.close)
        cls.srv.start()
        # three goals of the user's, for entries to count toward
        cls.fish, cls.brisk, cls.weight_goal = (cls.srv.goal(key, now="2026-11-23T08:00") for key in ("fish", "brisk", "weight"))
        cls.carbs = cls.srv.goal({"name": "Refined carbs", "kind": "less", "target": 3, "unit": "big portions",
                                  "counts": "A full bowl of white rice."}, now="2026-11-23T08:00")

    def one(self, eid):
        r = self.srv.get("/api/entries/%s" % eid)
        self.assertEqual(r.status, 200, r.text[:300])
        return r.json()

    def ids(self):
        return [e["id"] for e in self.srv.entries()]

    def assertRefused(self, r):
        self.assertEqual(r.status, 400, "expected a refusal, got %s: %s" % (r.status, r.text[:300]))
        self.assertEqual(r.error_code(), "bad_request")

    # -- create
    def test_create_a_meal(self):
        e = self.srv.create(dict(MEAL, at="2026-11-25T12:25", goals=[acc.link(self.fish, 1), {"id": self.carbs["id"]}]))
        self.assertIsInstance(e["id"], int)
        self.assertEqual((e["kind"], e["at"], e["title"], e["line"]),
                         ("meal", "2026-11-25T12:25", MEAL["title"], MEAL["line"]))
        self.assertEqual(sorted(acc.links(e)), [("Fish", 1), ("Refined carbs", 1)], "an amount that is left out is 1")
        fish = [l for l in e["goals"] if l["name"] == "Fish"][0]
        self.assertEqual((fish["id"], fish["kind"], fish["target"], fish["unit"], fish["week_total"]),
                         (self.fish["id"], "more", 2, "servings", 1))
        self.assertEqual(sorted(acc.links(self.one(e["id"]))), [("Fish", 1), ("Refined carbs", 1)])
        self.assertEqual(e.get("source"), "typed")
        self.assertIsNone(e.get("ai"), "an entry made by hand has no ai mark")
        self.assertEqual(self.one(e["id"])["title"], MEAL["title"])

    def test_create_a_drink(self):
        e = self.srv.create(DRINK)
        self.assertEqual((e["kind"], e["title"], e["goals"]), ("drink", DRINK["title"], []))

    def test_create_an_exercise_with_minutes(self):
        e = self.srv.create(dict(WALK, at="2026-11-26T17:45", goals=[acc.link(self.brisk, 22)]))
        self.assertEqual((e["kind"], e["minutes"], acc.links(e)), ("exercise", 22, [("Brisk walking", 22)]))
        self.assertFalse(e.get("running"))
        later = self.srv.create(dict(WALK, at="2026-11-27T07:30", title="Bike ride, 12.5 min", minutes=13, goals=[acc.link(self.brisk, 12.5)]))
        self.assertEqual([(l["amount"], l["week_total"]) for l in later["goals"]], [(12.5, 34.5)],
                         "the week's total up to this entry: 22 on Thursday, 12.5 on Friday")

    def test_create_an_exercise_that_is_still_running(self):
        e = self.srv.create(TIMER)
        self.assertIs(e["running"], True)
        self.assertIsNone(e.get("minutes"))

    def test_create_an_exercise_with_no_duration(self):
        e = self.srv.create(NO_DURATION)
        self.assertFalse(e.get("running"))
        self.assertIsNone(e.get("minutes"))
        self.assertEqual(e["goals"], [], "an entry counts toward nothing unless it is linked")

    def test_what_v2_sent_for_its_plan_is_ignored(self):
        e = self.srv.create(dict(MEAL, tags=["fatty_fish", "refined_carbs:small", "sugar_bomb"]))
        self.assertFalse(e.get("tags"), "v3 keeps no tag of v2's tag set for a new entry")
        self.assertEqual(e["goals"], [], "a v2 tag is not a link to a goal")
        w = self.srv.create(dict(WALK, counts_as="aerobic"))
        self.assertIn(w.get("counts_as"), (None, "none"))
        self.assertEqual(w["goals"], [])
        self.assertEqual(self.srv.create(dict(WALK, counts_as="cardio"))["kind"], "exercise")
        r = self.srv.patch("/api/entries/%s" % e["id"], {"tags": ["alcohol"], "title": "Salmon sashimi, 7 slices"})
        self.assertEqual(r.status, 200, r.text[:300])
        self.assertFalse(self.one(e["id"]).get("tags"))

    def test_create_a_weight(self):
        e = self.srv.create(WEIGHT)
        self.assertEqual(e["kind"], "weight")
        self.assertAlmostEqual(e["pounds"], 187.4, places=3)
        self.assertIn("187.4", e.get("title") or "", "a weight without a title gets 'Weight, 187.4 lb'")

    def test_a_time_with_seconds_comes_back_without_them(self):
        e = self.srv.create(dict(DRINK, at="2026-12-06T09:15:42", title="Black coffee"))
        self.assertEqual(e["at"], "2026-12-06T09:15")

    # -- list
    def test_list_is_newest_first_and_can_be_limited_to_days(self):
        a = self.srv.create(dict(MEAL, at="2026-11-30T08:00", title="Oatmeal with walnuts"))
        b = self.srv.create(dict(DRINK, at="2026-12-01T10:00", title="Green tea"))
        c = self.srv.create(dict(WALK, at="2026-12-01T18:00"))
        d = self.srv.create(dict(WEIGHT, at="2026-12-02T07:00", pounds=188.0))
        everything = self.srv.entries()
        times = [e["at"] for e in everything]
        self.assertEqual(times, sorted(times, reverse=True), "GET /api/entries is not newest first")
        for e in (a, b, c, d):
            self.assertIn(e["id"], [x["id"] for x in everything])
        day = self.srv.entries("?from=2026-12-01&to=2026-12-01")
        self.assertEqual([e["id"] for e in day], [c["id"], b["id"]])
        span = self.srv.entries("?from=2026-11-30&to=2026-12-01")
        self.assertEqual([e["id"] for e in span], [c["id"], b["id"], a["id"]])

    def test_an_unknown_id_is_not_found(self):
        for r in (self.srv.get("/api/entries/987654"), self.srv.patch("/api/entries/987654", {"title": "x"}),
                  self.srv.delete("/api/entries/987654")):
            self.assertEqual(r.status, 404)
            self.assertEqual(r.error_code(), "not_found")

    # -- edit
    def test_edit_a_meal(self):
        e = self.srv.create(dict(MEAL, goals=[acc.link(self.fish, 1)]))
        r = self.srv.patch("/api/entries/%s" % e["id"],
                           {"title": "Salmon sashimi (7 slices), full bowl of white rice",
                            "goals": [acc.link(self.fish, 1), acc.link(self.carbs, 1)], "at": "2026-12-09T12:40"})
        self.assertEqual(r.status, 200, r.text[:300])
        now = self.one(e["id"])
        self.assertEqual(now["title"], "Salmon sashimi (7 slices), full bowl of white rice")
        self.assertEqual(sorted(acc.links(now)), [("Fish", 1), ("Refined carbs", 1)])
        self.assertEqual(now["at"], "2026-12-09T12:40")
        self.assertEqual(now["line"], MEAL["line"], "a field that was not sent must stay")
        r = self.srv.patch("/api/entries/%s" % e["id"], {"line": "A full bowl this time."})
        self.assertEqual(r.status, 200, r.text[:300])
        self.assertEqual(sorted(acc.links(self.one(e["id"]))), [("Fish", 1), ("Refined carbs", 1)], "links that were not sent must stay")
        r = self.srv.patch("/api/entries/%s" % e["id"], {"goals": []})
        self.assertEqual(r.status, 200, r.text[:300])
        self.assertEqual(self.one(e["id"])["goals"], [], "goals in a PATCH replaces the whole list")

    def test_edit_a_drink(self):
        e = self.srv.create(DRINK)
        r = self.srv.patch("/api/entries/%s" % e["id"], {"title": "Unsweetened oolong tea"})
        self.assertEqual(r.status, 200, r.text[:300])
        self.assertEqual(r.json()["title"], "Unsweetened oolong tea")
        self.assertEqual(self.one(e["id"])["title"], "Unsweetened oolong tea")

    def test_edit_an_exercise_through_its_three_shapes(self):
        timer = self.srv.create(TIMER)
        r = self.srv.patch("/api/entries/%s" % timer["id"], {"running": False, "minutes": 31})
        self.assertEqual(r.status, 200, r.text[:300])
        stopped = self.one(timer["id"])
        self.assertEqual(stopped["minutes"], 31)
        self.assertFalse(stopped.get("running"))

        bare = self.srv.create(NO_DURATION)
        r = self.srv.patch("/api/entries/%s" % bare["id"], {"minutes": 20, "goals": [acc.link(self.brisk, 20)]})
        self.assertEqual(r.status, 200, r.text[:300])
        self.assertEqual((self.one(bare["id"])["minutes"], acc.links(self.one(bare["id"]))), (20, [("Brisk walking", 20)]))

        walk = self.srv.create(WALK)
        r = self.srv.patch("/api/entries/%s" % walk["id"], {"minutes": None})
        self.assertEqual(r.status, 200, r.text[:300])
        self.assertIsNone(self.one(walk["id"]).get("minutes"))

    def test_edit_a_weight(self):
        e = self.srv.create(WEIGHT)
        r = self.srv.patch("/api/entries/%s" % e["id"], {"pounds": 186.9})
        self.assertEqual(r.status, 200, r.text[:300])
        self.assertAlmostEqual(self.one(e["id"])["pounds"], 186.9, places=3)

    # -- delete
    def test_delete_each_kind(self):
        for entry in (MEAL, DRINK, WALK, TIMER, NO_DURATION, WEIGHT):
            e = self.srv.create(entry)
            self.assertIn(e["id"], self.ids())
            r = self.srv.delete("/api/entries/%s" % e["id"])
            self.assertIn(r.status, (200, 204), r.text[:300])
            self.assertNotIn(e["id"], self.ids())
            self.assertEqual(self.srv.get("/api/entries/%s" % e["id"]).status, 404)

    # -- refusals
    def test_an_unknown_kind_is_refused(self):
        before = self.ids()
        for kind in ("sleep", "lab", "steps", "", None):
            self.assertRefused(self.srv.post("/api/entries", {"kind": kind, "at": "2026-12-09T08:00", "title": "x"}))
        self.assertRefused(self.srv.post("/api/entries", {"at": "2026-12-09T08:00", "title": "no kind at all"}))
        self.assertEqual(self.ids(), before, "a refused entry was stored")

    def test_a_weight_outside_80_to_500_lb_is_refused(self):
        before = self.ids()
        for pounds in (79.9, 500.1, 0, -5, 1200, "heavy", None):
            self.assertRefused(self.srv.post("/api/entries", {"kind": "weight", "at": "2026-12-09T07:00", "pounds": pounds}))
        self.assertRefused(self.srv.post("/api/entries", {"kind": "weight", "at": "2026-12-09T07:00"}))
        self.assertEqual(self.ids(), before, "a refused weight was stored")
        for pounds in (80, 500):
            e = self.srv.create({"kind": "weight", "at": "2026-12-05T07:00", "pounds": pounds})
            self.assertAlmostEqual(e["pounds"], pounds, places=3)

    def test_a_refused_edit_changes_nothing(self):
        e = self.srv.create(WEIGHT)
        self.assertRefused(self.srv.patch("/api/entries/%s" % e["id"], {"pounds": 900}))
        self.assertAlmostEqual(self.one(e["id"])["pounds"], 187.4, places=3)
        m = self.srv.create(dict(MEAL, goals=[acc.link(self.fish, 1)]))
        self.assertRefused(self.srv.patch("/api/entries/%s" % m["id"], {"goals": [acc.link(self.fish, 1), {"id": 987654, "amount": 1}]}))
        self.assertEqual(acc.links(self.one(m["id"])), [("Fish", 1)])

    def test_other_bad_input_is_refused(self):
        before = self.ids()
        bad = [
            dict(MEAL, goals=[{"id": 987654, "amount": 1}]),          # a link to a goal that does not exist
            dict(MEAL, goals=[acc.link(self.weight_goal, 1)]),        # a link to a goal that is a number
            dict(MEAL, goals=[acc.link(self.fish, 1), acc.link(self.fish, 2)]),   # two links to one goal
            dict(MEAL, goals=[acc.link(self.fish, -1)]),
            dict(MEAL, goals=[acc.link(self.fish, 10001)]),
            dict(MEAL, goals=[acc.link(self.fish, "two")]),
            dict(MEAL, goals="Fish"),
            dict(WEIGHT, goals=[acc.link(self.fish, 1)]),             # a weight counts toward no goal
            dict(MEAL, title=""),
            dict(DRINK, title="   "),
            dict(WALK, minutes=0),
            dict(WALK, minutes=301),
            dict(WALK, minutes="a while"),
            dict(WALK, running=True),                                 # running, and minutes too
            dict(MEAL, at="yesterday at noon"),
        ]
        for entry in bad:
            self.assertRefused(self.srv.post("/api/entries", entry))
        self.assertEqual(self.ids(), before, "a refused entry was stored")


class EntriesPersistTest(unittest.TestCase):
    def test_entries_are_still_there_after_a_restart(self):
        srv = acc.Server()
        self.addCleanup(srv.close)
        srv.start()
        made = [srv.create(e) for e in (MEAL, DRINK, WALK, TIMER, NO_DURATION, WEIGHT)]
        srv.restart()
        after = {e["id"]: e for e in srv.entries()}
        self.assertEqual(sorted(after), sorted(e["id"] for e in made))
        for e in made:
            self.assertEqual(after[e["id"]]["kind"], e["kind"])
            self.assertEqual(after[e["id"]]["at"], e["at"])
            self.assertEqual(after[e["id"]].get("title"), e.get("title"))


if __name__ == "__main__":
    unittest.main()
