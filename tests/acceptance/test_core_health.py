"""The server starts from the repository root on a given port and data folder with Claude
stubbed, and GET /api/health returns ok and the commit."""

import os
import unittest

import acc


class HealthTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = acc.Server()
        cls.addClassCleanup(cls.srv.close)
        cls.srv.start()

    def test_health_says_ok(self):
        r = self.srv.get("/api/health")
        self.assertEqual(r.status, 200)
        self.assertIn("application/json", r.headers.get("Content-Type", ""))
        self.assertIs(r.json().get("ok"), True)

    def test_health_names_the_commit(self):
        commit = self.srv.get("/api/health").json().get("commit")
        self.assertIsInstance(commit, str)
        self.assertTrue(commit.strip(), "commit is empty")
        head = acc.git_head()
        if head is not None:       # a checkout that git can read: the commit must be this one
            self.assertGreaterEqual(len(commit), 7, "commit %r is shorter than 7 characters" % commit)
            self.assertTrue(head.startswith(commit),
                            "GET /api/health says commit %r, but the repository is at %s" % (commit, head))

    def test_the_given_data_folder_holds_the_database(self):
        self.srv.create({"kind": "weight", "at": "2026-12-09T07:10", "pounds": 187.4})
        self.assertTrue(os.path.isfile(os.path.join(self.srv.data, "health.db")),
                        "health.db is not in HEALTH_DATA_DIR after an entry was saved")

    def test_an_unknown_api_path_is_not_found(self):
        r = self.srv.get("/api/no-such-thing")
        self.assertEqual(r.status, 404)
        self.assertEqual(r.error_code(), "not_found")


if __name__ == "__main__":
    unittest.main()
