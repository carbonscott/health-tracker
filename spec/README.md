# The specification

| Here | What it is |
|---|---|
| `mockup/` | The specification, mockup v3: twelve boards and `canvas.json`. One board is one screen. `Main.dc.html` is Today on first open, `Goals.dc.html` the goals, `Week.dc.html` Today a week in. `Architecture.dc.html` is the system. `Scorecard.dc.html` is a review form, not part of the app. |
| `plan.md` | The rules of v3: goals and their kinds, the common goals, how an entry counts, the rows of the week, reminders and their ideas, weight. After them, kept as a record, the plan v2 built in: its length, the diet priorities, which fish count, the exercise schedule and its progression, the tag set, the six rows of the week, the default reminders. |
| `api.md` | The server's contract: how it starts, every request and answer, the page's markers, and what happens to a database from v2. |
| `claude-stub.md` | The switch that stands in for Claude where there is no network. |
| `reference/baby-tracker/` | Source of an earlier app of the same shape, to read: how it runs Claude Code through the Agent SDK, proposes entries, answers questions, and runs as a service. |

All sample data here is invented.
