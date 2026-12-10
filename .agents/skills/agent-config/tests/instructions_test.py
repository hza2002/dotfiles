"""Exercise live instruction and prompt safeguards in a disposable Stow home."""
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
ROOT = SKILL.parents[2]
SCRIPT = SKILL / "scripts/check-instructions.py"
SOURCE_ENTRY = "agent-config/.agents/AGENTS.md"
SAFEGUARDS = [("codex", 0)]
LINKS = (
    ".agents/AGENTS.md",
    ".claude/CLAUDE.md",
    ".codex/AGENTS.md",
    ".gemini/AGENTS.md",
    ".pi/agent/AGENTS.md",
)


class InstructionChecks(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        base = Path(temporary.name)
        self.home = base / "home"
        self.home.mkdir()
        self.repo = base / "repo"
        shutil.copytree(ROOT / "agent-config", self.repo / "agent-config", symlinks=True)
        self.script = self.repo / SCRIPT.relative_to(ROOT)
        self.script.parent.mkdir(parents=True)
        for script in (SCRIPT, SCRIPT.with_name("ccswitch_paths.py")):
            shutil.copyfile(script, self.script.parent / script.name)
        self.source = self.repo / SOURCE_ENTRY
        self.env = {
            "HOME": str(self.home), "PATH": os.environ.get("PATH", os.defpath),
            "GIT_CONFIG_NOSYSTEM": "1",
        }
        self.git("init", "--quiet")
        self.git("add", "agent-config")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "commit", "--quiet", "-m", "Instruction baseline")
        subprocess.run(
            ["stow", "--no-folding", "--target", str(self.home), "agent-config"],
            cwd=self.repo, env=self.env, check=True, capture_output=True, text=True,
        )
        self.db = self.home / ".cc-switch/cc-switch.db"
        self.db.parent.mkdir()
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("CREATE TABLE prompts (app_type TEXT NOT NULL, enabled INTEGER NOT NULL)")
            db.commit()
        self.set_prompts(SAFEGUARDS)

    def git(self, *args):
        subprocess.run(
            ["git", *args], cwd=self.repo, env=self.env,
            check=True, capture_output=True, text=True,
        )

    def set_prompts(self, rows):
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("DELETE FROM prompts")
            db.executemany("INSERT INTO prompts VALUES (?, ?)", rows)
            db.commit()

    def run_check(self):
        original_db = self.db.read_bytes() if self.db.exists() else None
        result = subprocess.run(
            [sys.executable, str(self.script)], cwd=self.repo, env=self.env,
            capture_output=True, text=True, timeout=10,
        )
        if original_db is None:
            self.assertFalse(self.db.exists(), "checker created a missing database")
        else:
            self.assertEqual(self.db.read_bytes(), original_db, "checker rewrote the database")
        return result

    def assert_findings(self, expected):
        result = self.run_check()
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(expected, result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_accepts_stow_links_and_single_inactive_codex_prompt(self):
        self.set_prompts([*SAFEGUARDS, ("gemini", 1)])
        for path in LINKS:
            with self.subTest(path=path):
                link = self.home / path
                self.assertTrue(link.is_symlink())
                self.assertEqual(link.resolve(), self.source.resolve())
        result = self.run_check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_rejects_direct_source_link_that_bypasses_stow(self):
        link = self.home / ".codex/AGENTS.md"
        link.unlink()
        link.symlink_to(self.source)
        self.assertEqual(link.resolve(), self.source.resolve())
        self.assert_findings("的第一跳应为")

    def test_rejects_regular_file_with_same_bytes(self):
        link = self.home / ".claude/CLAUDE.md"
        link.unlink()
        link.write_bytes(self.source.read_bytes())
        self.assert_findings("缺失或已被普通文件替换")

    def test_rejects_missing_active_or_extra_prompt_presets(self):
        for rows, expected in (
            ([], "Codex 预设 0 条"),
            ([("codex", 1)], "Codex 预设 1 条，其中停用 0 条"),
            (SAFEGUARDS * 2, "Codex 预设 2 条，其中停用 2 条"),
            ([*SAFEGUARDS, ("claude", 0)], "Claude 预设 1 条"),
            ([*SAFEGUARDS, ("kimi", 0)], "Kimi 预设 1 条"),
            ([*SAFEGUARDS, ("pi", 0)], "Pi 预设 1 条"),
        ):
            with self.subTest(rows=rows):
                self.set_prompts(rows)
                self.assert_findings(expected)

    def test_reports_missing_database_without_creating_it(self):
        self.db.unlink()
        self.assert_findings("无法验证 CC Switch 提示词状态")

    def test_detects_source_edit_through_the_pi_link(self):
        link = self.home / ".pi/agent/AGENTS.md"
        link.write_text("edited prompt\n")
        self.assertTrue(link.is_symlink())
        self.assert_findings(f"git diff HEAD -- {SOURCE_ENTRY}")
        self.assertEqual(self.source.read_text(), "edited prompt\n")

    def test_detects_staged_edit_even_when_worktree_matches_head(self):
        committed = self.source.read_bytes()
        self.source.write_text("staged prompt\n")
        self.git("add", "--", SOURCE_ENTRY)
        self.source.write_bytes(committed)
        self.assert_findings(f"git diff --cached HEAD -- {SOURCE_ENTRY}")


if __name__ == "__main__":
    unittest.main()
