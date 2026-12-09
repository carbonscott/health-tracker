"""Statement `ui-ask`: Ask works as the mockup's board 9 shows it (spec/mockup/Ask.dc.html):
starters, a thread, follow-ups that carry the thread and the user's goals, and the user's own words."""

import unittest

from playwright.sync_api import expect

from ui import UITest, squash

FIRST = "How am I doing this week?"
ANSWER = ("Three days in, most of your goals are on track.\n\n"
          "Brisk walking and Strength: 40 of 150 brisk minutes and 1 of 2 strength sessions.\n\n"
          "One thing for tomorrow: swap the afternoon milk tea for unsweetened tea. (ref 7Q4-KITE)")
FOLLOW_UPS = ("Why does a walk after dinner help?", "And compared with last week?")


class AskTest(UITest):
    def to_ask(self):
        self.press(self.screen("today"), "Ask about your log", exact=False)
        return self.screen("ask")

    def test_the_ask_screen(self):
        ask = self.to_ask()
        expect(ask.get_by_role("heading", name="Ask about your log")).to_be_visible()
        self.see(ask, "Common questions")
        for q in (FIRST, "What should I change first?", "Summary for my doctor"):
            expect(self.control(ask, q)).to_be_visible()
        self.see(ask, "Follow up")
        for q in FOLLOW_UPS:
            expect(self.control(ask, q)).to_be_visible()
        self.gone(ask, "Why does the dinner walk matter?")
        self.see(ask, "Or ask in your own words")
        expect(self.control(ask, "Ask")).to_be_disabled()
        self.see(ask, "Claude answers from your own log and keeps your last 6 questions as context, so follow-ups work.")
        self.see(ask, "General information, not medical advice: your doctor makes the medical decisions.")
        self.gone(ask, "You asked")                      # a new thread is empty

    def test_a_starter_a_follow_up_and_your_own_words(self):
        ask = self.to_ask()
        # Claude is given the user's goals, with their words for what counts, with every question
        self.srv.stub([{"for": "ask", "match": [FIRST, "Brisk walking", "Beer, wine and spirits."], "delay_s": 1.5, "answer": ANSWER,
                        "sql": ["SELECT count(*) FROM entries", "SELECT title FROM entries WHERE kind = 'drink'"]}])
        self.press(ask, FIRST)
        self.see(ask, "You asked")
        self.see(ask, "Claude is querying your log, read-only.")          # while the stub waits
        self.see(ask, "Claude answered")
        self.gone(ask, "Claude is querying your log, read-only.")
        self.see(ask, "Three days in, most of your goals are on track.")
        self.see(ask, "One thing for tomorrow: swap the afternoon milk tea for unsweetened tea.")
        self.see(ask, "2 read-only queries")
        expect(self.control(ask, "Copy the answer to: " + FIRST)).to_be_visible()

        # a follow-up reaches Claude with the question and the answer before it
        self.srv.stub([{"for": "ask", "match": ["And compared with last week?", FIRST, "7Q4-KITE"],
                        "answer": "Your log starts on Monday, Dec 7, so this is its first week."},
                       {"for": "ask", "answer": "(the thread did not reach Claude)"}])
        self.see(ask, "Follow up")
        self.press(ask, "And compared with last week?")
        self.see(ask, "Your log starts on Monday, Dec 7, so this is its first week.")
        self.see(ask, "no queries needed")
        self.assertEqual(squash(ask.inner_text()).count("You asked"), 2, "the thread keeps both questions")

        # and your own words
        self.srv.stub([{"for": "ask", "match": ["Did I eat fish this week?", "And compared with last week?", "7Q4-KITE"],
                        "answer": "Yes: salmon sashimi on Wednesday."},
                       {"for": "ask", "answer": "(the thread did not reach Claude)"}])
        box = ask.get_by_label("Or ask in your own words")
        box.fill("Did I eat fish this week?")
        self.press(ask, "Ask")
        self.see(ask, "Yes: salmon sashimi on Wednesday.")
        expect(box).to_have_value("")
        self.assertEqual(squash(ask.inner_text()).count("You asked"), 3)

    def test_an_answer_shows_its_formatting_not_its_markup(self):
        ask = self.to_ask()
        self.srv.stub([{"for": "ask", "answer": "You are at **15 of 150 brisk minutes** this week.\n\n"
                                                "- Strength: *none yet*\n- Dinner walks: 0 of 7\n\n"
                                                "## Tomorrow\n\nSwap the milk tea for _unsweetened_ tea."}])
        self.press(ask, FIRST)
        text = self.text(ask, "15 of 150 brisk minutes", "Dinner walks: 0 of 7", "Tomorrow", "unsweetened")
        for mark in ("**", "*none", "yet*", "##", "_unsweetened_", "- Strength"):
            self.assertNotIn(mark, text, "the answer shows Markdown markup instead of formatting: %r" % mark)
        self.assertEqual(ask.locator("li:visible").filter(has_text="Dinner walks: 0 of 7").count(), 1, "a list is shown as a list")

    def test_asking_fails_in_place_when_claude_is_at_its_limit(self):
        ask = self.to_ask()
        self.srv.stub([{"for": "ask", "error": "limit"}])
        self.press(ask, "What should I change first?")
        self.see(ask, "Claude's usage limit is reached")
        self.srv.stub([{"for": "ask", "answer": "Sugary drinks: it is the only goal you are over."}])
        self.press(ask, "What should I change first?")
        self.see(ask, "Sugary drinks: it is the only goal you are over.")

    def test_a_follow_up_chip_asks_about_the_walk_after_dinner(self):
        ask = self.to_ask()
        self.srv.stub([{"for": "ask", "match": ["Why does a walk after dinner help?", "Dinner walk"],
                        "answer": "The benefit of a session fades within about two days. That is why a short walk every evening, "
                                  "your Dinner walk goal, does more than a long one now and then."},
                       {"for": "ask", "answer": "(the goals did not reach Claude)"}])
        self.press(ask, "Why does a walk after dinner help?")
        self.see(ask, "your Dinner walk goal, does more than a long one now and then.")


if __name__ == "__main__":
    unittest.main()
