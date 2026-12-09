"""Export: every entry comes back as CSV and as JSON."""

import csv
import io
import unittest

import acc

ENTRIES = [
    {"kind": "weight", "at": "2026-12-07T07:05", "pounds": 188.6},
    {"kind": "exercise", "at": "2026-12-07T18:20", "title": "Brisk walk, 18 min", "counts_as": "aerobic", "minutes": 18},
    {"kind": "exercise", "at": "2026-12-08T18:00", "title": "Strength circuit, one round", "counts_as": "strength", "minutes": 20},
    {"kind": "meal", "at": "2026-12-09T12:25",
     "title": "Salmon sashimi (7 slices), seaweed salad, miso soup, half bowl of white rice",
     "tags": ["fatty_fish", "refined_carbs:small"], "line": 'Seven slices is about one "fish serving".'},
    {"kind": "drink", "at": "2026-12-09T15:10", "title": "Milk tea with boba, 16 oz", "tags": ["added_sugar:high"]},
    {"kind": "exercise", "at": "2026-12-09T17:23", "title": "Walk, outdoors", "counts_as": "aerobic", "running": True},
]


class ExportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = acc.Server()
        cls.addClassCleanup(cls.srv.close)
        cls.srv.start()
        cls.made = [cls.srv.create(e) for e in reversed(ENTRIES)]     # made out of order on purpose
        cls.by_id = {e["id"]: e for e in cls.made}

    def test_json_holds_every_entry_oldest_first(self):
        r = self.srv.get("/api/export.json")
        self.assertEqual(r.status, 200)
        out = r.json().get("entries")
        self.assertIsInstance(out, list)
        self.assertEqual(sorted(e["id"] for e in out), sorted(self.by_id))
        self.assertEqual([e["at"] for e in out], sorted(e["at"] for e in out), "the JSON export is not oldest first")
        for e in out:
            want = self.by_id[e["id"]]
            self.assertEqual((e["kind"], e["at"], e.get("title")), (want["kind"], want["at"], want.get("title")))
        weight = [e for e in out if e["kind"] == "weight"][0]
        self.assertAlmostEqual(weight["pounds"], 188.6, places=3)

    def test_csv_holds_every_entry(self):
        r = self.srv.get("/api/export.csv")
        self.assertEqual(r.status, 200)
        self.assertIn("text/csv", r.headers.get("Content-Type", ""))
        rows = list(csv.DictReader(io.StringIO(r.body.decode("utf-8-sig"))))
        self.assertTrue(rows, "the CSV export has no rows")
        for column in ("id", "kind", "at", "title", "tags", "minutes", "pounds", "source"):
            self.assertIn(column, rows[0], "the CSV export has no column %r" % column)
        self.assertEqual(sorted(int(row["id"]) for row in rows), sorted(self.by_id))
        self.assertEqual([row["at"] for row in rows], sorted(row["at"] for row in rows), "the CSV export is not oldest first")
        for row in rows:
            want = self.by_id[int(row["id"])]
            self.assertEqual((row["kind"], row["at"], row["title"]), (want["kind"], want["at"], want.get("title") or ""))
            if want["kind"] == "weight":
                self.assertAlmostEqual(float(row["pounds"]), 188.6, places=3)
            if want.get("minutes") is not None:
                self.assertEqual(int(row["minutes"]), want["minutes"])
        meal = [row for row in rows if row["kind"] == "meal"][0]
        self.assertEqual(sorted(meal["tags"].split()), ["fatty_fish", "refined_carbs:small"])

    def test_a_later_entry_is_in_the_next_export(self):
        e = self.srv.create({"kind": "drink", "at": "2026-12-10T08:00", "title": "Black coffee", "tags": ["added_sugar:none"]})
        self.addCleanup(self.srv.delete, "/api/entries/%s" % e["id"])
        self.assertIn(e["id"], [x["id"] for x in self.srv.get("/api/export.json").json()["entries"]])
        rows = list(csv.DictReader(io.StringIO(self.srv.get("/api/export.csv").body.decode("utf-8-sig"))))
        self.assertIn(str(e["id"]), [row["id"] for row in rows])


if __name__ == "__main__":
    unittest.main()
