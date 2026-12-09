"""Reminders: none on a fresh start; ideas come only from the goals and none is a reminder
until it is added; own reminders can be added, changed and deleted; and the reminder due at a
given time is returned for Today. No push or notification endpoint exists."""

import unittest

import acc

MONDAY = "2026-12-07T06:00"     # when the goals are added
EVERY_DAY = [0, 1, 2, 3, 4, 5, 6]
# spec/plan.md, "Reminders": the idea of each common goal: goal, title, time, days (Monday is 0), tap
IDEAS = {
    "Brisk walking": ("Brisk walk", "17:30", [0, 2, 5, 6], None),
    "Strength": ("Strength session", "18:00", [1, 4], "Strength session"),
    "Dinner walk": ("Dinner walk", "19:30", EVERY_DAY, "Walk after dinner"),
    "Fish": ("Plan a fish meal", "11:30", [2, 5], None),
    "Weight": ("Weigh in", "07:00", EVERY_DAY, None),
}


class RemindersBase(unittest.TestCase):
    def setUp(self):
        self.srv = acc.Server()
        self.addCleanup(self.srv.close)
        self.srv.start()
        self.ids = {}

    def goals(self, *goals):
        for g in goals:
            made = self.srv.goal(g, now=MONDAY)
            self.ids[made["name"]] = made["id"]

    def reminders(self, now="2026-12-09T08:00"):
        r = self.srv.get("/api/reminders?now=" + now)
        self.assertEqual(r.status, 200, r.text[:300])
        return r.json()["reminders"]

    def ideas(self):
        r = self.srv.get("/api/reminders/ideas")
        self.assertEqual(r.status, 200, r.text[:300])
        return r.json()["ideas"]

    def from_idea(self, goal_name):
        return self.srv.remind({"goal_id": self.ids[goal_name]})

    def switch(self, reminder, on):
        r = self.srv.patch("/api/reminders/%s" % reminder["id"], {"enabled": on})
        self.assertEqual(r.status, 200, r.text[:300])
        self.assertIs(r.json()["enabled"], on)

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


class IdeasTest(RemindersBase):
    def test_a_new_data_folder_has_no_reminders_and_no_ideas(self):
        self.assertEqual(self.reminders(), [], "nothing is preset: a new data folder holds no reminder")
        self.assertEqual(self.ideas(), [], "ideas are made from goals, and there are none")
        for now in ("2026-12-10T07:05", "2026-12-10T19:40", "2026-12-12T09:05"):
            self.assertIsNone(self.due(now), "nothing can be due at %s: there is no reminder" % now)
        self.srv.restart()
        self.assertEqual(self.reminders(), [], "a restart must not bring any reminder")

    def test_the_ideas_come_from_the_goals_and_none_is_a_reminder(self):
        stretching = {"name": "Stretching", "kind": "more", "target": 5, "unit": "sessions", "counts": "Ten minutes of stretching."}
        carbs = {"name": "Refined carbs", "kind": "less", "target": 3, "unit": "big portions", "counts": "A full bowl of white rice."}
        self.goals("dinnerwalk", "weight", "drinks", stretching, "strength", carbs, "fish", "brisk")
        before = self.srv.db_dump()
        got = self.ideas()
        # one for each "more" and each "number" goal, in the goals' order; none for a "less" goal
        want = ["Dinner walk", "Weight", "Stretching", "Strength", "Fish", "Brisk walking"]
        self.assertEqual([i["goal"] for i in got], want)
        for idea in got:
            self.assertEqual(idea["goal_id"], self.ids[idea["goal"]])
            self.assertIs(idea["added"], False, "no idea is on until the user adds it")
            title, time, days, tap = IDEAS.get(idea["goal"], ("Stretching", "18:00", EVERY_DAY, None))
            self.assertEqual((idea["title"], idea["time"], idea["days"], idea["tap"]), (title, time, days, tap),
                             "the idea for the goal %s" % idea["goal"])
        self.assertEqual(self.reminders(), [], "listing ideas added a reminder")
        self.assertEqual(self.srv.db_dump(), before, "listing ideas wrote to the database")
        self.assertIsNone(self.due("2026-12-10T19:40"), "an idea that was not added is never due")

    def test_an_idea_becomes_a_reminder_when_it_is_added(self):
        self.goals("dinnerwalk", "fish")
        walk = self.from_idea("Dinner walk")
        self.assertIsInstance(walk["id"], int)
        self.assertEqual((walk["title"], walk["time"], walk["days"], walk["enabled"], walk["goal_id"], walk["tap"]),
                         ("Dinner walk", "19:30", EVERY_DAY, True, self.ids["Dinner walk"], "Walk after dinner"))
        self.assertEqual([r["id"] for r in self.reminders()], [walk["id"]])
        self.assertEqual([(i["goal"], i["added"]) for i in self.ideas()], [("Dinner walk", True), ("Fish", False)])
        # an idea can be added with a time and days of the user's own
        fish = self.srv.remind({"goal_id": self.ids["Fish"], "time": "10:45", "days": [3]})
        self.assertEqual((fish["title"], fish["time"], fish["days"], fish["goal_id"], fish["tap"]),
                         ("Plan a fish meal", "10:45", [3], self.ids["Fish"], None))
        self.srv.restart()
        self.assertEqual([(r["id"], r["goal_id"]) for r in self.reminders()],
                         [(walk["id"], self.ids["Dinner walk"]), (fish["id"], self.ids["Fish"])])

        # deleting the goal keeps the reminder, as one the user wrote
        self.assertIn(self.srv.delete("/api/goals/%s" % self.ids["Fish"]).status, (200, 204))
        kept = {r["id"]: r for r in self.reminders()}
        self.assertEqual((kept[fish["id"]]["title"], kept[fish["id"]]["goal_id"]), ("Plan a fish meal", None))
        self.assertEqual([i["goal"] for i in self.ideas()], ["Dinner walk"])
        # and a reminder made from an idea can be deleted like any other
        self.assertIn(self.srv.delete("/api/reminders/%s" % walk["id"]).status, (200, 204))
        self.assertEqual([r["id"] for r in self.reminders()], [fish["id"]])
        self.assertEqual([(i["goal"], i["added"]) for i in self.ideas()], [("Dinner walk", False)])

    def test_a_reminder_for_a_goal_that_does_not_exist_is_refused(self):
        self.goals("drinks")
        for body in ({"goal_id": 987654}, {"goal_id": "walk"},
                     {"goal_id": self.ids["Sugary drinks"]},                       # a "less" goal has no idea to take a title from
                     {"goal_id": self.ids["Sugary drinks"], "title": "Tea, not soda"}):   # ... nor a time
            r = self.srv.post("/api/reminders", body)
            self.assertEqual(r.status, 400, "%r: %s" % (body, r.text[:300]))
            self.assertEqual(r.error_code(), "bad_request")
        self.assertEqual(self.reminders(), [])
        made = self.srv.remind({"goal_id": self.ids["Sugary drinks"], "title": "Tea, not soda", "time": "15:00"})
        self.assertEqual((made["title"], made["time"], made["days"], made["goal_id"], made["tap"]),
                         ("Tea, not soda", "15:00", EVERY_DAY, self.ids["Sugary drinks"], None))

    def test_switching_one_off_and_changing_its_time_persist(self):
        self.goals("weight", "dinnerwalk")
        weigh, walk = self.from_idea("Weight"), self.from_idea("Dinner walk")
        self.switch(weigh, False)
        r = self.srv.patch("/api/reminders/%s" % walk["id"], {"time": "20:15", "days": [0, 2, 4]})
        self.assertEqual(r.status, 200, r.text[:300])
        self.assertEqual((r.json()["time"], r.json()["days"], r.json()["title"]), ("20:15", [0, 2, 4], "Dinner walk"))
        self.srv.restart()
        after = {r["id"]: r for r in self.reminders()}
        self.assertIs(after[weigh["id"]]["enabled"], False, "the switch was lost when the server restarted")
        self.assertEqual((after[walk["id"]]["time"], after[walk["id"]]["days"], after[walk["id"]]["enabled"]),
                         ("20:15", [0, 2, 4], True), "the new time was lost when the server restarted")
        self.assertEqual(len(after), 2, "a restart must not add or remove a reminder")
        for patch in ({"time": "25:99"}, {"title": "  "}, {"days": [7]}):
            r = self.srv.patch("/api/reminders/%s" % walk["id"], patch)
            self.assertEqual(r.status, 400, "%r: %s" % (patch, r.text[:300]))
        self.assertEqual({r["id"]: r for r in self.reminders()}[walk["id"]]["time"], "20:15", "a refused change was kept")
        self.switch(after[weigh["id"]], True)
        self.assertIs({r["id"]: r for r in self.reminders()}[weigh["id"]]["enabled"], True)


class OwnRemindersTest(RemindersBase):
    def test_add_and_delete_your_own(self):
        tea = self.add("Unsweetened tea instead of milk tea", "15:00", [0, 1, 2, 3, 4])
        self.assertIsInstance(tea["id"], int)
        self.assertEqual((tea["title"], tea["time"], tea["days"], tea["enabled"]),
                         ("Unsweetened tea instead of milk tea", "15:00", [0, 1, 2, 3, 4], True))
        self.assertIsNone(tea.get("goal_id"), "a reminder the user wrote belongs to no goal")
        self.assertIsNone(tea.get("tap"))
        self.assertIsNone(tea.get("key"), "v2's plan keys are gone")
        water = self.add("Fill the water bottle before work", "08:00")
        self.assertEqual(water["days"], EVERY_DAY, "days defaults to every day")

        self.assertEqual([r["id"] for r in self.reminders()], [tea["id"], water["id"]], "your own, oldest first, and nothing else")

        self.srv.restart()
        self.assertEqual([r["id"] for r in self.reminders()], [tea["id"], water["id"]])

        r = self.srv.delete("/api/reminders/%s" % tea["id"])
        self.assertIn(r.status, (200, 204), r.text[:300])
        self.assertEqual([r["id"] for r in self.reminders()], [water["id"]])
        self.assertEqual(self.srv.delete("/api/reminders/%s" % tea["id"]).status, 404)

    def test_a_bad_reminder_is_refused(self):
        for body in ({"title": "", "time": "08:00"}, {"title": "   ", "time": "08:00"},
                     {"title": "Stretch", "time": "25:99"}, {"title": "Stretch", "time": "soon"},
                     {"title": "Stretch"}, {"title": "Stretch", "time": "08:00", "days": [7]}):
            r = self.srv.post("/api/reminders", body)
            self.assertEqual(r.status, 400, "%r: %s" % (body, r.text[:300]))
            self.assertEqual(r.error_code(), "bad_request")
        self.assertEqual(len(self.reminders()), 0)


class DueReminderTest(RemindersBase):
    def setUp(self):
        super().setUp()
        self.goals("weight", "dinnerwalk", "strength")
        self.weigh, self.walk, self.strength = (self.from_idea(n) for n in ("Weight", "Dinner walk", "Strength"))

    # Thursday 2026-12-10: only the weigh-in (07:00) and the dinner walk (19:30) are scheduled.
    def test_the_due_reminder_through_a_thursday(self):
        self.assertIsNone(self.due("2026-12-10T06:30"), "nothing is due before 07:00")

        weigh = self.due("2026-12-10T07:05")
        self.assertIsNotNone(weigh, "the weigh-in is due at 07:05")
        self.assertEqual((weigh["id"], weigh["title"], weigh["goal_id"]), (self.weigh["id"], "Weigh in", self.ids["Weight"]))

        self.srv.create({"kind": "weight", "at": "2026-12-10T07:06", "pounds": 187.0})
        self.assertIsNone(self.due("2026-12-10T07:10"), "a weight entry today makes the weigh-in done")

        tea = self.add("Unsweetened tea instead of milk tea", "15:00")
        self.assertIsNone(self.due("2026-12-10T14:59"))
        got = self.due("2026-12-10T15:05")
        self.assertIsNotNone(got, "your own reminder is due at 15:05")
        self.assertEqual((got["id"], got["title"], got["goal_id"]), (tea["id"], "Unsweetened tea instead of milk tea", None))

        r = self.srv.post("/api/reminders/%s/skip" % tea["id"], {"date": "2026-12-10"})
        self.assertEqual(r.status, 200, r.text[:300])
        self.assertIsNone(self.due("2026-12-10T15:06"), "a skipped reminder is put away for the day")
        r = self.srv.delete("/api/reminders/%s/skip?date=2026-12-10" % tea["id"])
        self.assertEqual(r.status, 200, r.text[:300])
        self.assertEqual(self.due("2026-12-10T15:07")["id"], tea["id"], "undoing the skip brings it back")

        walk = self.due("2026-12-10T19:40")
        self.assertEqual(walk["id"], self.walk["id"], "of two due reminders Today shows the one with the latest time")
        self.assertEqual(walk["tap"], "Walk after dinner")
        self.assertIn(self.srv.delete("/api/reminders/%s" % tea["id"]).status, (200, 204))
        self.assertEqual(self.due("2026-12-10T19:41")["id"], self.walk["id"])

        # an easy walk that counts toward nothing does not make it done; the one-tap entry does
        self.srv.create({"kind": "exercise", "at": "2026-12-10T19:45", "title": "Walk to the mailbox"})
        self.assertEqual(self.due("2026-12-10T19:46")["id"], self.walk["id"])
        self.srv.create({"kind": "exercise", "at": "2026-12-10T19:50", "title": "Walk after dinner", "source": "tap",
                         "goals": [{"id": self.ids["Dinner walk"], "amount": 1}]})
        self.assertIsNone(self.due("2026-12-10T19:55"), "an entry that counts toward its goal makes the walk reminder done")
        self.assertEqual(self.due("2026-12-11T07:30")["id"], self.weigh["id"], "the next morning the weigh-in is due again")

    def test_skip_tonight_marks_the_dinner_walk_missed(self):
        self.srv.create({"kind": "weight", "at": "2026-12-10T07:06", "pounds": 187.0})

        def dinner_walk_days(now):
            return self.srv.rows(now)["Dinner walk"]["days"]

        self.assertEqual(self.due("2026-12-10T19:40")["id"], self.walk["id"])
        self.assertEqual(dinner_walk_days("2026-12-10T19:40")[3], "due")
        r = self.srv.post("/api/reminders/%s/skip" % self.walk["id"], {"date": "2026-12-10"})
        self.assertEqual(r.status, 200, r.text[:300])
        self.assertIsNone(self.due("2026-12-10T19:45"))
        self.assertEqual(dinner_walk_days("2026-12-10T19:45")[3], "missed")
        r = self.srv.delete("/api/reminders/%s/skip?date=2026-12-10" % self.walk["id"])
        self.assertEqual(r.status, 200, r.text[:300])
        self.assertEqual(self.due("2026-12-10T19:50")["id"], self.walk["id"])
        self.assertEqual(dinner_walk_days("2026-12-10T19:50")[3], "due")

    def test_a_reminder_that_is_switched_off_is_never_due(self):
        # Friday 18:05: the weigh-in (07:00) and the strength session (18:00) are due; strength is the later one
        self.assertEqual(self.due("2026-12-11T18:05")["id"], self.strength["id"])
        self.switch(self.strength, False)
        self.assertEqual(self.due("2026-12-11T18:05")["id"], self.weigh["id"])
        self.assertEqual(self.srv.rows("2026-12-11T18:05")["Strength"]["days"][4], "none",
                         "a reminder that is switched off sets no day in its goal's row")
        self.switch(self.weigh, False)
        self.assertIsNone(self.due("2026-12-11T18:05"))
        self.switch(self.strength, True)
        self.assertEqual(self.due("2026-12-11T18:05")["id"], self.strength["id"])
        self.assertEqual(self.srv.rows("2026-12-11T18:05")["Strength"]["days"][4], "due")
        self.srv.create({"kind": "exercise", "at": "2026-12-11T18:10", "title": "Strength circuit, one round", "minutes": 20,
                         "goals": [{"id": self.ids["Strength"], "amount": 1}]})
        self.assertIsNone(self.due("2026-12-11T18:40"), "an entry that counts toward Strength makes its reminder done")


class NoPushTest(RemindersBase):
    def test_there_is_no_push_or_notification_endpoint(self):
        for path in ("/api/push", "/api/push/subscribe", "/api/push/public-key", "/api/subscribe", "/api/subscription",
                     "/api/subscriptions", "/api/notifications", "/api/notification", "/api/notify", "/api/vapid"):
            for method in ("GET", "POST"):
                r = self.srv.request(method, path, {} if method == "POST" else None)
                self.assertEqual(r.status, 404, "%s %s must not exist: reminders are in-app only" % (method, path))


if __name__ == "__main__":
    unittest.main()
