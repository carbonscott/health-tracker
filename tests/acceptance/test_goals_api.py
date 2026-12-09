"""Goals: create a do-more, a do-less and a log-a-number goal; list them in the user's order;
edit, reorder and delete them; bad input is refused (a missing name, a target that is not a
whole number from 0 to 10000, an empty unit, an unknown kind). Deleting a goal keeps every
entry. Common goals: listing them stores nothing, adding one creates exactly that goal. A
date to work toward can be set and removed."""

import unittest

import acc

NOW = "2026-12-09T09:00"
BRISK = {"name": "Brisk walking", "kind": "more", "target": 150, "unit": "min",
         "counts": "Brisk walks and bike rides. Not easy strolls."}
CARBS = {"name": "Refined carbs", "kind": "less", "target": 3, "unit": "big portions",
         "counts": "A full bowl of white rice, white bread or noodles. Half a bowl or less does not count."}
ALCOHOL = {"name": "Alcohol", "kind": "less", "target": 0, "unit": "drinks", "counts": "Beer, wine and spirits."}
WEIGHT = {"name": "Weight", "kind": "number", "unit": "lb", "direction": "down"}

# spec/plan.md, "Common goals", in its order: key, name, kind, target, unit, direction, counts, rule
COMMON = [
    ("brisk", "Brisk walking", "more", 150, "min", None, "Brisk walks, cycling, swimming. Not easy strolls.", "At least 150 min a week"),
    ("strength", "Strength", "more", 2, "sessions", None, "Weights, bands or a body-weight circuit.", "At least 2 sessions a week"),
    ("dinnerwalk", "Dinner walk", "more", 7, "days", None, "A walk of 10 minutes or more after dinner.", "At least 7 days a week"),
    ("fish", "Fish", "more", 2, "servings", None, "Salmon, sardines, mackerel or trout.", "At least 2 servings a week"),
    ("drinks", "Sugary drinks", "less", 0, "drinks", None, "Soda, juice, milk tea, sweetened coffee.", "None: 0 drinks a week"),
    ("weight", "Weight", "number", None, "lb", "down", "", "A number you log, in lb. Lower is better."),
]


class GoalsBase(unittest.TestCase):
    def setUp(self):
        self.srv = acc.Server()
        self.addCleanup(self.srv.close)
        self.srv.start()

    def names(self):
        return [g["name"] for g in self.srv.goals()]

    def assertRefused(self, r, what=""):
        self.assertEqual(r.status, 400, "expected a refusal%s, got %s: %s" % (what and " of " + what, r.status, r.text[:300]))
        self.assertEqual(r.error_code(), "bad_request")


class GoalsTest(GoalsBase):
    def test_create_the_three_kinds(self):
        self.assertEqual(self.srv.goals(), [], "a new data folder has no goals")
        brisk = self.srv.goal(BRISK, now=NOW)
        self.assertIsInstance(brisk["id"], int)
        self.assertEqual((brisk["name"], brisk["kind"], brisk["target"], brisk["unit"], brisk["direction"], brisk["counts"]),
                         ("Brisk walking", "more", 150, "min", None, BRISK["counts"]))
        self.assertEqual(brisk["rule"], "At least 150 min a week")
        self.assertEqual(brisk["since"], "2026-12-09", "since is the date of now when the goal was added")

        carbs = self.srv.goal(CARBS, now=NOW)
        self.assertEqual((carbs["kind"], carbs["target"], carbs["unit"], carbs["direction"]), ("less", 3, "big portions", None))
        self.assertEqual(carbs["rule"], "At most 3 big portions a week")
        alcohol = self.srv.goal(ALCOHOL, now=NOW)
        self.assertEqual(alcohol["rule"], "None: 0 drinks a week")

        weight = self.srv.goal(dict(WEIGHT, target=180), now=NOW)
        self.assertEqual((weight["kind"], weight["target"], weight["unit"], weight["direction"], weight["counts"]),
                         ("number", None, "lb", "down", ""), "a number has no weekly target, whatever was sent")
        self.assertEqual(weight["rule"], "A number you log, in lb. Lower is better.")
        up = self.srv.goal({"name": "Morning weight", "kind": "number", "unit": "lb", "direction": "up"})
        self.assertEqual(up["rule"], "A number you log, in lb. Higher is better.")
        either = self.srv.goal({"name": "Evening weight", "kind": "number", "unit": "lb", "direction": "either"})
        self.assertEqual(either["rule"], "A number you log, in lb.")
        plain = self.srv.goal({"name": "Weekend weight", "kind": "number", "unit": " lb "})
        self.assertEqual((plain["direction"], plain["unit"]), ("down", "lb"), "down is the default, and the unit is trimmed")

        # listed in the order they were added, and still there after a restart
        want = ["Brisk walking", "Refined carbs", "Alcohol", "Weight", "Morning weight", "Evening weight", "Weekend weight"]
        self.assertEqual(self.names(), want)
        self.assertEqual(len({g["id"] for g in self.srv.goals()}), len(want))
        self.srv.restart()
        self.assertEqual(self.names(), want)
        again = {g["name"]: g for g in self.srv.goals()}
        self.assertEqual(again["Brisk walking"], brisk, "a goal reads back as it was made")

    def test_edit_a_goal(self):
        brisk = self.srv.goal(BRISK, now=NOW)
        r = self.srv.patch("/api/goals/%s" % brisk["id"], {"target": 200, "counts": "Brisk walks only."})
        self.assertEqual(r.status, 200, r.text[:300])
        got = r.json()
        self.assertEqual((got["id"], got["name"], got["kind"], got["target"], got["unit"], got["counts"], got["rule"], got["since"]),
                         (brisk["id"], "Brisk walking", "more", 200, "min", "Brisk walks only.", "At least 200 min a week", "2026-12-09"))
        self.assertEqual(self.srv.goals(), [got])
        # a goal can change its kind, as the Goals board's form allows
        r = self.srv.patch("/api/goals/%s" % brisk["id"], {"name": "Screen time", "kind": "less", "target": 60, "unit": "min"})
        self.assertEqual(r.status, 200, r.text[:300])
        self.assertEqual((r.json()["name"], r.json()["rule"]), ("Screen time", "At most 60 min a week"))
        r = self.srv.patch("/api/goals/%s" % brisk["id"], {"kind": "number", "unit": "lb", "direction": "up"})
        self.assertEqual(r.status, 200, r.text[:300])
        self.assertEqual((r.json()["target"], r.json()["direction"], r.json()["rule"]),
                         (None, "up", "A number you log, in lb. Higher is better."))
        # keeping its own name is not a clash
        r = self.srv.patch("/api/goals/%s" % brisk["id"], {"name": "Screen time"})
        self.assertEqual(r.status, 200, r.text[:300])
        self.assertEqual(self.srv.patch("/api/goals/987654", {"target": 1}).status, 404)

    def test_reorder_the_goals(self):
        a, b, c = (self.srv.goal(g, now=NOW) for g in (BRISK, CARBS, ALCOHOL))
        r = self.srv.put("/api/goals/order", {"order": [c["id"], a["id"], b["id"]]})
        self.assertEqual(r.status, 200, r.text[:300])
        self.assertEqual([g["name"] for g in r.json()["goals"]], ["Alcohol", "Brisk walking", "Refined carbs"])
        self.assertEqual(self.names(), ["Alcohol", "Brisk walking", "Refined carbs"])
        self.assertEqual([row["name"] for row in self.srv.week(NOW)["rows"]], ["Alcohol", "Brisk walking", "Refined carbs"],
                         "the week follows the user's order")
        d = self.srv.goal(WEIGHT, now=NOW)
        self.assertEqual(self.names(), ["Alcohol", "Brisk walking", "Refined carbs", "Weight"], "a new goal is placed last")
        self.srv.restart()
        self.assertEqual(self.names(), ["Alcohol", "Brisk walking", "Refined carbs", "Weight"], "the order was lost in a restart")
        for order in ([a["id"], b["id"]], [a["id"], b["id"], c["id"], d["id"], 987654], [a["id"], a["id"], b["id"], c["id"]],
                      [], "last first", None):
            self.assertRefused(self.srv.put("/api/goals/order", {"order": order}), "the order %r" % (order,))
        self.assertEqual(self.names(), ["Alcohol", "Brisk walking", "Refined carbs", "Weight"], "a refused order changed the order")

    def test_bad_goals_are_refused(self):
        self.srv.goal(ALCOHOL, now=NOW)
        bad = [
            (dict(BRISK, name=""), "an empty name"),
            (dict(BRISK, name="   "), "a blank name"),
            ({k: v for k, v in BRISK.items() if k != "name"}, "no name"),
            (dict(BRISK, name="x" * 61), "a name of 61 characters"),
            (dict(BRISK, name="alcohol"), "a name another goal has, case ignored"),
            (dict(BRISK, kind="habit"), "an unknown kind"),
            (dict(BRISK, kind=""), "an empty kind"),
            ({k: v for k, v in BRISK.items() if k != "kind"}, "no kind"),
            (dict(BRISK, target=-1), "a target below 0"),
            (dict(BRISK, target=10001), "a target above 10000"),
            (dict(BRISK, target=2.5), "a target that is not whole"),
            (dict(BRISK, target="many"), "a target that is not a number"),
            (dict(BRISK, target=None), "a target of null"),
            ({k: v for k, v in BRISK.items() if k != "target"}, "no target"),
            (dict(CARBS, target=-1), "a limit below 0"),
            (dict(BRISK, unit=""), "an empty unit"),
            (dict(BRISK, unit="  "), "a blank unit"),
            ({k: v for k, v in BRISK.items() if k != "unit"}, "no unit"),
            ({"name": "Weight", "kind": "number", "unit": ""}, "a number with an empty unit"),
            (dict(WEIGHT, direction="sideways"), "an unknown direction"),
            ({"common": "no-such-key"}, "a common goal that does not exist"),
        ]
        for body, what in bad:
            self.assertRefused(self.srv.post("/api/goals", body), what)
        self.assertEqual(self.names(), ["Alcohol"], "a refused goal was stored")
        for target in (0, 10000):
            made = self.srv.goal(dict(BRISK, name="Walking %d" % target, target=target))
            self.assertEqual(made["target"], target, "0 and 10000 are both allowed")

        # the form's own messages
        self.assertEqual(self.srv.post("/api/goals", dict(BRISK, name="")).error_message(), "Give the goal a name.")
        self.assertEqual(self.srv.post("/api/goals", dict(BRISK, target=2.5)).error_message(), "Enter a whole number from 0 to 10000.")
        self.assertEqual(self.srv.post("/api/goals", dict(BRISK, unit="")).error_message(), "Enter a unit, such as min or servings.")
        self.assertEqual(self.srv.post("/api/goals", {"name": "Weight", "kind": "number", "unit": ""}).error_message(),
                         "Enter a unit, such as lb.")

        # a refused edit changes nothing
        brisk = self.srv.goal(BRISK)
        for patch in ({"target": 10001}, {"name": ""}, {"unit": " "}, {"kind": "habit"}, {"name": "Alcohol"}):
            self.assertRefused(self.srv.patch("/api/goals/%s" % brisk["id"], patch), "the edit %r" % patch)
        self.assertEqual([g for g in self.srv.goals() if g["id"] == brisk["id"]], [brisk])

    def test_deleting_a_goal_keeps_every_entry(self):
        carbs, brisk = self.srv.goal(CARBS, now="2026-12-07T06:00"), self.srv.goal(BRISK, now="2026-12-07T06:00")
        walk = self.srv.create({"kind": "exercise", "at": "2026-12-07T18:20", "title": "Brisk walk, 18 min", "minutes": 18,
                                "goals": [acc.link(brisk, 18)]})
        lunch = self.srv.create({"kind": "meal", "at": "2026-12-08T12:30", "title": "Beef noodle soup, large bowl",
                                 "line": "A full bowl of noodles counts toward Refined carbs.",
                                 "goals": [acc.link(carbs, 1), acc.link(brisk, 5)]})
        self.srv.create({"kind": "weight", "at": "2026-12-09T07:10", "pounds": 187.4})
        self.assertEqual(self.srv.rows(NOW)["Brisk walking"]["total"], "23 of 150 min")

        r = self.srv.delete("/api/goals/%s" % brisk["id"])
        self.assertIn(r.status, (200, 204), r.text[:300])
        self.assertEqual(self.names(), ["Refined carbs"])
        self.assertEqual(self.srv.delete("/api/goals/%s" % brisk["id"]).status, 404)
        log = {e["id"]: e for e in self.srv.entries()}
        self.assertEqual(len(log), 3, "deleting a goal must keep every entry")
        self.assertEqual((log[walk["id"]]["title"], log[walk["id"]]["minutes"], log[walk["id"]]["at"]),
                         ("Brisk walk, 18 min", 18, "2026-12-07T18:20"))
        self.assertEqual(log[walk["id"]]["goals"], [], "the links to a deleted goal are gone")
        self.assertEqual(acc.links(log[lunch["id"]]), [("Refined carbs", 1)], "the links to the other goals stay")
        self.assertEqual(log[lunch["id"]]["line"], "A full bowl of noodles counts toward Refined carbs.")
        self.assertEqual([row["name"] for row in self.srv.week(NOW)["rows"]], ["Refined carbs"])
        exported = self.srv.get("/api/export.json").json()["entries"]
        self.assertEqual(sorted(e["id"] for e in exported), sorted(log))

        # a goal of the same name, added again, starts from nothing
        self.srv.goal(BRISK, now=NOW)
        self.assertEqual(self.srv.rows(NOW)["Brisk walking"]["total"], "0 of 150 min")
        self.assertEqual(self.srv.entries("?from=2026-12-07&to=2026-12-07")[0]["goals"], [])


class CommonGoalsTest(GoalsBase):
    def common(self):
        r = self.srv.get("/api/goals/common")
        self.assertEqual(r.status, 200, r.text[:300])
        return r.json()["common"]

    def test_listing_them_stores_nothing(self):
        self.srv.create({"kind": "weight", "at": "2026-12-09T07:10", "pounds": 187.4})
        before = self.srv.db_dump()
        got = self.common()
        self.assertEqual([(c["key"], c["name"], c["kind"], c["target"], c["unit"], c["direction"], c["counts"], c["rule"]) for c in got],
                         COMMON)
        for c in got:
            self.assertIs(c["added"], False)
        self.common()
        self.assertEqual(self.srv.goals(), [], "listing the common goals added a goal")
        self.assertEqual(self.srv.week(NOW)["rows"], [])
        self.assertEqual(self.srv.db_dump(), before, "listing the common goals wrote to the database")

    def test_adding_one_creates_exactly_that_goal(self):
        made = self.srv.goal("fish", now=NOW)
        self.assertEqual((made["name"], made["kind"], made["target"], made["unit"], made["direction"], made["counts"], made["rule"], made["since"]),
                         ("Fish", "more", 2, "servings", None, "Salmon, sardines, mackerel or trout.", "At least 2 servings a week", "2026-12-09"))
        self.assertEqual(self.srv.goals(), [made], "adding one common goal adds that goal and no other")
        self.assertEqual([(c["key"], c["added"]) for c in self.common()],
                         [("brisk", False), ("strength", False), ("dinnerwalk", False), ("fish", True), ("drinks", False), ("weight", False)])
        self.assertRefused(self.srv.post("/api/goals", {"common": "fish"}), "a common goal that is already there")
        self.assertEqual(self.names(), ["Fish"])

        weight = self.srv.goal("weight", now=NOW)
        self.assertEqual((weight["name"], weight["kind"], weight["target"], weight["unit"], weight["direction"], weight["counts"]),
                         ("Weight", "number", None, "lb", "down", ""))
        self.assertEqual(self.names(), ["Fish", "Weight"])
        # a goal the user wrote under a common goal's name counts as that one being there
        self.srv.goal({"name": "strength", "kind": "more", "target": 3, "unit": "sessions"})
        self.assertEqual([c["key"] for c in self.common() if c["added"]], ["strength", "fish", "weight"])
        # once it is edited or deleted, the suggestion is free again
        self.assertEqual(self.srv.patch("/api/goals/%s" % made["id"], {"name": "Oily fish", "target": 3}).status, 200)
        self.assertIn(self.srv.delete("/api/goals/%s" % weight["id"]).status, (200, 204))
        self.assertEqual([c["key"] for c in self.common() if c["added"]], ["strength"])
        fish = [c for c in self.common() if c["key"] == "fish"][0]
        self.assertEqual((fish["target"], fish["name"]), (2, "Fish"), "editing a goal must not change the suggestion it came from")


class TargetDateTest(GoalsBase):
    def test_a_date_to_work_toward(self):
        r = self.srv.get("/api/target-date?now=" + NOW)
        self.assertEqual(r.status, 200, r.text[:300])
        self.assertEqual(r.json(), {"target_date": None}, "a new data folder has no date to work toward")
        r = self.srv.put("/api/target-date", {"label": "Blood test", "date": "2027-03-09", "now": NOW})
        self.assertEqual(r.status, 200, r.text[:300])
        self.assertEqual(r.json(), {"target_date": {"label": "Blood test", "date": "2027-03-09", "days_away": 90}})
        self.assertEqual(self.srv.get("/api/today?now=" + NOW).json()["target_date"],
                         {"label": "Blood test", "date": "2027-03-09", "days_away": 90})
        self.srv.restart()
        self.assertEqual(self.srv.get("/api/target-date?now=2027-03-08T23:00").json()["target_date"]["days_away"], 1)
        self.assertEqual(self.srv.get("/api/target-date?now=2027-03-09T00:30").json()["target_date"]["days_away"], 0)
        self.assertEqual(self.srv.get("/api/target-date?now=2027-03-12T08:00").json()["target_date"]["days_away"], -3)

        for body in ({"label": "", "date": "2027-03-09"}, {"label": "Blood test"}, {"label": "Blood test", "date": "soon"},
                     {"label": "Blood test", "date": "2027-02-30"}, {"date": "2027-03-09"}, {"label": "x" * 61, "date": "2027-03-09"}):
            r = self.srv.put("/api/target-date", body)
            self.assertRefused(r, "the date %r" % body)
            self.assertEqual(r.error_message(), "Enter what it is and pick a date.")
        self.assertEqual(self.srv.get("/api/target-date?now=" + NOW).json()["target_date"]["label"], "Blood test")

        r = self.srv.delete("/api/target-date")
        self.assertEqual(r.status, 200, r.text[:300])
        self.assertEqual(self.srv.get("/api/target-date?now=" + NOW).json(), {"target_date": None})
        self.assertIsNone(self.srv.get("/api/today?now=" + NOW).json()["target_date"])


if __name__ == "__main__":
    unittest.main()
