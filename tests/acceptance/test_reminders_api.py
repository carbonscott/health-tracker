"""Reminders: the six plan defaults exist, switching one off persists, own reminders can be
added and deleted, and the reminder due at a given time is returned for Today. No push or
notification endpoint exists."""

import unittest

import acc

START = "2026-12-07"      # a Monday
EVERY_DAY = [0, 1, 2, 3, 4, 5, 6]
DEFAULTS = [   # spec/plan.md, in order: key, title in weeks 1 and 2, time, days (Monday is 0)
    ("walk", "After-dinner walk, 10 to 15 min", "19:30", EVERY_DAY),
    ("aerobic", "Brisk walk or cycling, 20 min", "17:30", [0, 2, 6]),
    ("strength", "Strength circuit, one round", "18:00", [1, 4]),
    ("long", "Longer aerobic session, 45 min", "09:00", [5]),
    ("fish", "Fatty fish, 2 servings a week", "11:30", [2, 5]),
    ("weigh", "Weigh in", "07:00", EVERY_DAY),
]


class RemindersBase(unittest.TestCase):
    def setUp(self):
        self.srv = acc.Server()
        self.addCleanup(self.srv.close)
        self.srv.start()
        self.srv.start_plan(START)

    def reminders(self, now="2026-12-09T08:00"):
        r = self.srv.get("/api/reminders?now=" + now)
        self.assertEqual(r.status, 200, r.text[:300])
        return r.json()["reminders"]

    def by_key(self, now="2026-12-09T08:00"):
        return {r["key"]: r for r in self.reminders(now) if r.get("key")}

    def switch(self, reminder, on):
        r = self.srv.patch("/api/reminders/%s" % reminder["id"], {"enabled": on})
        self.assertEqual(r.status, 200, r.text[:300])
        self.assertIs(r.json()["enabled"], on)

    def all_on(self):
        for r in self.reminders():
            if not r["enabled"]:
                self.switch(r, True)

    def due(self, now):
        r = self.srv.get("/api/today?now=" + now)
        self.assertEqual(r.status, 200, r.text[:300])
        t = r.json()
        self.assertIn("reminder", t, "GET /api/today has no \"reminder\"")
        return t["reminder"]

    def add(self, title, time, days=None):
        body = {"title": title, "time": time}
        if days is not None:
            body["days"] = days
        r = self.srv.post("/api/reminders", body)
        self.assertEqual(r.status, 201, r.text[:300])
        return r.json()


class PlanDefaultsTest(RemindersBase):
    def test_the_six_plan_defaults_exist(self):
        got = self.reminders()
        self.assertEqual(len(got), 6, "a new data folder holds the six plan defaults and nothing else")
        self.assertEqual([(r["key"], r["title"], r["time"], r["days"]) for r in got],
                         [(k, title, time, days) for k, title, time, days in DEFAULTS])
        for r in got:
            self.assertIsInstance(r["id"], int)
            self.assertIs(r["own"], False)
            self.assertIsInstance(r["enabled"], bool)

    def test_the_titles_step_up_to_the_full_schedule_in_week_3(self):
        week2 = self.by_key("2026-12-16T08:00")
        week3 = self.by_key("2026-12-21T08:00")
        self.assertEqual(week2["aerobic"]["title"], "Brisk walk or cycling, 20 min")
        self.assertEqual(week3["aerobic"]["title"], "Brisk walk or cycling, 30 min")
        self.assertEqual(week3["walk"]["title"], "After-dinner walk, 10 to 15 min")

    def test_switching_one_off_persists(self):
        self.all_on()
        weigh = self.by_key()["weigh"]
        self.switch(weigh, False)
        self.assertIs(self.by_key()["weigh"]["enabled"], False)
        self.srv.restart()
        after = self.by_key()
        self.assertIs(after["weigh"]["enabled"], False, "the switch was lost when the server restarted")
        for key in ("walk", "aerobic", "strength", "long", "fish"):
            self.assertIs(after[key]["enabled"], True)
        self.assertEqual(len(self.reminders()), 6, "a restart must not add the defaults a second time")
        self.switch(after["weigh"], True)
        self.assertIs(self.by_key()["weigh"]["enabled"], True)

    def test_a_plan_default_cannot_be_deleted(self):
        walk = self.by_key()["walk"]
        r = self.srv.delete("/api/reminders/%s" % walk["id"])
        self.assertEqual(r.status, 400, r.text[:300])
        self.assertEqual(r.error_code(), "bad_request")
        self.assertIn("walk", self.by_key())


class OwnRemindersTest(RemindersBase):
    def test_add_and_delete_your_own(self):
        tea = self.add("Unsweetened tea instead of milk tea", "15:00", [0, 1, 2, 3, 4])
        self.assertIsInstance(tea["id"], int)
        self.assertEqual((tea["title"], tea["time"], tea["days"], tea["own"], tea["enabled"]),
                         ("Unsweetened tea instead of milk tea", "15:00", [0, 1, 2, 3, 4], True, True))
        self.assertIsNone(tea.get("key"))
        water = self.add("Fill the water bottle before work", "08:00")
        self.assertEqual(water["days"], EVERY_DAY, "days defaults to every day")

        got = self.reminders()
        self.assertEqual([r["key"] for r in got[:6]], [d[0] for d in DEFAULTS], "the plan defaults come first")
        self.assertEqual([r["id"] for r in got[6:]], [tea["id"], water["id"]], "then your own, oldest first")

        self.srv.restart()
        self.assertEqual([r["id"] for r in self.reminders()[6:]], [tea["id"], water["id"]])

        r = self.srv.delete("/api/reminders/%s" % tea["id"])
        self.assertIn(r.status, (200, 204), r.text[:300])
        self.assertEqual([r["id"] for r in self.reminders()[6:]], [water["id"]])
        self.assertEqual(self.srv.delete("/api/reminders/%s" % tea["id"]).status, 404)

    def test_a_bad_reminder_is_refused(self):
        for body in ({"title": "", "time": "08:00"}, {"title": "   ", "time": "08:00"},
                     {"title": "Stretch", "time": "25:99"}, {"title": "Stretch", "time": "soon"},
                     {"title": "Stretch"}, {"title": "Stretch", "time": "08:00", "days": [7]}):
            r = self.srv.post("/api/reminders", body)
            self.assertEqual(r.status, 400, "%r: %s" % (body, r.text[:300]))
            self.assertEqual(r.error_code(), "bad_request")
        self.assertEqual(len(self.reminders()), 6)


class DueReminderTest(RemindersBase):
    # Thursday 2026-12-10: of the plan defaults only the weigh-in (07:00) and the dinner walk (19:30) are scheduled.
    def test_the_due_reminder_through_a_thursday(self):
        self.all_on()
        keys = self.by_key()
        self.assertIsNone(self.due("2026-12-10T06:30"), "nothing is due before 07:00")

        weigh = self.due("2026-12-10T07:05")
        self.assertIsNotNone(weigh, "the weigh-in is due at 07:05")
        self.assertEqual((weigh["key"], weigh["id"], weigh["title"]), ("weigh", keys["weigh"]["id"], "Weigh in"))

        self.srv.create({"kind": "weight", "at": "2026-12-10T07:06", "pounds": 187.0})
        self.assertIsNone(self.due("2026-12-10T07:10"), "a weight entry today makes the weigh-in done")

        tea = self.add("Unsweetened tea instead of milk tea", "15:00")
        self.assertIsNone(self.due("2026-12-10T14:59"))
        got = self.due("2026-12-10T15:05")
        self.assertIsNotNone(got, "your own reminder is due at 15:05")
        self.assertEqual((got["id"], got["title"], got["own"]), (tea["id"], "Unsweetened tea instead of milk tea", True))

        r = self.srv.post("/api/reminders/%s/skip" % tea["id"], {"date": "2026-12-10"})
        self.assertEqual(r.status, 200, r.text[:300])
        self.assertIsNone(self.due("2026-12-10T15:06"), "a skipped reminder is put away for the day")
        r = self.srv.delete("/api/reminders/%s/skip?date=2026-12-10" % tea["id"])
        self.assertEqual(r.status, 200, r.text[:300])
        self.assertEqual(self.due("2026-12-10T15:07")["id"], tea["id"], "undoing the skip brings it back")

        walk = self.due("2026-12-10T19:40")
        self.assertEqual(walk["key"], "walk", "of two due reminders Today shows the one with the latest time")
        self.assertIn(self.srv.delete("/api/reminders/%s" % tea["id"]).status, (200, 204))
        self.assertEqual(self.due("2026-12-10T19:41")["key"], "walk")

        self.srv.create({"kind": "exercise", "at": "2026-12-10T19:50", "title": "Easy walk after dinner, 12 min",
                         "counts_as": "dinner_walk", "minutes": 12, "source": "tap"})
        self.assertIsNone(self.due("2026-12-10T19:55"), "a dinner walk entry today makes the walk reminder done")
        self.assertEqual(self.due("2026-12-11T07:30")["key"], "weigh", "the next morning the weigh-in is due again")

    def test_skip_tonight_marks_the_dinner_walk_missed(self):
        self.all_on()
        walk = self.by_key()["walk"]
        self.srv.create({"kind": "weight", "at": "2026-12-10T07:06", "pounds": 187.0})

        def dinner_walk_days(now):
            rows = {row["key"]: row for row in self.srv.get("/api/week?now=" + now).json()["rows"]}
            return rows["dinner_walk"]["days"]

        self.assertEqual(self.due("2026-12-10T19:40")["key"], "walk")
        self.assertEqual(dinner_walk_days("2026-12-10T19:40")[3], "due")
        r = self.srv.post("/api/reminders/%s/skip" % walk["id"], {"date": "2026-12-10"})
        self.assertEqual(r.status, 200, r.text[:300])
        self.assertIsNone(self.due("2026-12-10T19:45"))
        self.assertEqual(dinner_walk_days("2026-12-10T19:45")[3], "missed")
        r = self.srv.delete("/api/reminders/%s/skip?date=2026-12-10" % walk["id"])
        self.assertEqual(r.status, 200, r.text[:300])
        self.assertEqual(self.due("2026-12-10T19:50")["key"], "walk")
        self.assertEqual(dinner_walk_days("2026-12-10T19:50")[3], "due")

    def test_a_reminder_that_is_switched_off_is_never_due(self):
        self.all_on()
        keys = self.by_key()
        # Friday 18:05: the weigh-in (07:00) and the strength circuit (18:00) are due; strength is the later one
        self.assertEqual(self.due("2026-12-11T18:05")["key"], "strength")
        self.switch(keys["strength"], False)
        self.assertEqual(self.due("2026-12-11T18:05")["key"], "weigh")
        self.switch(keys["weigh"], False)
        self.assertIsNone(self.due("2026-12-11T18:05"))
        self.switch(keys["strength"], True)
        self.assertEqual(self.due("2026-12-11T18:05")["key"], "strength")
        self.srv.create({"kind": "exercise", "at": "2026-12-11T18:10", "title": "Strength circuit, one round",
                         "counts_as": "strength", "minutes": 20})
        self.assertIsNone(self.due("2026-12-11T18:40"), "a strength entry today makes the strength reminder done")


class NoPushTest(RemindersBase):
    def test_there_is_no_push_or_notification_endpoint(self):
        for path in ("/api/push", "/api/push/subscribe", "/api/push/public-key", "/api/subscribe", "/api/subscription",
                     "/api/subscriptions", "/api/notifications", "/api/notification", "/api/notify", "/api/vapid"):
            for method in ("GET", "POST"):
                r = self.srv.request(method, path, {} if method == "POST" else None)
                self.assertEqual(r.status, 404, "%s %s must not exist: reminders are in-app only" % (method, path))


if __name__ == "__main__":
    unittest.main()
