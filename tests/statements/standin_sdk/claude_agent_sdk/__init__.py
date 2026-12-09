"""A stand-in for the Claude Agent SDK, for the checks only (tests/statements/test_claude_real.py).

The real SDK starts Claude Code; this one starts nothing. It writes down what the server asked
for (STANDIN_RECORD, one JSON object for each run) and answers from a script (STANDIN_SCRIPT, a
JSON file read at every run), so that the server's real path can be checked without Claude:

    {"structured": {...}}                          a proposal run ends with this structured answer
    {"tool_calls": ["SELECT ...", ...], "result": "text, {{tool:0}}"}
                                                   a question run: each statement goes through the
                                                   server's own tool; {{tool:N}} is what it returned
    {"assistant_error": "authentication_failed", "is_error": true, "result": "...", "api_error_status": 401}
    {"raise": "CLINotFoundError"}  or  {"raise": "Exception", "message": "..."}

It offers the names the server may use: query, ClaudeAgentOptions, AssistantMessage,
ResultMessage, CLINotFoundError, tool, create_sdk_mcp_server, ToolAnnotations.
"""

import base64
import io
import json
import os

__version__ = "0.0.0-standin"


class CLINotFoundError(Exception):
    pass


class ProcessError(Exception):
    pass


class AssistantMessage:
    def __init__(self, content=None, model="stand-in", error=None):
        self.content, self.model, self.error = content or [], model, error


class ResultMessage:
    def __init__(self, **kw):
        self.subtype, self.is_error, self.result = "success", False, ""
        self.structured_output, self.errors, self.api_error_status = None, None, None
        self.num_turns, self.total_cost_usd, self.duration_ms, self.duration_api_ms = 1, 0.0, 0, 0
        self.session_id, self.usage, self.stop_reason = "stand-in", None, None
        self.__dict__.update(kw)


class ClaudeAgentOptions:
    def __init__(self, **kw):
        self.given = dict(kw)
        for name in ("model", "max_turns", "tools", "mcp_servers", "allowed_tools", "system_prompt", "setting_sources",
                     "strict_mcp_config", "permission_mode", "cwd", "extra_args", "env", "stderr", "output_format",
                     "effort", "cli_path", "disallowed_tools"):
            setattr(self, name, kw.get(name))
        self.__dict__.update(kw)


class SdkMcpTool:
    def __init__(self, name, description, input_schema, handler, annotations=None):
        self.name, self.description, self.input_schema, self.handler, self.annotations = name, description, input_schema, handler, annotations


def tool(name, description, input_schema, annotations=None):
    def wrap(fn):
        return SdkMcpTool(name, description, input_schema, fn, annotations)
    return wrap


def ToolAnnotations(**kw):
    return kw


def create_sdk_mcp_server(name, version="1.0.0", tools=None):
    return {"type": "sdk", "name": name, "version": version, "tools": list(tools or [])}


def _argument(t):
    """The name of the tool's one argument, from the schema it was given."""
    schema = t.input_schema
    if isinstance(schema, dict):
        props = schema.get("properties") if isinstance(schema.get("properties"), dict) else schema
        if props:
            return list(props)[0]
    return "query"


def _plain(value):
    try:
        json.dumps(value)
        return value
    except (TypeError, ValueError):
        return repr(value)


async def query(*, prompt, options=None, transport=None):
    options = options or ClaudeAgentOptions()
    content = prompt
    if not isinstance(prompt, str):
        content = None
        async for message in prompt:
            content = message["message"]["content"]
    blocks = [{"type": "text", "text": content}] if isinstance(content, str) else list(content or [])
    images = []
    for b in blocks:
        if b.get("type") == "image":
            raw = base64.b64decode(b["source"]["data"])
            info = {"media_type": b["source"].get("media_type"), "bytes": len(raw), "jpeg": raw[:3] == b"\xff\xd8\xff"}
            try:
                from PIL import Image
                with Image.open(io.BytesIO(raw)) as im:
                    info.update(width=im.width, height=im.height, exif_tags=len(im.getexif()))
            except Exception as e:      # the record says so; the check decides
                info["unreadable"] = str(e)
            images.append(info)
    servers = options.mcp_servers if isinstance(options.mcp_servers, dict) else {}
    tools = {"mcp__%s__%s" % (name, t.name): t for name, s in servers.items() if isinstance(s, dict) for t in s.get("tools", [])}
    cwd = str(options.cwd) if options.cwd is not None else None
    record = {
        "options": {k: _plain(v) for k, v in options.given.items() if k not in ("mcp_servers", "stderr", "system_prompt")},
        "system_prompt": options.system_prompt if isinstance(options.system_prompt, str) else _plain(options.system_prompt),
        "text": "\n".join(b.get("text", "") for b in blocks if b.get("type") == "text"),
        "images": images,
        "sdk_tools": sorted(tools),
        "cli_path": None if options.cli_path is None else str(options.cli_path),
        "cwd": cwd, "cwd_exists": bool(cwd and os.path.isdir(cwd)), "cwd_files": sorted(os.listdir(cwd)) if cwd and os.path.isdir(cwd) else None,
        "path": os.environ.get("PATH", ""),
        "tool_results": [],
    }
    with open(os.environ["STANDIN_SCRIPT"], encoding="utf-8") as f:
        script = json.load(f)
    result = str(script.get("result") or "")
    allowed = list(options.allowed_tools or [])
    for i, statement in enumerate(script.get("tool_calls") or []):
        if len(tools) != 1:
            got = {"text": "(the stand-in found %d tools, not one)" % len(tools), "is_error": True}
        else:
            name, t = list(tools.items())[0]
            if name not in allowed:
                got = {"text": "(%s is not in allowed_tools)" % name, "is_error": True}
            else:
                out = await t.handler({_argument(t): statement})
                got = {"text": "\n".join(c.get("text", "") for c in (out.get("content") or []) if c.get("type") == "text"),
                       "is_error": bool(out.get("is_error") or out.get("isError"))}
        record["tool_results"].append(got)
        result = result.replace("{{tool:%d}}" % i, got["text"])
    with open(os.environ["STANDIN_RECORD"], "a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")
    if script.get("raise") == "CLINotFoundError":
        raise CLINotFoundError("Claude Code not found")
    if script.get("raise"):
        raise Exception(script.get("message") or "the stand-in was told to fail")
    if script.get("assistant_error"):
        yield AssistantMessage(error=script["assistant_error"])
    yield ResultMessage(subtype=script.get("subtype", "success"), is_error=bool(script.get("is_error")), result=result,
                        structured_output=script.get("structured"), errors=script.get("errors"),
                        api_error_status=script.get("api_error_status"), num_turns=1 + len(script.get("tool_calls") or []))
