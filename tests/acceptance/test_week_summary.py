"""Week summary: the six plan rows (aerobic minutes, strength, dinner walk, fatty fish, sugary
drinks, alcohol) with counts, targets and per-day states computed from entries, and the plan
week from the start date. The data is the Wednesday of the mockup's Today board."""

import unittest

import acc

START = "2026-12-07"            # a Monday
NOW = "2026-12-09T19:20"        # the Wednesday of week 1, after dinner

LOG = [
    {"kind": "exercise", "at": "2026-12-07T18:20", "title": "Brisk walk, 18 min", "counts_as": "aerobic", "minutes": 18},
    {"kind": "exercise", "at": "2026-12-07T19:40", "title": "Easy walk after dinner, 12 min", "counts_as": "dinner_walk", "minutes": 12, "source": "tap"},
    {"kind": "exercise", "at": "2026-12-08T18:00", "title": "Strength circuit, one round", "counts_as": "strength", "minutes": 20},
    {"kind": "weight", "at": "2026-12-09T07:10", "pounds": 187.4},
    {"kind": "meal", "at": "2026-12-09T07:35", "title": "Two eggs, whole-grain toast, black coffee", "tags": ["added_sugar:none", "whole_grain"]},
    {"kind": "meal", "at": "2026-12-09T12:25", "title": "Salmon sashimi (7 slices), seaweed salad, miso soup, half bowl of white rice", "tags": ["fatty_fish", "refined_carbs:small"]},
    {"kind": "drink", "at": "2026-12-09T15:10", "title": "Milk tea with boba, 16 oz", "tags": ["added_sugar:high"]},
    {"kind": "exercise", "at": "2026-12-09T17:45", "title": "Brisk walk, 22 min, 1.2 mi", "counts_as": "aerobic", "minutes": 22, "source": "photo"},
    {"kind": "meal", "at": "2026-12-09T19:05", "title": "Chicken and broccoli stir-fry, half bowl of brown rice", "tags": ["added_sugar:none", "whole_grain"]},
]

KEYS = ["aerobic", "strength", "dinner_walk", "fatty_fish", "sugary_drinks", "alcohol"]


def new_server(test, start=START, log=LOG):
    srv = acc.Server()
    test.addCleanup(srv.close)
    srv.start()
    srv.start_plan(start)
    for e in log:
        srv.create(e)
    return srv


class WeekBase(unittest.TestCase):
    def week(self, srv, now=NOW):
        r = srv.get("/api/week?now=" + now)
        self.assertEqual(r.status, 200, r.text[:300])
        w = r.json()
        self.assertEqual([row.get("key") for row in w.get("rows", [])], KEYS, "the six rows, in the order of spec/plan.md")
        for row in w["rows"]:
            self.assertEqual(len(row["days"]), 7, "row %s needs seven day states" % row["key"])
        return w, {row["key"]: row for row in w["rows"]}

    def assertRow(self, row, count, target, total, days):
        self.assertEqual((row["count"], row["target"], row["total"]), (count, target, total), "row %s" % row["key"])
        self.assertEqual(row["days"], days, "day states of row %s (Monday first)" % row["key"])


class MockupWednesdayTest(WeekBase):
    def test_the_six_rows_of_the_mockup(self):
        srv = new_server(self)
        w, rows = self.week(srv)
        self.assertEqual((w["week_start"], w["today"], w["plan_week"]), ("2026-12-07", "2026-12-09", 1))
        self.assertEqual([r["name"] for r in w["rows"]],
                         ["Aerobic", "Strength", "Dinner walk", "Fatty fish", "Sugary drinks", "Alcohol"])
        self.assertRow(rows["aerobic"], 40, 100, "40 of 100 min", ["on", "none", "on", "none", "none", "plan", "plan"])
        self.assertRow(rows["strength"], 1, 2, "1 of 2 sessions", ["none", "on", "none", "none", "plan", "none", "none"])
        self.assertRow(rows["dinner_walk"], 1, 7, "1 of 7 days", ["on", "missed", "due", "plan", "plan", "plan", "plan"])
        self.assertRow(rows["fatty_fish"], 1, 2, "1 of 2 servings", ["none", "none", "on", "none", "none", "none", "none"])
        self.assertRow(rows["sugary_drinks"], 1, 0, "1 this week", ["on", "on", "off", "none", "none", "none", "none"])
        self.assertRow(rows["alcohol"], 0, 0, "0 drinks", ["on", "on", "due", "none", "none", "none", "none"])

    def test_the_rows_follow_the_entries(self):
        srv = new_server(self)
        # tonight's dinner walk, logged with one tap
        srv.create({"kind": "exercise", "at": "2026-12-09T19:42", "title": "Easy walk after dinner, 12 min",
                    "counts_as": "dinner_walk", "minutes": 12, "source": "tap"})
        _, rows = self.week(srv, "2026-12-09T19:45")
        self.assertRow(rows["dinner_walk"], 2, 7, "2 of 7 days", ["on", "missed", "on", "plan", "plan", "plan", "plan"])
        self.assertRow(rows["aerobic"], 40, 100, "40 of 100 min", ["on", "none", "on", "none", "none", "plan", "plan"])

        # an easy walk counts for nothing; a beer and a glass of wine are two drinks, off plan
        srv.create({"kind": "exercise", "at": "2026-12-09T20:30", "title": "Easy walk, 15 min", "counts_as": "none", "minutes": 15})
        beer = srv.create({"kind": "drink", "at": "2026-12-09T20:40", "title": "Beer, one bottle", "tags": ["alcohol"]})
        _, rows = self.week(srv, "2026-12-09T21:00")
        self.assertRow(rows["aerobic"], 40, 100, "40 of 100 min", ["on", "none", "on", "none", "none", "plan", "plan"])
        self.assertRow(rows["alcohol"], 1, 0, "1 drink", ["on", "on", "off", "none", "none", "none", "none"])
        srv.create({"kind": "drink", "at": "2026-12-09T20:55", "title": "Red wine, one glass", "tags": ["alcohol"]})
        _, rows = self.week(srv, "2026-12-09T21:00")
        self.assertRow(rows["alcohol"], 2, 0, "2 drinks", ["on", "on", "off", "none", "none", "none", "none"])
        self.assertRow(rows["sugary_drinks"], 1, 0, "1 this week", ["on", "on", "off", "none", "none", "none", "none"])

        # deleting an entry takes it out of the week again
        self.assertIn(srv.delete("/api/entries/%s" % beer["id"]).status, (200, 204))
        _, rows = self.week(srv, "2026-12-09T21:00")
        self.assertEqual((rows["alcohol"]["count"], rows["alcohol"]["total"]), (1, "1 drink"))

    def test_the_next_morning(self):
        srv = new_server(self)
        # Thursday 8:00: a walk that is still being timed marks the day and adds no minutes
        srv.create({"kind": "exercise", "at": "2026-12-10T07:40", "title": "Walk, outdoors", "counts_as": "aerobic", "running": True})
        w, rows = self.week(srv, "2026-12-10T08:00")
        self.assertEqual(w["today"], "2026-12-10")
        self.assertRow(rows["aerobic"], 40, 100, "40 of 100 min", ["on", "none", "on", "on", "none", "plan", "plan"])
        self.assertRow(rows["dinner_walk"], 1, 7, "1 of 7 days", ["on", "missed", "missed", "due", "plan", "plan", "plan"])
        self.assertRow(rows["sugary_drinks"], 1, 0, "1 this week", ["on", "on", "off", "due", "none", "none", "none"])
        self.assertRow(rows["alcohol"], 0, 0, "0 drinks", ["on", "on", "on", "due", "none", "none", "none"])
        self.assertRow(rows["strength"], 1, 2, "1 of 2 sessions", ["none", "on", "none", "none", "plan", "none", "none"])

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
        self.assertEqual((t["plan"]["week"], t["plan"]["day"]), (1, 3))


class PlanWeekTest(WeekBase):
    def test_the_plan_week_counts_from_the_start_date(self):
        srv = new_server(self, log=[])
        for now, week, day in (("2026-12-07T06:00", 1, 1), ("2026-12-09T19:20", 1, 3), ("2026-12-13T23:00", 1, 7),
                               ("2026-12-14T00:30", 2, 8), ("2026-12-21T09:00", 3, 15), ("2027-02-01T09:00", 9, 57)):
            r = srv.get("/api/plan?now=" + now)
            self.assertEqual(r.status, 200, r.text[:300])
            p = r.json()
            self.assertEqual((p["start_date"], p["week"], p["day"], p["days"]), (START, week, day, 90), "at %s" % now)
        self.assertEqual(srv.get("/api/plan?now=" + NOW).json()["retest"], "early March")

    def test_the_aerobic_target_steps_up_with_the_plan_week(self):
        srv = new_server(self, log=[])
        for now, plan_week, target in (("2026-12-09T19:20", 1, 100), ("2026-12-16T12:00", 2, 100),
                                       ("2026-12-21T09:00", 3, 150), ("2027-01-20T09:00", 7, 150),
                                       ("2027-02-01T09:00", 9, 200)):
            w, rows = self.week(srv, now)
            self.assertEqual(w["plan_week"], plan_week, "at %s" % now)
            self.assertRow(rows["aerobic"], 0, target, "0 of %d min" % target, rows["aerobic"]["days"])
            self.assertEqual(srv.get("/api/plan?now=" + now).json()["aerobic_target"], target)
        # Monday of week 3: an empty week, seen on its first morning
        w, rows = self.week(srv, "2026-12-21T09:00")
        self.assertEqual(w["week_start"], "2026-12-21")
        self.assertEqual(rows["aerobic"]["days"], ["due", "none", "plan", "none", "none", "plan", "plan"])
        self.assertEqual(rows["strength"]["days"], ["none", "plan", "none", "none", "plan", "none", "none"])
        self.assertEqual(rows["dinner_walk"]["days"], ["due", "plan", "plan", "plan", "plan", "plan", "plan"])
        self.assertEqual(rows["fatty_fish"]["days"], ["none"] * 7)
        self.assertEqual(rows["sugary_drinks"]["days"], ["due", "none", "none", "none", "none", "none", "none"])

    def test_days_before_the_start_date_are_empty(self):
        # the plan starts on a Wednesday; it is Thursday noon
        srv = new_server(self, start="2026-12-09", log=[])
        w, rows = self.week(srv, "2026-12-10T12:00")
        self.assertEqual((w["week_start"], w["plan_week"]), ("2026-12-07", 1))
        self.assertEqual(rows["aerobic"]["days"], ["none", "none", "missed", "none", "none", "plan", "plan"])
        self.assertEqual(rows["strength"]["days"], ["none", "none", "none", "none", "plan", "none", "none"])
        self.assertEqual(rows["dinner_walk"]["days"], ["none", "none", "missed", "due", "plan", "plan", "plan"])
        self.assertEqual(rows["sugary_drinks"]["days"], ["none", "none", "on", "due", "none", "none", "none"])
        self.assertEqual(rows["alcohol"]["days"], ["none", "none", "on", "due", "none", "none", "none"])
        p = srv.get("/api/plan?now=2026-12-10T12:00").json()
        self.assertEqual((p["week"], p["day"]), (1, 2))


if __name__ == "__main__":
    unittest.main()
