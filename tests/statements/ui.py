"""Shared by the checks that drive the page in a headless browser (Playwright, Chromium).

Each test starts the real server with the Claude stub, opens the page at phone width with the
browser's clock fixed to a moment of the mockup's Wednesday, and uses the page as a person
would: by the text, labels and roles the mockup gives its controls. Nothing leaves this
machine: every request to another host is cut off.
"""

import datetime as dt
import re
import unittest
import zoneinfo

from playwright.sync_api import expect, sync_playwright

from st import Server, acc  # noqa: F401

TZ = "America/Los_Angeles"
expect.set_options(timeout=8000)

# The goals of the mockup's Today, a week in (spec/mockup/Week.dc.html), in its order: five
# common goals by their key, two written by hand, and the weight. Added on the Monday.
GOALS = ["brisk", "strength", "dinnerwalk", "fish", "drinks",
         {"name": "Refined carbs", "kind": "less", "target": 3, "unit": "big portions",
          "counts": "A full bowl of white rice, white bread or noodles. Half a bowl or less does not count."},
         {"name": "Alcohol", "kind": "less", "target": 0, "unit": "drinks", "counts": "Beer, wine and spirits."},
         "weight"]
GOALS_SINCE = "2026-12-07T07:00"
# Reminders added from the ideas of these goals (by the goal's name): they give the board's
# dashed cells, and the Dinner walk is the one due on Wednesday evening.
REMINDERS = ["Brisk walking", "Strength", "Dinner walk"]

# The Wednesday of the mockup's board 3, as entries. A link names its goal: (name, amount).
WEDNESDAY = [
    {"kind": "weight", "at": "2026-12-07T07:05", "pounds": 188.6},
    {"kind": "exercise", "at": "2026-12-07T18:20", "title": "Brisk walk, 18 min", "minutes": 18, "goals": [("Brisk walking", 18)]},
    {"kind": "exercise", "at": "2026-12-07T19:40", "title": "Walk after dinner", "source": "tap", "goals": [("Dinner walk", 1)]},
    {"kind": "weight", "at": "2026-12-08T07:00", "pounds": 188.0},
    {"kind": "exercise", "at": "2026-12-08T18:00", "title": "Strength session", "minutes": 20, "goals": [("Strength", 1)]},
    {"kind": "weight", "at": "2026-12-09T07:10", "pounds": 187.4},
    {"kind": "meal", "at": "2026-12-09T07:35", "title": "Two eggs, whole-grain toast, black coffee"},
    {"kind": "meal", "at": "2026-12-09T12:25", "title": "Salmon sashimi (7 slices), seaweed salad, miso soup, half bowl of white rice",
     "goals": [("Fish", 1)], "line": "Seven slices is about one serving. Half a bowl of rice is under your Refined carbs line.", "source": "photo"},
    {"kind": "drink", "at": "2026-12-09T15:10", "title": "Milk tea with boba, 16 oz", "goals": [("Sugary drinks", 1)],
     "line": "Your first sugary drink this week. Unsweetened tea keeps the habit without the sugar."},
    {"kind": "exercise", "at": "2026-12-09T17:45", "title": "Brisk walk, 22 min, 1.2 mi", "minutes": 22, "source": "photo",
     "goals": [("Brisk walking", 22)], "line": "Read from your watch screenshot. 3.3 mph counts as brisk."},
    {"kind": "meal", "at": "2026-12-09T19:05", "title": "Chicken and broccoli stir-fry, half bowl of brown rice",
     "line": "None of your goals covers this. Brown rice isn't on your Refined carbs list."},
]


class UITest(unittest.TestCase):
    WIDTH, HEIGHT = 390, 844           # a phone
    NOW = "2026-12-09T19:40"           # what the page's clock says, on the user's wall clock
    GOALS = GOALS                      # goals that exist before the page opens ([] for a first open)
    REMINDERS = REMINDERS              # reminders added from the ideas of these goals
    LOG = WEDNESDAY                    # entries that exist before the page opens
    OPEN = True                        # open the page in setUp

    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.addClassCleanup(cls.pw.stop)
        cls.browser = cls.pw.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage"])
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.srv = Server()
        self.addCleanup(self.srv.close)
        self.srv.start()
        self.goal_ids = {}
        for g in self.GOALS:
            made = self.srv.goal(g, now=GOALS_SINCE)
            self.goal_ids[made["name"]] = made["id"]
        ideas = self.srv.get("/api/reminders/ideas").json()["ideas"] if self.REMINDERS else []
        for name in self.REMINDERS:
            self.srv.remind({"goal_id": [i for i in ideas if i["goal"] == name][0]["goal_id"]})
        for e in self.LOG:
            self.srv.create(self.with_ids(e))
        self.base = "http://127.0.0.1:%d" % self.srv.port
        self.context = self.browser.new_context(viewport={"width": self.WIDTH, "height": self.HEIGHT},
                                                timezone_id=TZ, locale="en-US")
        self.addCleanup(self.context.close)
        self.context.route(lambda url: not url.startswith(self.base), lambda route: route.abort())
        # Where the checks run there is no network at all, only this machine's loopback, and a
        # browser then calls itself offline although the server is in reach. The page is told
        # it is online unless a test takes the connection away (offline()).
        self.context.add_init_script(
            "Object.defineProperty(Navigator.prototype, 'onLine', {configurable: true, get: () => !window.__checkOffline});")
        self.page = self.context.new_page()
        self.page.set_default_timeout(8000)
        self.page_errors = []
        self.page.on("pageerror", lambda e: self.page_errors.append(str(e)))
        self.clock(self.NOW)
        if self.OPEN:
            self.open()

    def tearDown(self):
        self.assertEqual(self.page_errors, [], "the page threw a script error")

    # -- the clock and the page
    def clock(self, local):
        """Fix the page's clock at this wall-clock time of the user's time zone."""
        self.page.clock.set_fixed_time(dt.datetime.fromisoformat(local).replace(tzinfo=zoneinfo.ZoneInfo(TZ)))

    def open(self):
        self.page.goto(self.base + "/")
        return self.screen("today")

    def offline(self, off=True):
        """Take the connection away, or give it back, as a phone losing its signal does."""
        self.context.set_offline(off)
        self.page.evaluate("off => { window.__checkOffline = off; window.dispatchEvent(new Event(off ? 'offline' : 'online')); }", off)

    def reload(self, local=None):
        if local:
            self.clock(local)
        self.page.reload()

    # -- finding things the way a person does
    def screen(self, name):
        """The element of one screen (data-screen); it must be the one that is showing."""
        loc = self.page.locator('[data-screen="%s"]' % name)
        expect(loc, "the %s screen should be showing" % name).to_be_visible()
        for other in ("today", "goals", "tell", "review", "photo", "ask", "reminders"):
            if other != name:
                expect(self.page.locator('[data-screen="%s"]' % other),
                       "only one screen shows at a time (%s is showing, so %s must not)" % (name, other)).to_be_hidden()
        return loc

    def state(self, name):
        loc = self.page.locator('[data-state="%s"]' % name)
        expect(loc.first, "the state %s should be showing" % name).to_be_visible()
        return loc.first

    def control(self, scope, name, exact=True):
        """A button or link by its visible name."""
        return scope.get_by_role("button", name=name, exact=exact).or_(scope.get_by_role("link", name=name, exact=exact)).first

    def press(self, scope, name, exact=True):
        self.control(scope, name, exact).click()

    def see(self, scope, text, exact=False):
        """This text is visible inside scope."""
        expect(scope.get_by_text(text, exact=exact).locator("visible=true").first,
               "should show: %r" % (text,)).to_be_visible()

    def gone(self, scope, text):
        expect(scope.get_by_text(text).locator("visible=true"), "should not show: %r" % (text,)).to_have_count(0)

    def text(self, loc, *pieces):
        """The text of loc, once it holds each of these pieces (the page fills itself in after it opens)."""
        for piece in pieces:
            expect(loc, "should show: %r" % (piece,)).to_contain_text(piece, ignore_case=True)
        return squash(loc.inner_text())

    def pick(self, scope, name):
        """Choose a radio button by its label, as a tap on it does."""
        radio = scope.get_by_role("radio", name=name, exact=True)
        expect(radio, "a choice named %r" % name).to_have_count(1)
        try:
            radio.check(timeout=2500)
        except Exception:
            radio.dispatch_event("click")
        expect(radio).to_be_checked()

    def card(self, scope, heading):
        """The section or article that holds this heading."""
        h = self.page.get_by_role("heading", name=heading)     # looked for inside each candidate
        return scope.locator("section, article, form").filter(has=h).last

    def with_ids(self, entry):
        """An entry whose links name their goals, as the request carries it: with the goals' ids."""
        e = dict(entry)
        if "goals" in e:
            e["goals"] = [{"id": self.goal_ids[name], "amount": amount} for name, amount in e["goals"]]
        return e

    # -- what the server holds
    def entries(self, **where):
        got = self.srv.entries()
        return [e for e in got if all(e.get(k) == v for k, v in where.items())]

    def wait_for(self, what, test, seconds=8):
        """Poll until test() is true: the page saves in the background."""
        import time
        deadline = time.time() + seconds
        while time.time() < deadline:
            if test():
                return
            time.sleep(0.15)
        self.fail("after %s s: %s" % (seconds, what))


def rgb(hex_colour):
    h = hex_colour.lstrip("#")
    return "rgb(%d, %d, %d)" % (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def squash(text):
    return re.sub(r"\s+", " ", text or "").strip()
