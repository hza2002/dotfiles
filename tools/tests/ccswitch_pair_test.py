"""Exercise the CC Switch transaction with a real database and fake Homebrew."""
import importlib.machinery
import importlib.util
import io
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing, redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[2] / ".agents/skills/agent-config/scripts/ccswitch-update-check"
sys.dont_write_bytecode = True
sys.path.insert(0, str(SCRIPT.parent))
loader = importlib.machinery.SourceFileLoader("ccswitch_checker", str(SCRIPT))
spec = importlib.util.spec_from_loader(loader.name, loader)
checker = importlib.util.module_from_spec(spec)
sys.modules[loader.name] = checker
loader.exec_module(checker)
import ccswitch_pair as releases
from ccswitch_paths import shared_database


class SharedDatabase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.default = self.home / ".cc-switch/cc-switch.db"
        env = patch.dict(os.environ, {"HOME": str(self.home)}, clear=True)
        env.start()
        self.addCleanup(env.stop)

    def set_gui_path(self, base, override):
        store = base / "com.ccswitch.desktop/app_paths.json"
        store.parent.mkdir(parents=True, exist_ok=True)
        store.write_text(json.dumps({"app_config_dir_override": override}))

    def test_uses_existing_gui_override_with_absolute_cli_override(self):
        custom = self.home / "custom"
        custom.mkdir()
        os.environ["CC_SWITCH_CONFIG_DIR"] = str(custom)
        os.environ["XDG_DATA_HOME"] = str(self.home / "xdg")
        for system, base in (("darwin", self.home / "Library/Application Support"),
                             ("linux", self.home / "xdg")):
            with self.subTest(system=system), patch.object(sys, "platform", system):
                self.set_gui_path(base, "  ~/custom  ")
                self.assertEqual(shared_database(), custom / "cc-switch.db")
                os.environ["CC_SWITCH_CONFIG_DIR"] = "~/custom"
                with self.assertRaises(RuntimeError):
                    shared_database()
                os.environ["CC_SWITCH_CONFIG_DIR"] = str(custom)

    def test_missing_gui_override_and_blank_cli_setting_use_default(self):
        with patch.object(sys, "platform", "darwin"):
            self.set_gui_path(self.home / "Library/Application Support", "~/missing")
            os.environ["CC_SWITCH_CONFIG_DIR"] = "  "
            self.assertEqual(shared_database(), self.default)

    def test_cannot_check_the_installed_pair_with_a_test_home(self):
        os.environ["CC_SWITCH_TEST_HOME"] = str(self.home / "other")
        with self.assertRaises(RuntimeError):
            shared_database()


def pair(version, schema):
    return {
        "schema": schema,
        **{
            role: {
                "version": version, "schema": schema,
                "url": f"https://example.invalid/{role}/{version}",
                "sha256": "a" * 64,
            }
            for role in ("cli", "gui")
        },
    }


class FakeBrew:
    def __init__(self):
        self.packages = {
            "cli": {"token": "cc-switch-cli", "version": "1.0.0", "pinned": True},
            "gui": {"token": "cc-switch", "version": "1.0.0", "pinned": True},
        }
        self.changes = []
        self.staged = set()
        self.fail_stage = False
        self.fail_install = None
        self.pin_has_no_effect = False

    def installed(self):
        return {role: record.copy() if record is not None else None
                for role, record in self.packages.items()}

    def stage(self, target, roles):
        if self.fail_stage:
            raise RuntimeError("failed to stage artifacts")
        specs = {role: f"fixture/pins/{role}@{target[role]['version']}" for role in roles}
        self.staged.update(specs.values())
        return specs

    def remove(self, role, token):
        self.check_token(role, token)
        if any(
            f"fixture/pins/{kind}@{version}" not in self.staged
            for kind in ("cli", "gui") for version in ("1.0.0", "2.0.0")
        ):
            raise AssertionError("package removed before target and rollback were staged")
        self.changes.append(("remove", role, token))
        self.packages[role] = None

    def install(self, role, spec):
        self.changes.append(("install", role, spec))
        name, version = spec.rsplit("/", 1)[1].split("@", 1)
        if name != role:
            raise AssertionError(f"wrong staged artifact for {role}: {spec}")
        if spec == self.fail_install:
            raise RuntimeError("failed to install artifact")
        self.packages[role] = {
            "token": spec, "version": version, "pinned": False,
        }

    def pin(self, role, token):
        self.check_token(role, token)
        self.changes.append(("pin", role, token))
        if not self.pin_has_no_effect:
            self.packages[role]["pinned"] = True

    def check_token(self, role, token):
        if token != self.packages[role]["token"]:
            raise AssertionError(f"incorrect installed token for {role}: {token}")


class PairUpgrade(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name).resolve()
        config = home / ".cc-switch"
        config.mkdir(mode=0o700)
        env = patch.dict(os.environ, {
            "HOME": str(home),
            "CC_SWITCH_CONFIG_DIR": str(config),
            "CC_SWITCH_TEST_HOME": "",
            "XDG_CACHE_HOME": str(home / ".cache"),
        })
        env.start()
        self.addCleanup(env.stop)
        self.db = config / "cc-switch.db"
        connection = sqlite3.connect(self.db)
        self.addCleanup(connection.close)
        self.assertEqual(connection.execute("pragma journal_mode = WAL").fetchone(), ("wal",))
        connection.execute("pragma user_version = 1")
        connection.execute("create table fixture (value)")
        connection.execute("insert into fixture values ('committed in WAL')")
        connection.commit()
        self.brew = FakeBrew()
        self.plan = {"installed": pair("1.0.0", 1), "target": pair("2.0.0", 2)}
        for name, replacement in (
            ("brew", self.brew),
            ("ensure_idle", lambda: None),
            ("verify_cli", lambda schema: None),
        ):
            mock = patch.object(checker, name, replacement)
            mock.start()
            self.addCleanup(mock.stop)

    def upgrade(self, confirm=lambda: True):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return checker.upgrade(self.plan, self.brew.installed(), self.db, confirm)

    def run_main(self, *args):
        latest = {f"latest_{role}": self.plan["target"][role] for role in ("cli", "gui")}
        with patch.object(sys, "argv", [str(SCRIPT), *args]), \
             patch.object(checker, "discover", return_value={**self.plan, **latest}):
            with patch.object(checker, "confirm_upgrade", return_value=False) as confirm, \
                 redirect_stdout(io.StringIO()) as output:
                checker.main()
        return confirm.call_count, output.getvalue()

    def assert_pair(self, version):
        for package in self.brew.installed().values():
            self.assertEqual(package["version"], version)
            self.assertTrue(package["pinned"])

    def test_backup_reads_committed_wal_and_is_private(self):
        backup_path = Path(checker.backup_database(self.db))
        self.assertEqual(backup_path.stat().st_mode & 0o777, 0o600)
        with closing(sqlite3.connect(backup_path)) as backup:
            self.assertEqual(backup.execute("pragma user_version").fetchone(), (1,))
            self.assertEqual(backup.execute("select value from fixture").fetchone(),
                             ("committed in WAL",))

    def test_decline_leaves_packages_untouched(self):
        self.upgrade(confirm=lambda: False)
        self.assertEqual(self.brew.changes, [])
        self.assert_pair("1.0.0")

    def test_success_leaves_both_target_packages_pinned(self):
        self.upgrade()
        self.assert_pair("2.0.0")
        with closing(sqlite3.connect(self.db)) as database:
            self.assertEqual(database.execute("pragma user_version").fetchone(), (1,))

    def test_same_version_repairs_pin_without_replacing_packages(self):
        self.plan["target"] = self.plan["installed"]
        self.brew.packages["gui"]["pinned"] = False
        self.upgrade()
        self.assert_pair("1.0.0")
        self.assertEqual(self.brew.changes, [("pin", "gui", "cc-switch")])

    def test_staging_failure_leaves_packages_untouched(self):
        self.brew.fail_stage = True
        with self.assertRaises(RuntimeError):
            self.upgrade()
        self.assertEqual(self.brew.changes, [])
        self.assert_pair("1.0.0")

    def test_running_app_leaves_packages_untouched(self):
        with patch.object(checker, "ensure_idle", side_effect=RuntimeError("app running")):
            with self.assertRaises(RuntimeError):
                self.upgrade()
        self.assertEqual(self.brew.changes, [])
        self.assert_pair("1.0.0")

    def test_second_install_failure_restores_the_original_pair(self):
        self.brew.fail_install = "fixture/pins/gui@2.0.0"
        with self.assertRaises(RuntimeError):
            self.upgrade()
        self.assert_pair("1.0.0")

    def test_detects_brew_state_change_during_confirmation(self):
        def confirm():
            self.brew.packages["cli"]["version"] = "1.0.1"
            return True

        with self.assertRaises(RuntimeError):
            self.upgrade(confirm)
        self.assertEqual(self.brew.changes, [])

    def test_changed_database_directory_during_confirmation_leaves_packages_untouched(self):
        def confirm():
            os.environ["CC_SWITCH_CONFIG_DIR"] = str(self.db.parent / "other")
            return True

        with self.assertRaises(RuntimeError):
            self.upgrade(confirm)
        self.assertEqual(self.brew.changes, [])

    def test_package_cannot_claim_success_if_pin_is_missing(self):
        self.brew.pin_has_no_effect = True
        with self.assertRaises(RuntimeError):
            self.upgrade()

    def test_cli_schema_verification_failure_restores_original_pair(self):
        def verify(schema):
            if schema == 2:
                raise RuntimeError("CLI schema did not match")

        with patch.object(checker, "verify_cli", side_effect=verify):
            with self.assertRaises(RuntimeError):
                self.upgrade()
        self.assert_pair("1.0.0")

    def test_default_and_upgrade_alias_ask_before_replacing_packages(self):
        for args in ((), ("--upgrade",)):
            with self.subTest(args=args):
                prompts, output = self.run_main(*args)
                self.assertEqual(prompts, 1)
                self.assertIn("已取消", output)
                self.assertEqual(self.brew.changes, [])

    def test_default_does_not_prompt_when_already_latest_and_pinned(self):
        self.plan["target"] = self.plan["installed"]
        prompts, output = self.run_main()
        self.assertEqual(prompts, 0)
        self.assertIn("已是最新兼容组合", output)
        self.assertEqual(self.brew.changes, [])

    def test_check_never_prompts_or_replaces_packages(self):
        prompts, output = self.run_main("--check")
        self.assertEqual(prompts, 0)
        self.assertIn("2.0.0", output)
        self.assertEqual(self.brew.changes, [])


class ReleaseSelection(unittest.TestCase):
    def discover(self, cli, gui, db=1):
        catalog = {releases.CLI: cli, releases.GUI: gui}

        def stable_releases(repo):
            rows = []
            for version in catalog[repo]:
                name = releases.asset_names(repo, version)[0]
                rows.append((version, [{
                    "name": name, "digest": "sha256:" + "a" * 64,
                    "browser_download_url": releases.asset_url(repo, version, name),
                }]))
            return rows

        def schema_for(repo, version):
            if not version:
                return None
            schema = catalog[repo][version]
            if isinstance(schema, Exception):
                raise schema
            return schema

        with patch.object(releases, "stable_releases", side_effect=stable_releases), \
             patch.object(releases, "schema_for", side_effect=schema_for):
            return releases.discover(db, "", "")["target"]

    def assert_target(self, target, cli, gui, schema):
        self.assertIsNotNone(target)
        self.assertEqual(
            (target["cli"]["version"], target["gui"]["version"], target["schema"]),
            (cli, gui, schema),
        )

    def test_selects_newest_historical_gui_with_matching_schema(self):
        target = self.discover(
            {"2.0.0": 2, "1.0.0": 1},
            {"2.5.0": 3, "2.4.0": 2, "2.3.0": 2},
        )
        self.assert_target(target, "2.0.0", "2.4.0", 2)

    def test_falls_back_when_latest_cli_has_no_compatible_gui(self):
        target = self.discover(
            {"3.0.0": 5, "2.0.0": 2},
            {"2.5.0": 3, "2.4.0": 2},
        )
        self.assert_target(target, "2.0.0", "2.4.0", 2)

    def test_no_match_when_schemas_differ_or_are_below_database(self):
        self.assertIsNone(self.discover({"2.0.0": 2}, {"3.0.0": 3}))
        self.assertIsNone(self.discover({"2.0.0": 2}, {"3.0.0": 2}, db=3))

    def test_schema_lookup_failure_is_not_treated_as_incompatibility(self):
        with self.assertRaisesRegex(ValueError, "Cannot verify"):
            self.discover(
                {"3.0.0": ValueError("Cannot verify schema"), "2.0.0": 2},
                {"2.0.0": 2},
            )


class HomebrewAdapter(unittest.TestCase):
    def test_formula_pin_must_match_the_installed_keg_revision(self):
        with patch.object(checker.brew, "brew", side_effect=[
            "cc-switch-cli 5.11.4_2",
            "cc-switch-cli 5.11.4_1",
            "",
            "",
            "cc-switch-cli 5.11.4_2",
        ]) as command:
            checker.brew.pin("cli", "homebrew/core/cc-switch-cli")
        self.assertEqual([call.args for call in command.call_args_list], [
            ("list", "--versions", "--formula"),
            ("list", "--pinned", "--formula", "--versions"),
            ("unpin", "--formula", "homebrew/core/cc-switch-cli"),
            ("pin", "--formula", "homebrew/core/cc-switch-cli"),
            ("list", "--pinned", "--formula", "--versions"),
        ])

    def test_cask_pin_of_the_installed_version_needs_no_change(self):
        with patch.object(checker.brew, "brew", side_effect=[
            "cc-switch@4.0.33 4.0.33",
            "cc-switch@4.0.33 4.0.33",
        ]) as command:
            checker.brew.pin("gui", "ghot/pins/cc-switch@4.0.33")
        self.assertEqual(command.call_count, 2)

    def test_reinstall_restores_trust_removed_by_uninstall(self):
        fixed = "ghot/ccswitch-5-11-4--4-0-33/cc-switch-cli"
        with patch.object(checker.brew, "brew", side_effect=['{"formulae":[]}', "", ""]) as command:
            checker.brew.install("cli", fixed)
        self.assertEqual([call.args for call in command.call_args_list], [
            ("trust", "--json=v1"),
            ("trust", "--formula", fixed),
            ("install", "--formula", fixed),
        ])


if __name__ == "__main__":
    unittest.main()
