"""The one place that talks to Claude.

Two ways to get an answer, chosen by the environment:

- `HEALTH_CLAUDE_STUB` set: answers come from that JSON file (spec/claude-stub.md). The file is
  read again at every call. Claude Code is never started and the Agent SDK is never imported.
- not set: the installed Claude Code runs through the Claude Agent SDK, with no built-in tools,
  none of the user's settings, no saved transcript, in an empty temporary folder. A proposal and
  a suggestion of goals must match a JSON schema; a question gets one read-only SQL tool.

Either way the caller builds the real prompt and checks the real answer; only the hop to
Claude differs. Failures come back as ClaudeError with the API's error code and status.

No credential is handled here: Claude Code uses its own sign-in (`claude auth login`), or
ANTHROPIC_API_KEY if the service's environment file sets one.
"""

from __future__ import annotations

import asyncio
import base64
import collections
import io
import json
import os
import re
import shutil
import tempfile
import threading
import time

STUB_ENV = "HEALTH_CLAUDE_STUB"

MAX_EDGE = 1024                   # px, long edge of a photo sent to Claude
MAX_UPLOAD = 15 * 1024 * 1024     # bytes of photo accepted
MAX_PIXELS = 50_000_000           # refuse bigger images before decoding them
FORMATS = ["JPEG", "PNG", "WEBP"]

# Extra settings for the Claude Code run: no terminal title, telemetry, error reports or prompt history.
CLAUDE_ENV = {
    "CLAUDE_CODE_DISABLE_TERMINAL_TITLE": "1",
    "DISABLE_TELEMETRY": "1",
    "DISABLE_ERROR_REPORTING": "1",
    "CLAUDE_CODE_SKIP_PROMPT_HISTORY": "1",
}

PROPOSE_MODEL = os.environ.get("HEALTH_PROPOSE_MODEL", "sonnet")
ASK_MODEL = os.environ.get("HEALTH_ASK_MODEL", "sonnet")
EFFORTS = ("low", "medium", "high", "xhigh", "max")      # Claude Code's --effort levels


def _effort(value):
    v = (value or "").strip().lower()
    return v if v in EFFORTS else None


# A proposal must come back within 45 s: low effort (less thinking before the answer) for it.
PROPOSE_EFFORT = _effort(os.environ.get("HEALTH_PROPOSE_EFFORT", "low"))
ASK_EFFORT = _effort(os.environ.get("HEALTH_ASK_EFFORT", ""))

# The sign-in stays in Claude Code's own store: it must never be in the app's environment.
for _name in ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_AUTH_TOKEN"):
    if os.environ.get(_name):
        print("WARNING: %s is set in the health tracker's environment. Remove it and use "
              "`claude auth login` (or ANTHROPIC_API_KEY in the service's env file)." % _name, flush=True)

_slots = threading.BoundedSemaphore(2)    # at most two Claude runs at a time


# ---------- errors ----------

class ClaudeError(Exception):
    """A failure to get an answer from Claude: the API's error code, its status, a sentence for the user."""

    def __init__(self, code: str, message: str, status: int):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def signed_out() -> ClaudeError:
    return ClaudeError("claude_signed_out",
                       "Claude is signed out on the server. Entries you add by hand still save. "
                       "To fix it, run this on the VM: claude auth login", 503)


def usage_limit(resets: str | None = None) -> ClaudeError:
    when = ("It resets at %s." % resets) if resets else "Try Claude again later."
    return ClaudeError("claude_usage_limit",
                       "Claude's usage limit is reached. %s Entries you add by hand still save." % when, 429)


def timed_out(seconds: float) -> ClaudeError:
    return ClaudeError("claude_timeout",
                       "Claude did not answer within %d seconds. Nothing was saved; try again." % round(seconds), 504)


def too_many_steps() -> ClaudeError:
    return ClaudeError("claude_error", "Claude needed too many steps for this one. Try a simpler question.", 502)


def other_failure(detail: str) -> ClaudeError:
    return ClaudeError("claude_error", "Claude could not answer: " + " ".join(str(detail).split())[:200], 502)


STUB_ERRORS = {"auth": lambda t: signed_out(), "limit": lambda t: usage_limit(), "timeout": timed_out}


class PhotoError(Exception):
    """A photo that cannot be read (bad base64, not an image, too big)."""


# ---------- photos (in memory only) ----------

def decode_photo(value) -> bytes:
    """The bytes of a base64 photo (a data: URL is accepted too). Raises PhotoError."""
    if not isinstance(value, str) or not value.strip():
        raise PhotoError("The photo must be a JPEG or PNG, sent as base64.")
    if value.startswith("data:"):
        value = value.partition(",")[2]
    try:
        raw = base64.b64decode("".join(value.split()), validate=True)
    except ValueError:
        raise PhotoError("The photo is not valid base64.")
    if not raw:
        raise PhotoError("The photo is empty.")
    if len(raw) > MAX_UPLOAD:
        raise PhotoError("The photo is too large (15 MB at most).")
    return raw


def prepare_photo(raw: bytes) -> bytes:
    """Shrink to MAX_EDGE on the long side and re-encode as JPEG, in memory (EXIF dropped)."""
    from PIL import Image, ImageOps, UnidentifiedImageError   # Pillow: only needed for photos

    try:
        with Image.open(io.BytesIO(raw), formats=FORMATS) as im:
            if im.width * im.height > MAX_PIXELS:
                raise PhotoError("The photo has too many pixels (50 megapixels at most).")
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((MAX_EDGE, MAX_EDGE), Image.Resampling.LANCZOS)
            out = io.BytesIO()
            im.save(out, "JPEG", quality=85, optimize=True)
    except PhotoError:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, ValueError):
        raise PhotoError("That photo could not be read. Try a JPEG or PNG.")
    return out.getvalue()


# ---------- the stub ----------

def stub_path() -> str | None:
    return os.environ.get(STUB_ENV) or None


def _stub_reply(purpose: str, prompt_text: str, has_photo: bool, timeout_s: float) -> dict:
    """The first reply of the stub file that fits this call (spec/claude-stub.md)."""
    path = stub_path()
    try:
        with open(path, encoding="utf-8") as f:
            replies = json.load(f).get("replies") or []
    except (OSError, ValueError, AttributeError) as e:
        raise other_failure("the stub file %s cannot be read (%s)." % (os.path.basename(path), e))
    for reply in replies:
        if not isinstance(reply, dict) or reply.get("for") != purpose:
            continue
        match = reply.get("match") or []
        if isinstance(match, str):
            match = [match]
        if not all(str(m) in prompt_text for m in match):
            continue
        if "photo" in reply and bool(reply["photo"]) != has_photo:
            continue
        delay = reply.get("delay_s")
        if isinstance(delay, (int, float)) and not isinstance(delay, bool) and delay > 0:
            if delay > timeout_s:          # as long as a real call may take, and no longer
                time.sleep(timeout_s)
                raise timed_out(timeout_s)
            time.sleep(float(delay))
        error = reply.get("error")
        if error is not None:
            raise STUB_ERRORS.get(error, lambda t: other_failure("the stub reports %r." % error))(timeout_s)
        return reply
    raise ClaudeError("claude_error", "No stub reply fits this %s call (%s)." % (purpose, STUB_ENV), 502)


# ---------- what callers use ----------

def propose(system_prompt: str, user_text: str, *, jpeg: bytes | None, schema: dict,
            timeout_s: float = 45.0, purpose: str = "propose") -> dict:
    """Claude's structured answer to a proposal call, or (purpose "goals") to a suggestion of
    goals from notes. Raises ClaudeError."""
    if stub_path():
        reply = _stub_reply(purpose, system_prompt + "\n\n" + user_text, jpeg is not None, timeout_s)
        structured = reply.get("structured")
        if not isinstance(structured, dict):
            raise other_failure("the stub reply for %s has no structured answer." % purpose)
        return structured
    content = [{"type": "text", "text": user_text}]
    if jpeg is not None:
        content.insert(0, {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                       "data": base64.b64encode(jpeg).decode("ascii")}})
    # max_turns=3: a structured answer is usually one turn, but Claude Code sometimes needs another
    result = _run_real(content, system_prompt=system_prompt, model=PROPOSE_MODEL, timeout_s=timeout_s,
                       max_turns=3, output_schema=schema, sql=None, effort=PROPOSE_EFFORT)
    structured = getattr(result, "structured_output", None)
    if not isinstance(structured, dict):
        raise other_failure("its answer was not in the expected format.")
    return structured


def ask(system_prompt: str, user_text: str, *, run_sql, timeout_s: float = 120.0) -> tuple[str, int]:
    """(answer, number of SQL statements run) for a question. `run_sql(query)` returns
    (text, is_error) and is the only tool Claude has. Raises ClaudeError."""
    if stub_path():
        reply = _stub_reply("ask", system_prompt + "\n\n" + user_text, False, timeout_s)
        if "answer" not in reply and "sql" not in reply:
            raise other_failure("the stub reply for ask has no answer.")
        answer = str(reply.get("answer") or "")
        statements = reply.get("sql") or []
        if isinstance(statements, str):
            statements = [statements]
        for i, statement in enumerate(statements):
            text, _is_error = run_sql(str(statement))
            answer = answer.replace("{{sql:%d}}" % i, text)
        return answer, len(statements)
    calls: list = []
    result = _run_real([{"type": "text", "text": user_text}], system_prompt=system_prompt, model=ASK_MODEL,
                       timeout_s=timeout_s, max_turns=12, output_schema=None, sql=(run_sql, calls),
                       effort=ASK_EFFORT)
    answer = (getattr(result, "result", None) or "").strip()
    if not answer:
        raise other_failure("it gave no answer.")
    return answer, len(calls)


# ---------- the real Claude, through the Agent SDK ----------

def installed_claude() -> str | None:
    """The Claude Code installed on this machine: the `claude` on the server's PATH (the service
    puts ~/.local/bin there), else ~/.local/bin/claude. Never the copy inside the SDK's package."""
    found = shutil.which("claude")
    if found:
        return os.path.realpath(found)
    home = os.path.join(os.path.expanduser("~"), ".local", "bin", "claude")
    return home if os.path.isfile(home) and os.access(home, os.X_OK) else None


def _run_real(content, *, system_prompt, model, timeout_s, max_turns, output_schema, sql, effort=None):
    try:
        import claude_agent_sdk  # noqa: F401  (only ever imported here, never with the stub set)
    except ImportError:
        raise ClaudeError("claude_error",
                          "The Claude Agent SDK is not installed in the server's environment (see README.md).", 502)
    cli_path = installed_claude()
    if cli_path is None:
        raise ClaudeError("claude_error", "Claude Code is not installed on the server: no `claude` on its PATH "
                          "(see README.md).", 502)
    if not _slots.acquire(timeout=5):
        raise ClaudeError("claude_error", "Claude is still busy with another request. Try again in a moment.", 502)
    workdir = tempfile.mkdtemp(prefix="health-claude-")     # empty, outside the data folder and the checkout
    try:
        coro = _run_async(content, system_prompt=system_prompt, model=model, max_turns=max_turns,
                          output_schema=output_schema, sql=sql, workdir=workdir, effort=effort,
                          cli_path=cli_path)
        return asyncio.run(asyncio.wait_for(coro, timeout_s))
    except asyncio.TimeoutError:
        raise timed_out(timeout_s)
    except ClaudeError:
        raise
    except Exception as e:          # anything else the SDK raises is still Claude failing, not the server
        raise classify(str(e))
    finally:
        _slots.release()
        shutil.rmtree(workdir, ignore_errors=True)


async def _run_async(content, *, system_prompt, model, max_turns, output_schema, sql, workdir, effort=None,
                     cli_path=None):
    from claude_agent_sdk import (AssistantMessage, ClaudeAgentOptions, CLINotFoundError, ResultMessage,
                                  create_sdk_mcp_server, query, tool)

    mcp_servers, allowed = {}, []
    if sql is not None:
        run_sql, calls = sql

        try:
            from claude_agent_sdk import ToolAnnotations
            extra = {"annotations": ToolAnnotations(readOnlyHint=True)}
        except ImportError:
            extra = {}

        @tool("sql", "Run one read-only SQLite SELECT on a copy of the health log. "
                     "Returns at most 200 rows as 'col | col' lines.", {"query": str}, **extra)
        async def sql_tool(args):
            calls.append(args.get("query"))
            text, is_error = run_sql(str(args.get("query") or ""))
            return {"content": [{"type": "text", "text": text}], "is_error": is_error}

        mcp_servers = {"log": create_sdk_mcp_server("log", tools=[sql_tool])}
        allowed = ["mcp__log__sql"]

    async def messages():
        yield {"type": "user", "message": {"role": "user", "content": content}}

    stderr_tail: collections.deque = collections.deque(maxlen=20)
    extra_options = {"effort": effort} if effort else {}
    options = ClaudeAgentOptions(
        model=model,
        max_turns=max_turns,
        tools=[],                        # no built-in tools at all
        mcp_servers=mcp_servers,         # only the read-only SQL tool, for questions
        allowed_tools=allowed,
        system_prompt=system_prompt,
        setting_sources=[],              # none of the user's settings, CLAUDE.md, hooks or plugins
        strict_mcp_config=True,
        permission_mode="dontAsk",
        cwd=workdir,
        cli_path=cli_path,               # the installed, unmodified Claude Code, not the SDK's bundled copy
        extra_args={"no-session-persistence": None},    # no saved transcript (it would hold the photo)
        env=CLAUDE_ENV,
        stderr=lambda line: stderr_tail.append(line[-300:]),
        output_format={"type": "json_schema", "schema": output_schema} if output_schema else None,
        **extra_options,
    )
    result, kind = None, None
    try:
        async for msg in query(prompt=messages(), options=options):
            if isinstance(msg, AssistantMessage) and getattr(msg, "error", None):
                kind = msg.error
            elif isinstance(msg, ResultMessage):
                result = msg
    except CLINotFoundError:
        raise ClaudeError("claude_error", "Claude Code is not installed for the server (see README.md).", 502)
    except ClaudeError:
        raise
    except Exception as e:      # the SDK reports a failed run as an exception
        raise classify("%s %s" % (e, " ".join(stderr_tail)), kind)
    if result is None:
        raise classify(" ".join(stderr_tail) or "Claude Code ended without an answer", kind)
    if result.subtype == "error_max_turns":
        raise too_many_steps()
    if result.is_error or result.subtype != "success":
        detail = " ".join([str(result.result or ""), *map(str, getattr(result, "errors", None) or []), result.subtype])
        raise classify(detail, kind, getattr(result, "api_error_status", None))
    return result


def classify(detail: str, kind: str | None = None, status: int | None = None) -> ClaudeError:
    """Map what Claude Code reported to one of the API's errors: structured signals first, then text."""
    d = (detail or "").lower()
    if "maximum number of turns" in d or "max_turns" in d:
        return too_many_steps()
    if kind == "rate_limit" or status == 429 or re.search(r"usage limit|rate limit|hit your limit|\b429\b", d):
        m = re.search(r"resets?(?: at)? (\d{1,2})(?::(\d{2}))?\s*([ap])\.?m\b", d)
        return usage_limit("%d:%s %sM" % (int(m.group(1)), m.group(2) or "00", m.group(3).upper()) if m else None)
    if kind == "authentication_failed" or status in (401, 403) or re.search(
            r"not logged in|please run /login|log ?in expired|invalid api key|oauth token has expired|"
            r"authentication|\b401\b", d):
        return signed_out()
    if re.search(r"timed? ?out|timeout", d):
        return timed_out(45)
    return other_failure(detail or "unknown failure")


# ---------- what Claude is told about the user's goals ----------

KIND_WORDS = {"more": "do more", "less": "do less", "number": "a number to log"}


def goals_text(goals: list[dict]) -> str:
    """The user's goals as Claude is told them, in the user's order: id, name, kind, target, unit
    and their own words for what counts. The app has no plan of its own beyond these."""
    if not goals:
        return "The user has no goals yet."
    lines = []
    for g in goals:
        if g.get("kind") == "number":
            head = "- goal id %s: %s (%s, in %s; %s)" % (g["id"], g["name"], KIND_WORDS["number"], g["unit"],
                                                         {"down": "lower is better", "up": "higher is better"}
                                                         .get(g.get("direction"), "either way"))
        else:
            head = "- goal id %s: %s (%s: %s)" % (g["id"], g["name"], KIND_WORDS.get(g.get("kind"), g.get("kind")),
                                                  g.get("rule") or "%s %s a week" % (g.get("target"), g.get("unit")))
        counts = (g.get("counts") or "").strip()
        lines.append(head + (". What counts, in the user's words: " + counts if counts else ""))
    return "\n".join(lines)
