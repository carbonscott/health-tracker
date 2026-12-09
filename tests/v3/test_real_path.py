"""Statement `claude`, on the server's real path: without the stub, Claude is given the user's
goals and no built-in plan; the JSON schema of a proposal carries links to goals, not v2's
tags; and suggesting goals from notes is a run of its own, with a schema and no tools.

Checked with the stand-in for the Agent SDK that the repository's own tests use
(tests/statements/standin_sdk, started by tests/statements/st.py): it starts nothing and
writes down what the server asked for."""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "statements"))

from st import RealPathServer, acc  # noqa: E402

NOW = "2026-12-09T15:12"
MONDAY = "2026-12-07T06:00"
SNACKS = {"name": "Late snacks", "kind": "less", "target": 2, "unit": "snacks", "counts": "Anything eaten after 9 pm (ref LS77-HERON)."}
NOTES = "From the visit (ref ZX41-KOALA): eat more fish, and come back in three months."
FISH = {"name": "Fish", "kind": "more", "target": 2, "unit": "servings", "counts": "Salmon, sardines, mackerel or trout.", "from": "eat more fish"}


def prompt_of(run):
    """Everything the server sent to Claude as text in one run."""
    system = run["system_prompt"]
    return (system if isinstance(system, str) else json.dumps(system)) + "\n" + (run["text"] or "")


class RealPathBase(unittest.TestCase):
    def setUp(self):
        self.srv = RealPathServer()
        self.addCleanup(self.srv.close)
        self.srv.start()

    def last_run(self):
        runs = self.srv.runs()
        self.assertTrue(runs, "the server did not run Claude through the Agent SDK's query()")
        return runs[-1]

    def assertNoPlan(self, text, where):
        found = [w for w in acc.PLAN_WORDS if w in text]
        self.assertEqual(found, [], "%s still holds words of v2's built-in plan" % where)

    def assertBareRun(self, run):
        o = run["options"]
        self.assertEqual(o.get("tools"), [], "no built-in tools")
        self.assertEqual(o.get("setting_sources"), [], "none of the user's settings")
        self.assertIn("no-session-persistence", o.get("extra_args") or {}, "no saved transcript")
        self.assertTrue(run["cwd_exists"], "Claude Code is given a folder of its own")
        self.assertEqual(run["cwd_files"], [], "and that folder is empty")
        self.assertFalse(os.path.exists(run["cwd"]), "the folder is removed after the run")


class ProposeTest(RealPathBase):
    def test_a_proposal_run_is_given_the_goals_and_no_plan(self):
        fish, brisk = self.srv.goal("fish", now=MONDAY), self.srv.goal("brisk", now=MONDAY)
        self.srv.goal(SNACKS, now=MONDAY)
        self.srv.create({"kind": "exercise", "at": "2026-12-08T18:20", "title": "Brisk walk, 15 min", "minutes": 15,
                         "goals": [acc.link(brisk, 15)]})
        lunch = {"kind": "meal", "at": "2026-12-09T12:25", "title": "Grilled mackerel with rice",
                 "line": "Mackerel is on your Fish list: 1 of 2 this week.", "goals": [acc.link(fish, 1)]}
        self.srv.script({"structured": {"reading": "", "proposals": [{"op": "create", "entry": lunch, "why": "said so"}]}})
        r = self.srv.post("/api/propose", {"text": "grilled mackerel with rice for lunch", "now": NOW})
        self.assertEqual(r.status, 200, r.text[:300])
        entry = r.json()["proposals"][0]["entry"]
        self.assertEqual([(l["name"], l["amount"], l["week_total"]) for l in entry["goals"]], [("Fish", 1, 1)])
        self.assertEqual(entry["line"], lunch["line"])

        run = self.last_run()
        self.assertBareRun(run)
        prompt = prompt_of(run)
        for needle, what in (("grilled mackerel with rice for lunch", "the user's words"),
                             ("Brisk walk, 15 min", "the last 48 hours of the log"),
                             ("Fish", "the goal Fish"), ("Salmon, sardines, mackerel or trout.", "the words for what counts as Fish"),
                             ("Brisk walking", "the goal Brisk walking"), ("Late snacks", "a goal the user wrote"),
                             ("LS77-HERON", "the user's own words for what counts")):
            self.assertIn(needle, prompt, "Claude is not given %s" % what)
        self.assertNoPlan(prompt, "the prompt of a proposal")

        fmt = run["options"].get("output_format") or {}
        self.assertEqual(fmt.get("type"), "json_schema", "every proposal must match a JSON schema")
        schema = json.dumps(fmt.get("schema") or {})
        self.assertIn('"goals"', schema, "the schema of a proposal has no links to goals")
        self.assertIn('"amount"', schema, "a link in the schema has no amount")
        self.assertNoPlan(schema, "the JSON schema of a proposal")
        self.assertNotIn('"tags"', schema, "v2's tags are still in the schema of a proposal")

    def test_with_no_goals_claude_judges_nothing(self):
        oatmeal = {"kind": "meal", "at": "2026-12-09T08:00", "title": "Oatmeal with walnuts and blueberries",
                   "line": "A good start to the day.", "goals": [{"id": 1, "amount": 1}]}
        self.srv.script({"structured": {"reading": "", "proposals": [{"op": "create", "entry": oatmeal, "why": 'time from "at 8".'}]}})
        r = self.srv.post("/api/propose", {"text": "Had oatmeal with walnuts and blueberries at 8", "now": NOW})
        self.assertEqual(r.status, 200, r.text[:300])
        entry = r.json()["proposals"][0]["entry"]
        self.assertEqual((entry["title"], entry["goals"], entry["line"]), ("Oatmeal with walnuts and blueberries", [], ""))
        run = self.last_run()
        self.assertNoPlan(prompt_of(run), "the prompt of a proposal, with no goals,")
        self.assertNoPlan(json.dumps((run["options"].get("output_format") or {}).get("schema") or {}), "the JSON schema of a proposal")


class AskTest(RealPathBase):
    def test_a_question_run_is_given_the_goals(self):
        fish, brisk = self.srv.goal("fish", now=MONDAY), self.srv.goal("brisk", now=MONDAY)
        self.srv.goal(SNACKS, now=MONDAY)
        self.srv.create({"kind": "exercise", "at": "2026-12-08T18:20", "title": "Brisk walk, 15 min", "minutes": 15,
                         "goals": [acc.link(brisk, 15)]})
        before = self.srv.db_dump()
        self.srv.script({"tool_calls": ["SELECT name FROM goals ORDER BY id",
                                        "SELECT sum(amount) FROM entry_goals WHERE goal_id = %d" % brisk["id"],
                                        "DELETE FROM goals"],
                         "result": "Goals: {{tool:0}}. Brisk minutes: {{tool:1}}."})
        r = self.srv.post("/api/ask", {"question": "How am I doing this week?", "history": [], "now": NOW})
        self.assertEqual(r.status, 200, r.text[:300])
        answer = r.json()["answer"]
        for needle in ("Fish", "Brisk walking", "Late snacks", "15"):
            self.assertIn(needle, answer, "the read-only tool did not find %r in the copy's goals and links" % needle)
        run = self.last_run()
        self.assertBareRun(run)
        prompt = prompt_of(run)
        for needle in ("How am I doing this week?", "Fish", "Brisk walking", "Salmon, sardines, mackerel or trout.", "LS77-HERON"):
            self.assertIn(needle, prompt, "Claude is not given %r with a question" % needle)
        self.assertNoPlan(prompt, "the prompt of a question")
        self.assertTrue(run["tool_results"][2]["is_error"], "the tool refuses to delete the goals of the copy")
        self.assertEqual(self.srv.db_dump(), before, "asking changed the database")
        self.assertEqual(len(self.srv.goals()), 3)


class SuggestTest(RealPathBase):
    def test_suggesting_goals_is_a_run_with_a_schema_and_no_tools(self):
        self.srv.goal(SNACKS, now=MONDAY)
        before = self.srv.db_dump()
        self.srv.script({"structured": {"goals": [FISH, {"name": "", "kind": "more", "target": 1, "unit": "x", "from": "come back"}]}})
        r = self.srv.post("/api/goals/suggest", {"notes": NOTES, "now": NOW})
        self.assertEqual(r.status, 200, r.text[:300])
        out = r.json()
        self.assertEqual([(s["name"], s["from"], s["rule"], s["added"]) for s in out["suggestions"]],
                         [("Fish", "eat more fish", "At least 2 servings a week", False)])
        self.assertEqual(out["dropped"], 1)
        self.assertEqual([g["name"] for g in self.srv.goals()], ["Late snacks"], "a suggestion is no goal until the user adds it")
        self.assertEqual(self.srv.db_dump(), before, "suggesting goals wrote to the database")

        run = self.last_run()
        self.assertBareRun(run)
        o = run["options"]
        self.assertEqual(run["sdk_tools"], [], "a suggestion run has no tool at all")
        self.assertFalse(o.get("allowed_tools"))
        fmt = o.get("output_format") or {}
        self.assertEqual(fmt.get("type"), "json_schema", "the suggested goals must match a JSON schema")
        self.assertIn("goals", (fmt.get("schema") or {}).get("properties", {}))
        self.assertIn('"from"', json.dumps(fmt.get("schema") or {}), "each suggested goal names the phrase it came from")
        self.assertEqual(run["images"], [])
        prompt = prompt_of(run)
        self.assertIn("ZX41-KOALA", prompt, "Claude is not given the notes")
        self.assertIn("Late snacks", prompt, "Claude is not given the goals that already exist")
        self.assertNoPlan(prompt, "the prompt of a suggestion")

    def test_failures_of_claude_code_become_the_apis_errors(self):
        cases = [
            ({"assistant_error": "authentication_failed", "is_error": True, "result": "Invalid API key · Please run /login"}, 503, "claude_signed_out"),
            ({"assistant_error": "rate_limit", "is_error": True, "api_error_status": 429, "result": "You've hit your limit"}, 429, "claude_usage_limit"),
            ({"raise": "CLINotFoundError"}, 502, "claude_error"),
        ]
        for script, status, code in cases:
            self.srv.script(script)
            r = self.srv.post("/api/goals/suggest", {"notes": NOTES, "now": NOW})
            self.assertEqual((r.status, r.error_code()), (status, code), "a suggestion with Claude Code failing as %r" % (script,))
        self.assertEqual(self.srv.goals(), [])
        self.assertEqual(self.srv.goal(SNACKS)["name"], "Late snacks", "a goal written by hand still saves")


if __name__ == "__main__":
    unittest.main()
