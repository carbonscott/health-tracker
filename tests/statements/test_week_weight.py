"""Statement `week`, beyond the acceptance suite: the weight card of Today
(spec/api.md, "Today"; the mockup's Today board: "Weight, this morning")."""

import unittest

from st import Server


class WeightCardTest(unittest.TestCase):
    def setUp(self):
        self.srv = Server()
        self.addCleanup(self.srv.close)
        self.srv.start()
        self.srv.start_plan("2026-12-07")

    def today(self, now):
        r = self.srv.get("/api/today?now=" + now)
        self.assertEqual(r.status, 200, r.text[:300])
        return r.json()

    def test_no_weight_yet(self):
        self.assertIsNone(self.today("2026-12-09T08:00")["weight"])

    def test_the_weight_card_of_the_mockup(self):
        self.srv.create({"kind": "weight", "at": "2026-12-01T07:00", "pounds": 190.2})   # before the plan started
        for at, pounds in (("2026-12-07T07:05", 188.6), ("2026-12-08T07:00", 188.4), ("2026-12-08T21:00", 188.0),
                           ("2026-12-09T07:10", 187.4), ("2026-12-10T07:00", 187.0)):
            self.srv.create({"kind": "weight", "at": at, "pounds": pounds})
        w = self.today("2026-12-09T19:20")["weight"]
        self.assertAlmostEqual(w["pounds"], 187.4, places=3, msg="the latest weight on or before today")
        self.assertAlmostEqual(w["change"], -1.2, places=3, msg="against the first weight since the plan started")
        series = [(p["date"], round(p["pounds"], 1)) for p in w["series"]]
        self.assertEqual(series[-3:], [("2026-12-07", 188.6), ("2026-12-08", 188.0), ("2026-12-09", 187.4)],
                         "the last weight of each day, oldest first, up to today")
        self.assertEqual(series, sorted(series))
        w = self.today("2026-12-07T08:00")["weight"]
        self.assertAlmostEqual(w["pounds"], 188.6, places=3)
        self.assertAlmostEqual(w["change"], 0.0, places=3)


if __name__ == "__main__":
    unittest.main()
