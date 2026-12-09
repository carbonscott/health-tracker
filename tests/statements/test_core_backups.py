"""Statement `core`, beyond the acceptance suite: the daily snapshot of the database
(spec/api.md, "Backups"; the mockup's Architecture board: "Daily backups, 90 kept")."""

import datetime as dt
import glob
import os
import time
import unittest

from st import Server


class BackupsTest(unittest.TestCase):
    def test_a_snapshot_is_written_at_start_and_the_newest_90_are_kept(self):
        srv = Server()
        self.addCleanup(srv.close)
        backups = os.path.join(srv.data, "backups")
        os.makedirs(backups)
        day = dt.date(2026, 1, 1)
        old = []
        for i in range(95):        # 95 earlier snapshots, 2026-01-01 to 2026-04-05
            name = "health-%s.db" % (day + dt.timedelta(days=i)).isoformat()
            with open(os.path.join(backups, name), "wb") as f:
                f.write(b"SQLite format 3\x00 (an earlier snapshot)")
            old.append(name)
        srv.start()
        srv.create({"kind": "weight", "at": "2026-12-09T07:10", "pounds": 187.4})

        today = dt.date.today()
        wanted = {"health-%s.db" % d.isoformat() for d in (today, today - dt.timedelta(days=1), today + dt.timedelta(days=1))}
        deadline = time.time() + 20
        new = set()
        while time.time() < deadline:
            names = {os.path.basename(p) for p in glob.glob(os.path.join(backups, "health-*.db"))}
            new = names & wanted
            if new and len(names) <= 90:
                break
            time.sleep(0.25)
        names = sorted(os.path.basename(p) for p in glob.glob(os.path.join(backups, "health-*.db")))
        self.assertTrue(new, "no snapshot backups/health-<today>.db within 20 s of the start; the folder holds %s ... %s"
                        % (names[:2], names[-2:]))
        self.assertLessEqual(len(names), 90, "more than 90 snapshots are kept")
        self.assertGreaterEqual(len(names), 89, "pruning must keep the newest 90, not fewer")
        self.assertNotIn(old[0], names, "the oldest snapshot must go first")
        self.assertIn(old[-1], names, "a recent snapshot must stay")
        with open(os.path.join(backups, sorted(new)[-1]), "rb") as f:
            self.assertEqual(f.read(16), b"SQLite format 3\x00", "the snapshot is not an SQLite database")


if __name__ == "__main__":
    unittest.main()
