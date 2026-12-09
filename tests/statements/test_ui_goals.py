"""Statement `ui-goals`: the Your goals screen works as the mockup's board 2 shows it
(spec/mockup/Goals.dc.html): a goal written by hand, picked from the common goals or suggested
from notes; edited, moved up and removed; and a date to work toward."""

import unittest

from playwright.sync_api import expect

from ui import UITest

NOTES = "Cut the sweet drinks, eat more fish, less white rice, and walk after dinner."
SUGGESTED = {"goals": [
    {"name": "Sugary drinks", "kind": "less", "target": 0, "unit": "drinks",
     "counts": "Soda, juice, milk tea, sweetened coffee.", "from": "Cut the sweet drinks"},
    {"name": "Fish", "kind": "more", "target": 2, "unit": "servings",
     "counts": "Salmon, sardines, mackerel or trout.", "from": "eat more fish"},
    {"name": "Refined carbs", "kind": "less", "target": 3, "unit": "big portions",
     "counts": "A full bowl of white rice, white bread or noodles.", "from": "less white rice"},
    {"name": "Dinner walk", "kind": "more", "target": 7, "unit": "days",
     "counts": "A walk of 10 minutes or more after dinner.", "from": "walk after dinner"},
]}


class GoalsTest(UITest):
    GOALS, REMINDERS, LOG = [], [], []

    def to_goals(self):
        self.press(self.screen("today"), "Your goals")
        return self.screen("goals")

    def goals(self):
        return self.srv.goals()

    def test_no_goals_yet_and_write_your_own(self):
        goals = self.to_goals()
        expect(goals.get_by_role("heading", name="Your goals")).to_be_visible()
        self.see(goals, "You start with none.")
        expect(goals.get_by_role("heading", name="No goals yet")).to_be_visible()
        self.press(goals, "Write your own")
        self.see(goals, "Name it, set a weekly target, say what counts.")
        form = goals.locator("#g-own")
        self.press(form, "Add goal")
        self.see(form, "Give the goal a name.")
        form.get_by_label("Name").fill("Brisk walking")
        form.get_by_label("At least, per week").fill("2.5")
        self.press(form, "Add goal")
        self.see(form, "Enter a whole number from 0 to 10000.")
        self.assertEqual(self.goals(), [], "nothing is stored by a refused goal")
        form.get_by_label("At least, per week").fill("150")
        form.get_by_role("textbox", name="Unit", exact=True).fill("min")
        form.get_by_label("What counts").fill("Brisk walks and bike rides. Not easy strolls.")
        self.see(form, "Claude matches your entries against these words.")
        self.press(form, "Add goal")
        self.see(goals, "Added Brisk walking.")
        expect(goals.get_by_role("heading", name="1 goal")).to_be_visible()
        self.see(goals, "At least 150 min a week")
        self.see(goals, "Counts: Brisk walks and bike rides. Not easy strolls.")
        self.wait_for("the goal is stored", lambda: len(self.goals()) == 1)
        g = self.goals()[0]
        self.assertEqual((g["name"], g["kind"], g["target"], g["unit"], g["counts"]),
                         ("Brisk walking", "more", 150, "min", "Brisk walks and bike rides. Not easy strolls."))
        # a number to log, and a goal to do less of
        self.press(goals, "Write your own")
        self.pick(form, "Log a number")
        self.see(form, "Better when it goes")
        form.get_by_label("Name").fill("Weight")
        self.press(form, "Add goal")
        self.see(form, "Enter a unit, such as lb.")
        form.get_by_role("textbox", name="Unit", exact=True).fill("lb")
        self.press(form, "Add goal")
        self.see(goals, "A number you log, in lb. Lower is better.")
        self.press(goals, "Write your own")
        self.pick(form, "Do less")
        form.get_by_label("Name").fill("Sugary drinks")
        form.get_by_label("At most, per week").fill("0")
        form.get_by_role("textbox", name="Unit", exact=True).fill("drinks")
        self.press(form, "Add goal")
        self.see(goals, "None: 0 drinks a week")
        self.wait_for("three goals, in the order they were added",
                      lambda: [g["name"] for g in self.goals()] == ["Brisk walking", "Weight", "Sugary drinks"])
        self.press(goals, "Add reminders for these goals")
        self.screen("reminders")

    def test_pick_from_common_goals(self):
        goals = self.to_goals()
        self.press(goals, "Pick from common goals")
        self.see(goals, "Each is added only when you tap Add.")
        self.see(goals, "Targets are starting points.")
        for name in ("Brisk walking", "Strength", "Dinner walk", "Fish", "Sugary drinks", "Weight"):
            expect(self.control(goals, "Add " + name)).to_be_visible()
        self.assertEqual(self.goals(), [], "listing the common goals stores nothing")
        self.press(goals, "Add Fish")
        self.see(goals, "Added Fish. Edit it to change the target.")
        self.see(goals, "At least 2 servings a week")
        self.wait_for("the common goal is stored", lambda: [g["name"] for g in self.goals()] == ["Fish"])
        expect(goals.get_by_role("button", name="Fish is in your goals")).to_be_disabled()
        self.press(goals, "Add Sugary drinks")
        self.wait_for("two goals", lambda: [g["name"] for g in self.goals()] == ["Fish", "Sugary drinks"])

    def test_edit_move_up_and_remove(self):
        self.srv.goal("brisk")
        self.srv.goal("fish")
        drink = self.srv.goal("drinks")
        self.srv.create({"kind": "drink", "at": "2026-12-09T15:10", "title": "Milk tea with boba, 16 oz",
                         "goals": [{"id": drink["id"], "amount": 1}]})
        goals = self.to_goals()
        expect(goals.get_by_role("heading", name="3 goals")).to_be_visible()
        self.see(goals, "Today shows one row per goal, in this order.")
        expect(goals.get_by_role("button", name="Move Brisk walking up")).to_be_disabled()
        self.press(goals, "Move Sugary drinks up")
        self.see(goals, "Sugary drinks moved up. Today shows it one row higher.")
        self.wait_for("the order is stored", lambda: [g["name"] for g in self.goals()] == ["Brisk walking", "Sugary drinks", "Fish"])
        self.press(goals, "Edit Fish")
        form = goals.locator("#g-own")
        expect(goals.get_by_text("Edit goal", exact=True)).to_be_visible()
        expect(form.get_by_label("Name")).to_have_value("Fish")
        form.get_by_label("At least, per week").fill("3")
        self.press(form, "Save changes")
        self.see(goals, "Saved changes to Fish.")
        self.see(goals, "At least 3 servings a week")
        self.wait_for("the change is stored", lambda: [g["target"] for g in self.goals() if g["name"] == "Fish"] == [3])
        self.press(goals, "Remove Sugary drinks")
        self.see(goals, "Removed Sugary drinks. Entries already in your log stay.")
        self.wait_for("the goal is gone", lambda: [g["name"] for g in self.goals()] == ["Brisk walking", "Fish"])
        self.assertEqual([e["title"] for e in self.entries()], ["Milk tea with boba, 16 oz"], "the entry stays")
        self.press(goals, "Today")
        week = self.card(self.screen("today"), "This week, your goals")
        text = self.text(week, "Brisk walking", "Fish")
        self.assertLess(text.find("Brisk walking"), text.find("Fish"))
        self.assertNotIn("Sugary drinks", text)

    def test_suggest_from_my_notes(self):
        self.srv.goal("fish")
        self.srv.stub([{"for": "goals", "match": [NOTES], "delay_s": 1, "structured": SUGGESTED}])
        goals = self.to_goals()
        self.press(goals, "Suggest from my notes")
        self.see(goals, "The notes themselves are not saved.")
        expect(self.control(goals, "Suggest goals")).to_be_disabled()
        goals.get_by_label("Your notes").fill(NOTES)
        self.press(goals, "Suggest goals")
        self.see(goals, "Claude is reading your notes")
        self.see(goals, "None is added until you tick it.")
        self.see(goals, 'From your words: "Cut the sweet drinks"')
        self.see(goals, "Already in your goals.")
        self.assertEqual([g["name"] for g in self.goals()], ["Fish"], "nothing is added until the user ticks it")
        expect(self.control(goals, "Tick the goals you want")).to_be_disabled()
        goals.get_by_role("checkbox", name="Sugary drinks").check()
        goals.get_by_role("checkbox", name="Dinner walk").check()
        self.press(goals, "Add 2 goals")
        self.see(goals, "Added 2 goals from your notes. Edit any of them below.")
        self.wait_for("the ticked goals are added",
                      lambda: [g["name"] for g in self.goals()] == ["Fish", "Sugary drinks", "Dinner walk"])
        drinks = [g for g in self.goals() if g["name"] == "Sugary drinks"][0]
        self.assertEqual((drinks["kind"], drinks["target"], drinks["unit"], drinks["counts"]),
                         ("less", 0, "drinks", "Soda, juice, milk tea, sweetened coffee."))
        dump = repr(self.srv.db_dump())
        self.assertNotIn("Cut the sweet drinks", dump, "the notes are not stored")

    def test_suggest_finds_nothing(self):
        self.srv.stub([{"for": "goals", "structured": {"goals": []}}])
        goals = self.to_goals()
        self.press(goals, "Suggest from my notes")
        goals.get_by_label("Your notes").fill("Nothing much.")
        self.press(goals, "Suggest goals")
        self.see(goals, "I found no goal in that.")
        self.assertEqual(self.goals(), [])

    def test_a_date_to_work_toward(self):
        goals = self.to_goals()
        date = self.card(goals, "A date to work toward")
        self.see(date, "Optional. If a check-up or test is coming, add it and Today counts down to it.")
        self.press(date, "Add a date")
        self.press(date, "Save date")
        self.see(date, "Enter what it is and pick a date.")
        date.get_by_label("What it is").fill("Blood test")
        date.get_by_label("Date").fill("2027-03-09")
        self.press(date, "Save date")
        self.see(date, "Blood test, Mar 9, 2027 (90 days away)")
        self.see(date, "Today counts down to it.")
        got = self.srv.get("/api/target-date?now=" + self.NOW).json()["target_date"]
        self.assertEqual((got["label"], got["date"], got["days_away"]), ("Blood test", "2027-03-09", 90))
        self.press(goals, "Today")
        self.see(self.screen("today"), "Blood test on Mar 9, 90 days away.")
        self.press(self.screen("today"), "Your goals")
        date = self.card(self.screen("goals"), "A date to work toward")
        self.press(date, "Remove")
        expect(self.control(date, "Add a date")).to_be_visible()
        self.wait_for("the date is removed", lambda: self.srv.get("/api/target-date").json()["target_date"] is None)


if __name__ == "__main__":
    unittest.main()
