"""GET / serves one page that holds every screen of mockup v3: Today on first open, Goals,
Today with goals, Reminders, Tell Claude, Review, the photo reviews, Ask, and the empty,
loading and error states."""

import html
import re
import unittest
from urllib.parse import urljoin, urlsplit

import acc

SCREENS = ["today", "goals", "reminders", "tell", "review", "photo", "ask"]
STATES = ["first-open", "no-goals", "empty-day", "loading", "nothing-to-log", "usage-limit", "photo-unreadable", "signed-out", "offline"]

# Copy of the mockup, board by board. Each must be in the page or in a script the page loads.
COPY = {
    "1 Today, first open": ["Type or dictate", "Nothing logged yet.", "Today's log", "What you track", "None yet",
                            "The log works without either.", "General information, not medical advice"],
    "2 Your goals": ["Your goals", "No goals yet", "You start with none.", "Add a goal", "Write your own",
                     "Name it, set a weekly target, say what counts.", "Do more", "Do less", "Log a number",
                     "Better when it goes", "What counts", "Claude matches your entries against these words.",
                     "Suggest from my notes", "The notes themselves are not saved.", "Suggest goals",
                     "Claude is reading your notes", "I found no goal in that.", "None is added until you tick it.",
                     "Pick from common goals", "Each is added only when you tap Add.", "Targets are starting points.",
                     "A date to work toward", "Add a date", "Give the goal a name.",
                     "Enter a whole number from 0 to 10000.", "Entries already in your log stay.",
                     "Add reminders for these goals"],
    "3 Today, a week in": ["This week, your goals", "Edit goals", "On track", "Over a limit", "Due today", "Reminder set",
                           "Edit reminders", "Skip tonight", "Weight in pounds", "Ask about your log",
                           "since your first weigh-in"],
    "4 Reminders": ["There are none until you add one.", "Your reminders", "None yet.", "Ideas from your goals",
                    "None is on until you add it", "Remind me to", "Add reminder"],
    "5 Tell Claude": ["Tell Claude", "Your words", "To talk instead, tap the mic key", "Send to Claude",
                      "Nothing is saved until you tap Save on the next screen."],
    "6 Review": ["Claude is reading your words", "Nothing is saved yet", "Add a detail and ask again",
                 "Nothing to save", "Back to Today"],
    "7 and 8 From a photo": ["From a photo", "the photo is never written to disk", "Is the walk over?", "Still going",
                             "It ended", "How many minutes?", "What pace?", "Start timer"],
    "9 Ask": ["Common questions", "How am I doing this week?", "What should I change first?", "Summary for my doctor",
              "Claude is querying your log, read-only", "Follow up", "Or ask in your own words",
              "keeps your last 6 questions"],
    "10 States": ["A meal, with nothing to check it against", "no tags and no verdict", "Nothing logged yet today",
                  "Taking longer than usual", "I found nothing to log in that", "usage limit is reached", "Log by hand",
                  "tell what this photo shows", "Claude is signed out on the server", "claude auth login",
                  "No connection, nothing was sent"],
}

# v2's built-in plan: its copy, and its data. None of it may be left in the page or its scripts
# (spec/api.md, "The page").
GONE = ["This week against the plan", "From your plan", "What do you drink on a typical day?", "Off plan",
        "on your plan", "Fasting retest", "/api/plan", "counts_as"]

# Reminders are in-app only, and talking is the phone keyboard's job.
FORBIDDEN = ["PushManager", "pushManager", "Notification.requestPermission", "showNotification",
             "SpeechRecognition", "MediaRecorder"]


def plain(text):
    """Source text made comparable with the mockup's copy: entities decoded, typographic
    apostrophes straightened, the backslash of an escaped quote dropped, spaces collapsed."""
    text = html.unescape(text)
    text = text.replace("\u2019", "'").replace("\\'", "'").replace('\\"', '"')
    return re.sub(r"\s+", " ", text)


class PageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = acc.Server()
        cls.addClassCleanup(cls.srv.close)
        cls.srv.start()
        r = cls.srv.get("/")
        cls.status, cls.type, cls.page = r.status, r.headers.get("Content-Type", ""), r.text
        cls.sources = [cls.page]
        if r.status == 200:
            for src in re.findall(r"""<script[^>]*\ssrc\s*=\s*["']([^"']+)["']""", cls.page, flags=re.I):
                url = urljoin("http://127.0.0.1:%d/" % cls.srv.port, src)
                parts = urlsplit(url)
                if parts.hostname != "127.0.0.1" or parts.port != cls.srv.port:
                    continue          # not served by this server
                s = cls.srv.get(parts.path + ("?" + parts.query if parts.query else ""))
                if s.status != 200:
                    raise AssertionError("the page loads %s, which answered %s" % (src, s.status))
                cls.sources.append(s.text)
        cls.raw = "\n".join(cls.sources)
        cls.text = plain(cls.raw)

    def test_the_root_serves_one_html_page(self):
        self.assertEqual(self.status, 200)
        self.assertIn("text/html", self.type)
        self.assertEqual(len(re.findall(r"<html[\s>]", self.page, flags=re.I)), 1)
        self.assertRegex(self.page, r"(?i)</html>")
        self.assertRegex(self.page, r"""(?i)<meta[^>]+name\s*=\s*["']viewport["']""", "the page is made for a phone")

    def marked(self, attribute, value):
        return re.search(attribute + r"""\s*=\s*\\?["']?""" + re.escape(value) + r"""\\?["']?(?![\w-])""", self.raw)

    def test_every_screen_of_the_mockup_is_in_the_page(self):
        missing = [s for s in SCREENS if not self.marked("data-screen", s)]
        self.assertEqual(missing, [], 'no element carries data-screen="..." for: %s' % ", ".join(missing))

    def test_every_state_is_in_the_page(self):
        missing = [s for s in STATES if not self.marked("data-state", s)]
        self.assertEqual(missing, [], 'no element carries data-state="..." for: %s' % ", ".join(missing))

    def test_the_copy_of_each_board_is_in_the_page(self):
        missing = ["%s: %r" % (board, line) for board, lines in COPY.items() for line in lines if line not in self.text]
        self.assertEqual(missing, [], "copy of the mockup that the page does not hold:\n  " + "\n  ".join(missing))

    def test_none_of_the_copy_of_the_built_in_plan_is_left(self):
        found = [line for line in GONE if line in self.text]
        self.assertEqual(found, [], "what the page still holds of v2's built-in plan:\n  " + "\n  ".join(found))
        self.assertIsNone(self.marked("data-state", "first-run"), "v2's first-run questionnaire is gone: v3 asks nothing at a first run")

    def test_no_push_and_no_in_app_voice(self):
        found = [word for word in FORBIDDEN if word in self.raw]
        self.assertEqual(found, [], "the page must not use: %s" % ", ".join(found))


if __name__ == "__main__":
    unittest.main()
