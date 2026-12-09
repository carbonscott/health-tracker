# Health tracker

A small, private health tracker for one person who keeps goals of their own. It is one Python
server (`server.py`), one installable HTML page and one SQLite file (`health.db`).

- Log meals, drinks, exercise and your weight by hand, or tell Claude in a sentence or show it a
  photo: Claude proposes the entries, linked to your goals, with one line of feedback, and
  nothing is stored until you tap Save.
- Today shows the day's log, one row of the week for each of your goals, your weight, the date
  you work toward (if you set one) and the reminder that is due.
- Ask questions about your log: Claude reads a read-only, in-memory copy of it.
- Reminders show in the app only. There are no phone notifications, no stored photos, and no
  calorie counting.

## Goals

Nothing is preset: a new install starts empty, with no goal, no target and no reminder. Your
goals drive the rows of the week, what Claude checks your entries against and the reminder
ideas. A goal has a name, a unit, a weekly target and your own words for what counts, and is one
of three kinds:

- **Do more** (at least a target a week: 150 min of brisk walking, 2 servings of fish),
- **Do less** (at most a limit a week, or none: sugary drinks, 0 a week),
- **Log a number** (a number you log, such as your weight in lb; it has no weekly target).

There are three ways to add one, on the Goals screen: write your own; pick from the six common
goals the app carries (brisk walking, strength, dinner walk, fish, sugary drinks, weight); or
paste your notes (from a doctor's visit, say) and let Claude suggest goals from them, each with
the phrase of your notes it came from. A suggestion joins only when you add it, one at a time,
and the notes are kept nowhere. You can edit, reorder and delete goals; deleting a goal keeps
every entry. A date to work toward (a blood test, say) is optional, and Today counts down to it.

Reminders start empty too. The Reminders screen shows reminder ideas made from your goals (a
brisk walk on Mon, Wed, Sat and Sun at 17:30 for brisk walking, a weigh-in at 07:00 for your
weight); an idea is no reminder until you add it, and you can write your own.

Everything the app says about health is general information, **not medical advice**. Chest
pain, unusual breathlessness or dizziness during exercise means stop and call your doctor.

All data in this repository (the mockup, the tests, the examples) is invented demo data.

## Set it up

The commands below assume the checkout is at `/home/exedev/projects/health-tracker` on the VM
and that you run them as the user `exedev`.

1. Make the environment inside the checkout. The server itself needs only the Python standard
   library; the environment adds Pillow (photos) and the Claude Agent SDK (`claude-agent-sdk`,
   real Claude):

   ```sh
   cd /home/exedev/projects/health-tracker
   python3 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   ```

   (With uv instead: `uv venv .venv && uv pip install --python .venv/bin/python -r requirements.txt`.)

2. Claude Code is installed for the user `exedev` at `/home/exedev/.local/bin/claude` (the
   service puts that folder on its `PATH`). Check it, then sign in once:

   ```sh
   /home/exedev/.local/bin/claude --version
   claude auth login
   ```

   Claude Code keeps the sign-in in its own store. The app never sees it, and it is never
   written into the repository or the service file. To use an API key instead, put it in
   `/home/exedev/.config/health-tracker/env` (readable only by you, `chmod 600`); the service
   reads that file if it exists.

3. Try it in the foreground (Ctrl-C to stop):

   ```sh
   .venv/bin/python server.py
   ```

   | Variable | Meaning | Default |
   |---|---|---|
   | `PORT` | port to listen on | `8430` |
   | `HOST` | address to listen on | `127.0.0.1` |
   | `HEALTH_DATA_DIR` | the data folder, created when missing | `data/` in the checkout |
   | `HEALTH_CLAUDE_STUB` | a JSON file that stands in for Claude (tests, offline work; see `spec/claude-stub.md`) | not set: real Claude |
   | `HEALTH_PROPOSE_MODEL`, `HEALTH_ASK_MODEL` | the Claude model for proposals and for questions | `sonnet` |
   | `HEALTH_PROPOSE_EFFORT`, `HEALTH_ASK_EFFORT` | Claude Code's effort level (`low` ... `max`) | `low` for proposals, Claude Code's own for questions |

## How Claude runs

`claude_ai.py` is the one place that talks to Claude. It runs the installed, unmodified Claude
Code through the Claude Agent SDK: in an empty temporary folder, with no built-in tools, none of
your personal Claude Code settings, and no saved transcript.

- Tell Claude and photos (`propose_ai.py`): Claude is given your goals with your words for what
  counts (and no plan of the app's own), the time, the log of the last 48 hours with ids, your
  words and the photo (shrunk to 1024 px in memory), and must answer with JSON that matches a
  schema. The server checks every proposal again with the rules a hand-made entry must pass, and
  keeps only links to goals that exist. With no goals, Claude describes and judges nothing. A
  proposal has 45 seconds.
- Suggest from my notes (`goals_suggest_api.py`): Claude is given your notes and your goals, and
  answers with goals that match a schema, run with no tools. Nothing is stored.
- Ask (`ask_ai.py`): Claude is given your goals; its only tool runs one read-only SQL statement on
  an in-memory copy of the log, your goals and the links between them; it never sees the database
  file.
- When Claude is signed out, at its usage limit, or does not answer in time, Tell Claude, photos
  and Ask say so (and how to fix it); entries you add by hand still save.

## Run it as a service

The unit file is `deploy/health-tracker.service`. It runs `server.py` as `exedev` from the
checkout, with the Python of `.venv`, on 127.0.0.1 port 8430, with `/home/exedev/.local/bin`
(Claude Code) on its `PATH`, and restarts it after a crash or a reboot.

```sh
sudo cp deploy/health-tracker.service /etc/systemd/system/health-tracker.service
sudo systemctl daemon-reload
sudo systemctl enable --now health-tracker
systemctl status health-tracker
```

After a `git pull`, restart it with `sudo systemctl restart health-tracker`. Its log is in
`journalctl -u health-tracker`.

## Upgrade a deployed v2

v2 followed a plan built into the app. v3 has none: your goals take its place. A v2 database is
upgraded, never thrown away. In the checkout on the VM:

```sh
cd /home/exedev/projects/health-tracker
git pull
.venv/bin/pip install -r requirements.txt     # only needed when requirements.txt changed
sudo systemctl restart health-tracker
```

On its first start on a v2 database the server upgrades it, once:

1. It first writes a copy of the database file as it is to
   `data/backups/before-v3-<UTC time>.db` (such as `before-v3-20261209T201500Z.db`). The daily
   snapshots never remove this copy. If the copy cannot be written, nothing changes and the
   server does not start.
2. It removes what v2 preset and you never chose: the plan's targets and the six preset plan
   reminders (with their skips).
3. Everything else is kept exactly as it was: every entry with all its v2 fields (v2's tags and
   "counts as" stay on the entries and in the exports, and nothing reads them), every setting,
   and every reminder you made yourself.

Afterwards the app is as on a first run with your log in it: no goals and no reminders but your
own. Add your goals on the Goals screen, and link older entries to them by editing an entry.
A later start changes nothing more.

The server listens on the loopback address only. Reach it from your phone through the exe.dev
HTTPS proxy pointed at port 8430, and keep the proxy **private** (the default), so that only
your own exe.dev login gets through. Never make the app's address public. Open the page on the
phone and add it to the home screen to install it.

## Check it

```sh
curl -s http://127.0.0.1:8430/api/health
```

answers `{"ok": true, "commit": "<the commit the checkout is at>"}`.

The test suites start their own server on a free port with their own data folder and with
Claude replaced by a stub, so they need neither the network nor a sign-in:

```sh
python3 -m unittest discover -s tests/acceptance
python3 -m unittest discover -s tests/statements
python3 -m unittest discover -s tests/unit
```

## What it keeps, and where

Everything lives in the data folder (`HEALTH_DATA_DIR`, by default `data/` in the checkout,
which Git ignores):

| Path | What |
|---|---|
| `data/health.db` | the SQLite database: your entries and weights, your goals and the links from entries to them, the date you work toward, your reminders and their switches |
| `data/backups/health-YYYY-MM-DD.db` | a snapshot of the database, written at start and once a day; the newest 90 are kept |
| `data/backups/before-v3-<UTC time>.db` | the v2 database as it was before the upgrade to v3 (only on an upgraded install) |

Nothing else is written. A photo is read once, shrunk in memory, sent to Claude and discarded:
it is never written to disk, not as a file, not in the database and not as a thumbnail. Ask
works on an in-memory copy of the log and changes nothing. You can download every entry from
`/api/export.csv` and `/api/export.json`.

To back up or move the app, copy `data/health.db` (or the newest snapshot) while the service is
stopped.
