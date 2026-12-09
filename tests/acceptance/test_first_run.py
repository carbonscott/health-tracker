"""First run: a fresh data folder has no goals, targets or reminders; the week has no goal
rows; Today shows the first-open empty state. Nothing is preset, and nothing appears by
itself: not after a restart, and not by looking at the suggestions."""

import glob
import os
import unittest

import acc

NOW = "2026-12-09T09:00"


class FirstRunTest(unittest.TestCase):
    def setUp(self):
        self.srv = acc.Server()
        self.addCleanup(self.srv.close)
        self.srv.start()

    def assertNothingPreset(self):
        self.assertEqual(self.srv.goals(), [], "a new data folder has no goals")
        r = self.srv.get("/api/reminders?now=" + NOW)
        self.assertEqual((r.status, r.json().get("reminders")), (200, []), "a new data folder has no reminders")
        self.assertEqual(self.srv.get("/api/reminders/ideas").json().get("ideas"), [], "no goals, no reminder ideas")
        w = self.srv.week(NOW)
        self.assertEqual(w["rows"], [], "no goals, no rows in the week")
        self.assertEqual((w["week_start"], w["today"]), ("2026-12-07", "2026-12-09"))
        self.assertNotIn("plan_week", w)
        self.assertEqual(self.srv.get("/api/target-date?now=" + NOW).json(), {"target_date": None})
        self.assertEqual(self.srv.get("/api/plan?now=" + NOW).status, 404, "v2's built-in plan is gone")

    def test_today_on_first_open(self):
        r = self.srv.get("/api/today?now=" + NOW)
        self.assertEqual(r.status, 200, r.text[:300])
        t = r.json()
        self.assertEqual(t["date"], "2026-12-09")
        self.assertEqual(t["entries"], [], "nothing is logged yet")
        self.assertIsNone(t["reminder"], "there is no reminder, so none is due")
        self.assertIsNone(t["weight"])
        self.assertIsNone(t["target_date"])
        self.assertNotIn("plan", t, "v3 has no built-in plan")
        self.assertEqual((t["summary"]["meals"], t["summary"]["drinks"], t["summary"]["moving_minutes"]), (0, 0, 0))
        for now in ("2026-12-10T07:05", "2026-12-10T19:40", "2026-12-12T09:05", "2026-12-12T11:35", "2026-12-11T18:05"):
            self.assertIsNone(self.srv.get("/api/today?now=" + now).json()["reminder"],
                              "at %s one of v2's six plan reminders would have been due; v3 has none" % now)

    def test_nothing_is_preset(self):
        self.assertNothingPreset()
        # looking at the suggestions adds nothing
        self.assertEqual(len(self.srv.get("/api/goals/common").json()["common"]), 6)
        self.assertNothingPreset()
        self.srv.restart()
        self.assertNothingPreset()

    def test_the_database_holds_no_goal_target_or_reminder(self):
        self.srv.create({"kind": "meal", "at": "2026-12-09T08:00", "title": "Oatmeal with walnuts and blueberries"})
        self.srv.get("/api/week?now=" + NOW)
        self.srv.get("/api/today?now=" + NOW)
        self.srv.get("/api/reminders?now=" + NOW)
        self.srv.restart()
        for table, rows in self.srv.db_dump():
            if table == "reminders" or "goal" in table or "target" in table or "plan" in table:
                self.assertEqual(rows, [], "the table %s of a new data folder holds rows that the user never added" % table)
        self.assertEqual(glob.glob(os.path.join(self.srv.data, "backups", "before-v3-*")), [],
                         "a new data folder is no v2 database: it gets no before-v3 copy")

    def test_an_entry_saves_without_any_goal(self):
        e = self.srv.create({"kind": "meal", "at": "2026-12-09T08:00", "title": "Oatmeal with walnuts and blueberries"})
        self.assertEqual((e["goals"], e["line"]), ([], ""))
        t = self.srv.get("/api/today?now=" + NOW).json()
        self.assertEqual([x["title"] for x in t["entries"]], ["Oatmeal with walnuts and blueberries"])
        self.assertEqual(t["summary"]["meals"], 1)
        self.assertEqual(self.srv.week(NOW)["rows"], [], "the log works without goals, and the week stays empty")


if __name__ == "__main__":
    unittest.main()
