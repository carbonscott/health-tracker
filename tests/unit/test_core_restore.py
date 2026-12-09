"""Undo of a Save: POST /api/entries/restore deletes what the Save created and writes the entries
it changed back exactly as they were (ai mark and source too), all or nothing."""

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "acceptance"))

import acc  # noqa: E402

WALK = {"kind": "exercise", "at": "2026-12-07T18:20", "title": "Brisk walk, 15 min", "counts_as": "aerobic", "minutes": 15}
DRINK = {"kind": "drink", "at": "2026-12-09T15:10", "title": "Milk tea with boba, 16 oz", "tags": ["added_sugar:high"],
         "line": "First sweet drink this week."}


class RestoreTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = acc.Server()
        cls.addClassCleanup(cls.srv.close)
        cls.srv.start()

    def save(self, walk):
        r = self.srv.post("/api/save", {"source": "typed", "changes": [
            {"op": "create", "entry": DRINK, "edited": False},
            {"op": "update", "id": walk["id"], "patch": {"title": "Brisk walk, 18 min", "minutes": 18}, "edited": False}]})
        self.assertEqual(r.status, 200, r.text[:300])
        return r.json()["saved"]

    def test_undo_of_a_save_puts_everything_back(self):
        walk = self.srv.create(WALK)
        before = self.srv.entries()
        drink, changed = self.save(walk)
        self.assertEqual(changed["ai"], {"proposed": True, "edited": False})
        r = self.srv.post("/api/entries/restore", {"delete": [drink["id"]], "restore": [walk]})
        self.assertEqual(r.status, 200, r.text[:300])
        self.assertEqual(r.json()["deleted"], [drink["id"]])
        self.assertEqual(self.srv.entries(), before, "the log is as it was before the Save, ai mark included")
        self.assertIsNone(self.srv.get("/api/entries/%s" % walk["id"]).json()["ai"])

    def test_a_bad_undo_changes_nothing(self):
        walk = self.srv.create(WALK)
        drink, _changed = self.save(walk)
        after_save = self.srv.entries()
        for body in ({"delete": [drink["id"]], "restore": [dict(walk, minutes=900)]},
                     {"delete": [drink["id"], 987654], "restore": [walk]},
                     {"delete": [drink["id"]], "restore": [dict(walk, id=None)]},
                     {}):
            r = self.srv.post("/api/entries/restore", body)
            self.assertGreaterEqual(r.status, 400, "%r: %s" % (body, r.text[:300]))
            self.assertEqual(self.srv.entries(), after_save, "a refused undo changed the log: %r" % body)

    def test_a_deleted_entry_comes_back_with_its_id(self):
        e = self.srv.create(dict(DRINK, source="photo"))
        self.assertIn(self.srv.delete("/api/entries/%s" % e["id"]).status, (200, 204))
        r = self.srv.post("/api/entries/restore", {"restore": [e]})
        self.assertEqual(r.status, 200, r.text[:300])
        self.assertEqual(self.srv.get("/api/entries/%s" % e["id"]).json(), e)


if __name__ == "__main__":
    unittest.main()
