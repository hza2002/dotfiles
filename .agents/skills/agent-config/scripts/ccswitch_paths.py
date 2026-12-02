"""Locate the SQLite database shared by the CC Switch CLI and desktop app."""
import json
import os
from pathlib import Path
import sys


def desktop_directory(home):
    if sys.platform == "darwin":
        base = home / "Library/Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", ""))
        if not base.is_absolute():
            base = home / ".local/share"
    store = base / "com.ccswitch.desktop/app_paths.json"
    default = home / ".cc-switch"
    try:
        config = json.loads(store.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default
    if not isinstance(config, dict):
        raise ValueError(f"无法识别 CC Switch 桌面端目录设置：{store}")
    raw = config.get("app_config_dir_override")
    if raw is None:
        return default
    if not isinstance(raw, str):
        raise ValueError(f"无法识别 CC Switch 桌面端目录设置：{store}")
    raw = raw.strip()
    if not raw:
        return default
    if raw == "~":
        path = home
    elif raw.startswith(("~/", "~\\")):
        path = home / raw[2:]
    else:
        path = Path(raw)
    if not path.is_absolute():
        raise RuntimeError("桌面端数据目录使用相对路径，无法从终端确认其位置。")
    return path if path.exists() else default


def shared_database():
    if os.environ.get("CC_SWITCH_TEST_HOME", "").strip():
        raise RuntimeError("请清除 CC_SWITCH_TEST_HOME 后再检查这台机器的共享数据库。")
    home = Path.home()
    raw = os.environ.get("CC_SWITCH_CONFIG_DIR", "")
    # Unlike the GUI, the CLI uses a nonblank override literally.
    cli = Path(raw) if raw.strip() else home / ".cc-switch"
    if not cli.is_absolute():
        raise RuntimeError("请为 CC_SWITCH_CONFIG_DIR 使用绝对路径，以便从任意工作目录访问同一个数据库。")
    if cli.resolve() != desktop_directory(home).resolve():
        raise RuntimeError("CLI 和桌面端的数据目录不同，无法验证共享数据库。")
    return cli.resolve() / "cc-switch.db"
