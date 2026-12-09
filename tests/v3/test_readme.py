"""Statement `docs`: the README describes v3. It says what goals are and how they are added
(written by hand, picked from the common goals, suggested from notes), that nothing is preset,
how a deployed v2 is upgraded and what the upgrade keeps, removes and backs up; and it no
longer describes the plan v2 had built in. Read from the file; nothing is started."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
README = ROOT / "README.md"

# What the v2 README said about the built-in plan. None of it describes the app any more.
V2_PHRASES = ["90-day", "triglyceride", "tags from the plan", "against the plan", "the plan's start date", "gets the plan"]


class ReadmeTest(unittest.TestCase):
    def setUp(self):
        self.assertTrue(README.is_file(), "README.md is missing")
        self.text = README.read_text(encoding="utf-8")
        self.flat = re.sub(r"\s+", " ", self.text)

    def test_it_says_what_goals_are_and_how_they_are_added(self):
        self.assertRegex(self.flat, r"(?i)\bgoals\b", "the README does not mention goals")
        for kind in ("do more", "do less", "number"):
            self.assertRegex(self.flat, "(?i)" + kind, "the README does not name the kind of goal: %s" % kind)
        self.assertRegex(self.flat, r"(?i)common goals", "the README does not mention the common goals")
        self.assertRegex(self.flat, r"(?i)\bnotes\b", "the README does not say that Claude can suggest goals from your notes")
        self.assertRegex(self.flat, r"(?i)what counts", "the README does not say that a goal has your own words for what counts")
        self.assertRegex(self.flat, r"(?i)reminder ideas|ideas? (for|from)", "the README does not mention the reminder ideas made from goals")

    def test_it_says_that_nothing_is_preset(self):
        self.assertRegex(self.flat, r"(?i)nothing is preset|starts? (out )?empty|no (goal|preset)",
                         "the README does not say that the app starts with no goals and no reminders")
        self.assertRegex(self.flat, r"(?i)one at a time|only when you|until you add",
                         "the README does not say that a suggestion joins only when the user adds it")

    def test_it_says_how_a_v2_database_is_upgraded(self):
        self.assertRegex(self.flat, r"(?i)upgrad", "the README has nothing on upgrading from v2")
        self.assertIn("before-v3-", self.text, "the README does not name the copy the upgrade keeps (backups/before-v3-...)")
        self.assertIn("backups", self.text)
        self.assertRegex(self.flat, r"(?i)(kept|keeps|keep|stay)", "the README does not say what the upgrade keeps")
        self.assertRegex(self.flat, r"(?i)(removes?|removed|gone|drops?)", "the README does not say what the upgrade removes")
        self.assertRegex(self.flat, r"(?i)preset", "the README does not say that v2's preset targets and reminders are removed")
        self.assertRegex(self.text, r"git pull", "the README does not show how a deployed checkout gets the new version")
        self.assertRegex(self.text, r"systemctl\s+restart[^\n]*health-tracker")
        self.assertRegex(self.flat, r"(?i)requirements\.txt", "the README does not say what to do when requirements.txt changed")

    def test_the_built_in_plan_is_no_longer_described(self):
        found = [p for p in V2_PHRASES if p.lower() in self.flat.lower()]
        self.assertEqual(found, [], "the README still describes v2's built-in plan")

    def test_the_service_file_no_longer_names_the_plan(self):
        unit = (ROOT / "deploy" / "health-tracker.service").read_text(encoding="utf-8")
        self.assertNotIn("90-day", unit, "deploy/health-tracker.service still describes the app as a 90-day plan log")

    def test_it_still_says_how_to_run_and_check_it(self):
        for needle in ("claude auth login", "HEALTH_DATA_DIR", "deploy/health-tracker.service", "/api/health", "health.db",
                       "python3 -m unittest discover -s tests/acceptance"):
            self.assertIn(needle, self.text, "the README no longer mentions %s" % needle)
        self.assertRegex(self.text, r"(?i)not medical advice")
        self.assertRegex(self.text, r"(?i)private", "the README says the app's address stays private")


if __name__ == "__main__":
    unittest.main()
