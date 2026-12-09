"""Statement `ui-today`: the Today screen works as the mockup's board 1 shows it
(spec/mockup/Main.dc.html), with the empty day of board 7, at phone and at desktop width."""

import re
import unittest

from playwright.sync_api import expect

from ui import UITest, rgb, squash

ROWS = [("Aerobic", "40 of 100 min"), ("Strength", "1 of 2 sessions"), ("Dinner walk", "1 of 7 days"),
        ("Fatty fish", "1 of 2 servings"), ("Sugary drinks", "1 this week"), ("Alcohol", "0 drinks")]


class TodayTest(UITest):
    def week(self):
        return self.card(self.screen("today"), "This week against the plan")

    def test_the_header_and_the_two_ways_to_log(self):
        today = self.screen("today")
        expect(today.get_by_role("heading", name="Wed, Dec 9")).to_be_visible()
        self.see(today, "Week 1, day 3 of 90. Fasting retest in early March.")
        expect(self.control(today, "Type or dictate")).to_be_visible()
        expect(self.control(today, "Photo")).to_be_visible()
        expect(self.control(today, "Ask about your log", exact=False)).to_be_visible()
        self.see(today, "General information, not medical advice.")
        self.gone(today, "Nothing logged yet today")

    def test_the_week_against_the_plan(self):
        week = self.week()
        text = self.text(week, "Aerobic", "0 drinks")
        for name, total in ROWS:
            self.assertIn(name, text)
            self.assertIn(total, text, "the row %s should read %r; the card reads: %s" % (name, total, text))
        for legend in ("On plan", "Off plan", "Due today", "Planned"):
            self.assertIn(legend, text)
        # the 42 day cells, read by the colours the mockup gives each state
        cells = week.evaluate("""el => [...el.querySelectorAll('*')].filter(n => {
            const r = n.getBoundingClientRect();
            return n.children.length === 0 && r.width >= 20 && r.width <= 34 && Math.abs(r.width - r.height) < 2 && !n.textContent.trim();
        }).map(n => { const s = getComputedStyle(n); return [s.backgroundColor, s.borderTopColor, s.borderTopStyle]; })""")
        self.assertEqual(len(cells), 42, "six rows of seven day cells")

        def count(bg, border=None, style=None):
            return sum(1 for c in cells if c[0] == rgb(bg) and (border is None or c[1] == rgb(border)) and (style is None or c[2] == style))

        self.assertEqual(count("#0B5D6B"), 9, "cells that are on plan (filled teal)")
        self.assertEqual(count("#F2B866", "#8A4B0A"), 1, "cells that are off plan (amber): the milk tea")
        self.assertEqual(count("#FFFFFF", "#14211C", "solid"), 2, "cells due today (dark outline): tonight's walk, alcohol")
        self.assertEqual(count("#FFFFFF", "#7F8B85", "dashed"), 7, "planned cells (dashed outline)")
        self.assertEqual(count("#FFFFFF", "#B4BCB7", "solid"), 1, "the missed dinner walk on Tuesday (pale outline)")
        self.assertEqual(count("#FFFFFF", "#FFFFFF"), 22, "the other cells are blank")
        sizes = week.evaluate("""el => [...el.querySelectorAll('*')].filter(n => n.children.length === 0 && !n.textContent.trim()
            && getComputedStyle(n).borderTopStyle !== 'none' && n.getBoundingClientRect().width >= 20)
            .map(n => { const r = n.getBoundingClientRect(); return [Math.round(r.width), Math.round(r.height)]; })""")
        self.assertEqual(sorted(set(map(tuple, sizes))), [(26, 26)], "every day cell is a 26 px square, as on the board")

    def test_the_reminder_is_done_with_one_tap_and_can_be_undone(self):
        today = self.screen("today")
        self.see(today, "Reminder, from your plan")
        expect(today.get_by_role("heading", name="After-dinner walk")).to_be_visible()
        self.see(today, "10 to 15 minutes at an easy pace.")
        self.press(today, "Done, 12 min")
        self.see(today, "Logged at 7:40 PM. That is 2 of 7 dinner walks this week.")
        self.wait_for("a dinner walk entry is stored", lambda: len(self.entries(counts_as="dinner_walk")) == 2)
        walk = [e for e in self.entries(counts_as="dinner_walk") if e["at"].startswith("2026-12-09")][0]
        self.assertEqual((walk["at"], walk["minutes"], walk["source"], walk["title"]),
                         ("2026-12-09T19:40", 12, "tap", "Easy walk after dinner, 12 min"))
        self.text(self.week(), "2 of 7 days")
        self.see(today, "Easy walk after dinner, 12 min")
        self.see(today, "34 min moving")
        self.press(today, "Undo")
        expect(self.control(today, "Done, 12 min")).to_be_visible()
        self.wait_for("the dinner walk entry is taken back", lambda: len(self.entries(counts_as="dinner_walk")) == 1)
        self.text(self.week(), "1 of 7 days")

    def test_the_reminder_can_be_skipped_for_tonight(self):
        today = self.screen("today")
        self.press(today, "Skip tonight")
        self.see(today, "Skipped tonight. Tomorrow's walk shows up after dinner.")
        self.wait_for("the skip reaches the server",
                      lambda: self.srv.get("/api/today?now=2026-12-09T19:41").json()["reminder"] is None)
        self.assertEqual(len(self.entries(counts_as="dinner_walk")), 1, "skipping stores no walk")
        self.press(today, "Undo")
        expect(self.control(today, "Skip tonight")).to_be_visible()
        self.wait_for("the skip is undone",
                      lambda: (self.srv.get("/api/today?now=2026-12-09T19:41").json()["reminder"] or {}).get("key") == "walk")

    def test_the_weight_card(self):
        today = self.screen("today")
        self.see(today, "Weight, this morning")
        self.see(today, "187.4 lb")
        self.see(today, "Down 1.2 lb since you started on Monday.")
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
        self.see(today, "Down 1.7 lb since you started on Monday.")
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
                      "No added sugar", "Whole grain", "Added sugar: high", "Refined carbs: small", "Fatty fish",
                      "First sweet drink this week.", "On plan. Dinner finished before 7:30, so it is not a late meal."):
            self.assertIn(piece, text, "the log should show %r" % piece)
        self.assertNotIn("Brisk walk, 18 min", text, "Monday's walk is not part of today's log")


class EmptyDayTest(UITest):
    NOW = "2026-12-10T08:15"       # Thursday morning, nothing logged yet

    def test_an_empty_day_says_so_and_offers_the_two_ways_to_log(self):
        today = self.screen("today")
        expect(today.get_by_role("heading", name="Thu, Dec 10")).to_be_visible()
        empty = self.state("empty-day")
        self.see(empty, "Nothing logged yet today")
        self.see(today, "Week 1, day 4 of 90.")
        self.text(empty, "Thursday is a rest day on your plan, or an easy walk.")
        self.press(empty, "Type or dictate")
        self.screen("tell")


class DesktopTest(UITest):
    WIDTH, HEIGHT = 1280, 900

    def test_at_desktop_width_the_log_sits_beside_the_week(self):
        today = self.screen("today")
        self.text(self.card(today, "This week against the plan"), "0 drinks")
        self.text(self.card(today, "Today's log"), "Weight, 187.4 lb")
        week = self.card(today, "This week against the plan").bounding_box()
        log = self.card(today, "Today's log").bounding_box()
        self.assertGreater(log["x"], week["x"] + week["width"] - 1, "the log is a second column, right of the week")
        self.assertLess(abs(log["y"] - self.card(today, "After-dinner walk").bounding_box()["y"]), 40,
                        "the two columns start at the same height")
        self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), 1280, "no sideways scrolling")


class PhoneLayoutTest(UITest):
    def test_at_phone_width_everything_is_one_column(self):
        today = self.screen("today")
        self.text(self.card(today, "This week against the plan"), "0 drinks")
        self.text(self.card(today, "Today's log"), "Weight, 187.4 lb")
        week = self.card(today, "This week against the plan").bounding_box()
        log = self.card(today, "Today's log").bounding_box()
        self.assertGreater(log["y"], week["y"] + week["height"] - 1, "the log comes below the week")
        self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), 390, "no sideways scrolling")


if __name__ == "__main__":
    unittest.main()
