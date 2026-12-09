"""Statement `claude`: without the stub, the server runs Claude Code as the mockup's Architecture
board says: the installed, unmodified program, through the Agent SDK, with no built-in tools,
none of the user's settings and no saved transcript; a JSON schema for every proposal; one
read-only tool for questions. Checked with a stand-in for the SDK (tests/statements/standin_sdk)
that starts nothing and writes down what the server asked for."""

import os
import unittest

from st import ROOT, RealPathServer, acc

NOW = "2026-12-09T15:12"
MEAL = {"kind": "meal", "at": "2026-12-09T07:35", "title": "Two eggs, whole-grain toast, black coffee",
        "line": "None of your goals covers this meal, so nothing is counted."}


class RealPathTest(unittest.TestCase):
    def setUp(self):
        self.srv = RealPathServer()
        self.addCleanup(self.srv.close)
        self.srv.start()
        self.brisk = self.srv.goal("brisk", now="2026-12-07T06:00")
        self.walk = self.srv.create({"kind": "exercise", "at": "2026-12-08T18:20", "title": "Brisk walk, 15 min",
                                     "minutes": 15, "goals": [acc.link(self.brisk, 15)]})
        self.srv.create({"kind": "meal", "at": "2026-12-09T12:25", "title": "Zebra quinoa bowl with walnuts"})

    def propose(self, body=None, **script):
        self.srv.script(script or {"structured": {"reading": "Breakfast.", "proposals": [{"op": "create", "entry": MEAL, "why": "said so"}]}})
        return self.srv.post("/api/propose", dict({"text": "I forgot to log breakfast: two eggs, whole-grain toast and black coffee.", "now": NOW}, **(body or {})))

    def last_run(self):
        runs = self.srv.runs()
        self.assertTrue(runs, "the server did not run Claude through the Agent SDK's query()")
        return runs[-1]

    def test_claude_code_is_the_one_installed_on_the_machine(self):
        r = self.propose()
        self.assertEqual(r.status, 200, r.text[:300])
        run = self.last_run()
        self.assertIsNotNone(run["cli_path"], "the server does not say which Claude Code to run, so the SDK starts the copy "
                             "that comes inside its own package, not the one installed on the machine")
        self.assertEqual(os.path.realpath(run["cli_path"]), os.path.realpath(self.srv.claude),
                         "the server must run the `claude` that is found on its PATH")

    def test_a_proposal_run_has_no_tools_no_settings_and_no_transcript(self):
        r = self.propose()
        self.assertEqual(r.status, 200, r.text[:300])
        out = r.json()
        self.assertEqual([(p["op"], p["entry"]["title"]) for p in out["proposals"]], [("create", MEAL["title"])])
        self.assertEqual(self.srv.entries()[0]["title"], "Zebra quinoa bowl with walnuts", "a proposal stores nothing")
        self.assertEqual(len(self.srv.entries()), 2)
        run = self.last_run()
        o = run["options"]
        self.assertEqual(o.get("tools"), [], "no built-in tools")
        self.assertEqual(o.get("setting_sources"), [], "none of the user's settings")
        self.assertIn("no-session-persistence", o.get("extra_args") or {}, "no saved transcript")
        self.assertEqual(o.get("permission_mode"), "dontAsk")
        self.assertEqual(run["sdk_tools"], [], "a proposal has no tool at all")
        self.assertFalse(o.get("allowed_tools"))
        self.assertEqual((o.get("output_format") or {}).get("type"), "json_schema", "every proposal must match a JSON schema")
        self.assertIn("proposals", (o["output_format"].get("schema") or {}).get("properties", {}))
        self.assertTrue(run["cwd_exists"], "Claude Code is given a folder of its own")
        self.assertEqual(run["cwd_files"], [], "and that folder is empty")
        cwd = os.path.realpath(run["cwd"])
        for name, place in (("the repository", str(ROOT)), ("the data folder", self.srv.data)):
            self.assertFalse(cwd == os.path.realpath(place) or cwd.startswith(os.path.realpath(place) + os.sep),
                             "Claude Code must not run inside %s" % name)
        self.assertFalse(os.path.exists(run["cwd"]), "the folder is removed after the run")
        self.assertIn("Brisk walks, cycling, swimming. Not easy strolls.", run["system_prompt"] + run["text"],
                      "Claude is told the user's goals, with their words for what counts")
        self.assertNotIn("added_sugar", run["system_prompt"] + run["text"], "v2's tag set is gone")
        self.assertIn("two eggs, whole-grain toast and black coffee", run["text"], "Claude is given the user's words")
        self.assertIn("Brisk walk, 15 min", run["text"], "Claude is given the last 48 hours of the log")
        self.assertEqual(run["images"], [])

    def test_a_photo_reaches_claude_as_one_small_jpeg_and_is_kept_nowhere(self):
        big = acc.png_bytes(1600, 1200)
        r = self.propose({"photo": acc.b64(big), "photo_time": "2026-12-09T12:25", "text": ""},
                         structured={"reading": "Lunch.", "proposals": [{"op": "create", "why": "seen", "entry": {
                             "kind": "meal", "title": "Lunch tray", "line": "None of your goals covers this meal."}}]})
        self.assertEqual(r.status, 200, r.text[:300])
        self.assertEqual(r.json()["proposals"][0]["entry"]["at"], "2026-12-09T12:25")
        run = self.last_run()
        self.assertEqual(len(run["images"]), 1)
        image = run["images"][0]
        self.assertEqual((image["media_type"], image["jpeg"]), ("image/jpeg", True))
        self.assertEqual(max(image["width"], image["height"]), 1024, "the photo is shrunk to 1024 px on its long side")
        self.assertEqual(image["exif_tags"], 0, "the photo carries no camera data")
        self.assertEqual(run["cwd_files"], [], "the photo is not written into Claude Code's folder")
        self.assertFalse(os.path.exists(run["cwd"]))
        for base, _dirs, files in os.walk(self.srv.data):
            for name in files:
                with open(os.path.join(base, name), "rb") as f:
                    content = f.read()
                self.assertNotIn(b"JFIF\x00", content, "image data in the data folder: %s" % name)
                self.assertNotIn(b"\x89PNG\r\n\x1a\n", content, "image data in the data folder: %s" % name)

    def test_a_question_run_has_one_read_only_tool(self):
        before = self.srv.db_dump()
        self.srv.script({"tool_calls": ["SELECT title FROM entries WHERE kind = 'meal'", "DELETE FROM entries",
                                        "SELECT count(*) FROM entries"],
                         "result": "Meals: {{tool:0}}. Entries: {{tool:2}}."})
        r = self.srv.post("/api/ask", {"question": "What did I eat today?", "history": [{"q": "Earlier question 4KD?", "a": "Earlier answer 9PX."}], "now": NOW})
        self.assertEqual(r.status, 200, r.text[:300])
        out = r.json()
        self.assertIn("Zebra quinoa bowl with walnuts", out["answer"])
        self.assertEqual(out["queries"], 3)
        run = self.last_run()
        o = run["options"]
        self.assertEqual(o.get("tools"), [], "no built-in tools")
        self.assertEqual(o.get("setting_sources"), [])
        self.assertIn("no-session-persistence", o.get("extra_args") or {})
        self.assertEqual(len(run["sdk_tools"]), 1, "questions get exactly one tool")
        self.assertEqual(o.get("allowed_tools"), run["sdk_tools"], "and only that tool is allowed")
        self.assertIn("What did I eat today?", run["text"])
        self.assertIn("Earlier question 4KD?", run["text"] + run["system_prompt"], "the thread reaches Claude")
        self.assertIn("Earlier answer 9PX.", run["text"] + run["system_prompt"])
        select, delete, count = run["tool_results"]
        self.assertIn("Zebra quinoa bowl with walnuts", select["text"])
        self.assertTrue(delete["is_error"], "the tool refuses a statement that is not a read, and says so: %r" % delete["text"])
        self.assertIn("2", count["text"], "the copy still holds both entries")
        self.assertEqual(self.srv.db_dump(), before, "asking changed the database")

    def test_failures_of_claude_code_become_the_apis_errors(self):
        cases = [
            ({"assistant_error": "authentication_failed", "is_error": True, "result": "Invalid API key · Please run /login"}, 503, "claude_signed_out"),
            ({"assistant_error": "rate_limit", "is_error": True, "api_error_status": 429, "result": "You've hit your limit"}, 429, "claude_usage_limit"),
            ({"raise": "CLINotFoundError"}, 502, "claude_error"),
            ({"raise": "Exception", "message": "something else went wrong"}, 502, "claude_error"),
        ]
        for script, status, code in cases:
            r = self.propose(**script)
            self.assertEqual((r.status, r.error_code()), (status, code), "a proposal with Claude Code failing as %r" % (script,))
            self.srv.script(script)
            r = self.srv.post("/api/ask", {"question": "How am I doing?", "history": [], "now": NOW})
            self.assertEqual((r.status, r.error_code()), (status, code), "a question with Claude Code failing as %r" % (script,))
        self.assertIn("claude auth login", self.propose(**cases[0][0]).error_message())
        self.srv.create({"kind": "drink", "at": "2026-12-09T16:00", "title": "Water"})
        self.assertEqual(len(self.srv.entries()), 3, "entries added by hand still save, and no failed run stored anything")


if __name__ == "__main__":
    unittest.main()
