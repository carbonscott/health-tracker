"""Statement `docs`: the repository's own tests (tests/unit, tests/statements) were brought to
v3 in place. Every file of v2 is still there, and the browser tests drive the screens that are
new in v3. This file only looks at them; the statement's check runs them."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STATEMENTS = ROOT / "tests" / "statements"

# The repository's own test files at the commit v3 starts from (0ef75f7).
V2_FILES = [
    "tests/statements/standin_sdk/claude_agent_sdk/__init__.py", "tests/statements/st.py", "tests/statements/ui.py",
    "tests/statements/test_claude_real.py", "tests/statements/test_core_backups.py", "tests/statements/test_deploy_files.py",
    "tests/statements/test_page_design.py", "tests/statements/test_propose_choice.py", "tests/statements/test_ui_ask.py",
    "tests/statements/test_ui_photo.py", "tests/statements/test_ui_reminders.py", "tests/statements/test_ui_tell.py",
    "tests/statements/test_ui_today.py", "tests/statements/test_week_weight.py",
    "tests/unit/test_claude_crew.py", "tests/unit/test_claude_real_path.py", "tests/unit/test_core_restore.py",
]


def tests_in(path):
    return re.findall(r"(?m)^\s+def (test_\w+)\(", path.read_text(encoding="utf-8"))


class OwnTestsTest(unittest.TestCase):
    def test_every_test_file_of_v2_is_still_there(self):
        missing = [f for f in V2_FILES if not (ROOT / f).is_file()]
        self.assertEqual(missing, [], "tests of v2 are updated in place, not deleted")
        emptied = [f for f in V2_FILES if "/test_" in f and not tests_in(ROOT / f)]
        self.assertEqual(emptied, [], "these files no longer hold a test")

    def test_the_browser_tests_drive_the_goals_screen(self):
        path = STATEMENTS / "test_ui_goals.py"
        self.assertTrue(path.is_file(), "tests/statements/test_ui_goals.py is missing: the Goals screen has no browser test")
        text = path.read_text(encoding="utf-8")
        self.assertGreaterEqual(len(tests_in(path)), 4, "the Goals screen needs at least four browser tests")
        for copy in ("Write your own", "Suggest from my notes", "Pick from common goals", "A date to work toward"):
            self.assertIn(copy, text, "no browser test of the Goals screen uses %r" % copy)

    def test_the_browser_tests_drive_today_with_and_without_goals(self):
        text = (STATEMENTS / "test_ui_today.py").read_text(encoding="utf-8")
        for copy in ("What you track", "This week, your goals"):
            self.assertIn(copy, text, "no browser test of Today uses %r" % copy)

    def test_the_browser_tests_drive_the_reminder_ideas(self):
        text = (STATEMENTS / "test_ui_reminders.py").read_text(encoding="utf-8")
        self.assertIn("Ideas from your goals", text, "no browser test of Reminders uses the ideas made from goals")


if __name__ == "__main__":
    unittest.main()
