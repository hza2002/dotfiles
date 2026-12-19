"""Exercise the installed CLI entry points with isolated command doubles."""
import json
import os
import runpy
import sqlite3
import stat
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
import pty
import select
import subprocess
import tempfile
import time
import unittest
import unicodedata
from pathlib import Path

BIN = Path(__file__).resolve().parents[1] / ".local/bin"
FAKE = """#!/usr/bin/env python3
import json, os, signal, sys, time
from pathlib import Path
cmd = Path(sys.argv[0]).name
args = sys.argv[1:]
with open(os.environ["LOG"], "a") as out:
    print(cmd, *args, file=out)
mode = os.environ.get("MODE")
logged_in = Path(os.environ["LOG"] + ".login").exists()
provider = Path.home() / ".cc-switch/settings.json"
if cmd == "pgrep":
    sys.exit(0 if mode == "gui" else 2 if mode == "pgrep-error" else 1)
if cmd == "codex":
    sys.exit(int(mode == "restart-error" or (mode == "restart-expired" and not logged_in)))
if args[:4] == ["--app", "codex", "provider", "quota"]:
    if mode in ("overlap", "kill-overlap"):
        guard = Path(os.environ["LOG"] + ".busy")
        guard.mkdir()
        try:
            if mode == "kill-overlap":
                release = Path(os.environ["LOG"] + ".release")
                deadline = time.monotonic() + 10
                while not release.exists() and time.monotonic() < deadline:
                    time.sleep(0.02)
            else:
                time.sleep(0.15)
        finally:
            guard.rmdir()
    if mode == "network":
        print(json.dumps({"status":"login_expired","error":"Codex OAuth token unavailable: 网络错误: timeout",
                          "target":{"kind":{"account_id":"auth-Plus"}}}))
        sys.exit(0)
    if mode == "access-rejected":
        print(json.dumps({"status":"login_expired",
                          "error":"Codex OAuth access token expired or rejected. Please re-login via cc-switch. (HTTP 401 Unauthorized)",
                          "target":{"kind":{"account_id":"auth-Plus"}}}))
        sys.exit(0)
    if mode == "malformed-quota":
        print(json.dumps({"status":"ok","result":{"quota":{"success":True,"tiers":[{}]}}}))
        sys.exit(0)
    print("progress noise", file=sys.stderr)
    if mode == "bad-verification" and logged_in:
        print(json.dumps({"status": "ok"}))
        sys.exit(0)
    if mode == "ambiguous":
        print(json.dumps({"status":"error","error":"token expired?", "target":{"kind":{"account_id":"auth-Plus"}}}))
        sys.exit(0)
    if mode in ("expired", "switch-expired", "restart-expired", "bad-verification") and not logged_in:
        print(json.dumps({"status":"login_expired","error":"Codex OAuth token unavailable: Refresh Token 失效或已过期",
              "target":{"kind":{"account_id":args[-1].replace("provider-", "auth-")}}}))
        sys.exit(0)
    print(json.dumps({"status":"ok","result":{"quota":{"success":True}}}))
elif args[:2] == ["auth", "login"]:
    Path(os.environ["LOG"] + ".login").touch()
elif args[:4] == ["--app", "codex", "provider", "switch"]:
    print("switch progress")
    if mode in ("switch-error", "ambiguous") or (mode in ("switch-expired", "bad-verification") and not logged_in):
        sys.exit(1)
    if mode in ("restart-error", "interrupt-switch") or provider.exists():
        provider.write_text(json.dumps({"currentProviderCodex": args[-1]}))
    if mode == "interrupt-switch":
        os.kill(os.getppid(), signal.SIGKILL)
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
        self.env = dict(os.environ, HOME=tmp.name, PATH=tmp.name + ":" + os.environ["PATH"], LOG=str(self.log))

        self.env.pop("CC_SWITCH_CONFIG_DIR", None)
        self.env.pop("CC_SWITCH_TEST_HOME", None)
        self.root = Path(tmp.name) / ".cc-switch"
        self.root.mkdir()
        self.db = sqlite3.connect(self.root / "cc-switch.db")
        self.addCleanup(self.db.close)
        self.db.execute("""CREATE TABLE providers (
            id TEXT, name TEXT, app_type TEXT, category TEXT, meta TEXT,
            is_current INTEGER, sort_index INTEGER, created_at INTEGER)""")
        for key in ("Pro", "Plus", "Apple"):
            self.add_account("provider-" + key, "OpenAI " + key, key == "Apple")

    def add_account(self, pid, name, active=False, *, category="official", meta=None):
        if meta is None:
            meta = {"providerType": "codex_oauth", "authBinding": {
                "source": "managed_account", "authProvider": "codex_oauth", "accountId": "auth-" + pid}}
        self.db.execute("INSERT INTO providers VALUES (?, ?, 'codex', ?, ?, ?, NULL, NULL)",
                        (pid, name, category, json.dumps(meta), active))
        self.db.commit()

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
                         ["* apple", "plus", "pro"])
        self.assertEqual(self.call("cx", "current").stdout, "当前账号：OpenAI Apple (apple)\n可选账号：apple plus pro\n")
        result = self.call("cx", "apple", mode="expired")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("cx apple", result.stderr)
        self.assertNotIn("cc-switch auth login", self.log.read_text())
        self.assertEqual(self.call("cx", "unknown").returncode, 64)

    def test_malformed_provider_metadata(self):
        self.add_account("custom", "Custom", category="custom")
        with self.db:
            self.db.execute("UPDATE providers SET meta = '' WHERE id = 'custom'")
            self.db.execute("UPDATE providers SET meta = '{' WHERE id = 'provider-Pro'")
        result = self.call("cx", "current")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "当前账号：OpenAI Apple (apple)\n可选账号：apple plus\n")
        self.assertEqual(self.call("cx", "use", "pro").returncode, 64)
        self.assertNotIn("provider switch", self.log.read_text())

    def test_option_like_provider_id(self):
        self.add_account("--help", "OpenAI Work")
        self.assertEqual(self.call("cx", "work").returncode, 0)
        self.assertIn("provider quota --json -- --help", self.log.read_text())
        self.assertEqual(self.call("cx", "use", "work").returncode, 0)
        self.assertIn("provider switch -- --help", self.log.read_text())

    def test_provider_order(self):
        with self.db:
            self.db.execute("UPDATE providers SET sort_index = 1 WHERE id = 'provider-Pro'")
            self.db.execute("UPDATE providers SET created_at = 2 WHERE id = 'provider-Apple'")
            self.db.execute("UPDATE providers SET created_at = 1 WHERE id = 'provider-Plus'")
        self.assertIn("可选账号：pro plus apple", self.call("cx", "current").stdout)

    def test_native_login(self):
        self.db.execute("DELETE FROM providers")
        self.add_account("custom", "OpenAI Fake", category="custom", meta={})
        self.add_account("native", "native-login", True, meta={
            "usage_script": {"enabled": True, "templateType": "official_subscription"}})
        self.add_account("other", "other", meta={
            "usage_script": {"enabled": True, "templateType": "official_subscription"}})
        result = self.call("cx")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("* native-login", result.stdout)
        self.assertEqual(self.log.read_text().count("provider quota"), 1)
        self.assertIn("provider quota --json -- native", self.log.read_text())
        self.assertEqual(self.call("cx", "use", "native-login").returncode, 0)
        self.assertNotIn("provider switch", self.log.read_text())
        self.assertEqual(self.call("cx", "use", "other").returncode, 64)
        self.assertNotIn("provider switch", self.log.read_text())

    def test_duplicate_alias_and_config_override(self):
        self.add_account("work", "PLUS")
        self.assertIn("id:work", self.call("cx", "current").stdout)
        self.assertEqual(self.call("cx", "use", "plus").returncode, 64)
        self.assertNotIn("provider switch", self.log.read_text())
        self.assertEqual(self.call("cx", "use", "work").returncode, 0)
        self.assertIn("provider switch -- work", self.log.read_text())
        self.env["CC_SWITCH_CONFIG_DIR"] = str(self.root / "absent")
        self.assertEqual(self.call("cx").returncode, 1)
        self.assertFalse((self.root / "absent").exists())

    def test_id_collision_and_reserved_name(self):
        self.add_account("plus", "current")
        result = self.call("cx", "current")
        self.assertIn("id:plus", result.stdout)
        self.assertIn("id:provider-Plus", result.stdout)
        self.assertEqual(self.call("cx", "use", "plus").returncode, 64)
        self.assertNotIn("provider switch", self.log.read_text())
        result = self.call("cx", "use", "id:provider-Plus", mode="restart-error")
        self.assertIn("cx use id:provider-Plus", result.stderr)
        self.assertIn("provider switch -- provider-Plus", self.log.read_text())
        self.assertEqual(self.call("cx", "id:plus").returncode, 0)
        self.assertIn("provider quota --json -- plus", self.log.read_text())

    def test_empty(self):
        self.db.execute("DELETE FROM providers")
        self.add_account("only", "OpenAI Official", True, meta={})
        self.assertEqual(self.call("cx").returncode, 1)
        self.assertNotIn("provider quota", self.log.read_text())
        self.assertNotIn("provider switch", self.log.read_text())

    def test_two_managed_accounts(self):
        self.db.execute("DELETE FROM providers")
        self.add_account("one", "OpenAI Work", True)
        self.add_account("two", "个人 账号")
        self.add_account("extra", "OpenAI Unrelated", category="custom", meta={})
        (self.root / "settings.json").write_text(json.dumps({"currentProviderCodex": "two"}))
        self.assertIn("当前账号：个人 账号", self.call("cx", "current").stdout)
        result = self.call("cx")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("* 个人 账号", result.stdout)
        self.assertEqual(self.log.read_text().count("provider quota"), 2)
        self.assertNotIn("extra", self.log.read_text())
        self.assertEqual(self.call("cx", "use", "WORK").returncode, 0)
        self.assertIn("provider switch -- one", self.log.read_text())
        self.assertIn("OpenAI Work", self.call("cx", "current").stdout)
        self.assertEqual(self.call("cx", "OpenAI Work").returncode, 0)
        self.assertIn("provider quota --json -- one", self.log.read_text())
        (self.root / "settings.json").write_text(json.dumps({"currentProviderCodex": "deleted"}))
        self.assertIn("OpenAI Work", self.call("cx", "current").stdout)

    def test_concurrent_queries(self):
        env = dict(self.env, MODE="overlap")
        with subprocess.Popen([BIN / "cx"], env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE) as overview:
            result = subprocess.run([BIN / "cx", "plus"], env=env, capture_output=True, timeout=10)
            _, overview_stderr = overview.communicate(timeout=10)
            self.assertEqual((overview.returncode, result.returncode), (0, 0),
                             (overview_stderr + result.stderr).decode(errors="replace"))

    def test_lock_survives_cx_process_exit_while_quota_is_running(self):
        guard = Path(str(self.log) + ".busy")
        release = Path(str(self.log) + ".release")
        with subprocess.Popen([BIN / "cx", "pro"], env=dict(self.env, MODE="kill-overlap"),
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as first:
            try:
                deadline = time.monotonic() + 5
                while not guard.exists() and time.monotonic() < deadline:
                    time.sleep(0.02)
                self.assertTrue(guard.exists())
                first.kill()
                first.wait(timeout=5)
                with subprocess.Popen([BIN / "cx", "plus"], env=dict(self.env, MODE="overlap"),
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as second:
                    try:
                        with self.assertRaises(subprocess.TimeoutExpired):
                            second.wait(timeout=0.5)
                    finally:
                        release.touch()
                    self.assertEqual(second.wait(timeout=5), 0)
            finally:
                release.touch()
                if first.poll() is None:
                    first.kill()

    def test_network_failure_and_gui(self):
        result = self.call("cx", "plus", mode="network")
        self.assertEqual(result.returncode, 1)
        self.assertIn("timeout", result.stderr)
        self.assertNotIn("重新登录", result.stderr)
        result = self.call("cx", "plus", mode="gui")
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("provider quota", self.log.read_text())

    def test_private_journal(self):
        self.assertEqual(self.call("cx", "plus").returncode, 0)
        self.assertEqual(self.call("cx", "plus", mode="network").returncode, 1)
        self.assertEqual(self.call("cx", "plus", mode="expired").returncode, 1)
        result = self.call("cx", "plus", mode="access-rejected")
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("重新登录", result.stderr)
        self.assertEqual(self.call("cx", "plus", mode="malformed-quota").returncode, 1)
        state = Path(self.env["HOME"]) / ".local/state/cx"
        self.assertEqual(stat.S_IMODE(state.stat().st_mode), 0o700)
        contents = []
        for journal in sorted(state.glob("events-*.jsonl")):
            self.assertEqual(stat.S_IMODE(journal.stat().st_mode), 0o600)
            contents.append(journal.read_text())
        raw = "".join(contents)
        for secret in ("OpenAI Plus", "progress noise", "timeout", "auth-Plus", "provider-Plus"):
            self.assertNotIn(secret, raw)
        events = list(map(json.loads, raw.splitlines()))
        quota_events = [event for event in events
                        if event["event"] == "quota" and event["outcome"] != "started"]
        self.assertEqual(len({event["account"] for event in quota_events}), 1)
        self.assertEqual([(event["outcome"], event["returncode"])
                          for event in quota_events],
                         [("ok", 0), ("network_error", 0),
                          ("login_expired", 0), ("access_rejected", 0),
                          ("ok", 0)])
        self.assertTrue(all(event["duration_ms"] >= 0 for event in quota_events))
        self.assertEqual([event["outcome"]
                          for event in events if event["event"] == "render"],
                         ["invalid_response"])

    def test_journal_retention(self):
        state = Path(self.env["HOME"]) / ".local/state/cx"
        state.mkdir(mode=0o700, parents=True)
        today = datetime.now(timezone.utc).date()
        recent = state / f"events-{today - timedelta(days=5)}.jsonl"
        expired = state / f"events-{today - timedelta(days=20)}.jsonl"
        unrelated = state / "unrelated.jsonl"
        for path in (recent, expired, unrelated):
            path.touch(mode=0o600)
        self.assertEqual(self.call("cx", "plus").returncode, 0)
        self.assertTrue(recent.exists())
        self.assertFalse(expired.exists())
        self.assertTrue(unrelated.exists())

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
        self.call("cx", "use", "plus")
        self.assertNotIn("provider switch", self.log.read_text())

    def test_use_retries_a_pending_restart(self):
        result = self.call("cx", "use", "plus", mode="restart-error")
        self.assertEqual(result.returncode, 1)
        self.assertIn("codex app-server daemon restart", result.stderr)
        self.assertIn("运行 cx use plus 重试", result.stderr)
        self.assertIn("OpenAI Plus", self.call("cx", "current").stdout)

        result = self.call("cx", "use", "plus")
        self.assertEqual(result.returncode, 0)
        self.assertIn("app-server 已重启", result.stdout)
        self.assertIn("codex app-server daemon restart", self.log.read_text())
        self.assertNotIn("provider switch", self.log.read_text())

        result = self.call("cx", "use", "plus")
        self.assertEqual(result.returncode, 0)
        self.assertIn("无需重启", result.stdout)
        self.assertNotIn("daemon restart", self.log.read_text())

    def test_use_recovers_when_cx_is_interrupted_after_switching(self):
        result = self.call("cx", "use", "plus", mode="interrupt-switch")
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("daemon restart", self.log.read_text())

        result = self.call("cx", "use", "plus")
        self.assertEqual(result.returncode, 0)
        self.assertIn("app-server 已重启", result.stdout)
        self.assertIn("codex app-server daemon restart", self.log.read_text())
        self.assertNotIn("provider switch", self.log.read_text())

    def test_switch_to_another_account_completes_a_pending_restart(self):
        self.assertEqual(self.call("cx", "use", "plus", mode="restart-error").returncode, 1)
        self.assertEqual(self.call("cx", "use", "pro").returncode, 0)
        log = self.log.read_text()
        self.assertIn("provider switch -- provider-Pro", log)
        self.assertIn("daemon restart", log)
        self.assertEqual(self.call("cx", "use", "pro").returncode, 0)
        self.assertNotIn("daemon restart", self.log.read_text())

    def test_switch_diagnosis(self):
        result = self.call("cx", "use", "plus", mode="ambiguous")
        self.assertEqual(result.returncode, 1)
        self.assertIn("token expired?", result.stderr)
        self.assertNotIn("auth login", result.stderr)
        result = self.call("cx", "use", "plus", mode="switch-expired")
        self.assertEqual(result.returncode, 1)
        self.assertIn("cx plus", result.stderr)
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
        self.assertEqual(log.count("provider quota --json -- provider-Apple"), 2)
        self.assertIn("codex app-server daemon restart", log)

    def test_incomplete_verification(self):
        self.interactive_login(["use", "plus"], "bad-verification", expected_status=1)
        self.assertEqual(self.log.read_text().count("provider switch -- provider-Plus"), 1)
        self.assertNotIn("daemon restart", self.log.read_text())

    def test_interactive_switch_recovery(self):
        for mode in ("switch-expired", "restart-expired"):
            self.log.write_text("")
            Path(str(self.log) + ".login").unlink(missing_ok=True)
            self.interactive_login(["use", "plus"], mode)
            log = self.log.read_text()
            self.assertEqual(log.count("auth login -a codex --account-id auth-Plus"), 1)
            self.assertEqual(log.count("provider quota --json -- provider-Plus"), 2)
            self.assertEqual(log.count("provider switch -- provider-Plus"), 2 if mode == "switch-expired" else 1)
            self.assertEqual(log.count("codex app-server daemon restart"), 2 if mode == "restart-expired" else 1)


if __name__ == "__main__":
    unittest.main()
