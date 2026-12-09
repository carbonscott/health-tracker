"""Statement `ui-reminders`: the Reminders screen works as the mockup's board 8 shows it
(spec/mockup/Reminders.dc.html): the plan's six with their switches, and the user's own."""

import unittest

from playwright.sync_api import expect

from ui import UITest, squash

PLAN = [("After-dinner walk, 10 to 15 min", "Every day, 7:30 PM"), ("Brisk walk or cycling, 20 min", "Mon, Wed and Sun, 5:30 PM"),
        ("Strength circuit, one round", "Tue and Fri, 6:00 PM"), ("Longer aerobic session, 45 min", "Sat, 9:00 AM"),
        ("Fatty fish, 2 servings a week", "Wed and Sat, 11:30 AM"), ("Weigh in", "Every day, 7:00 AM")]


class RemindersTest(UITest):
    def to_reminders(self):
        self.press(self.screen("today"), "Edit reminders")
        return self.screen("reminders")

    def server(self):
        return self.srv.get("/api/reminders?now=" + self.NOW).json()["reminders"]

    def test_the_six_from_the_plan_with_their_switches(self):
        rem = self.to_reminders()
        expect(rem.get_by_role("heading", name="Reminders", exact=True)).to_be_visible()
        self.see(rem, "A reminder shows at the top of Today when it is due.")
        plan = self.text(self.card(rem, "From your plan"), "Weigh in")
        at = [plan.find(title) for title, _ in PLAN]
        self.assertNotIn(-1, at, "a plan reminder is missing: %s" % plan)
        self.assertEqual(at, sorted(at), "the six are in the plan's order")
        for _, when in PLAN:
            self.assertIn(when, plan)
        self.assertIn("Minutes and rounds follow your plan week: these step up to the full schedule in week 3.", plan)

        switch = rem.get_by_role("switch", name="Weigh in reminder")
        was = switch.is_checked()
        switch.click(force=True)
        self.wait_for("the switch reaches the server",
                      lambda: {r["key"]: r["enabled"] for r in self.server() if r["key"]}["weigh"] is (not was))
        self.reload()
        rem = self.screen("reminders")                    # a reload stays on the screen it was on
        self.text(self.card(rem, "From your plan"), "Weigh in")
        self.assertIs(rem.get_by_role("switch", name="Weigh in reminder").is_checked(), not was, "the switch keeps its place after a reload")

    def test_add_your_own_and_delete_it(self):
        rem = self.to_reminders()
        self.see(rem, "None yet. Add one with the form below.")
        expect(self.control(rem, "Add reminder")).to_be_disabled()
        rem.get_by_label("Remind me to").fill("Unsweetened tea instead of milk tea")
        rem.get_by_label("Time").fill("15:00")
        self.pick(rem, "Weekdays")
        self.press(rem, "Add reminder")
        self.see(rem, "Added. It will show on Today at 3:00 PM.")
        own = self.text(self.card(rem, "Your own"), "Unsweetened tea instead of milk tea")
        self.assertIn("Weekdays, 3:00 PM", own)
        self.gone(rem, "None yet. Add one with the form below.")
        mine = [r for r in self.server() if r["own"]]
        self.assertEqual([(r["title"], r["time"], r["days"]) for r in mine], [("Unsweetened tea instead of milk tea", "15:00", [0, 1, 2, 3, 4])])
        expect(rem.get_by_label("Remind me to")).to_have_value("")

        self.press(rem, "Delete reminder: Unsweetened tea instead of milk tea")
        self.see(rem, "Deleted.")
        self.see(rem, "None yet. Add one with the form below.")
        self.wait_for("the reminder is deleted on the server", lambda: not [r for r in self.server() if r["own"]])
        self.press(rem, "Today")
        self.screen("today")


class OwnReminderDueTest(UITest):
    NOW = "2026-12-09T15:05"

    def test_your_own_reminder_shows_on_today_when_it_is_due(self):
        r = self.srv.post("/api/reminders", {"title": "Unsweetened tea instead of milk tea", "time": "15:00", "days": [0, 1, 2, 3, 4]})
        self.assertEqual(r.status, 201)
        self.reload()
        today = self.screen("today")
        expect(today.get_by_role("heading", name="Unsweetened tea instead of milk tea")).to_be_visible()


if __name__ == "__main__":
    unittest.main()
