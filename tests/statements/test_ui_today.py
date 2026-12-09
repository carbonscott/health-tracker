"""Statement `ui-today`: the Today screen works as the mockup's boards show it: Today a week in
(spec/mockup/Week.dc.html), Today on first open (Main.dc.html), and the empty day of board 10,
at phone and at desktop width."""

import re
import unittest

from playwright.sync_api import expect

from ui import UITest, rgb

# Board 3: one row for each goal to do more or less of, in the user's order. The weight is a card.
ROWS = [("Brisk walking", "40 of 150 min"), ("Strength", "1 of 2 sessions"), ("Dinner walk", "1 of 7 days"),
        ("Fish", "1 of 2 servings"), ("Sugary drinks", "1, limit 0"), ("Refined carbs", "0, limit 3"),
        ("Alcohol", "0, limit 0")]


class TodayTest(UITest):
    def week(self):
        return self.card(self.screen("today"), "This week, your goals")

    def test_the_header_and_the_two_ways_to_log(self):
        self.srv.put("/api/target-date", {"label": "Blood test", "date": "2027-03-09", "now": self.NOW})
        self.page.reload()
        today = self.screen("today")
        expect(today.get_by_role("heading", name="Wed, Dec 9")).to_be_visible()
        self.see(today, "Blood test on Mar 9, 90 days away.")
        expect(self.control(today, "Type or dictate")).to_be_visible()
        expect(self.control(today, "Photo")).to_be_visible()
        expect(self.control(today, "Ask about your log", exact=False)).to_be_visible()
        self.see(today, "General information, not medical advice.")
        self.gone(today, "Nothing logged yet today")
        self.gone(today, "What you track")
        self.press(today, "Your goals")
        self.screen("goals")

    def test_this_week_your_goals(self):
        week = self.week()
        text = self.text(week, "Brisk walking", "0, limit 0")
        at = [text.find(name) for name, _ in ROWS]
        self.assertNotIn(-1, at, "a goal has no row: %s" % text)
        self.assertEqual(at, sorted(at), "the rows follow the order of the goals")
        for name, total in ROWS:
            self.assertIn(total, text, "the row %s should read %r; the card reads: %s" % (name, total, text))
        self.assertNotIn("Weight", text, "a number goal is the weight card, not a row")
        for legend in ("On track", "Over a limit", "Due today", "Reminder set"):
            self.assertIn(legend, text)
        expect(self.control(week, "Edit goals")).to_be_visible()
        # the 49 day cells, read by the colours the mockup gives each state
        cells = week.evaluate("""el => [...el.querySelectorAll('*')].filter(n => {
            const r = n.getBoundingClientRect();
            return n.children.length === 0 && r.width >= 20 && r.width <= 34 && Math.abs(r.width - r.height) < 2 && !n.textContent.trim();
        }).map(n => { const s = getComputedStyle(n); return [s.backgroundColor, s.borderTopColor, s.borderTopStyle]; })""")
        self.assertEqual(len(cells), 49, "seven rows of seven day cells")

        def count(bg, border=None, style=None):
            return sum(1 for c in cells if c[0] == rgb(bg) and (border is None or c[1] == rgb(border)) and (style is None or c[2] == style))

        self.assertEqual(count("#0B5D6B"), 13, "cells that are on track (filled teal)")
        self.assertEqual(count("#F2B866", "#8A4B0A"), 1, "cells over a limit (amber): the milk tea")
        self.assertEqual(count("#FFFFFF", "#14211C", "solid"), 1, "cells due today (dark outline): tonight's dinner walk")
        self.assertEqual(count("#FFFFFF", "#7F8B85", "dashed"), 7, "cells with a reminder set (dashed outline)")
        self.assertEqual(count("#FFFFFF", "#B4BCB7", "solid"), 1, "the missed dinner walk on Tuesday (pale outline)")
        self.assertEqual(count("#FFFFFF", "#FFFFFF"), 26, "the other cells are blank")
        sizes = week.evaluate("""el => [...el.querySelectorAll('*')].filter(n => n.children.length === 0 && !n.textContent.trim()
            && getComputedStyle(n).borderTopStyle !== 'none' && n.getBoundingClientRect().width >= 20)
            .map(n => { const r = n.getBoundingClientRect(); return [Math.round(r.width), Math.round(r.height)]; })""")
        self.assertEqual(sorted(set(map(tuple, sizes))), [(26, 26)], "every day cell is a 26 px square, as on the board")

    def test_a_goal_added_later_is_a_row_at_once(self):
        self.text(self.week(), "Alcohol")
        self.srv.goal({"name": "Water", "kind": "more", "target": 14, "unit": "glasses"})
        self.page.reload()
        self.text(self.week(), "Water", "0 of 14 glasses")

    def test_the_reminder_is_done_with_one_tap_and_can_be_undone(self):
        today = self.screen("today")
        self.see(today, "Your reminder, 7:30 PM")
        expect(today.get_by_role("heading", name="Dinner walk")).to_be_visible()
        self.see(today, "For your goal Dinner walk: 1 of 7 days so far this week.")
        self.press(today, "Done")
        self.see(today, "Logged at 7:40 PM. Dinner walk is 2 of 7 days this week.")
        walks = lambda: [e for e in self.entries(title="Walk after dinner") if e["at"].startswith("2026-12-09")]
        self.wait_for("the walk after dinner is stored", lambda: len(walks()) == 1)
        walk = walks()[0]
        self.assertEqual((walk["at"], walk["kind"], walk["minutes"], walk["source"]), ("2026-12-09T19:40", "exercise", None, "tap"))
        self.assertEqual([(l["name"], l["amount"]) for l in walk["goals"]], [("Dinner walk", 1)])
        self.text(self.week(), "2 of 7 days")
        self.see(today, "Dinner walk 2 of 7")
        self.press(today, "Undo")
        expect(self.control(today, "Done")).to_be_visible()
        self.wait_for("the walk is taken back", lambda: len(walks()) == 0)
        self.text(self.week(), "1 of 7 days")

    def test_the_reminder_can_be_skipped_for_tonight(self):
        today = self.screen("today")
        self.press(today, "Skip tonight")
        self.see(today, "Skipped tonight. It shows again tomorrow at 7:30 PM.")
        self.wait_for("the skip reaches the server",
                      lambda: self.srv.get("/api/today?now=2026-12-09T19:41").json()["reminder"] is None)
        self.assertEqual(len(self.entries(title="Walk after dinner")), 1, "skipping stores no walk")
        self.press(today, "Undo")
        expect(self.control(today, "Skip tonight")).to_be_visible()
        self.wait_for("the skip is undone",
                      lambda: (self.srv.get("/api/today?now=2026-12-09T19:41").json()["reminder"] or {}).get("title") == "Dinner walk")

    def test_the_weight_card(self):
        today = self.screen("today")
        self.see(today, "Weight, this morning")
        self.see(today, "187.4 lb")
        self.see(today, "Down 1.2 lb since your first weigh-in, Monday.")
        self.press(today, "Change today's weight")
        box = today.get_by_label("Weight in pounds")
        expect(box).to_have_value(re.compile(r"^187\.4$"))
        box.fill("50")
        self.press(today, "Save")
        self.see(today, "Enter a weight between 80 and 500 lb.")
        self.assertEqual([e["pounds"] for e in self.entries(kind="weight") if e["at"].startswith("2026-12-09")], [187.4])
        box.fill("186.9")
        self.press(today, "Save")
        self.see(today, "186.9 lb")
        self.see(today, "Down 1.7 lb since your first weigh-in, Monday.")
        self.wait_for("today's weight is changed, not added to",
                      lambda: [e["pounds"] for e in self.entries(kind="weight") if e["at"].startswith("2026-12-09")] == [186.9])
        self.gone(today, "Weight in pounds")

    def test_todays_log(self):
        today = self.screen("today")
        log = self.card(today, "Today's log")
        text = self.text(log, "3 meals, 1 drink, 22 min moving", "Weight, 187.4 lb")
        order = ["Chicken and broccoli stir-fry, half bowl of brown rice", "Brisk walk, 22 min, 1.2 mi", "Milk tea with boba, 16 oz",
                 "Salmon sashimi (7 slices), seaweed salad, miso soup, half bowl of white rice",
                 "Two eggs, whole-grain toast, black coffee", "Weight, 187.4 lb"]
        at = [text.find(t) for t in order]
        self.assertNotIn(-1, at, "an entry of today is not in the log: %s" % text)
        self.assertEqual(at, sorted(at), "the log is newest first")
        for piece in ("7:05 PM", "5:45 PM", "3:10 PM", "12:25 PM", "7:35 AM", "7:10 AM", "Typed", "Photo",
                      "Brisk walking 40 of 150 min", "Sugary drinks 1, limit 0", "Fish 1 of 2",
                      "Your first sugary drink this week.", "None of your goals covers this."):
            self.assertIn(piece, text, "the log should show %r" % piece)
        self.assertNotIn("Brisk walk, 18 min", text, "Monday's walk is not part of today's log")
        for v2 in ("Aerobic", "Fatty fish", "No added sugar", "Whole grain", "plan"):
            self.assertNotIn(v2, text, "v2's tags and plan are gone from the log")


class FirstOpenTest(UITest):
    """Board 1: a new data folder, no goals, no reminders, nothing logged."""
    GOALS, REMINDERS, LOG = [], [], []

    def test_today_on_first_open(self):
        today = self.screen("today")
        self.state("first-open")
        expect(today.get_by_role("heading", name="Wed, Dec 9")).to_be_visible()
        self.see(today, "Nothing logged yet.")
        self.see(today, "Empty. Type, dictate or photograph what you ate, drank or did.")
        track = self.card(today, "What you track")
        text = self.text(track, "Goals", "Reminders", "The log works without either.")
        self.assertEqual(text.count("None yet"), 2, "no goal and no reminder: %s" % text)
        for gone in ("This week, your goals", "Weight, this morning", "Your reminder", "Nothing logged yet today"):
            self.gone(today, gone)
        self.press(track, "Add a goal")
        self.screen("goals")
        self.page.go_back()
        self.press(self.card(self.screen("today"), "What you track"), "Add a reminder")
        self.screen("reminders")

    def test_a_goal_makes_the_week_show(self):
        self.screen("today")
        self.state("first-open")
        self.srv.goal("brisk")
        self.page.reload()
        today = self.screen("today")
        self.text(self.card(today, "This week, your goals"), "Brisk walking", "0 of 150 min")
        self.gone(today, "What you track")


class EmptyDayTest(UITest):
    NOW = "2026-12-10T08:15"       # Thursday morning, nothing logged yet

    def test_an_empty_day_says_so_and_offers_the_two_ways_to_log(self):
        today = self.screen("today")
        expect(today.get_by_role("heading", name="Thu, Dec 10")).to_be_visible()
        empty = self.state("empty-day")
        self.see(empty, "Nothing logged yet today")
        self.text(empty, "Type it, dictate it or snap a photo. You check each entry before it saves.")
        self.press(empty, "Type or dictate")
        self.screen("tell")


class DesktopTest(UITest):
    WIDTH, HEIGHT = 1280, 900

    def test_at_desktop_width_the_log_sits_beside_the_week(self):
        today = self.screen("today")
        self.text(self.card(today, "This week, your goals"), "0, limit 0")
        self.text(self.card(today, "Today's log"), "Weight, 187.4 lb")
        week = self.card(today, "This week, your goals").bounding_box()
        log = self.card(today, "Today's log").bounding_box()
        self.assertGreater(log["x"], week["x"] + week["width"] - 1, "the log is a second column, right of the week")
        self.assertLess(abs(log["y"] - self.card(today, "Dinner walk").bounding_box()["y"]), 40,
                        "the two columns start at the same height")
        self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), 1280, "no sideways scrolling")


class PhoneLayoutTest(UITest):
    def test_at_phone_width_everything_is_one_column(self):
        today = self.screen("today")
        self.text(self.card(today, "This week, your goals"), "0, limit 0")
        self.text(self.card(today, "Today's log"), "Weight, 187.4 lb")
        week = self.card(today, "This week, your goals").bounding_box()
        log = self.card(today, "Today's log").bounding_box()
        self.assertGreater(log["y"], week["y"] + week["height"] - 1, "the log comes below the week")
        self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), 390, "no sideways scrolling")


if __name__ == "__main__":
    unittest.main()
