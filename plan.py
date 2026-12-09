"""What is left of v2's plan module: the table `settings` and its helpers.

v3 follows no plan of its own (spec/plan.md): there is no start date, plan week, retest, target
table or default reminder. The user's goals are in goals.py. A v2 database keeps its settings as
they are (its `start_date` among them), and nothing reads them.

    get_setting(conn, key) / set_setting(conn, key, value)
    EVERY_DAY: the weekday numbers, Monday is 0
"""

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT
);
"""

# Weekday numbers: Monday is 0.
EVERY_DAY = [0, 1, 2, 3, 4, 5, 6]


def init_db(conn):
    conn.executescript(SCHEMA)


def get_setting(conn, key):
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row[0] if row else None


def set_setting(conn, key, value):
    conn.execute("INSERT INTO settings (key, value) VALUES (?, ?) "
                 "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))
