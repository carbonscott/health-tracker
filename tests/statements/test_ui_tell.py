"""Statement `ui-tell`: Tell Claude and Review work as the mockup's boards 5 and 6 show them
(spec/mockup/Tell.dc.html, Review.dc.html), with the waits and failures of board 10. Claude's
proposals carry links to the user's goals, and the cards show them as chips that name the goal."""

import unittest

from playwright.sync_api import expect

from ui import UITest, squash

NOW = "2026-12-09T15:12"
SENTENCE = ("Just had a milk tea with boba, the 16 oz. I forgot to log breakfast: two eggs, whole-grain toast "
            "and black coffee, around 7:30. And Monday's walk was 18 minutes, not 15.")
LOG = [   # what is in the log when the sentence is written; a link names its goal
    {"kind": "weight", "at": "2026-12-07T07:05", "pounds": 188.6},
    {"kind": "exercise", "at": "2026-12-07T18:20", "title": "Brisk walk, 15 min", "minutes": 15, "goals": [("Brisk walking", 15)]},
    {"kind": "exercise", "at": "2026-12-08T18:00", "title": "Strength session", "minutes": 20, "goals": [("Strength", 1)]},
    {"kind": "meal", "at": "2026-12-09T12:25", "title": "Salmon sashimi (7 slices), seaweed salad, miso soup, half bowl of white rice",
     "goals": [("Fish", 1)]},
]
DRINK_LINE = "Your first sugary drink this week. Your goal for these is none."
BREAKFAST_LINE = "None of your goals covers this meal, so nothing is counted."
WALK_LINE = "Monday now counts 18 minutes toward Brisk walking."


class TellBase(UITest):
    NOW = NOW
    LOG = LOG

    def walk_id(self):
        return self.entries(title="Brisk walk, 15 min")[0]["id"]

    def claude_proposes(self, **reply):
        """Claude (the stub) answers the sentence as board 6 shows: a drink linked to Sugary
        drinks, a breakfast no goal covers, and Monday's walk corrected to 18 brisk minutes."""
        drink = {"kind": "drink", "at": "2026-12-09T15:10", "title": "Milk tea with boba, 16 oz",
                 "goals": [{"id": self.goal_ids["Sugary drinks"], "amount": 1}], "line": DRINK_LINE}
        breakfast = {"kind": "meal", "at": "2026-12-09T07:35", "title": "Two eggs, whole-grain toast, black coffee",
                     "goals": [], "line": BREAKFAST_LINE}
        self.srv.stub([dict({"for": "propose", "match": ["milk tea with boba"], "structured": {"reading": "", "proposals": [
            {"op": "create", "entry": drink, "why": 'time from "just had", size from "the 16 oz".'},
            {"op": "create", "entry": breakfast, "why": 'time from "around 7:30". Change it if that is off.'},
            {"op": "update", "id": self.walk_id(),
             "patch": {"title": "Brisk walk, 18 min", "minutes": 18, "goals": [{"id": self.goal_ids["Brisk walking"], "amount": 18}],
                       "line": WALK_LINE},
             "why": "matched to the only walk logged on Monday."}]}}, **reply)])

    def to_tell(self):
        self.press(self.screen("today"), "Type or dictate")
        return self.screen("tell")

    def send(self, words=SENTENCE):
        tell = self.to_tell()
        tell.get_by_label("Your words").fill(words)
        self.press(tell, "Send to Claude")


class TellTest(TellBase):
    def test_the_tell_screen(self):
        tell = self.to_tell()
        expect(tell.get_by_role("heading", name="Tell Claude")).to_be_visible()
        self.see(tell, "One sentence can hold several things, and can correct something already logged.")
        self.see(tell, "To talk instead, tap the mic key on your phone's keyboard.")
        words = tell.get_by_label("Your words")
        expect(words).to_have_value("")
        expect(self.control(tell, "Send to Claude")).to_be_disabled()
        expect(self.control(tell, "Clear")).to_be_disabled()
        self.see(tell, "Write something first, then send.")
        self.press(tell, "I weighed 187.4 this morning")                  # an example fills the box
        expect(words).to_have_value("I weighed 187.4 this morning.")
        expect(self.control(tell, "Send to Claude")).to_be_enabled()
        self.see(tell, "Nothing is saved until you tap Save on the next screen.")
        self.press(tell, "Clear")
        expect(words).to_have_value("")
        expect(self.control(tell, "Send to Claude")).to_be_disabled()
        self.press(tell, "Today")                                          # back
        self.screen("today")

    def test_a_sentence_becomes_three_cards(self):
        self.claude_proposes(delay_s=1.5)
        self.send()
        review = self.screen("review")
        self.see(review, "Claude is reading your words.")                  # while the stub waits
        self.see(review, SENTENCE)
        self.see(review, "Claude found two new entries and one correction. Nothing is saved yet.")
        self.gone(review, "Claude is reading your words.")
        text = self.text(review, "Brisk walk, 18 min").lower()        # the kind pills are upper-cased by the style sheet
        for piece in ("You wrote, 3:12 PM", "New drink", "New meal", "Change",
                      "Milk tea with boba, 16 oz", "Today, 3:10 PM", "Sugary drinks 1, limit 0", DRINK_LINE,
                      'Why: time from "just had", size from "the 16 oz".',
                      "Two eggs, whole-grain toast, black coffee", "Today, 7:35 AM", BREAKFAST_LINE,
                      "Brisk walk, 18 min", "Mon, Dec 7, 6:20 PM. Was: 15 min.", "Brisk walking 18 of 150 min",
                      WALK_LINE, "Why: matched to the only walk logged on Monday."):
            self.assertIn(piece.lower(), text, "the review should show %r" % piece)
        # the chips name goals: the drink is over its limit (amber), the walk counts (teal), the breakfast has none
        drink = self.card(review, "Milk tea with boba, 16 oz")
        expect(drink.get_by_text("Sugary drinks 1, limit 0", exact=True)).to_have_css("color", "rgb(138, 75, 10)")
        walk = self.card(review, "Brisk walk, 18 min")
        expect(walk.get_by_text("Brisk walking 18 of 150 min", exact=True)).to_have_css("color", "rgb(11, 93, 107)")
        expect(self.control(review, "Save 3 changes")).to_be_enabled()
        self.assertEqual(len(self.srv.entries()), len(LOG), "nothing is stored before Save")

    def test_edit_remove_and_save(self):
        self.claude_proposes()
        self.send()
        review = self.screen("review")
        self.press(review, "Edit Two eggs, whole-grain toast, black coffee")
        box = review.get_by_label("What it was")
        expect(box).to_have_value("Two eggs, whole-grain toast, black coffee")
        box.fill("Two eggs, whole-grain toast, black coffee, an orange")
        self.press(review, "Finish editing", exact=False)
        expect(review.get_by_role("heading", name="Two eggs, whole-grain toast, black coffee, an orange")).to_be_visible()

        self.press(review, "Remove Milk tea with boba, 16 oz")
        self.see(review, "Removed: Milk tea with boba, 16 oz")
        expect(self.control(review, "Save 2 changes")).to_be_visible()
        self.press(review, "Undo")
        expect(self.control(review, "Save 3 changes")).to_be_visible()
        self.press(review, "Remove Milk tea with boba, 16 oz")
        self.press(review, "Save 2 changes")

        expect(review.get_by_role("heading", name="Saved 2 changes")).to_be_visible()
        self.see(review, "Your week is updated. Each entry is marked as proposed by Claude, and whether you edited it first.")
        log = {e["title"]: e for e in self.srv.entries()}
        self.assertNotIn("Milk tea with boba, 16 oz", log, "a removed card must not be saved")
        breakfast = log["Two eggs, whole-grain toast, black coffee, an orange"]
        self.assertEqual((breakfast["ai"], breakfast["source"], breakfast["at"]),
                         ({"proposed": True, "edited": True}, "typed", "2026-12-09T07:35"))
        self.assertEqual(breakfast["goals"], [], "a meal no goal covers is counted nowhere")
        walk = log["Brisk walk, 18 min"]
        self.assertEqual((walk["minutes"], walk["ai"]), (18, {"proposed": True, "edited": False}))
        self.assertEqual([(l["name"], l["amount"]) for l in walk["goals"]], [("Brisk walking", 18)])
        self.assertEqual(len(log), len(LOG) + 1)

        self.press(review, "Back to Today")
        today = self.screen("today")
        self.see(today, "Two eggs, whole-grain toast, black coffee, an orange")
        self.text(self.card(today, "This week, your goals"), "18 of 150 min")

    def test_saved_can_be_undone(self):
        self.claude_proposes()
        self.send()
        review = self.screen("review")
        self.press(review, "Save 3 changes")
        expect(review.get_by_role("heading", name="Saved 3 changes")).to_be_visible()
        self.assertEqual(len(self.srv.entries()), len(LOG) + 2)
        self.press(review, "Undo")
        self.wait_for("Undo takes the two new entries out and puts the walk back to 15 minutes",
                      lambda: len(self.srv.entries()) == len(LOG) and self.entries(title="Brisk walk, 15 min"))
        walk = self.entries(title="Brisk walk, 15 min")[0]
        self.assertEqual([(l["name"], l["amount"]) for l in walk["goals"]], [("Brisk walking", 15)], "Undo puts the walk's link back too")
        expect(self.control(review, "Save 3 changes")).to_be_visible()

    def test_everything_removed_leaves_nothing_to_save(self):
        self.claude_proposes()
        self.send()
        review = self.screen("review")
        for title in ("Milk tea with boba, 16 oz", "Two eggs, whole-grain toast, black coffee", "Brisk walk, 18 min"):
            self.press(review, "Remove " + title)
        expect(self.control(review, "Nothing to save")).to_be_disabled()
        self.press(review, "Cancel")
        self.screen("today")
        self.assertEqual(len(self.srv.entries()), len(LOG))

    def test_edit_words_keeps_the_sentence(self):
        self.claude_proposes()
        self.send()
        review = self.screen("review")
        self.press(review, "Edit words")
        expect(self.screen("tell").get_by_label("Your words")).to_have_value(SENTENCE)


class TellStatesTest(TellBase):
    def test_nothing_to_log(self):
        self.srv.stub([{"for": "propose", "structured": {"reading": "", "proposals": []}}])
        self.send("ok done")
        state = self.state("nothing-to-log")
        self.see(state, "I found nothing to log in that")
        self.see(state, 'You wrote "ok done".')
        self.press(state, "Edit words")
        expect(self.screen("tell").get_by_label("Your words")).to_have_value("ok done")

    def test_the_usage_limit_keeps_the_words_and_offers_to_log_by_hand(self):
        self.srv.stub([{"for": "propose", "error": "limit"}])
        self.send("Oatmeal with walnuts at 8")
        state = self.state("usage-limit")
        self.see(state, "Claude's usage limit is reached")
        self.see(state, "entries you add by hand still save, and your words stay in the box")
        expect(self.control(state, "Log by hand")).to_be_visible()
        self.assertEqual(len(self.srv.entries()), len(LOG))

    def test_signed_out_names_the_fix_and_a_hand_made_entry_still_saves(self):
        self.srv.stub([{"for": "propose", "error": "auth"}])
        self.send("Oatmeal with walnuts at 8")
        state = self.state("signed-out")
        self.see(state, "Claude is signed out on the server")
        self.see(state, "Tell Claude, Photo and Ask are paused. Entries you add by hand still save.")
        self.see(state, "claude auth login")
        self.press(state, "Log by hand")
        form = self.page.locator("form:visible, [data-screen]:visible").last
        form.get_by_label("What it was").fill("Oatmeal with walnuts")
        self.press(self.page.locator("body"), "Save")
        self.wait_for("the hand-made entry is stored", lambda: self.entries(title="Oatmeal with walnuts"))
        made = self.entries(title="Oatmeal with walnuts")[0]
        self.assertEqual((made["kind"], made["ai"], made["source"]), ("meal", None, "typed"))

    def test_a_long_wait_says_so_and_can_be_cancelled(self):
        self.claude_proposes(delay_s=20)
        self.send()
        review = self.screen("review")
        self.see(review, "Claude is reading your words.")
        expect(review.get_by_text("Taking longer than usual. It stops by itself at 45 seconds.").locator("visible=true").first
               ).to_be_visible(timeout=16000)
        self.press(review, "Cancel")
        expect(self.screen("tell").get_by_label("Your words")).to_have_value(SENTENCE)
        self.assertEqual(len(self.srv.entries()), len(LOG))

    def test_without_a_connection_nothing_is_sent(self):
        tell = self.to_tell()
        tell.get_by_label("Your words").fill("Oatmeal with walnuts at 8")
        self.offline()
        state = self.state("offline")
        self.see(state, "No connection, nothing was sent")
        self.see(state, "Your words are still in the box.")
        expect(self.control(self.page.locator("body"), "Send to Claude")).to_be_disabled()
        expect(tell.get_by_label("Your words")).to_have_value("Oatmeal with walnuts at 8")
        self.offline(False)
        expect(self.control(tell, "Send to Claude")).to_be_enabled()


class NoGoalsTest(TellBase):
    """Board 10, "No goals yet": a meal with nothing to check it against."""
    GOALS = []
    REMINDERS = []
    LOG = []
    NOW = "2026-12-09T08:05"

    def test_without_goals_a_meal_has_no_chips_and_no_verdict(self):
        # Whatever Claude answers, while there are no goals the server sends no links and no line.
        self.srv.stub([{"for": "propose", "match": ["Oatmeal with walnuts"], "structured": {"reading": "", "proposals": [
            {"op": "create", "entry": {"kind": "meal", "at": "2026-12-09T08:00", "title": "Oatmeal with walnuts and blueberries",
                                       "goals": [{"id": 1, "amount": 1}], "line": "On track for your goals."},
             "why": 'time from "at 8".'}]}}])
        self.send("Oatmeal with walnuts and blueberries at 8")
        review = self.screen("review")
        card = self.card(review, "Oatmeal with walnuts and blueberries")
        self.text(card, "Today, 8:00 AM", 'Why: time from "at 8".')
        expect(card.locator(".chip:visible")).to_have_count(0)
        self.gone(card, "On track for your goals.")
        self.press(review, "Save 1 change")
        expect(review.get_by_role("heading", name="Saved 1 change")).to_be_visible()
        saved = self.entries(title="Oatmeal with walnuts and blueberries")
        self.assertEqual(len(saved), 1)
        self.assertEqual((saved[0]["goals"], saved[0]["line"], saved[0]["ai"]), ([], "", {"proposed": True, "edited": False}))
        self.press(review, "Back to Today")
        today = self.screen("today")
        self.see(today, "Oatmeal with walnuts and blueberries")
        self.gone(today, "This week, your goals")


if __name__ == "__main__":
    unittest.main()
