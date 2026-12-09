# The switch that stands in for Claude

The checks run offline, so they cannot reach Claude. Setting `HEALTH_CLAUDE_STUB` to the path
of a JSON file makes the server answer from that file wherever it would have run Claude.
Everything around the call stays the real thing: the prompt is built, the answer is checked,
the tool is the real tool.

With the variable set, the server must not start Claude Code and must not import the Agent
SDK (it is not installed where the checks run).

## The file

    {"replies": [
      {"for": "propose", "match": ["milk tea"], "structured": { ... }},
      {"for": "ask", "match": ["How am I doing"], "sql": ["SELECT ..."], "answer": "..."},
      {"for": "goals", "match": ["sweet drinks"], "structured": { ... }},
      {"for": "propose", "error": "limit"}
    ]}

The server reads the file again at every call, so a check can rewrite it between two
requests. For one call it takes the **first** reply, in file order, that fits:

| Key | Fits when |
|---|---|
| `for` | it equals the purpose of the call: `propose` (words or a photo), `ask`, or `goals` (suggest from my notes). Required |
| `match` | every string in the list occurs in the prompt text of the call, exactly as written (case matters). Optional |
| `photo` | it equals whether the call carries a photo. Optional |

The **prompt text** is everything the server would send to Claude as text for this call: the
system prompt and the user message, without the photo. So `match` can test what reaches
Claude: the user's words, an entry of the last 48 hours, an earlier answer of an Ask thread,
a goal's name or its words for what counts, the notes of a suggestion. It can also test what
must not reach Claude: a reply that is first in the file and matches a word of v2's plan is
taken only when that word is in the prompt.

When no reply fits, the call fails as `claude_error` (502), and the message says that no stub
reply fits.

## What a reply does

| Key | Effect |
|---|---|
| `structured` | for `propose`: the JSON that Claude answered with (the first shape under "Tell Claude, and a photo" in `api.md`). For `goals`: the JSON under "Suggest from my notes". The server checks it exactly as it checks a real answer |
| `answer` | for `ask`: the text of Claude's answer |
| `sql` | for `ask`: a list of SQL statements. Before it answers, the stand-in runs each one, in order, through the same read-only tool that Claude would call. In `answer`, `{{sql:0}}` is replaced by the text the tool returned for the first statement, `{{sql:1}}` for the second, and so on. `queries` in the response is the length of this list |
| `error` | the call fails as if Claude Code had reported it: `auth` → `claude_signed_out`, `limit` → `claude_usage_limit`, `timeout` → `claude_timeout`. No waiting is needed for `timeout` |
| `delay_s` | wait this many seconds before the reply takes effect, so that the page's loading state can be seen |

A reply has `structured`, or `answer` (with or without `sql`), or `error`.
