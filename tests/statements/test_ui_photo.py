"""Statement `ui-photo`: a photo becomes a reviewed entry as the mockup's boards 4 and 5 show
(spec/mockup/Photo.dc.html, Move.dc.html), with the unreadable photo of board 7."""

import datetime as dt
import os
import tempfile
import unittest
import zoneinfo

from playwright.sync_api import expect

from ui import TZ, UITest, acc, squash

BASE = "Salmon sashimi (7 slices), seaweed salad, miso soup, "
LOG = [
    {"kind": "weight", "at": "2026-12-07T07:05", "pounds": 188.6},
    {"kind": "exercise", "at": "2026-12-07T18:20", "title": "Brisk walk, 18 min", "counts_as": "aerobic", "minutes": 18},
]
MEAL = {"op": "create", "why": "seven salmon slices are visible on the plate; the rice bowl is half covered by the soup lid. About 80% sure.",
        "entry": {"kind": "meal", "title": BASE + "half bowl of white rice", "tags": ["fatty_fish", "refined_carbs:small"],
                  "line": "Seven slices is about one fish serving, your first of two this week. The rice stayed at half a bowl."},
        "choice": {"question": "How much rice was in the bowl?", "guess": 1, "options": [
            {"label": "A few bites", "patch": {"title": BASE + "a few bites of white rice", "tags": ["fatty_fish", "refined_carbs:minimal"],
                                               "line": "Seven slices is about one fish serving, your first of two this week. Almost no rice: on plan."}},
            {"label": "Half a bowl", "patch": {"title": BASE + "half bowl of white rice", "tags": ["fatty_fish", "refined_carbs:small"],
                                               "line": "Seven slices is about one fish serving, your first of two this week. The rice stayed at half a bowl."}},
            {"label": "A full bowl", "patch": {"title": BASE + "full bowl of white rice", "tags": ["fatty_fish", "refined_carbs:large"],
                                               "line": "Seven slices is about one fish serving, your first of two this week. A full bowl of white rice is the part to halve next time."}}]}}
WALK = {"op": "create", "why": "outdoor path, daylight and a jacket; no watch or treadmill display in view. About 85% sure it is a walk.",
        "entry": {"kind": "exercise", "title": "Walk, outdoors", "counts_as": "aerobic", "running": True,
                  "line": "A timer starts from the photo's time."}}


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
        return self.take("lunch.png", acc.png_bytes(640, 480), "Lunch: a salmon sashimi set. I count 7 slices. The rice bowl is half hidden, so I guessed half a bowl.", [MEAL], **reply)

    def test_the_review_of_a_meal_photo(self):
        photo = self.meal(delay_s=1.5)
        self.see(self.page.locator("body"), "Claude is reading your photo")        # while the stub waits
        expect(photo.get_by_role("heading", name="From a photo")).to_be_visible()
        self.see(photo, "Read once, then discarded: the photo is never written to disk.")
        self.see(photo, "Lunch: a salmon sashimi set. I count 7 slices.")
        text = self.text(photo, "New meal", "Why:").lower()
        self.assertIn("taken at 12:25 pm.", text)
        for piece in ("New meal", BASE + "half bowl of white rice", "Today, 12:25 PM (the photo's time)", "How much rice was in the bowl?",
                      "Fatty fish", "Refined carbs: small", "The rice stayed at half a bowl.",
                      "Why: seven salmon slices are visible on the plate", "Claude guessed half a bowl. Your answer replaces the guess."):
            self.assertIn(piece.lower(), text, "the photo review should show %r" % piece)
        expect(photo.get_by_role("radio", name="Half a bowl")).to_be_checked()
        expect(photo.locator("img:visible, svg[role=img]:visible").first).to_be_visible()   # the photo itself, shown from memory
        self.assertEqual(len(self.srv.entries()), len(LOG), "nothing is stored before Save")

    def test_answering_the_question_changes_the_entry_and_marks_it_edited(self):
        photo = self.meal()
        self.pick(photo, "A full bowl")
        expect(photo.get_by_role("heading", name=BASE + "full bowl of white rice")).to_be_visible()
        self.see(photo, "Refined carbs: large")
        self.see(photo, "A full bowl of white rice is the part to halve next time.")
        self.see(photo, "Your answer replaced Claude's guess. The entry is marked as edited.")
        self.press(photo, "Save")
        expect(photo.get_by_role("heading", name="Saved 1 entry")).to_be_visible()
        self.see(photo, "The photo itself was not kept.")
        saved = self.entries(kind="meal")
        self.assertEqual(len(saved), 1)
        self.assertEqual((saved[0]["title"], sorted(saved[0]["tags"]), saved[0]["ai"], saved[0]["source"]),
                         (BASE + "full bowl of white rice", ["fatty_fish", "refined_carbs:large"], {"proposed": True, "edited": True}, "photo"))
        self.press(photo, "Back to Today")
        self.text(self.card(self.screen("today"), "This week against the plan"), "1 of 2 servings")

    def test_keeping_the_guess_saves_it_unedited(self):
        photo = self.meal()
        self.press(photo, "Save")
        expect(photo.get_by_role("heading", name="Saved 1 entry")).to_be_visible()
        saved = self.entries(kind="meal")[0]
        self.assertEqual((saved["title"], saved["ai"], saved["source"]),
                         (BASE + "half bowl of white rice", {"proposed": True, "edited": False}, "photo"))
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
                         "It cannot tell me how long or how fast, so I am asking.", [WALK])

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
                      "Why: outdoor path, daylight and a jacket"):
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
        self.assertEqual((e["running"], e["minutes"], e["counts_as"], e["source"], e["ai"]["proposed"]), (True, None, "aerobic", "photo", True))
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
        self.see(photo, "Aerobic 40 of 100 min")
        self.see(photo, "22 brisk minutes brings this week to 40 of 100 aerobic minutes.")
        self.press(photo, "Save")
        expect(photo.get_by_role("heading", name="Saved 1 entry")).to_be_visible()
        e = self.saved_walk()
        self.assertEqual((e["running"], e["minutes"], e["counts_as"], e["ai"]), (False, 22, "aerobic", {"proposed": True, "edited": True}))

    def test_an_easy_walk_adds_nothing_to_the_aerobic_goal(self):
        photo = self.walk()
        self.pick(photo, "It ended")
        photo.get_by_label("How many minutes?").fill("22")
        self.pick(photo, "Easy")
        self.see(photo, "Easy walk, 22 min")
        self.see(photo, "only brisk minutes count toward the aerobic goal")
        self.press(photo, "Save")
        expect(photo.get_by_role("heading", name="Saved 1 entry")).to_be_visible()
        e = self.saved_walk()
        self.assertEqual((e["minutes"], e["counts_as"]), (22, "none"))
        rows = {r["key"]: r for r in self.srv.get("/api/week?now=2026-12-09T17:30").json()["rows"]}
        self.assertEqual(rows["aerobic"]["total"], "18 of 100 min")

    def test_dont_know_saves_a_walk_with_no_duration(self):
        photo = self.walk()
        self.pick(photo, "Don't know")
        self.see(photo, "No duration")
        self.press(photo, "Save")
        expect(photo.get_by_role("heading", name="Saved 1 entry")).to_be_visible()
        e = self.saved_walk()
        self.assertEqual((e["running"], e["minutes"]), (False, None))


if __name__ == "__main__":
    unittest.main()
