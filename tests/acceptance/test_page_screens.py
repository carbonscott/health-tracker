"""GET / serves one page that holds every screen of the mockup: Today, Tell Claude, Review,
photo review, Ask, Reminders, and the empty, loading and error states."""

import html
import re
import unittest
from urllib.parse import urljoin, urlsplit

import acc

SCREENS = ["today", "tell", "review", "photo", "ask", "reminders"]
STATES = ["first-run", "empty-day", "loading", "nothing-to-log", "usage-limit", "photo-unreadable", "signed-out", "offline"]

# Copy of the mockup, board by board. Each must be in the page or in a script the page loads.
COPY = {
    "1 Today": ["Type or dictate", "This week against the plan", "On plan", "Off plan", "Due today", "Planned",
                "Today's log", "Edit reminders", "Skip tonight", "Weight in pounds", "Ask about your log",
                "General information, not medical advice"],
    "2 Tell Claude": ["Tell Claude", "Your words", "To talk instead, tap the mic key", "Send to Claude",
                      "Nothing is saved until you tap Save on the next screen."],
    "3 Review": ["Claude is reading your words", "Nothing is saved yet", "Add a detail and ask again",
                 "Nothing to save", "Back to Today"],
    "4 and 5 From a photo": ["From a photo", "the photo is never written to disk", "Is the walk over?", "Still going",
                             "It ended", "How many minutes?", "What pace?", "Start timer"],
    "6 Ask": ["Common questions", "How am I doing this week?", "What should I change first?", "Summary for my doctor",
              "Claude is querying your log, read-only", "Follow up", "Or ask in your own words",
              "keeps your last 6 questions"],
    "8 Reminders": ["From your plan", "Your own", "Add a reminder", "Remind me to", "Add reminder"],
    "7 States": ["What do you drink on a typical day?", "Nothing logged yet today", "Taking longer than usual",
                 "I found nothing to log in that", "usage limit is reached", "Log by hand",
                 "tell what this photo shows", "Claude is signed out on the server", "claude auth login",
                 "No connection, nothing was sent"],
}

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

    def test_every_state_of_board_7_is_in_the_page(self):
        missing = [s for s in STATES if not self.marked("data-state", s)]
        self.assertEqual(missing, [], 'no element carries data-state="..." for: %s' % ", ".join(missing))

    def test_the_copy_of_each_board_is_in_the_page(self):
        missing = ["%s: %r" % (board, line) for board, lines in COPY.items() for line in lines if line not in self.text]
        self.assertEqual(missing, [], "copy of the mockup that the page does not hold:\n  " + "\n  ".join(missing))

    def test_no_push_and_no_in_app_voice(self):
        found = [word for word in FORBIDDEN if word in self.raw]
        self.assertEqual(found, [], "the page must not use: %s" % ", ".join(found))


if __name__ == "__main__":
    unittest.main()
