"""Exercise the installed CLI entry points with isolated command doubles."""
import os
import runpy
from datetime import datetime, timezone
from unittest.mock import patch
import pty
import select
import subprocess
import tempfile
import unittest
import unicodedata
from pathlib import Path

BIN = Path(__file__).resolve().parents[1] / "cx-cli/.local/bin"
FAKE = """#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
cmd = Path(sys.argv[0]).name
args = sys.argv[1:]
with open(os.environ["LOG"], "a") as out:
    print(cmd, *args, file=out)
mode = os.environ.get("MODE")
logged_in = Path(os.environ["LOG"] + ".login").exists()
if cmd == "pgrep":
    sys.exit(0 if mode == "gui" else 2 if mode == "pgrep-error" else 1)
if cmd == "codex":
    sys.exit(int(mode == "restart-error" or (mode == "restart-expired" and not logged_in)))
if "list" in args:
    for key in ("Pro", "Plus", "Apple"):
        print(f"│   ┆ provider-{key} ┆ OpenAI {key} ┆ N/A │")
    print("→ Current: provider-Apple")
elif "quota" in args:
    print("progress noise", file=sys.stderr)
    if mode == "bad-verification" and logged_in:
        print(json.dumps({"status": "ok"}))
        sys.exit(0)
    if mode == "ambiguous":
        print(json.dumps({"status":"error","error":"token expired?", "target":{"kind":{"account_id":"auth-Plus"}}}))
        sys.exit(1)
    if mode in ("expired", "switch-expired", "restart-expired", "bad-verification") and not logged_in:
        print(json.dumps({"status":"login_expired","error":"expired",
              "target":{"kind":{"account_id":args[4].replace("provider-", "auth-")}}}))
        sys.exit(1)
    print(json.dumps({"status":"ok","result":{"quota":{"success":True}}}))
elif "login" in args:
    Path(os.environ["LOG"] + ".login").touch()
elif "switch" in args:
    print("switch progress")
    sys.exit(int(mode in ("switch-error", "ambiguous") or (mode in ("switch-expired", "bad-verification") and not logged_in)))
else:
    sys.exit(99)
"""


class Commands(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log = Path(tmp.name) / "log"
        for name in ("pgrep", "cc-switch", "codex"):
            path = Path(tmp.name) / name
            path.write_text(FAKE)
            path.chmod(0o755)
        self.env = dict(os.environ, PATH=tmp.name + ":" + os.environ["PATH"], LOG=str(self.log))

    def call(self, *args, mode=""):
        self.log.write_text("")
        return subprocess.run([BIN / args[0], *args[1:]], env=dict(self.env, MODE=mode),
                              stdin=subprocess.DEVNULL, capture_output=True, text=True)

    def test_queries(self):
        result = self.call("cx")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stderr, "")
        self.assertNotIn("\033", result.stdout)
        header, *rows = result.stdout.splitlines()[:4]
        width = lambda line: sum(2 if unicodedata.east_asian_width(c) in ("W", "F") else 1 for c in line)
        self.assertTrue(all(width(row) == width(header) for row in rows))
        self.assertEqual([s[:8].strip() for s in result.stdout.splitlines()[1:4]],
                         ["pro", "plus", "* apple"])
        self.assertEqual(self.call("cx", "current").stdout, "当前账号：OpenAI Apple (apple)\n可选账号：pro plus apple\n")
        result = self.call("cx", "apple", mode="expired")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("--account-id auth-Apple", result.stderr)
        self.assertNotIn("cc-switch auth login", self.log.read_text())
        self.assertEqual(self.call("cx", "unknown").returncode, 64)

    def test_terminal_colors(self):
        for disabled in (False, True):
            master, slave = pty.openpty()
            self.addCleanup(os.close, master)
            env = dict(self.env, MODE="expired", TERM="xterm-256color")
            env.pop("NO_COLOR", None)
            if disabled:
                env["NO_COLOR"] = "1"
            try:
                result = subprocess.run([BIN / "cx"], env=env, stdout=slave,
                                        stdin=subprocess.DEVNULL, stderr=subprocess.PIPE)
                output = os.read(master, 8192).decode()
            finally:
                os.close(slave)
            self.assertEqual(result.returncode, 1)
            self.assertIn("登录已过期", output)
            self.assertIn("运行 cx pro 可重新登录", output)
            self.assertEqual("\033[33m" in output, not disabled)
            self.assertEqual("\033[36m" in output, not disabled)

    def test_quota_format(self):
        cli = runpy.run_path(str(BIN / "cx.py"))
        for seconds, expected in ((-1, "现在"), (0, "现在"), (1, "1m"), (2520, "42m"),
                                  (3599, "1h"), (3601, "1h1m"), (86399, "1d"),
                                  (295200, "3d10h")):
            reset = datetime.fromtimestamp(seconds, timezone.utc).isoformat()
            self.assertEqual(cli["countdown"](reset, 0), expected)
        self.assertEqual(cli["countdown"](None, 0), "—")
        with patch.dict(os.environ, {"TERM": "xterm"}, clear=True), patch("sys.stdout.isatty", return_value=True):
            for low, high, rgb in ((80, 100, "184;187;38"), (60, 79, "142;192;124"),
                                   (40, 59, "250;189;47"), (20, 39, "231;138;78"),
                                   (0, 19, "251;73;52")):
                for remaining in (low, high):
                    rendered = cli["percentage"](100 - remaining, 4)
                    self.assertIn(f"38;2;{rgb}m", rendered)
                    self.assertIn(f"{remaining}%", rendered)
        self.assertEqual(cli["percentage"](46.5, 4).strip(), "54%")

    def test_switch(self):
        result = self.call("cx", "use", "plus")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "已切换到 OpenAI Plus，app-server 已重启\n")
        self.assertNotIn("quota", self.log.read_text())
        for mode in ("gui", "pgrep-error", "switch-error", "restart-error"):
            result = self.call("cx", "use", "plus", mode=mode)
            self.assertEqual(result.returncode, 1)
            log = self.log.read_text()
            if mode in ("gui", "pgrep-error"):
                self.assertNotIn("provider switch", log)
            if mode == "restart-error":
                self.assertIn("codex app-server daemon restart", result.stderr)
            if mode != "restart-error":
                self.assertNotIn("daemon restart", log)
        self.call("cx", "use", "apple")
        self.assertNotIn("provider switch", self.log.read_text())
        self.assertEqual(self.call("cx", "use-provider", "DeepSeek").returncode, 0)
        self.assertNotIn("codex app-server", self.log.read_text())

    def test_switch_diagnosis(self):
        result = self.call("cx", "use", "plus", mode="ambiguous")
        self.assertEqual(result.returncode, 1)
        self.assertIn("token expired?", result.stderr)
        self.assertNotIn("auth login", result.stderr)
        result = self.call("cx", "use", "plus", mode="switch-expired")
        self.assertEqual(result.returncode, 1)
        self.assertIn("--account-id auth-Plus", result.stderr)
        self.assertNotIn("cc-switch auth login", self.log.read_text())

    def interactive_login(self, args, mode, expected_status=0):
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        with subprocess.Popen([BIN / "cx", *args], env=dict(self.env, MODE=mode),
                              stdin=slave, stderr=slave, stdout=subprocess.PIPE) as proc:
            try:
                prompt = b""
                while b"[y/N]" not in prompt:
                    self.assertTrue(select.select([master], [], [], 5)[0])
                    prompt += os.read(master, 1024)
                os.write(master, b"y")
                output, _ = proc.communicate(timeout=10)
            finally:
                proc.kill()
            self.assertEqual(proc.returncode, expected_status)
            return output

    def test_interactive_login(self):
        output = self.interactive_login(["apple"], "expired")
        self.assertTrue(output.startswith("OpenAI Apple [当前账号]".encode()))
        log = self.log.read_text()
        self.assertIn("auth login -a codex --account-id auth-Apple", log)
        self.assertEqual(log.count("provider quota provider-Apple"), 2)
        self.assertIn("codex app-server daemon restart", log)

    def test_incomplete_verification(self):
        self.interactive_login(["use", "plus"], "bad-verification", expected_status=1)
        self.assertEqual(self.log.read_text().count("provider switch OpenAI Plus"), 1)
        self.assertNotIn("daemon restart", self.log.read_text())

    def test_interactive_switch_recovery(self):
        for mode in ("switch-expired", "restart-expired"):
            self.log.write_text("")
            Path(str(self.log) + ".login").unlink(missing_ok=True)
            self.interactive_login(["use", "plus"], mode)
            log = self.log.read_text()
            self.assertEqual(log.count("auth login -a codex --account-id auth-Plus"), 1)
            self.assertEqual(log.count("provider quota provider-Plus"), 2)
            self.assertEqual(log.count("provider switch OpenAI Plus"), 2 if mode == "switch-expired" else 1)
            self.assertEqual(log.count("codex app-server daemon restart"), 2 if mode == "restart-expired" else 1)


if __name__ == "__main__":
    unittest.main()
