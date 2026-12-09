"""Statement `ui-photo`: a photo becomes a reviewed entry as the mockup's boards 7 and 8 show
(spec/mockup/Photo.dc.html, Move.dc.html), with the unreadable photo of board 10. What an entry
counts toward is a link to one of the user's goals, shown as a chip that names the goal."""

import datetime as dt
import os
import tempfile
import unittest
import zoneinfo

from playwright.sync_api import expect

from ui import TZ, UITest, acc, squash

BASE = "Salmon sashimi (7 slices), seaweed salad, miso soup, "
LOG = [   # a link names its goal
    {"kind": "weight", "at": "2026-12-07T07:05", "pounds": 188.6},
    {"kind": "exercise", "at": "2026-12-07T18:20", "title": "Brisk walk, 18 min", "minutes": 18, "goals": [("Brisk walking", 18)]},
]
FISH = "Seven slices is about one serving, so Fish is 1 of 2 this week. "
FEW, HALF, FULL = ("Almost no rice, so Refined carbs is unchanged.", "Half a bowl is under your Refined carbs line, so it does not count.",
                   "A full bowl counts toward Refined carbs: 1 of your 3 for the week.")
TIMER_LINE = "A timer starts from the photo's time. End it with one tap on Today, or with a second photo when you are back."


def meal(ids):
    """Claude's proposal for the lunch photo of board 7: a Fish serving, and a question about the rice
    whose answer decides whether it counts toward Refined carbs (at most 3 big portions a week)."""
    fish = {"id": ids["Fish"], "amount": 1}
    return {"op": "create", "why": "seven salmon slices are visible on the plate; the rice bowl is half covered by the soup lid. About 80% sure.",
            "entry": {"kind": "meal", "title": BASE + "half bowl of white rice", "goals": [fish], "line": FISH + HALF},
            "choice": {"question": "How much rice was in the bowl?", "guess": 1, "options": [
                {"label": "A few bites", "patch": {"title": BASE + "a few bites of white rice", "goals": [fish], "line": FISH + FEW}},
                {"label": "Half a bowl", "patch": {"title": BASE + "half bowl of white rice", "goals": [fish], "line": FISH + HALF}},
                {"label": "A full bowl", "patch": {"title": BASE + "full bowl of white rice",
                                                   "goals": [fish, {"id": ids["Refined carbs"], "amount": 1}], "line": FISH + FULL}}]}}


def walk(ids):
    """Claude's proposal for the walk photo of board 8: a timed walk toward Brisk walking, 0 minutes so far."""
    return {"op": "create", "why": "outdoor path, daylight and a jacket; no watch or treadmill display in view. About 85% sure it is a walk.",
            "entry": {"kind": "exercise", "title": "Walk, outdoors", "running": True,
                      "goals": [{"id": ids["Brisk walking"], "amount": 0}], "line": TIMER_LINE}}


class PhotoBase(UITest):
    LOG = LOG

    def setUp(self):
        super().setUp()
        self.tmp = tempfile.mkdtemp(prefix="health-ui-photo-")
        self.addCleanup(lambda: [os.remove(os.path.join(self.tmp, f)) for f in os.listdir(self.tmp)] and None or os.rmdir(self.tmp))

    TAKEN = None        # when the photo was taken, on the user's wall clock

    def take(self, name, raw, reading, proposals, **reply):
        """Choose a photo with the Photo button; Claude (the stub) answers with these proposals.
        The file's own time stands for the moment the photo was taken."""
        self.srv.stub([dict({"for": "propose", "photo": True, "structured": {"reading": reading, "proposals": proposals}}, **reply)])
        path = os.path.join(self.tmp, name)
        with open(path, "wb") as f:
            f.write(raw)
        taken = dt.datetime.fromisoformat(self.TAKEN).replace(tzinfo=zoneinfo.ZoneInfo(TZ)).timestamp()
        os.utime(path, (taken, taken))
        with self.page.expect_file_chooser() as chooser:
            self.press(self.screen("today"), "Photo")
        chooser.value.set_files(path)
        return self.screen("photo")


class MealPhotoTest(PhotoBase):
    NOW = "2026-12-09T12:31"
    TAKEN = "2026-12-09T12:25"

    def meal(self, **reply):
        return self.take("lunch.png", acc.png_bytes(640, 480), "Lunch: a salmon sashimi set. I count 7 slices. The rice bowl is half hidden, so I guessed half a bowl.", [meal(self.goal_ids)], **reply)

    def test_the_review_of_a_meal_photo(self):
        photo = self.meal(delay_s=1.5)
        self.see(self.page.locator("body"), "Claude is reading your photo")        # while the stub waits
        expect(photo.get_by_role("heading", name="From a photo")).to_be_visible()
        self.see(photo, "Read once, then discarded: the photo is never written to disk.")
        self.see(photo, "Lunch: a salmon sashimi set. I count 7 slices.")
        text = self.text(photo, "New meal", "Why:").lower()
        self.assertIn("taken at 12:25 pm.", text)
        for piece in ("New meal", BASE + "half bowl of white rice", "Today, 12:25 PM (the photo's time)", "How much rice was in the bowl?",
                      "Fish 1 of 2", FISH + HALF,
                      "Why: seven salmon slices are visible on the plate", "Claude guessed half a bowl. Your answer replaces the guess."):
            self.assertIn(piece.lower(), text, "the photo review should show %r" % piece)
        self.assertNotIn("refined carbs 1, limit 3", text, "half a bowl does not count toward Refined carbs")
        expect(photo.get_by_role("radio", name="Half a bowl")).to_be_checked()
        expect(photo.locator("img:visible, svg[role=img]:visible").first).to_be_visible()   # the photo itself, shown from memory
        self.assertEqual(len(self.srv.entries()), len(LOG), "nothing is stored before Save")

    def test_answering_the_question_changes_the_entry_and_marks_it_edited(self):
        photo = self.meal()
        self.pick(photo, "A full bowl")
        expect(photo.get_by_role("heading", name=BASE + "full bowl of white rice")).to_be_visible()
        self.see(photo, "Fish 1 of 2")
        self.see(photo, "Refined carbs 1, limit 3")
        self.see(photo, FULL)
        self.see(photo, "Your answer replaced Claude's guess. The entry is marked as edited.")
        self.press(photo, "Save")
        expect(photo.get_by_role("heading", name="Saved 1 entry")).to_be_visible()
        self.see(photo, "Fish is now 1 of 2 for the week. The photo itself was not kept.")
        saved = self.entries(kind="meal")
        self.assertEqual(len(saved), 1)
        self.assertEqual((saved[0]["title"], sorted((l["name"], l["amount"]) for l in saved[0]["goals"]), saved[0]["ai"], saved[0]["source"]),
                         (BASE + "full bowl of white rice", [("Fish", 1), ("Refined carbs", 1)], {"proposed": True, "edited": True}, "photo"))
        self.press(photo, "Back to Today")
        week = self.card(self.screen("today"), "This week, your goals")
        self.text(week, "1 of 2 servings", "1, limit 3")

    def test_keeping_the_guess_saves_it_unedited(self):
        photo = self.meal()
        self.press(photo, "Save")
        expect(photo.get_by_role("heading", name="Saved 1 entry")).to_be_visible()
        saved = self.entries(kind="meal")[0]
        self.assertEqual((saved["title"], saved["ai"], saved["source"]),
                         (BASE + "half bowl of white rice", {"proposed": True, "edited": False}, "photo"))
        self.assertEqual([(l["name"], l["amount"]) for l in saved["goals"]], [("Fish", 1)])
        self.press(photo, "Undo")
        self.wait_for("Undo takes the entry out again", lambda: not self.entries(kind="meal"))

    def test_a_photo_claude_cannot_read(self):
        self.take("dark.png", acc.png_bytes(64, 48), "It is dark and out of focus, so I proposed nothing.", [])
        state = self.state("photo-unreadable")
        self.see(state, "I can't tell what this photo shows")
        expect(self.control(state, "Retake")).to_be_visible()
        self.press(state, "Add words")
        self.screen("tell")
        self.assertEqual(len(self.srv.entries()), len(LOG))


class ExercisePhotoTest(PhotoBase):
    NOW = "2026-12-09T17:24"
    TAKEN = "2026-12-09T17:23"

    def walk(self):
        return self.take("walk.jpg", acc.jpeg_bytes(), "You, out walking on a tree-lined path. A photo tells me that a walk happened and when. "
                         "It cannot tell me how long or how fast, so I am asking.", [walk(self.goal_ids)])

    def saved_walk(self):
        got = [e for e in self.entries(kind="exercise") if e["at"].startswith("2026-12-09")]
        self.assertEqual(len(got), 1, "one exercise entry for today")
        return got[0]

    def test_the_review_of_an_exercise_photo(self):
        photo = self.walk()
        text = self.text(photo, "New exercise", "Why:").lower()
        self.assertIn("taken at 5:23 pm.", text)
        for piece in ("New exercise", "Walk, outdoors", "Today, from about 5:23 PM (the photo's time)", "Is the walk over?", "What pace?",
                      "Brisk means you can talk in full sentences but not sing: about 3 to 4 mph.",
                      "Timer running since 5:23 PM", TIMER_LINE, "Why: outdoor path, daylight and a jacket"):
            self.assertIn(piece.lower(), text, "the photo review should show %r" % piece)
        for name in ("Still going", "It ended", "Don't know", "Brisk", "Easy"):
            expect(photo.get_by_role("radio", name=name, exact=True)).to_be_visible()
        expect(photo.get_by_role("radio", name="Still going")).to_be_checked()
        expect(photo.get_by_role("radio", name="Brisk", exact=True)).to_be_checked()
        expect(self.control(photo, "Start timer")).to_be_visible()

    def test_still_going_starts_a_timer(self):
        photo = self.walk()
        self.press(photo, "Start timer")
        expect(photo.get_by_role("heading", name="Timer started at 5:23 PM")).to_be_visible()
        self.see(photo, "The walk shows on Today with a running clock. The photo itself was not kept.")
        e = self.saved_walk()
        self.assertEqual((e["running"], e["minutes"], e["source"], e["ai"]["proposed"]), (True, None, "photo", True))
        self.assertEqual([(l["name"], l["amount"]) for l in e["goals"]], [("Brisk walking", 0)], "a walk still being timed is a link of 0")
        self.press(photo, "Back to Today")
        self.see(self.screen("today"), "Walk, outdoors")

    def test_it_ended_asks_for_the_minutes(self):
        photo = self.walk()
        self.pick(photo, "It ended")
        minutes = photo.get_by_label("How many minutes?")
        minutes.fill("0")
        self.press(photo, "Save")
        self.see(photo, "Enter a whole number from 1 to 300.")
        self.assertEqual(len([e for e in self.entries(kind="exercise") if e["at"].startswith("2026-12-09")]), 0)
        minutes.fill("22")
        self.see(photo, "Brisk walking 40 of 150 min")
        self.see(photo, "22 brisk minutes brings Brisk walking to 40 of 150 for the week.")
        self.press(photo, "Save")
        expect(photo.get_by_role("heading", name="Saved 1 entry")).to_be_visible()
        self.see(photo, "Brisk walking is now 40 of 150 minutes for the week. The photo itself was not kept.")
        e = self.saved_walk()
        self.assertEqual((e["running"], e["minutes"], e["ai"]), (False, 22, {"proposed": True, "edited": True}))
        self.assertEqual([(l["name"], l["amount"]) for l in e["goals"]], [("Brisk walking", 22)])

    def test_an_easy_walk_adds_nothing_to_brisk_walking(self):
        photo = self.walk()
        self.pick(photo, "It ended")
        photo.get_by_label("How many minutes?").fill("22")
        self.pick(photo, "Easy")
        self.see(photo, "Easy walk, 22 min")
        self.see(photo, "Your Brisk walking goal counts brisk walks only, so it stays at 18 of 150.")
        self.press(photo, "Save")
        expect(photo.get_by_role("heading", name="Saved 1 entry")).to_be_visible()
        self.see(photo, "Logged as an easy walk. Brisk walking is unchanged.")
        e = self.saved_walk()
        self.assertEqual((e["minutes"], e["goals"]), (22, []))
        self.assertEqual(self.srv.rows("2026-12-09T17:30")["Brisk walking"]["total"], "18 of 150 min")

    def test_dont_know_saves_a_walk_with_no_duration(self):
        photo = self.walk()
        self.pick(photo, "Don't know")
        self.see(photo, "No duration")
        self.see(photo, "Saved as a walk with no minutes. It shows in your log but adds nothing to Brisk walking.")
        self.press(photo, "Save")
        expect(photo.get_by_role("heading", name="Saved 1 entry")).to_be_visible()
        self.see(photo, "Logged without a duration. You can add the minutes later from Today.")
        e = self.saved_walk()
        self.assertEqual((e["running"], e["minutes"]), (False, None))


if __name__ == "__main__":
    unittest.main()
