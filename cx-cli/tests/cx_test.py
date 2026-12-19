"""Exercise the installed CLI entry points with isolated command doubles."""
import json
import os
import pty
import runpy
import select
import sqlite3
import stat
import subprocess
import tempfile
import time
import unicodedata
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

BIN = Path(__file__).resolve().parents[1] / ".local/bin"
FAKE = Path(__file__).with_name("fake_cli.py").read_bytes()


class Commands(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log = Path(tmp.name) / "log"
        for name in ("pgrep", "cc-switch", "codex"):
            path = Path(tmp.name) / name
            path.write_bytes(FAKE)
            path.chmod(0o755)
        self.env = dict(os.environ, HOME=tmp.name, PATH=tmp.name + ":" + os.environ["PATH"], LOG=str(self.log))

        self.env.pop("CC_SWITCH_CONFIG_DIR", None)
        self.env.pop("CC_SWITCH_TEST_HOME", None)
        self.env["CODEX_HOME"] = str(Path(tmp.name) / ".codex")
        self.root = Path(tmp.name) / ".cc-switch"
        self.root.mkdir()
        self.db = sqlite3.connect(self.root / "cc-switch.db")
        self.addCleanup(self.db.close)
        self.db.execute("""CREATE TABLE providers (
            id TEXT, name TEXT, app_type TEXT, category TEXT, meta TEXT,
            is_current INTEGER, sort_index INTEGER, created_at INTEGER)""")
        for key in ("Pro", "Plus", "Apple"):
            self.add_account("provider-" + key, "OpenAI " + key, key == "Apple")

        self.set_marker("provider-Apple")

    def set_marker(self, pid):
        (self.root / "codex_managed_oauth_live_auth.json").write_text(json.dumps({
            "version": 3, "account_id": "auth-" + pid, "chatgpt_account_id": "sample-workspace",
            "user_identity": "sample-owner",
        }))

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
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=12)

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

    def test_summary_uses_native_quota_only_for_current_login(self):
        result = self.call("cx")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("17%", result.stdout.splitlines()[1])
        self.assertIn("75%", result.stdout.splitlines()[2])
        self.assertIn("0%", result.stdout.splitlines()[2])
        log = self.log.read_text()
        self.assertNotIn("provider quota --json -- provider-Apple", log)
        self.assertEqual(log.count("cc-switch --app codex provider quota"), 2)
        self.assertEqual(log.count("rpc account/read"), 2)
        self.assertEqual(log.count('"refreshToken": false'), 2)
        self.assertIn('rpc account/rateLimits/read {"excludeResetCreditDetails": true}', log)
        self.assertNotIn("auth login", log)
        self.assertNotIn("daemon restart", log)
        result = self.call("cx", "apple")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertRegex(result.stdout, r"5小时剩余\s+—")
        self.assertRegex(result.stdout, r"7天剩余\s+17%")
        self.assertIn("Weekly", result.stdout)
        self.assertIn('"excludeResetCreditDetails": false', self.log.read_text())
        self.assertEqual(self.call("cx", "current").returncode, 0)
        self.assertEqual(self.log.read_text(), "")

    def test_native_windows_are_identified_by_duration_with_legacy_rates(self):
        result = self.call("cx", "apple", mode="legacy-rates")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertRegex(result.stdout, r"5小时剩余\s+35%")
        self.assertRegex(result.stdout, r"7天剩余\s+17%")
        self.assertEqual(self.log.read_text().count("rpc account/read"), 2)

    def test_equal_bindings_do_not_trigger_two_refreshes(self):
        meta = {"providerType": "codex_oauth", "authBinding": {
            "source": "managed_account", "authProvider": "codex_oauth", "accountId":"auth-provider-Apple"}}
        self.add_account("alias", "OpenAI Alias", meta=meta)
        result = self.call("cx")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.count("17%"), 2)
        self.assertEqual(self.log.read_text().count("rpc account/rateLimits/read"), 1)
        self.assertNotIn("provider quota --json -- alias", self.log.read_text())
        self.assertEqual(self.call("cx", "alias").returncode, 0)
        self.assertNotIn("provider quota", self.log.read_text())

    def test_model_or_account_mismatch_never_falls_back_to_managed_refresh(self):
        for mode in ("wrong-workspace", "wrong-user", "wrong-owner", "identity-changed",
                     "no-binding", "wrong-bucket", "codex-exit", "bad-codex", "codex-error", "oversize"):
            with self.subTest(mode=mode):
                result = self.call("cx", "apple", mode=mode)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, "")
                self.assertNotIn("Traceback", result.stderr)
                self.assertNotIn("SECRET", result.stderr)
                log = self.log.read_text()
                self.assertNotIn("provider quota", log)
                self.assertNotIn("auth login", log)
                if mode in ("wrong-workspace", "wrong-user", "no-binding"):
                    self.assertNotIn("account/rateLimits/read", log)
        for mode in ("marker-changed", "card-changed"):
            self.set_marker("provider-Apple")
            result = self.call("cx", "apple", mode=mode)
            self.assertEqual(result.returncode, 1)
            self.assertNotIn("17%", result.stdout)
            self.assertNotIn("provider quota", self.log.read_text())

    def test_managed_warning_does_not_override_a_verified_codex_login(self):
        result = self.call("cx", "apple", mode="managed-warning")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("17%", result.stdout)
        self.assertNotIn("provider quota", self.log.read_text())
        self.assertNotIn("auth login", self.log.read_text())

    def test_stale_selection_cannot_refresh_the_live_account(self):
        (self.root / "settings.json").write_text(json.dumps({"currentProviderCodex": "provider-Plus"}))
        result = self.call("cx")
        self.assertEqual(result.returncode, 1)
        self.assertIn("账号与本机登录不一致", result.stdout)
        self.assertIn("75%", result.stdout)
        log = self.log.read_text()
        self.assertNotIn("provider quota --json -- provider-Apple", log)
        self.assertNotIn("provider quota --json -- provider-Plus", log)
        self.assertIn("provider quota --json -- provider-Pro", log)

    def test_active_marker_is_required(self):
        path = self.root / "codex_managed_oauth_live_auth.json"
        for marker in (None, "{", "{}", '{"version":2}', '{"version":3,"account_id":"other"}'):
            if marker is None:
                path.unlink()
            else:
                path.write_text(marker)
            result = self.call("cx", "apple")
            self.assertEqual(result.returncode, 1)
            # On Linux, cc-switch is an argument to the GUI check (pgrep -x cc-switch).
            for command in self.log.read_text().splitlines():
                self.assertEqual(command.split()[0], "pgrep")

    def test_cc_switch_failures_remain_local_to_one_row(self):
        result = self.call("cx", mode="malformed-one")
        self.assertEqual(result.returncode, 1)
        self.assertIn("无法解析", result.stdout)
        self.assertIn("17%", result.stdout)
        self.assertIn("75%", result.stdout)
        self.assertEqual(result.stderr, "")
        self.assertNotIn("auth login", self.log.read_text())

    def test_untrusted_cc_switch_output_does_not_choose_login_or_reach_terminal(self):
        for mode in ("bad-card", "bad-binding", "missing", "ambiguous", "no-quota",
                     "wrong-app", "wrong-type", "throttled", "exit-error"):
            with self.subTest(mode=mode):
                result = self.call("cx", "plus", mode=mode)
                self.assertEqual(result.returncode, 1)
                self.assertNotIn("SECRET", result.stderr)
                self.assertNotIn("重新登录", result.stderr)
                self.assertNotIn("auth login", self.log.read_text())
                self.assertNotIn("登录已过期", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
        result = self.call("cx", "apple", mode="codex-error")
        self.assertIn("额度请求被拒", result.stderr)
        raw = "".join(p.read_text() for p in (Path(self.env["HOME"])/".local/state/cx").glob("events*"))
        for value in ("SECRET", "example.invalid", "sample-workspace", "sample-user", "untrusted"):
            self.assertNotIn(value, raw)

    def test_codex_error_messages_do_not_turn_http_failures_into_login_prompts(self):
        cli = runpy.run_path(str(BIN / "cx.py"))
        from quotas import rejected
        for message, code in (
            ("GET /usage failed: 401 Unauthorized; body=SECRET", "access_rejected"),
            ("GET /usage failed: 403 Forbidden; body=refresh_token_expired", "access_rejected"),
            ("GET /usage failed: 429 Too Many Requests", "rate_limited"),
            ("workspace routing discovery failed", "query_failed"),
            ("account 429401", "query_failed"),
            ("Your access token could not be refreshed because your refresh token was revoked.", "refresh_failed"),
        ):
            with self.subTest(message=message):
                error = rejected(message)
                self.assertEqual(error.code, code)
                account = cli["Account"]("test", "Example", "sample")
                self.assertEqual(cli["can_login"](account, error), code == "refresh_failed")

    def test_missing_credits_are_distinct_from_zero(self):
        for mode in ("credits-error", "missing-credits"):
            result = self.call("cx", "plus", mode=mode)
            self.assertEqual(result.returncode, 0)
            self.assertRegex(result.stdout, r"重置额度\s+—")
        self.assertRegex(self.call("cx", "plus").stdout, r"重置额度\s+0")

    def test_invalid_managed_binding_cannot_be_treated_as_native(self):
        for key, binding in (("blank", " "), ("bool", True), ("absent", None)):
            self.add_account(key, "OpenAI "+key, meta={
                "providerType":"codex_oauth", "authBinding":{"source":"managed_account",
                    "authProvider":"codex_oauth","accountId":binding},
                "usage_script":{"enabled":True, "templateType":"official_subscription"}})
            (self.root / "settings.json").write_text(json.dumps({"currentProviderCodex":key}))
            self.assertEqual(self.call("cx", key).returncode, 64)
            self.assertEqual(self.log.read_text(), "")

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
        self.set_marker("two")
        self.assertIn("当前账号：个人 账号", self.call("cx", "current").stdout)
        result = self.call("cx")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("* 个人 账号", result.stdout)
        self.assertEqual(self.log.read_text().count("provider quota"), 1)
        self.assertNotIn("extra", self.log.read_text())
        self.assertEqual(self.call("cx", "use", "WORK").returncode, 0)
        self.assertIn("provider switch -- one", self.log.read_text())
        self.assertIn("OpenAI Work", self.call("cx", "current").stdout)
        self.assertEqual(self.call("cx", "OpenAI Work").returncode, 0)
        self.assertIn("rpc account/rateLimits/read", self.log.read_text())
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
        self.assertIn("查询超时", result.stderr)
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
                          ("refresh_failed", 0), ("access_rejected", 0),
                          ("invalid_response", 0)])
        self.assertTrue(all(event["duration_ms"] >= 0 for event in quota_events))
        self.assertTrue(all(event["source"] == "cc-switch" for event in quota_events))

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
            self.assertIn("CC Switch 登录续期失败", output)
            self.assertNotIn("登录已过期", output)
            self.assertIn("运行 cx pro 查看详情", output)
            self.assertEqual("\033[33m" in output, not disabled)
            self.assertEqual("\033[36m" in output, not disabled)

    def test_quota_format(self):
        cli = runpy.run_path(str(BIN / "cx.py"))
        for seconds, expected in ((-1, "现在"), (0, "现在"), (1, "1m"), (2520, "42m"),
                                  (3599, "1h"), (3601, "1h1m"), (86399, "1d"),
                                  (295200, "3d10h")):
            self.assertEqual(cli["countdown"](seconds, 0), expected)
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
        for mode in ("gui", "pgrep-error", "switch-error", "no-switch", "restart-error"):
            (self.root / "settings.json").write_text(json.dumps({"currentProviderCodex":"provider-Apple"}))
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

    def test_rejected_switch_does_not_schedule_an_unrelated_restart(self):
        for mode in ("switch-error", "no-switch"):
            self.assertEqual(self.call("cx", "use", "plus", mode=mode).returncode, 1)
            self.assertEqual(self.call("cx", "use", "apple").returncode, 0)
            self.assertNotIn("daemon restart", self.log.read_text())
        self.assertEqual(self.call("cx", "use", "plus", mode="restart-error").returncode, 1)
        self.assertEqual(self.call("cx", "use", "pro", mode="switch-error").returncode, 1)
        self.assertEqual(self.call("cx", "use", "plus").returncode, 0)
        self.assertIn("daemon restart", self.log.read_text())

    def test_wrong_binding_after_switch_prevents_restart_and_retry(self):
        for mode in ("stale-switch", ""):
            result = self.call("cx", "use", "plus", mode=mode)
            self.assertEqual(result.returncode, 1)
            self.assertNotIn("daemon restart", self.log.read_text())

    def test_use_checks_the_binding_even_when_the_card_is_already_selected(self):
        self.set_marker("provider-Pro")
        for state in ("mismatched", "missing"):
            if state == "missing":
                (self.root / "codex_managed_oauth_live_auth.json").unlink()
            result = self.call("cx", "use", "apple")
            self.assertEqual(result.returncode, 1)
            self.assertIn("不一致", result.stderr)
            self.assertNotIn("无需重启", result.stdout)
            self.assertEqual(self.log.read_text(), "")

    def test_restart_does_not_follow_an_external_account_switch(self):
        self.assertEqual(self.call("cx", "use", "plus", mode="restart-error").returncode, 1)
        # A selection made outside cx supersedes the earlier restart request.
        for name in ("Pro", "Plus"):
            card = "provider-" + name
            (self.root / "settings.json").write_text(json.dumps({"currentProviderCodex": card}))
            self.set_marker(card)
            result = self.call("cx", "use", name)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("无需重启", result.stdout)
            self.assertEqual(self.log.read_text(), "")

    def test_rebinding_a_card_does_not_reuse_its_old_restart_request(self):
        self.assertEqual(self.call("cx", "use", "plus", mode="restart-error").returncode, 1)
        with self.db:
            self.db.execute("""UPDATE providers SET meta = json_set(
                meta, '$.authBinding.accountId', 'auth-replacement') WHERE id = 'provider-Plus'""")
        self.set_marker("replacement")
        result = self.call("cx", "use", "plus")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("无需重启", result.stdout)
        self.assertEqual(self.log.read_text(), "")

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

    def test_switch_failure_never_queries_or_authenticates(self):
        for mode in ("switch-error", "restart-error"):
            result = self.call("cx", "use", "plus", mode=mode)
            self.assertEqual(result.returncode, 1)
            log = self.log.read_text()
            for forbidden in ("quota", "auth login", "account/rateLimits/read"):
                self.assertNotIn(forbidden, log)

    def interactive_login(self, args, mode, expected_status=0, *, answer=b"y", on_prompt=None):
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
                if on_prompt:
                    on_prompt()
                os.write(master, answer)
                output, _ = proc.communicate(timeout=10)
            finally:
                proc.kill()
            self.assertEqual(proc.returncode, expected_status)
            return output

    def test_login_requires_confirmation_and_a_stable_selection(self):
        self.interactive_login(["plus"], "expired", 1, answer=b"\r")
        self.assertNotIn("auth login", self.log.read_text())

        def change_card():
            (self.root / "settings.json").write_text(json.dumps({"currentProviderCodex":"provider-Plus"}))
        self.interactive_login(["plus"], "expired", 1, on_prompt=change_card)
        self.assertNotIn("auth login", self.log.read_text())
        self.assertNotIn("daemon restart", self.log.read_text())

    def test_external_switch_during_login_is_preserved(self):
        self.interactive_login(["plus"], "login-race", 1)
        log = self.log.read_text()
        self.assertEqual(log.count("auth login"), 1)
        self.assertEqual(log.count("provider quota"), 1)
        self.assertNotIn("provider switch", log)
        self.assertNotIn("daemon restart", log)

    def test_interactive_login(self):
        output = self.interactive_login(["apple"], "expired")
        self.assertIn("OpenAI Apple [当前账号]".encode(), output)
        log = self.log.read_text()
        self.assertIn("auth login -a codex --account-id auth-provider-Apple", log)
        self.assertEqual(log.count("rpc account/rateLimits/read"), 2)
        self.assertIn("provider switch -- provider-Apple", log)
        self.assertIn("codex app-server daemon restart", log)

    def test_incomplete_verification(self):
        self.interactive_login(["plus"], "bad-verification", expected_status=1)
        log = self.log.read_text()
        self.assertEqual(log.count("auth login"), 1)
        self.assertNotIn("provider switch", log)
        self.assertNotIn("daemon restart", log)

    def test_renewing_other_login_keeps_current_session(self):
        self.interactive_login(["plus"], "expired")
        log = self.log.read_text()
        self.assertEqual(log.count("auth login -a codex --account-id auth-provider-Plus"), 1)
        self.assertEqual(log.count("provider quota --json -- provider-Plus"), 2)
        self.assertNotIn("provider switch", log)
        self.assertNotIn("daemon restart", log)


if __name__ == "__main__":
    unittest.main()
