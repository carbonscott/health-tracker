"""Shared by the statement checks: the acceptance suite's helpers (tests/acceptance/acc.py), and
a way to start the server on its real Claude path with a stand-in for the Agent SDK."""

import os
import stat
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "acceptance"))

import acc  # noqa: E402,F401
from acc import ROOT, Server  # noqa: E402,F401

STANDIN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "standin_sdk")


class RealPathServer(Server):
    """server.py started WITHOUT the Claude stub, so that it takes its real path. The Agent SDK it
    imports is the stand-in in tests/statements/standin_sdk, which starts nothing and writes
    down what it was asked for. A stand-in `claude` program is first on the PATH, where an
    installed Claude Code would be."""

    def __init__(self):
        super().__init__()
        self.script_path = os.path.join(self.tmp, "standin-script.json")
        self.record_path = os.path.join(self.tmp, "standin-record.jsonl")
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)
        self.claude = os.path.join(self.bin, "claude")
        with open(self.claude, "w") as f:
            f.write("#!/bin/sh\necho 'stand-in for the installed Claude Code'\n")
        os.chmod(self.claude, os.stat(self.claude).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        self.script({})

    def script(self, script):
        import json
        tmp = self.script_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(script, f)
        os.replace(tmp, self.script_path)

    def runs(self):
        import json
        if not os.path.exists(self.record_path):
            return []
        with open(self.record_path, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]

    def start(self):
        self.port = acc.free_port()
        env = dict(os.environ)
        for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN", "HEALTH_CLAUDE_STUB"):
            env.pop(name, None)
        env.update(PORT=str(self.port), HOST="127.0.0.1", HEALTH_DATA_DIR=self.data, PYTHONDONTWRITEBYTECODE="1",
                   PYTHONUNBUFFERED="1", PYTHONPATH=STANDIN, STANDIN_SCRIPT=self.script_path,
                   STANDIN_RECORD=self.record_path, PATH=self.bin + os.pathsep + env.get("PATH", ""))
        log = open(self.log_path, "ab")
        try:
            self.proc = subprocess.Popen([sys.executable, "server.py"], cwd=str(ROOT), env=env, stdout=log, stderr=subprocess.STDOUT)
        finally:
            log.close()
        deadline = time.time() + 30
        while time.time() < deadline:
            if self.proc.poll() is not None:
                raise AssertionError("`python3 server.py` exited with status %s:\n%s" % (self.proc.returncode, self.log_tail()))
            try:
                if self.get("/api/health", timeout=5).status == 200:
                    return self
            except OSError:
                pass
            time.sleep(0.1)
        self.stop()
        raise AssertionError("the server did not answer GET /api/health within 30 s:\n" + self.log_tail())
