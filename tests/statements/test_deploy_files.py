"""Statement `deploy`: the systemd unit for this VM, and a README that says how to set the app
up and run it as a service. Read from the files; nothing is started."""

import re
import unittest

from st import ROOT

CHECKOUT = "/home/exedev/projects/health-tracker"      # where the service will run from on the VM
UNIT = ROOT / "deploy" / "health-tracker.service"
README = ROOT / "README.md"


def unit_sections():
    """{section: [(key, value), ...]} of the unit file; a key may come more than once."""
    out, cur = {}, None
    for raw in UNIT.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", ";")):
            continue
        m = re.fullmatch(r"\[(.+)\]", line)
        if m:
            cur = out.setdefault(m.group(1), [])
        elif "=" in line and cur is not None:
            k, v = line.split("=", 1)
            cur.append((k.strip(), v.strip()))
    return out


class UnitTest(unittest.TestCase):
    def setUp(self):
        self.assertTrue(UNIT.is_file(), "deploy/health-tracker.service is missing")
        self.unit = unit_sections()
        self.service = self.unit.get("Service", [])

    def values(self, key):
        return [v for k, v in self.service if k == key]

    def env(self):
        out = {}
        for v in self.values("Environment"):
            for pair in re.findall(r'"([^"]+)"|(\S+)', v):
                item = pair[0] or pair[1]
                if "=" in item:
                    k, val = item.split("=", 1)
                    out[k] = val
        return out

    def test_it_runs_the_server_from_the_checkout(self):
        self.assertEqual(self.values("WorkingDirectory"), [CHECKOUT])
        self.assertEqual(self.values("User"), ["exedev"])
        start = self.values("ExecStart")
        self.assertEqual(len(start), 1, "one ExecStart line")
        self.assertIn(CHECKOUT + "/server.py", start[0])
        self.assertTrue(start[0].startswith(CHECKOUT + "/"), "ExecStart runs the Python of the checkout's own environment")

    def test_it_listens_on_127_0_0_1_port_8430(self):
        env = self.env()
        self.assertEqual(env.get("PORT"), "8430")
        self.assertEqual(env.get("HOST"), "127.0.0.1")
        self.assertNotIn("8420", UNIT.read_text(encoding="utf-8"), "8420 is another service's port")

    def test_claude_code_is_on_the_path_and_no_credential_is_in_the_unit(self):
        self.assertIn("/home/exedev/.local/bin", self.env().get("PATH", ""), "Claude Code is installed in ~/.local/bin")
        text = UNIT.read_text(encoding="utf-8")
        for line in text.splitlines():
            if line.strip().startswith("#"):
                continue
            for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN", "HEALTH_CLAUDE_STUB"):
                self.assertNotIn(name + "=", line, "%s must not be set in the unit" % name)

    def test_it_comes_back_after_a_crash_and_a_reboot(self):
        self.assertIn(self.values("Restart"), (["always"], ["on-failure"]))
        self.assertIn(("WantedBy", "multi-user.target"), self.unit.get("Install", []))
        self.assertTrue(dict(self.unit.get("Unit", [])).get("Description", "").strip())


class ReadmeTest(unittest.TestCase):
    def setUp(self):
        self.assertTrue(README.is_file(), "README.md is missing")
        self.text = README.read_text(encoding="utf-8")

    def test_it_says_how_to_set_the_app_up(self):
        for needle in ("claude-agent-sdk", "claude auth login", "HEALTH_DATA_DIR", "server.py"):
            self.assertIn(needle, self.text, "the README does not mention %s" % needle)
        self.assertRegex(self.text, r"(?i)pillow")
        self.assertRegex(self.text, r"(?m)^\s*(uv |python3? -m venv|pip )", "the README shows the commands that make the environment")

    def test_it_says_how_to_run_it_as_a_service(self):
        for needle in ("deploy/health-tracker.service", "systemctl", "8430", "/api/health"):
            self.assertIn(needle, self.text, "the README does not mention %s" % needle)
        self.assertRegex(self.text, r"systemctl\s+(enable|start|restart)[^\n]*health-tracker")

    def test_it_says_how_to_check_it_and_what_it_keeps(self):
        self.assertIn("python3 -m unittest discover -s tests/acceptance", self.text)
        self.assertIn("health.db", self.text)
        self.assertRegex(self.text, r"(?i)not medical advice")
        self.assertRegex(self.text, r"(?i)private", "the README says the app's address stays private")


if __name__ == "__main__":
    unittest.main()
