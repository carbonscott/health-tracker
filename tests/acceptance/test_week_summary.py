"""Week summary: one row for each goal, in the user's order, with name, unit, target, total
and per-day states computed from the entries; a goal added later appears without a restart;
there is no plan week. The data is the Wednesday of the mockup's board 3."""

import unittest

import acc

MONDAY = "2026-12-07T06:00"     # when the goals are added
NOW = "2026-12-09T19:20"        # the Wednesday of the mockup, after dinner

# The goals of board 3, in its order: five common goals, then two the user wrote.
GOALS = ["brisk", "strength", "dinnerwalk", "fish", "drinks",
         {"name": "Refined carbs", "kind": "less", "target": 3, "unit": "big portions",
          "counts": "A full bowl of white rice, white bread or noodles. Half a bowl or less does not count."},
         {"name": "Alcohol", "kind": "less", "target": 0, "unit": "drinks", "counts": "Beer, wine and spirits."}]
NAMES = ["Brisk walking", "Strength", "Dinner walk", "Fish", "Sugary drinks", "Refined carbs", "Alcohol"]
REMINDED = ["Brisk walking", "Strength", "Dinner walk"]      # the reminder ideas the user added

# The log of board 3: what each entry is, and what it counts toward (goal name, amount).
LOG = [
    ({"kind": "exercise", "at": "2026-12-07T18:20", "title": "Brisk walk, 18 min", "minutes": 18}, [("Brisk walking", 18)]),
    ({"kind": "exercise", "at": "2026-12-07T19:40", "title": "Easy walk after dinner, 12 min", "minutes": 12, "source": "tap"}, [("Dinner walk", 1)]),
    ({"kind": "exercise", "at": "2026-12-08T18:00", "title": "Strength circuit, one round", "minutes": 20}, [("Strength", 1)]),
    ({"kind": "weight", "at": "2026-12-09T07:10", "pounds": 187.4}, []),
    ({"kind": "meal", "at": "2026-12-09T07:35", "title": "Two eggs, whole-grain toast, black coffee"}, []),
    ({"kind": "meal", "at": "2026-12-09T12:25", "title": "Salmon sashimi (7 slices), seaweed salad, miso soup, half bowl of white rice"}, [("Fish", 1)]),
    ({"kind": "drink", "at": "2026-12-09T15:10", "title": "Milk tea with boba, 16 oz"}, [("Sugary drinks", 1)]),
    ({"kind": "exercise", "at": "2026-12-09T17:45", "title": "Brisk walk, 22 min, 1.2 mi", "minutes": 22, "source": "photo"}, [("Brisk walking", 22)]),
    ({"kind": "meal", "at": "2026-12-09T19:05", "title": "Chicken and broccoli stir-fry, half bowl of brown rice"}, []),
]


def new_server(test, goals=GOALS, reminded=REMINDED, log=LOG, added=MONDAY):
    srv = acc.Server()
    test.addCleanup(srv.close)
    srv.start()
    srv.ids = {}
    for g in goals:
        made = srv.goal(g, now=added)
        srv.ids[made["name"]] = made["id"]
    for name in reminded:
        srv.remind({"goal_id": srv.ids[name]})
    for entry, counts in log:
        log_entry(srv, entry, counts)
    return srv


def log_entry(srv, entry, counts=()):
    return srv.create(dict(entry, goals=[{"id": srv.ids[name], "amount": amount} for name, amount in counts]))


class WeekBase(unittest.TestCase):
    def week(self, srv, now=NOW, names=NAMES):
        w = srv.week(now)
        self.assertEqual([row.get("name") for row in w["rows"]], names, "one row for each goal, in the user's order")
        for row in w["rows"]:
            self.assertEqual(len(row["days"]), 7, "row %s needs seven day states" % row["name"])
            self.assertEqual(row["goal_id"], srv.ids[row["name"]])
        self.assertNotIn("plan_week", w, "v3 has no plan week")
        return w, {row["name"]: row for row in w["rows"]}

    def assertRow(self, row, count, target, total, days):
        self.assertEqual((row["count"], row["target"], row["total"]), (count, target, total), "row %s" % row["name"])
        self.assertEqual(row["days"], days, "day states of row %s (Monday first)" % row["name"])


class MockupWednesdayTest(WeekBase):
    def test_the_seven_rows_of_the_mockup(self):
        srv = new_server(self)
        w, rows = self.week(srv)
        self.assertEqual((w["week_start"], w["today"]), ("2026-12-07", "2026-12-09"))
        self.assertEqual([(r["kind"], r["unit"]) for r in w["rows"]],
                         [("more", "min"), ("more", "sessions"), ("more", "days"), ("more", "servings"),
                          ("less", "drinks"), ("less", "big portions"), ("less", "drinks")])
        self.assertRow(rows["Brisk walking"], 40, 150, "40 of 150 min", ["on", "none", "on", "none", "none", "plan", "plan"])
        self.assertRow(rows["Strength"], 1, 2, "1 of 2 sessions", ["none", "on", "none", "none", "plan", "none", "none"])
        self.assertRow(rows["Dinner walk"], 1, 7, "1 of 7 days", ["on", "missed", "due", "plan", "plan", "plan", "plan"])
        self.assertRow(rows["Fish"], 1, 2, "1 of 2 servings", ["none", "none", "on", "none", "none", "none", "none"])
        self.assertRow(rows["Sugary drinks"], 1, 0, "1, limit 0", ["on", "on", "off", "none", "none", "none", "none"])
        self.assertRow(rows["Refined carbs"], 0, 3, "0, limit 3", ["on", "on", "on", "none", "none", "none", "none"])
        self.assertRow(rows["Alcohol"], 0, 0, "0, limit 0", ["on", "on", "on", "none", "none", "none", "none"])

    def test_the_rows_follow_the_entries(self):
        srv = new_server(self)
        # tonight's dinner walk, logged with one tap
        log_entry(srv, {"kind": "exercise", "at": "2026-12-09T19:42", "title": "Walk after dinner", "source": "tap"},
                  [("Dinner walk", 1)])
        _, rows = self.week(srv, "2026-12-09T19:45")
        self.assertRow(rows["Dinner walk"], 2, 7, "2 of 7 days", ["on", "missed", "on", "plan", "plan", "plan", "plan"])
        self.assertRow(rows["Brisk walking"], 40, 150, "40 of 150 min", ["on", "none", "on", "none", "none", "plan", "plan"])

        # an easy walk counts toward nothing; a beer and a glass of wine are two drinks, over a limit of none
        log_entry(srv, {"kind": "exercise", "at": "2026-12-09T20:30", "title": "Easy walk, 15 min", "minutes": 15})
        beer = log_entry(srv, {"kind": "drink", "at": "2026-12-09T20:40", "title": "Beer, one bottle"}, [("Alcohol", 1)])
        _, rows = self.week(srv, "2026-12-09T21:00")
        self.assertRow(rows["Brisk walking"], 40, 150, "40 of 150 min", ["on", "none", "on", "none", "none", "plan", "plan"])
        self.assertRow(rows["Alcohol"], 1, 0, "1, limit 0", ["on", "on", "off", "none", "none", "none", "none"])
        log_entry(srv, {"kind": "drink", "at": "2026-12-09T20:55", "title": "Red wine, one glass"}, [("Alcohol", 1)])
        _, rows = self.week(srv, "2026-12-09T21:00")
        self.assertRow(rows["Alcohol"], 2, 0, "2, limit 0", ["on", "on", "off", "none", "none", "none", "none"])
        self.assertRow(rows["Sugary drinks"], 1, 0, "1, limit 0", ["on", "on", "off", "none", "none", "none", "none"])

        # deleting an entry takes it out of the week again
        self.assertIn(srv.delete("/api/entries/%s" % beer["id"]).status, (200, 204))
        _, rows = self.week(srv, "2026-12-09T21:00")
        self.assertEqual((rows["Alcohol"]["count"], rows["Alcohol"]["total"]), (1, "1, limit 0"))

    def test_a_limit_is_passed_only_when_the_weeks_count_goes_above_it(self):
        srv = new_server(self)
        # at most 3 big portions a week: two on Monday and one on Tuesday are within it, Wednesday's is the fourth
        log_entry(srv, {"kind": "meal", "at": "2026-12-07T12:30", "title": "Beef noodle soup, two bowls"}, [("Refined carbs", 2)])
        log_entry(srv, {"kind": "meal", "at": "2026-12-08T08:00", "title": "White toast, four slices"}, [("Refined carbs", 1)])
        _, rows = self.week(srv)
        self.assertRow(rows["Refined carbs"], 3, 3, "3, limit 3", ["on", "on", "on", "none", "none", "none", "none"])
        log_entry(srv, {"kind": "meal", "at": "2026-12-09T19:10", "title": "Full bowl of white rice"}, [("Refined carbs", 1)])
        _, rows = self.week(srv)
        self.assertRow(rows["Refined carbs"], 4, 3, "4, limit 3", ["on", "on", "off", "none", "none", "none", "none"])
        # half a serving is a number with one decimal
        log_entry(srv, {"kind": "meal", "at": "2026-12-09T19:15", "title": "A few slices of smoked salmon"}, [("Fish", 0.5)])
        _, rows = self.week(srv)
        self.assertRow(rows["Fish"], 1.5, 2, "1.5 of 2 servings", ["none", "none", "on", "none", "none", "none", "none"])

    def test_the_next_morning(self):
        srv = new_server(self)
        # Thursday 8:00: a walk that is still being timed marks the day and adds no minutes
        log_entry(srv, {"kind": "exercise", "at": "2026-12-10T07:40", "title": "Walk, outdoors", "running": True},
                  [("Brisk walking", 0)])
        w, rows = self.week(srv, "2026-12-10T08:00")
        self.assertEqual(w["today"], "2026-12-10")
        self.assertRow(rows["Brisk walking"], 40, 150, "40 of 150 min", ["on", "none", "on", "on", "none", "plan", "plan"])
        self.assertRow(rows["Dinner walk"], 1, 7, "1 of 7 days", ["on", "missed", "missed", "due", "plan", "plan", "plan"])
        self.assertRow(rows["Sugary drinks"], 1, 0, "1, limit 0", ["on", "on", "off", "on", "none", "none", "none"])
        self.assertRow(rows["Alcohol"], 0, 0, "0, limit 0", ["on", "on", "on", "on", "none", "none", "none"])
        self.assertRow(rows["Strength"], 1, 2, "1 of 2 sessions", ["none", "on", "none", "none", "plan", "none", "none"])

    def test_today_lists_the_day_newest_first(self):
        srv = new_server(self)
        r = srv.get("/api/today?now=" + NOW)
        self.assertEqual(r.status, 200, r.text[:300])
        t = r.json()
        self.assertEqual(t["date"], "2026-12-09")
        self.assertEqual([e["at"] for e in t["entries"]],
                         ["2026-12-09T19:05", "2026-12-09T17:45", "2026-12-09T15:10",
                          "2026-12-09T12:25", "2026-12-09T07:35", "2026-12-09T07:10"])
        self.assertEqual((t["summary"]["meals"], t["summary"]["drinks"], t["summary"]["moving_minutes"]), (3, 1, 22))
        self.assertNotIn("plan", t, "v3 has no built-in plan")
        # each entry says what it counts toward, with the goal's total for the week up to that entry
        by_time = {e["at"]: e for e in t["entries"]}
        walk = by_time["2026-12-09T17:45"]["goals"]
        self.assertEqual(len(walk), 1)
        self.assertEqual((walk[0]["id"], walk[0]["amount"], walk[0]["name"], walk[0]["kind"], walk[0]["target"],
                          walk[0]["unit"], walk[0]["week_total"]),
                         (srv.ids["Brisk walking"], 22, "Brisk walking", "more", 150, "min", 40))
        tea = by_time["2026-12-09T15:10"]["goals"]
        self.assertEqual([(l["name"], l["amount"], l["target"], l["week_total"]) for l in tea], [("Sugary drinks", 1, 0, 1)])
        self.assertEqual(by_time["2026-12-09T19:05"]["goals"], [], "an entry that no goal covers counts nowhere")
        monday = [e for e in srv.entries("?from=2026-12-07&to=2026-12-07") if e["minutes"] == 18][0]
        self.assertEqual(monday["goals"][0]["week_total"], 18, "Monday's walk was the first of its week")


class GoalsDriveTheWeekTest(WeekBase):
    def test_there_is_no_plan_and_no_row_without_a_goal(self):
        srv = new_server(self, goals=[], reminded=[], log=[(e, []) for e, _ in LOG])
        w, _ = self.week(srv, names=[])
        self.assertEqual(w["rows"], [], "no goals, no rows: nothing is preset")
        for r in (srv.get("/api/plan?now=" + NOW), srv.put("/api/plan", {"start_date": "2026-12-07"})):
            self.assertEqual(r.status, 404, "v2's built-in plan is gone: %s answered %s" % (r.what, r.status))
            self.assertEqual(r.error_code(), "not_found")
        self.assertEqual(srv.week(NOW)["rows"], [], "asking for the plan must not bring one back")

    def test_a_goal_added_later_appears_without_a_restart(self):
        srv = new_server(self, goals=[], reminded=[], log=[(e, []) for e, _ in LOG])
        self.week(srv, names=[])
        fish = srv.goal("fish", now=NOW)
        srv.ids["Fish"] = fish["id"]
        _, rows = self.week(srv, names=["Fish"])
        self.assertRow(rows["Fish"], 0, 2, "0 of 2 servings", ["none"] * 7)
        # the lunch that is already in the log is linked to the new goal
        lunch = [e for e in srv.entries() if e["title"].startswith("Salmon sashimi")][0]
        r = srv.patch("/api/entries/%s" % lunch["id"], {"goals": [acc.link(fish, 1)]})
        self.assertEqual(r.status, 200, r.text[:300])
        _, rows = self.week(srv, names=["Fish"])
        self.assertRow(rows["Fish"], 1, 2, "1 of 2 servings", ["none", "none", "on", "none", "none", "none", "none"])

        tea_goal = srv.goal({"name": "Sweet tea", "kind": "less", "target": 2, "unit": "cups", "counts": "Milk tea, bubble tea."}, now=NOW)
        srv.ids["Sweet tea"] = tea_goal["id"]
        _, rows = self.week(srv, names=["Fish", "Sweet tea"])
        self.assertRow(rows["Sweet tea"], 0, 2, "0, limit 2", ["none", "none", "on", "none", "none", "none", "none"])

        # a changed target, a new order and a deleted goal are all in the next answer
        r = srv.patch("/api/goals/%s" % fish["id"], {"target": 3, "unit": "meals"})
        self.assertEqual(r.status, 200, r.text[:300])
        r = srv.put("/api/goals/order", {"order": [tea_goal["id"], fish["id"]]})
        self.assertEqual(r.status, 200, r.text[:300])
        _, rows = self.week(srv, names=["Sweet tea", "Fish"])
        self.assertRow(rows["Fish"], 1, 3, "1 of 3 meals", ["none", "none", "on", "none", "none", "none", "none"])
        self.assertIn(srv.delete("/api/goals/%s" % tea_goal["id"]).status, (200, 204))
        self.week(srv, names=["Fish"])

    def test_days_before_a_goal_was_added_are_empty(self):
        # the goals are added on a Wednesday; it is Thursday noon
        srv = new_server(self, goals=["dinnerwalk", "drinks"], reminded=["Dinner walk"], log=[], added="2026-12-09T09:00")
        names = ["Dinner walk", "Sugary drinks"]
        self.assertEqual([g["since"] for g in srv.goals()], ["2026-12-09", "2026-12-09"])
        w, rows = self.week(srv, "2026-12-10T12:00", names)
        self.assertEqual(w["week_start"], "2026-12-07")
        self.assertEqual(rows["Dinner walk"]["days"], ["none", "none", "missed", "due", "plan", "plan", "plan"])
        self.assertEqual(rows["Sugary drinks"]["days"], ["none", "none", "on", "on", "none", "none", "none"])
        # something from before the goal existed still counts once it is linked
        log_entry(srv, {"kind": "exercise", "at": "2026-12-07T19:30", "title": "Walk after dinner"}, [("Dinner walk", 1)])
        log_entry(srv, {"kind": "drink", "at": "2026-12-08T15:00", "title": "Cola, one can"}, [("Sugary drinks", 1)])
        _, rows = self.week(srv, "2026-12-10T12:00", names)
        self.assertRow(rows["Dinner walk"], 1, 7, "1 of 7 days", ["on", "none", "missed", "due", "plan", "plan", "plan"])
        self.assertRow(rows["Sugary drinks"], 1, 0, "1, limit 0", ["none", "off", "on", "on", "none", "none", "none"])

    def test_a_number_goal_shows_the_weight(self):
        srv = new_server(self, goals=["weight", "fish"], reminded=[], log=[])
        names = ["Weight", "Fish"]
        _, rows = self.week(srv, names=names)
        self.assertRow(rows["Weight"], None, None, "Nothing logged", ["none"] * 7)
        self.assertEqual((rows["Weight"]["kind"], rows["Weight"]["unit"]), ("number", "lb"))
        srv.create({"kind": "weight", "at": "2026-12-07T07:05", "pounds": 188.6})
        srv.create({"kind": "weight", "at": "2026-12-09T07:10", "pounds": 188})
        _, rows = self.week(srv, names=names)
        self.assertRow(rows["Weight"], 188.0, None, "188.0 lb", ["on", "none", "on", "none", "none", "none", "none"])
        # Today's weight card: the latest weight, and its change since the first weight in the log
        weight = srv.get("/api/today?now=" + NOW).json()["weight"]
        self.assertEqual((weight["pounds"], weight["change"], weight["first_date"]), (188.0, -0.6, "2026-12-07"))
        self.assertEqual(weight["series"], [{"date": "2026-12-07", "pounds": 188.6}, {"date": "2026-12-09", "pounds": 188.0}])
        # with the weigh-in reminder set, the days without a weight show it
        srv.remind({"goal_id": srv.ids["Weight"]})
        _, rows = self.week(srv, names=names)
        self.assertRow(rows["Weight"], 188.0, None, "188.0 lb", ["on", "missed", "on", "plan", "plan", "plan", "plan"])
        _, rows = self.week(srv, "2026-12-10T08:00", names)
        self.assertRow(rows["Weight"], 188.0, None, "188.0 lb", ["on", "missed", "on", "due", "plan", "plan", "plan"])
        # the week after: the latest weight still stands, and no day of the new week has one yet
        _, rows = self.week(srv, "2026-12-14T06:00", names)
        self.assertRow(rows["Weight"], 188.0, None, "188.0 lb", ["due", "plan", "plan", "plan", "plan", "plan", "plan"])


if __name__ == "__main__":
    unittest.main()
