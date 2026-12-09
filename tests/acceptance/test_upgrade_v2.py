"""Upgrade: started on a copy of a v2 database, the app keeps every entry, setting and
user-made reminder unchanged, removes the preset plan targets and preset reminders, and first
keeps a copy of the old file in the backups folder.

The v2 database is fixtures/v2-health.db: written by v2's own code (the app at 0ef75f7) from
invented entries, with its one setting, its 8 preset targets, its 6 preset reminders and one
reminder the user made. fixtures/v2-export.json is what v2 answered to GET /api/export.json."""

import csv
import glob
import io
import json
import os
import re
import unittest

import acc

PRESET_KEYS = ("walk", "aerobic", "strength", "long", "fish", "weigh")
V2_FIELDS = ("id", "kind", "at", "title", "line", "tags", "counts_as", "minutes", "running", "pounds", "source", "ai")


def v2_entries_sql():
    """Every v2 column of the table entries, in id order."""
    columns = acc.db_columns(acc.V2_DB, "entries")
    return "SELECT %s FROM entries ORDER BY id" % ", ".join('"%s"' % c for c in columns)


def v2_view(entry):
    """An entry as v2 exported it: the v2 fields, with a missing or null tag list as empty."""
    out = {k: entry.get(k) for k in V2_FIELDS}
    out["tags"] = sorted(out["tags"] or [])
    out["running"] = bool(out["running"]) if out["kind"] == "exercise" else None
    return out


def upgraded_server(test_or_class, cleanup):
    srv = acc.Server()
    cleanup(srv.close)
    srv.seed_db(acc.V2_DB)
    srv.start()
    return srv


class TheFixtureTest(unittest.TestCase):
    def test_the_fixture_is_a_v2_database(self):
        count = lambda sql: acc.query_db(acc.V2_DB, sql)[0][0]
        self.assertEqual(count("SELECT count(*) FROM entries"), 17)
        self.assertEqual(count("SELECT count(*) FROM settings"), 1)
        self.assertEqual(count("SELECT count(*) FROM plan_targets"), 8, "v2's eight preset targets")
        self.assertEqual(sorted(r[0] for r in acc.query_db(acc.V2_DB, "SELECT key FROM reminders WHERE key IS NOT NULL")),
                         sorted(PRESET_KEYS), "v2's six preset reminders")
        self.assertEqual(count("SELECT count(*) FROM reminders WHERE key IS NULL"), 1, "one reminder the user made")
        with open(acc.V2_EXPORT, encoding="utf-8") as f:
            self.assertEqual(len(json.load(f)["entries"]), 17)


class UpgradeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = upgraded_server(cls, cls.addClassCleanup)
        with open(acc.V2_EXPORT, encoding="utf-8") as f:
            cls.v2_export = json.load(f)["entries"]

    def backups(self):
        return sorted(glob.glob(os.path.join(self.srv.data, "backups", "before-v3-*")))

    def test_every_entry_is_kept_unchanged(self):
        before = acc.query_db(acc.V2_DB, v2_entries_sql())
        self.assertEqual(len(before), 17)
        after = self.srv.db_query(v2_entries_sql())
        self.assertEqual(after, before, "the rows of the table entries, in their v2 columns, are not what the v2 file held")
        # and they come back from the app as v2 gave them: nothing lost, the v2 tags included
        r = self.srv.get("/api/export.json")
        self.assertEqual(r.status, 200, r.text[:300])
        exported = r.json()["entries"]
        self.assertEqual([v2_view(e) for e in exported], [v2_view(e) for e in self.v2_export])
        for e in exported:
            self.assertEqual(acc.links(e), [], "an entry from v2 counts toward no goal: there are none")
        rows = list(csv.DictReader(io.StringIO(self.srv.get("/api/export.csv").body.decode("utf-8-sig"))))
        self.assertEqual(len(rows), 17)
        by_title = {row["title"]: row for row in rows}
        self.assertEqual(sorted(by_title["Grilled mackerel, brown rice, greens"]["tags"].split()), ["fatty_fish", "whole_grain"])
        self.assertEqual(by_title["Brisk walk, 18 min"]["counts_as"], "aerobic")
        self.assertEqual(len(self.srv.entries()), 17)

    def test_every_setting_is_kept_unchanged(self):
        before = acc.query_db(acc.V2_DB, "SELECT * FROM settings ORDER BY key")
        self.assertEqual(before, [("start_date", "2026-11-30")])
        self.assertEqual(self.srv.db_query("SELECT * FROM settings ORDER BY key"), before,
                         "the upgrade keeps every row of settings and adds none of its own")

    def test_the_reminder_the_user_made_is_kept_unchanged(self):
        (rid, title, time, days, enabled), = acc.query_db(
            acc.V2_DB, "SELECT id, title, time, days, enabled FROM reminders WHERE key IS NULL")
        r = self.srv.get("/api/reminders?now=2026-12-09T08:00")
        self.assertEqual(r.status, 200, r.text[:300])
        got = r.json()["reminders"]
        self.assertEqual(len(got), 1, "after the upgrade the only reminder is the one the user made")
        self.assertEqual((got[0]["id"], got[0]["title"], got[0]["time"], got[0]["days"], got[0]["enabled"]),
                         (rid, title, time, json.loads(days), bool(enabled)))
        self.assertEqual((title, time, json.loads(days)), ("Fill the water bottle before work", "08:00", [0, 1, 2, 3, 4]))
        self.assertIsNone(got[0].get("goal_id"))
        due = lambda now: self.srv.get("/api/today?now=" + now).json()["reminder"]
        self.assertEqual(due("2026-12-09T08:05")["id"], rid, "the user's reminder is still due on a weekday at 08:00")
        self.assertIsNone(due("2026-12-08T08:05"), "the user had skipped it for 2026-12-08, and the skip is kept")

    def test_the_preset_targets_and_reminders_are_gone(self):
        db = os.path.join(self.srv.data, "health.db")
        if "plan_targets" in acc.db_tables(db):
            self.assertEqual(self.srv.db_query("SELECT count(*) FROM plan_targets")[0][0], 0, "the preset plan targets are still there")
        for table in acc.db_tables(db):
            if "key" in acc.db_columns(db, table) and "reminder" in table:
                left = self.srv.db_query('SELECT key FROM "%s" WHERE key IN (%s)' % (table, ", ".join("'%s'" % k for k in PRESET_KEYS)))
                self.assertEqual(left, [], "preset reminders are still in the table %s" % table)
        self.assertEqual(self.srv.goals(), [], "the upgrade makes no goal out of v2's plan")
        self.assertEqual(self.srv.week("2026-12-09T19:20")["rows"], [], "the six plan rows are gone, and nothing takes their place")
        self.assertEqual(self.srv.get("/api/target-date").json(), {"target_date": None})
        self.assertEqual(self.srv.get("/api/reminders/ideas").json()["ideas"], [])
        self.assertEqual(self.srv.get("/api/plan?now=2026-12-09T19:20").status, 404)
        t = self.srv.get("/api/today?now=2026-12-09T19:20").json()
        self.assertNotIn("plan", t)
        # times at which v2's presets were due and the user's own reminder (weekdays, 08:00) is not:
        # Thursday's weigh-in, Saturday's weigh-in and longer session, its dinner walk, Sunday's brisk walk
        for now in ("2026-12-10T07:30", "2026-12-12T09:05", "2026-12-12T19:45", "2026-12-13T17:35"):
            self.assertIsNone(self.srv.get("/api/today?now=" + now).json()["reminder"],
                              "at %s only a preset reminder of v2 could be due, and they are gone" % now)

    def test_a_copy_of_the_old_file_is_kept_first(self):
        found = self.backups()
        self.assertEqual(len(found), 1, "the backups folder holds %s" % sorted(os.listdir(os.path.join(self.srv.data, "backups"))
                                                                                if os.path.isdir(os.path.join(self.srv.data, "backups")) else "nothing"))
        self.assertRegex(os.path.basename(found[0]), r"^before-v3-\d{8}T\d{6}Z\.db$")
        # the copy is the v2 file as it was: every table and row, the presets included, so it was made before anything changed
        self.assertEqual(acc.dump_db(found[0]), acc.dump_db(acc.V2_DB))
        self.assertEqual(acc.query_db(found[0], "SELECT count(*) FROM plan_targets")[0][0], 8)
        self.assertEqual(acc.query_db(found[0], "SELECT count(*) FROM reminders WHERE key IS NOT NULL")[0][0], 6)


class AfterTheUpgradeTest(unittest.TestCase):
    def setUp(self):
        self.srv = upgraded_server(self, self.addCleanup)

    def test_a_second_start_changes_nothing_more(self):
        backups = lambda: sorted(glob.glob(os.path.join(self.srv.data, "backups", "before-v3-*")))
        first, rows, settings = backups(), self.srv.db_query(v2_entries_sql()), self.srv.db_query("SELECT * FROM settings ORDER BY key")
        self.assertEqual(len(first), 1)
        self.srv.restart()
        self.srv.restart()
        self.assertEqual(backups(), first, "the copy of the v2 file is written once, at the upgrade")
        self.assertEqual(acc.dump_db(first[0]), acc.dump_db(acc.V2_DB), "a later start changed the copy of the v2 file")
        self.assertEqual(self.srv.db_query(v2_entries_sql()), rows)
        self.assertEqual(self.srv.db_query("SELECT * FROM settings ORDER BY key"), settings)
        self.assertEqual(len(self.srv.get("/api/reminders").json()["reminders"]), 1)
        self.assertEqual(self.srv.goals(), [])

    def test_the_log_from_v2_works_with_goals_the_user_adds(self):
        now = "2026-12-09T19:20"
        brisk = self.srv.goal("brisk", now=now)
        self.assertEqual(self.srv.rows(now)["Brisk walking"]["total"], "0 of 150 min",
                         "what v2 counted as aerobic is not counted for a goal the user adds later")
        walk = [e for e in self.srv.entries() if e["title"] == "Brisk walk, 18 min"][0]
        r = self.srv.patch("/api/entries/%s" % walk["id"], {"goals": [acc.link(brisk, 18)]})
        self.assertEqual(r.status, 200, r.text[:300])
        self.assertEqual(self.srv.rows(now)["Brisk walking"]["total"], "18 of 150 min")
        # what v2 stored on an entry stays, also when the entry is edited
        self.assertEqual(r.json().get("counts_as"), "aerobic")
        meal = [e for e in self.srv.entries() if e["title"] == "Grilled mackerel, brown rice, greens"][0]
        r = self.srv.patch("/api/entries/%s" % meal["id"], {"line": "Mackerel, as planned."})
        self.assertEqual(r.status, 200, r.text[:300])
        self.assertEqual(sorted(r.json()["tags"]), ["fatty_fish", "whole_grain"])
        # the weights logged with v2 show for a number goal, and new entries and reminders work
        self.srv.goal("weight", now=now)
        self.assertEqual(self.srv.rows(now)["Weight"]["total"], "187.4 lb")
        self.assertEqual(self.srv.get("/api/today?now=" + now).json()["weight"]["pounds"], 187.4)
        made = self.srv.create({"kind": "exercise", "at": "2026-12-09T18:00", "title": "Brisk walk, 25 min", "minutes": 25,
                                "goals": [acc.link(brisk, 25)]})
        self.assertEqual(made["goals"][0]["week_total"], 43)
        self.assertEqual(len(self.srv.entries()), 18)
        reminder = self.srv.remind({"goal_id": brisk["id"]})
        self.assertEqual(reminder["title"], "Brisk walk")
        self.assertEqual(len(self.srv.get("/api/reminders").json()["reminders"]), 2)
        self.srv.restart()
        self.assertEqual(len(self.srv.entries()), 18)
        self.assertEqual([g["name"] for g in self.srv.goals()], ["Brisk walking", "Weight"])

    def test_claude_is_not_given_what_v2_stored_for_its_plan(self):
        # The log of the last 48 hours holds entries with v2's tags and counts_as. They stay in the
        # database, and none of them reaches Claude: not in a prompt, and not in Ask's copy of the log.
        now = "2026-12-09T19:20"
        tagged = self.srv.db_query("SELECT count(*) FROM entries WHERE at >= '2026-12-07T19:20' AND (tags LIKE '%fatty_fish%' "
                                   "OR tags LIKE '%added_sugar%' OR counts_as = 'dinner_walk')")[0][0]
        self.assertGreaterEqual(tagged, 4, "the fixture's last 48 hours hold entries that v2 tagged")
        self.srv.stub(acc.plan_word_replies("propose") + [
            {"for": "propose", "match": ["green tea", "Milk tea with boba, 16 oz"],
             "structured": {"reading": "A cup of green tea.", "proposals": []}}])
        r = self.srv.post("/api/propose", {"text": "a cup of green tea just now", "now": now})
        self.assertEqual(r.status, 200, r.text[:300])
        self.assertEqual(r.json()["reading"], "A cup of green tea.",
                         "the last 48 hours did not reach Claude, or they came with v2's tags or counts_as")
        self.srv.stub(acc.plan_word_replies("ask") + [
            {"for": "ask", "match": ["What did I eat today?"],
             "sql": ["SELECT * FROM entries WHERE title LIKE 'Salmon sashimi%' OR title LIKE 'Easy walk after dinner%'",
                     "SELECT count(*) FROM entries"],
             "answer": "rows=[{{sql:0}}] count=[{{sql:1}}]"}])
        r = self.srv.post("/api/ask", {"question": "What did I eat today?", "history": [], "now": now})
        self.assertEqual(r.status, 200, r.text[:300])
        answer = r.json()["answer"]
        self.assertIn("rows=[", answer, "the prompt of a question held a word of v2's built-in plan")
        rows = answer.split("rows=[", 1)[1].split("] count=[", 1)[0]
        self.assertIn("Salmon sashimi (7 slices)", rows)
        self.assertIn("Easy walk after dinner, 12 min", rows)
        for word in ("fatty_fish", "refined_carbs", "dinner_walk"):
            self.assertNotIn(word, rows, "Ask's copy of the log still carries what v2 stored for its plan")
        self.assertIn("17", answer.split("] count=[", 1)[1])


if __name__ == "__main__":
    unittest.main()
