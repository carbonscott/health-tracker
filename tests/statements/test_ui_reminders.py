"""Statement `ui-reminders`: the Reminders screen works as the mockup's board 4 shows it
(spec/mockup/Reminders.dc.html): none until the user adds one, ideas made from the goals and
added one at a time, and reminders the user writes."""

import unittest

from playwright.sync_api import expect

from ui import UITest

# The ideas of the goals of board 3, in the goals' order: one for each goal to do more of and
# for the weight, none for a goal to do less of (spec/plan.md, "Reminders").
IDEAS = [("Brisk walk", "Mon, Wed, Sat and Sun, 5:30 PM", "Brisk walking"), ("Strength session", "Tue and Fri, 6:00 PM", "Strength"),
         ("Dinner walk", "Every day, 7:30 PM", "Dinner walk"), ("Plan a fish meal", "Wed and Sat, 11:30 AM", "Fish"),
         ("Weigh in", "Every day, 7:00 AM", "Weight")]


class RemindersTest(UITest):
    REMINDERS = []                     # the goals of board 3, and no reminder yet

    def to_reminders(self):
        self.page.goto(self.base + "/#reminders")
        return self.screen("reminders")

    def server(self):
        return self.srv.get("/api/reminders?now=" + self.NOW).json()["reminders"]

    def test_none_until_you_add_one_and_ideas_from_your_goals(self):
        rem = self.to_reminders()
        expect(rem.get_by_role("heading", name="Reminders", exact=True)).to_be_visible()
        self.see(rem, "There are none until you add one.")
        self.see(self.card(rem, "Your reminders"), "None yet.")
        ideas = self.text(self.card(rem, "Ideas from your goals"), "Weigh in")
        self.assertIn("None is on until you add it", ideas)
        at = [ideas.find(title) for title, _, _ in IDEAS]
        self.assertNotIn(-1, at, "an idea is missing: %s" % ideas)
        self.assertEqual(at, sorted(at), "the ideas follow the order of the goals")
        for _, when, goal in IDEAS:
            self.assertIn(when, ideas)
            self.assertIn("For your goal " + goal, ideas)
        for less in ("Sugary drinks", "Refined carbs", "Alcohol"):
            self.assertNotIn(less, ideas, "a goal to do less of has no idea")
        self.assertEqual(self.server(), [], "listing ideas stores nothing")

    def test_an_idea_is_added_one_at_a_time(self):
        rem = self.to_reminders()
        self.press(rem, "Add reminder: Dinner walk")
        self.see(rem, "Added Dinner walk. It shows on Today at 7:30 PM.")
        self.text(self.card(rem, "Your reminders"), "Dinner walk", "Every day, 7:30 PM")
        expect(rem.get_by_role("button", name="Dinner walk is in your reminders")).to_be_disabled()
        self.wait_for("the reminder is stored", lambda: len(self.server()) == 1)
        r = self.server()[0]
        self.assertEqual((r["title"], r["time"], r["days"], r["goal_id"], r["tap"]),
                         ("Dinner walk", "19:30", [0, 1, 2, 3, 4, 5, 6], self.goal_ids["Dinner walk"], "Walk after dinner"))
        expect(self.control(rem, "Add reminder: Weigh in")).to_be_enabled()
        self.press(rem, "Today")
        today = self.screen("today")
        expect(today.get_by_role("heading", name="Dinner walk")).to_be_visible()

    def test_write_your_own_and_delete_it(self):
        rem = self.to_reminders()
        expect(rem.get_by_role("heading", name="Write your own")).to_be_visible()
        expect(self.control(rem, "Add reminder")).to_be_disabled()
        rem.get_by_label("Remind me to").fill("Unsweetened tea instead of milk tea")
        rem.get_by_label("Time").fill("15:00")
        self.pick(rem, "Weekdays")
        self.press(rem, "Add reminder")
        self.see(rem, "Added. It shows on Today at 3:00 PM.")
        self.text(self.card(rem, "Your reminders"), "Unsweetened tea instead of milk tea", "Weekdays, 3:00 PM")
        self.gone(self.card(rem, "Your reminders"), "None yet.")
        got = self.server()
        self.assertEqual([(r["title"], r["time"], r["days"], r["goal_id"]) for r in got],
                         [("Unsweetened tea instead of milk tea", "15:00", [0, 1, 2, 3, 4], None)])
        expect(rem.get_by_label("Remind me to")).to_have_value("")

        self.press(rem, "Delete reminder: Unsweetened tea instead of milk tea")
        self.see(rem, "Deleted Unsweetened tea instead of milk tea.")
        self.see(self.card(rem, "Your reminders"), "None yet.")
        self.wait_for("the reminder is deleted on the server", lambda: self.server() == [])
        self.press(rem, "Today")
        self.screen("today")


class NoGoalsTest(UITest):
    GOALS, REMINDERS, LOG = [], [], []

    def test_no_goals_no_ideas(self):
        self.page.goto(self.base + "/#reminders")
        rem = self.screen("reminders")
        self.see(self.card(rem, "Your reminders"), "None yet.")
        self.gone(rem, "Ideas from your goals")
        expect(rem.get_by_role("heading", name="Write your own")).to_be_visible()


class OwnReminderDueTest(UITest):
    NOW = "2026-12-09T15:05"
    REMINDERS, LOG = [], []

    def test_your_own_reminder_shows_on_today_when_it_is_due(self):
        r = self.srv.post("/api/reminders", {"title": "Unsweetened tea instead of milk tea", "time": "15:00", "days": [0, 1, 2, 3, 4]})
        self.assertEqual(r.status, 201)
        self.reload()
        today = self.screen("today")
        expect(today.get_by_role("heading", name="Unsweetened tea instead of milk tea")).to_be_visible()
        self.see(today, "Your reminder, 3:00 PM")
        self.press(today, "Done")
        self.see(today, "Done for today.")
        self.wait_for("Done puts it away for the day",
                      lambda: self.srv.get("/api/today?now=2026-12-09T15:06").json()["reminder"] is None)
        self.assertEqual([e for e in self.entries() if e["at"].startswith("2026-12-09T15")], [], "Done logs nothing for a reminder you wrote")


if __name__ == "__main__":
    unittest.main()
