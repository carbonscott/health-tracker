"""Entries: create, list, edit and delete a meal, a drink, an exercise (with minutes, still
running, and no duration) and a weight; bad input is refused (unknown kind, weight outside
80 to 500 lb)."""

import unittest

import acc

MEAL = {"kind": "meal", "at": "2026-12-09T12:25",
        "title": "Salmon sashimi (7 slices), seaweed salad, miso soup, half bowl of white rice",
        "tags": ["fatty_fish", "refined_carbs:small"],
        "line": "Seven slices is about one fish serving. The rice stayed at half a bowl."}
DRINK = {"kind": "drink", "at": "2026-12-09T15:10", "title": "Milk tea with boba, 16 oz",
         "tags": ["added_sugar:high"], "line": "First sweet drink this week."}
WALK = {"kind": "exercise", "at": "2026-12-09T17:45", "title": "Brisk walk, 22 min",
        "counts_as": "aerobic", "minutes": 22}
TIMER = {"kind": "exercise", "at": "2026-12-09T17:23", "title": "Walk, outdoors",
         "counts_as": "aerobic", "running": True}
NO_DURATION = {"kind": "exercise", "at": "2026-12-08T18:00", "title": "Walk, outdoors", "counts_as": "none"}
WEIGHT = {"kind": "weight", "at": "2026-12-09T07:10", "pounds": 187.4}


class EntriesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = acc.Server()
        cls.addClassCleanup(cls.srv.close)
        cls.srv.start()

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
        e = self.srv.create(MEAL)
        self.assertIsInstance(e["id"], int)
        self.assertEqual((e["kind"], e["at"], e["title"], e["line"]),
                         ("meal", MEAL["at"], MEAL["title"], MEAL["line"]))
        self.assertEqual(sorted(e["tags"]), sorted(MEAL["tags"]))
        self.assertEqual(e.get("source"), "typed")
        self.assertIsNone(e.get("ai"), "an entry made by hand has no ai mark")
        self.assertEqual(self.one(e["id"])["title"], MEAL["title"])

    def test_create_a_drink(self):
        e = self.srv.create(DRINK)
        self.assertEqual((e["kind"], e["title"], e["tags"]), ("drink", DRINK["title"], ["added_sugar:high"]))

    def test_create_an_exercise_with_minutes(self):
        e = self.srv.create(WALK)
        self.assertEqual((e["kind"], e["counts_as"], e["minutes"]), ("exercise", "aerobic", 22))
        self.assertFalse(e.get("running"))

    def test_create_an_exercise_that_is_still_running(self):
        e = self.srv.create(TIMER)
        self.assertIs(e["running"], True)
        self.assertIsNone(e.get("minutes"))

    def test_create_an_exercise_with_no_duration(self):
        e = self.srv.create(NO_DURATION)
        self.assertFalse(e.get("running"))
        self.assertIsNone(e.get("minutes"))
        self.assertEqual(e["counts_as"], "none")

    def test_create_a_weight(self):
        e = self.srv.create(WEIGHT)
        self.assertEqual(e["kind"], "weight")
        self.assertAlmostEqual(e["pounds"], 187.4, places=3)
        self.assertIn("187.4", e.get("title") or "", "a weight without a title gets 'Weight, 187.4 lb'")

    def test_a_time_with_seconds_comes_back_without_them(self):
        e = self.srv.create(dict(DRINK, at="2026-12-06T09:15:42", title="Black coffee", tags=["added_sugar:none"]))
        self.assertEqual(e["at"], "2026-12-06T09:15")

    # -- list
    def test_list_is_newest_first_and_can_be_limited_to_days(self):
        a = self.srv.create(dict(MEAL, at="2026-11-30T08:00", title="Oatmeal with walnuts"))
        b = self.srv.create(dict(DRINK, at="2026-12-01T10:00", title="Green tea", tags=["added_sugar:none"]))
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
        e = self.srv.create(MEAL)
        r = self.srv.patch("/api/entries/%s" % e["id"],
                           {"title": "Salmon sashimi (7 slices), full bowl of white rice",
                            "tags": ["fatty_fish", "refined_carbs:large"], "at": "2026-12-09T12:40"})
        self.assertEqual(r.status, 200, r.text[:300])
        now = self.one(e["id"])
        self.assertEqual(now["title"], "Salmon sashimi (7 slices), full bowl of white rice")
        self.assertEqual(sorted(now["tags"]), ["fatty_fish", "refined_carbs:large"])
        self.assertEqual(now["at"], "2026-12-09T12:40")
        self.assertEqual(now["line"], MEAL["line"], "a field that was not sent must stay")

    def test_edit_a_drink(self):
        e = self.srv.create(DRINK)
        r = self.srv.patch("/api/entries/%s" % e["id"], {"title": "Unsweetened oolong tea", "tags": ["added_sugar:none"]})
        self.assertEqual(r.status, 200, r.text[:300])
        self.assertEqual(r.json()["title"], "Unsweetened oolong tea")
        self.assertEqual(self.one(e["id"])["tags"], ["added_sugar:none"])

    def test_edit_an_exercise_through_its_three_shapes(self):
        timer = self.srv.create(TIMER)
        r = self.srv.patch("/api/entries/%s" % timer["id"], {"running": False, "minutes": 31})
        self.assertEqual(r.status, 200, r.text[:300])
        stopped = self.one(timer["id"])
        self.assertEqual(stopped["minutes"], 31)
        self.assertFalse(stopped.get("running"))

        bare = self.srv.create(NO_DURATION)
        r = self.srv.patch("/api/entries/%s" % bare["id"], {"minutes": 20, "counts_as": "aerobic"})
        self.assertEqual(r.status, 200, r.text[:300])
        self.assertEqual((self.one(bare["id"])["minutes"], self.one(bare["id"])["counts_as"]), (20, "aerobic"))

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
        m = self.srv.create(MEAL)
        self.assertRefused(self.srv.patch("/api/entries/%s" % m["id"], {"tags": ["fatty_fish", "sugar_bomb"]}))
        self.assertEqual(sorted(self.one(m["id"])["tags"]), sorted(MEAL["tags"]))

    def test_other_bad_input_is_refused(self):
        before = self.ids()
        bad = [
            dict(MEAL, tags=["fatty_fish", "sugar_bomb"]),            # a tag outside the tag set
            dict(MEAL, tags=["added_sugar:none", "added_sugar:high"]),  # two added_sugar tags
            dict(MEAL, title=""),
            dict(DRINK, title="   "),
            dict(WALK, minutes=0),
            dict(WALK, minutes=301),
            dict(WALK, minutes="a while"),
            dict(WALK, counts_as="cardio"),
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
