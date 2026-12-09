"""Photo: a meal photo and an exercise photo each yield a proposal, linked to the user's
goals, and no image file exists under the data folder or the repository afterwards."""

import os
import unittest

import acc

MONDAY = "2026-12-07T06:00"
MEAL = {"kind": "meal",          # no "at": the server gives it the photo's time
        "title": "Salmon sashimi (7 slices), seaweed salad, miso soup, half bowl of white rice",
        "line": "Seven slices is about one serving, so Fish is 1 of 2 this week."}
WALK = {"kind": "exercise", "title": "Walk, outdoors", "running": True,
        "line": "A timer starts from the photo's time."}

IMAGE_MARKS = [b"\x89PNG\r\n\x1a\n", b"JFIF\x00", b"Exif\x00", b"iVBORw0KGgo", b"/9j/4AAQ", b"data:image/"]


class PhotoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repo_before = acc.repo_files()
        cls.srv = acc.Server()
        cls.addClassCleanup(cls.srv.close)
        cls.srv.start()
        cls.fish = cls.srv.goal("fish", now=MONDAY)
        cls.brisk = cls.srv.goal("brisk", now=MONDAY)
        cls.meal = dict(MEAL, goals=[acc.link(cls.fish, 1)])
        cls.walk = dict(WALK, goals=[acc.link(cls.brisk, 0)])     # still being timed: it adds nothing yet
        cls.png = acc.png_bytes()
        cls.jpeg = acc.jpeg_bytes()

    def photo(self, raw, taken, now, reading, entry, why):
        self.srv.stub(acc.plan_word_replies("propose") + [
            # a reply for a call without a photo must not be taken for one that has a photo
            {"for": "propose", "photo": False, "structured": {"reading": "no photo", "proposals": []}},
            # the user's goals go to Claude with a photo too
            {"for": "propose", "photo": True, "match": ["Fish", "Salmon, sardines, mackerel or trout.", "Brisk walking"],
             "structured": {"reading": reading, "proposals": [{"op": "create", "entry": entry, "why": why}]}},
        ])
        r = self.srv.post("/api/propose", {"photo": acc.b64(raw), "photo_time": taken, "now": now})
        self.assertEqual(r.status, 200, r.text[:400])
        return r.json()

    def meal_photo(self):
        return self.photo(self.png, "2026-12-09T12:25", "2026-12-09T12:31",
                          "Lunch: a salmon sashimi set. I count 7 slices.", self.meal,
                          "seven salmon slices are visible on the plate")

    def walk_photo(self):
        return self.photo(self.jpeg, "2026-12-09T17:23", "2026-12-09T17:24",
                          "You, out walking on a tree-lined path.", self.walk,
                          "outdoor path, daylight and a jacket")

    def test_a_meal_photo_yields_a_proposal(self):
        out = self.meal_photo()
        self.assertEqual(len(out["proposals"]), 1)
        p = out["proposals"][0]
        self.assertEqual((p["op"], p["entry"]["kind"], p["entry"]["title"]), ("create", "meal", MEAL["title"]))
        self.assertEqual(p["entry"]["at"], "2026-12-09T12:25", "the entry takes the photo's time")
        self.assertEqual([(l["name"], l["amount"], l["target"], l["unit"]) for l in p["entry"]["goals"]],
                         [("Fish", 1, 2, "servings")])
        self.assertTrue(p["entry"]["line"].strip())
        self.assertTrue(p["why"].strip())
        self.assertEqual(out["reading"], "Lunch: a salmon sashimi set. I count 7 slices.")

    def test_an_exercise_photo_yields_a_proposal(self):
        out = self.walk_photo()
        self.assertEqual(len(out["proposals"]), 1)
        p = out["proposals"][0]
        self.assertEqual((p["op"], p["entry"]["kind"], p["entry"]["title"]), ("create", "exercise", "Walk, outdoors"))
        self.assertEqual(p["entry"]["at"], "2026-12-09T17:23", "the entry takes the photo's time")
        self.assertIs(p["entry"]["running"], True)
        self.assertIsNone(p["entry"].get("minutes"))
        self.assertEqual(acc.links(p["entry"]), [("Brisk walking", 0)])

    def test_no_image_is_kept_anywhere(self):
        before = len(self.srv.entries())
        meal = self.meal_photo()["proposals"][0]
        walk = self.walk_photo()["proposals"][0]
        self.assertEqual(len(self.srv.entries()), before, "a photo proposal stored an entry before Save")
        r = self.srv.post("/api/save", {"source": "photo", "changes": [
            {"op": "create", "entry": meal["entry"], "edited": False},
            {"op": "create", "entry": walk["entry"], "edited": True}]})
        self.assertEqual(r.status, 200, r.text[:400])
        saved = r.json()["saved"]
        self.assertEqual([e["source"] for e in saved], ["photo", "photo"])
        self.assertEqual([e["ai"] for e in saved],
                         [{"proposed": True, "edited": False}, {"proposed": True, "edited": True}])
        self.assertEqual(len(self.srv.entries()), before + 2)
        self.srv.stop()          # let the database settle on disk before the folders are read
        self.addCleanup(self.srv.start)

        new_in_repo = acc.repo_files() - self.repo_before
        self.assertEqual(new_in_repo, set(), "files appeared in the repository: %s" % sorted(new_in_repo))

        needles = IMAGE_MARKS + [self.png[40:104], self.jpeg[300:364],
                                 acc.b64(self.png)[80:144].encode(), acc.JPEG_B64[400:464].encode()]
        seen = []
        for base, _dirs, files in os.walk(self.srv.data):
            for name in files:
                path = os.path.join(base, name)
                seen.append(os.path.relpath(path, self.srv.data))
                self.assertFalse(name.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".gif", ".heic", ".bmp")),
                                 "an image file is in the data folder: %s" % path)
                with open(path, "rb") as f:
                    content = f.read()
                for needle in needles:
                    self.assertNotIn(needle, content, "image data is in the data folder, in %s" % path)
        self.assertIn("health.db", seen, "the data folder was read, and holds the database")


if __name__ == "__main__":
    unittest.main()
