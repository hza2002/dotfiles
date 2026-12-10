"""Check the installed Stow links and the CC Switch prompt policy without repairing them."""
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

sys.dont_write_bytecode = True
from ccswitch_paths import shared_database

ROOT = Path(__file__).resolve().parents[4]
PACKAGE = ROOT / "agent-config"
SOURCE_ENTRY = "agent-config/.agents/AGENTS.md"
SOURCE = ROOT / SOURCE_ENTRY
ENTRIES = (
    ".agents/AGENTS.md",
    ".claude/CLAUDE.md",
    ".codex/AGENTS.md",
    ".gemini/AGENTS.md",
    ".pi/agent/AGENTS.md",
)


def check_links():
    problems = []
    if SOURCE.is_symlink() or not SOURCE.is_file():
        problems.append(f"缺少仓库指令源文件：{SOURCE}")
    for entry in ENTRIES:
        link = Path.home() / entry
        try:
            expected = os.path.relpath(PACKAGE / entry, link.parent.resolve(strict=True))
            if not link.is_symlink():
                problems.append(f"{link} 缺失或已被普通文件替换")
            elif os.readlink(link) != expected:
                problems.append(f"{link} 的第一跳应为 {expected}")
            elif link.resolve(strict=True) != SOURCE:
                problems.append(f"{link} 未解析到 {SOURCE}")
        except (OSError, RuntimeError) as exc:
            problems.append(f"{link} 无法解析：{exc}")
    return problems


def check_source():
    if SOURCE.is_symlink() or not SOURCE.is_file():
        return []
    committed = subprocess.run(
        ["git", "cat-file", "blob", f"HEAD:{SOURCE_ENTRY}"],
        cwd=ROOT, capture_output=True, check=True,
    ).stdout
    staged = subprocess.run(
        ["git", "diff", "--cached", "--quiet", "--no-ext-diff", "--no-textconv",
         "HEAD", "--", SOURCE_ENTRY],
        cwd=ROOT, capture_output=True,
    )
    if staged.returncode not in (0, 1):
        staged.check_returncode()
    if SOURCE.read_bytes() == committed and staged.returncode == 0:
        return []
    return [
        "指令源文件与 HEAD 有差异，正常编辑待审也会触发。"
        f"请核对 git diff HEAD -- {SOURCE_ENTRY} 与"
        f" git diff --cached HEAD -- {SOURCE_ENTRY}。"
    ]


def check_prompts():
    path = shared_database()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute("""
            SELECT app_type, COUNT(*), COUNT(CASE WHEN enabled = 0 THEN 1 END)
            FROM prompts WHERE app_type IN ('claude', 'codex', 'kimi', 'pi') GROUP BY app_type
        """).fetchall()
    state = {app: (count, inactive) for app, count, inactive in rows}
    problems = []
    count, inactive = state.get("codex", (0, 0))
    if (count, inactive) != (1, 1):
        problems.append(f"Codex 预设 {count} 条，其中停用 {inactive} 条；应仅保留 1 条停用预设")
    for app, label in (("claude", "Claude"), ("kimi", "Kimi"), ("pi", "Pi")):
        if app in state:
            problems.append(f"{label} 预设 {state[app][0]} 条；本机策略要求为 0 条")
    return problems


if __name__ == "__main__":
    problems = check_links()
    try:
        problems.extend(check_source())
    except (OSError, subprocess.SubprocessError) as exc:
        problems.append(f"无法与 Git HEAD 核对指令源文件：{exc}")
    try:
        problems.extend(check_prompts())
    except (OSError, RuntimeError, ValueError, sqlite3.Error) as exc:
        problems.append(f"无法验证 CC Switch 提示词状态：{exc}")
    if problems:
        for message in problems:
            print(message, file=sys.stderr)
        sys.exit(1)
    print(f"{len(ENTRIES)} 条 Stow 指令链接正常，指令源文件与 HEAD 一致。"
          "Codex 仅有 1 条停用预设，Claude、Kimi 和 Pi 预设为空。")
