"""The real-Claude path of claude_ai.py, run against a fake `claude_agent_sdk` (the SDK is not
installed where the checks run): which options Claude Code gets, the one read-only tool for
questions, the JSON schema for proposals, and how failures map to the API's errors."""

import asyncio
import os
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import ask_ai  # noqa: E402
import claude_ai  # noqa: E402
import propose_ai  # noqa: E402


class Result:
    def __init__(self, subtype="success", is_error=False, result="", structured_output=None, errors=None,
                 api_error_status=None):
        self.subtype, self.is_error, self.result = subtype, is_error, result
        self.structured_output, self.errors, self.api_error_status = structured_output, errors, api_error_status


class Assistant:
    def __init__(self, error=None):
        self.error = error


def fake_sdk(script):
    """A stand-in for claude_agent_sdk. `script(options, content)` returns the messages to yield
    (it may call the tools first); what Claude Code was given is kept in `sdk.seen`."""
    sdk = types.ModuleType("claude_agent_sdk")
    sdk.seen = {}
    sdk.AssistantMessage, sdk.ResultMessage = Assistant, Result

    class CLINotFoundError(Exception):
        pass

    class Options:
        def __init__(self, **kw):
            self.__dict__.update(kw)
            sdk.seen["options"] = kw

    def tool(name, description, schema, annotations=None):
        def wrap(fn):
            return types.SimpleNamespace(name=name, handler=fn, schema=schema, annotations=annotations)
        return wrap

    async def query(prompt, options):
        content = None
        async for message in prompt:
            content = message["message"]["content"]
        sdk.seen["content"] = content
        for message in await script(options, content):
            if isinstance(message, Exception):
                raise message
            yield message

    sdk.CLINotFoundError, sdk.ClaudeAgentOptions, sdk.tool, sdk.query = CLINotFoundError, Options, tool, query
    sdk.ToolAnnotations = lambda **kw: kw
    sdk.create_sdk_mcp_server = lambda name, tools: {"name": name, "tools": tools}
    return sdk


class RealPathTest(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop(claude_ai.STUB_ENV, None)
        which = mock.patch.object(claude_ai, "installed_claude", return_value="/opt/test/bin/claude")
        which.start()
        self.addCleanup(which.stop)

    def run_with(self, script, call):
        sdk = fake_sdk(script)
        with mock.patch.dict(sys.modules, {"claude_agent_sdk": sdk}):
            return call(), sdk

    def test_a_proposal_gets_a_schema_and_nothing_else(self):
        answer = {"reading": "Lunch.", "proposals": []}

        async def script(options, content):
            return [Result(structured_output=answer)]
        got, sdk = self.run_with(script, lambda: claude_ai.propose("SYSTEM", "words", jpeg=b"\xff\xd8jpeg",
                                                                    schema=propose_ai.OUTPUT_SCHEMA))
        self.assertEqual(got, answer)
        o = sdk.seen["options"]
        self.assertEqual(o["tools"], [], "no built-in tools")
        self.assertEqual(o["setting_sources"], [], "none of the user's settings")
        self.assertIn("no-session-persistence", o["extra_args"], "no saved transcript")
        self.assertEqual(o["output_format"], {"type": "json_schema", "schema": propose_ai.OUTPUT_SCHEMA})
        self.assertEqual((o["mcp_servers"], o["allowed_tools"]), ({}, []))
        self.assertEqual(o["system_prompt"], "SYSTEM")
        self.assertEqual(o["cli_path"], "/opt/test/bin/claude", "the installed Claude Code, not the SDK's copy")
        self.assertFalse(os.path.exists(o["cwd"]), "the empty working folder is removed afterwards")
        self.assertEqual([b["type"] for b in sdk.seen["content"]], ["image", "text"])

    def test_a_question_gets_one_read_only_sql_tool(self):
        conn = ask_ai.build_copy([{"id": 1, "kind": "meal", "at": "2026-12-09T12:25", "title": "Oatmeal",
                                   "tags": [], "source": "typed", "ai": None}], None)
        self.addCleanup(conn.close)

        async def script(options, content):
            server = options.mcp_servers["log"]
            handler = server["tools"][0].handler
            first = await handler({"query": "SELECT title FROM entries"})
            second = await handler({"query": "DELETE FROM entries"})
            return [Result(result="You had %s. %s" % (first["content"][0]["text"].splitlines()[1],
                                                       second["is_error"]))]
        (answer, queries), sdk = self.run_with(script, lambda: claude_ai.ask(
            "SYSTEM", "Q", run_sql=lambda q: ask_ai.run_sql(conn, q)))
        self.assertEqual((answer, queries), ("You had Oatmeal. True", 2))
        o = sdk.seen["options"]
        self.assertEqual((o["tools"], o["allowed_tools"], list(o["mcp_servers"])), ([], ["mcp__log__sql"], ["log"]))
        self.assertIsNone(o["output_format"])

    def test_failures_map_to_the_api_errors(self):
        cases = [
            ([Assistant("authentication_failed"), Result(subtype="success", is_error=True,
                                                         result="Not logged in · Please run /login")],
             "claude_signed_out"),
            ([Assistant("rate_limit"), Result(is_error=True, result="You've hit your limit · resets 9pm")],
             "claude_usage_limit"),
            ([Result(subtype="error_max_turns", is_error=True)], "claude_error"),
            ([RuntimeError("Command failed with exit code 1: Invalid API key")], "claude_signed_out"),
            ([RuntimeError("something odd")], "claude_error"),
        ]
        for messages, code in cases:
            async def script(options, content, messages=messages):
                return messages
            with self.assertRaises(claude_ai.ClaudeError) as cm:
                self.run_with(script, lambda: claude_ai.propose("S", "u", jpeg=None, schema={}))
            self.assertEqual(cm.exception.code, code, messages)
        self.assertIn("9:00 PM", cm.exception.message if code == "claude_usage_limit" else
                      claude_ai.classify("You've hit your limit · resets 9pm", "rate_limit").message)
        self.assertIn("claude auth login", claude_ai.classify("Not logged in", "authentication_failed").message)

    def test_no_answer_in_time_is_a_timeout(self):
        async def script(options, content):
            await asyncio.sleep(5)
            return []
        with self.assertRaises(claude_ai.ClaudeError) as cm:
            self.run_with(script, lambda: claude_ai.propose("S", "u", jpeg=None, schema={}, timeout_s=0.2))
        self.assertEqual((cm.exception.code, cm.exception.status), ("claude_timeout", 504))

    def test_without_claude_code_on_the_path_it_is_a_claude_error(self):
        with mock.patch.object(claude_ai, "installed_claude", return_value=None):
            with self.assertRaises(claude_ai.ClaudeError) as cm:
                self.run_with(lambda o, c: None, lambda: claude_ai.ask("S", "u", run_sql=None))
        self.assertEqual(cm.exception.code, "claude_error")

    def test_without_the_sdk_it_is_a_claude_error(self):
        with mock.patch.dict(sys.modules, {"claude_agent_sdk": None}):
            with self.assertRaises(claude_ai.ClaudeError) as cm:
                claude_ai.ask("S", "u", run_sql=None)
        self.assertEqual(cm.exception.code, "claude_error")


if __name__ == "__main__":
    unittest.main()
