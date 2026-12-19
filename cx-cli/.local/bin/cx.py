#!/usr/bin/env python3
"""Query Codex quotas and switch CC Switch providers."""
import fcntl
import hashlib
import json
import math
import os
import re
import shlex
import sqlite3
import stat
import subprocess
import sys
import termios
import time
import tty
import unicodedata
from contextlib import ExitStack, closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import NamedTuple

PROVIDER = ["cc-switch", "--app", "codex", "provider"]
RESTART = ["codex", "app-server", "daemon", "restart"]
USAGE = """用法：
  cx [账号]             实时查询额度，默认逐个查询全部账号
  cx current            查看当前账号
  cx use <账号>         切换账号并重启 app-server

账号可用 CC Switch 供应商名、去掉 OpenAI 前缀的简称或 id:<供应商 ID>。
查询和切换前请关闭 CC Switch 图形界面。
诊断日志：~/.local/state/cx/events-*.jsonl"""


RETENTION_DAYS = 14
MAX_FILE_BYTES = 1024 * 1024
JOURNAL_NAME = re.compile(r"events-(\d{4}-\d{2}-\d{2})(?:\.previous)?\.jsonl")
RESTART_PENDING = "app-server-restart.pending"

_directory = None


def prune_journal(directory_fd):
    cutoff = (datetime.now(timezone.utc).date() - timedelta(days=RETENTION_DAYS - 1)).isoformat()
    for name in os.listdir(directory_fd):
        match = JOURNAL_NAME.fullmatch(name)
        if match and match[1] < cutoff:
            os.unlink(name, dir_fd=directory_fd)


def write_event(action, **fields):
    """Append a diagnostic using only caller-provided, vetted fields."""
    if _directory is None:
        return
    now = datetime.now(timezone.utc)
    stem = f"events-{now.date()}"
    name = stem + ".jsonl"
    record = json.dumps(
        {**fields, "time": now.isoformat(timespec="milliseconds"), "event": action, "pid": os.getpid()},
        ensure_ascii=True,
        separators=(",", ":"),
    ).encode("ascii") + b"\n"
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(name, flags, 0o600, dir_fd=_directory), "ab") as log:
        info = os.fstat(log.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or info.st_nlink != 1 or stat.S_IMODE(info.st_mode) != 0o600):
            raise PermissionError("cx journal file must be private and owned by the user")
        if info.st_size + len(record) <= MAX_FILE_BYTES:
            log.write(record)
            return
    os.replace(name, stem + ".previous.jsonl", src_dir_fd=_directory, dst_dir_fd=_directory)
    with os.fdopen(os.open(name, flags | os.O_EXCL, 0o600, dir_fd=_directory), "ab") as log:
        log.write(record)


_journal_failed = False
_lock_fd = None


def event(action, **fields):
    global _journal_failed
    if not _journal_failed:
        try:
            write_event(action, **fields)
        except OSError:
            _journal_failed = True
            diagnostic("cx: 本次诊断日志写入失败", 33)


def child_lock(args):
    # A surviving cc-switch writer must retain the lock if cx is killed.
    return (_lock_fd,) if args[0] == "cc-switch" and _lock_fd is not None else ()


def color(text, code, stream=sys.stdout):
    if stream.isatty() and "NO_COLOR" not in os.environ and os.getenv("TERM") != "dumb":
        return f"\033[{code}m{text}\033[0m"
    return text


def diagnostic(text, code=31):
    print(color(text, code, sys.stderr), file=sys.stderr)


def display_width(text):
    return sum(2 if unicodedata.east_asian_width(c) in ("W", "F") else 1 for c in text)


def cell(value, width, right=True):
    text = str(value)
    used = display_width(text)
    padding = " " * (width - used)
    return padding + text if right else text + padding


# Remaining quota colors from tmux-agent-sidebar, ordered by lower bound.
QUOTA_COLORS = (
    (80, "184;187;38"), (60, "142;192;124"), (40, "250;189;47"),
    (20, "231;138;78"), (0, "251;73;52"),
)


def percentage(used, width):
    if used is None:
        return cell("—", width)
    remaining = math.floor(max(0, min(100, 100 - used)) + 0.5)
    rgb = next(rgb for threshold, rgb in QUOTA_COLORS if remaining >= threshold)
    return color(cell(f"{remaining}%", width), f"1;38;2;{rgb}")


def countdown(reset, now):
    if not reset:
        return "—"
    end = datetime.fromisoformat(reset.replace("Z", "+00:00")).timestamp()
    minutes = math.ceil((end - now) / 60)
    if minutes <= 0:
        return "现在"
    if minutes < 60:
        return f"{minutes}m"
    hours, minutes = divmod(minutes, 60)
    if hours < 24:
        return f"{hours}h" + (f"{minutes}m" if minutes else "")
    days, hours = divmod(hours, 24)
    return f"{days}d" + (f"{hours}h" if hours else "")


class Failure(Exception):
    pass


def capture(args):
    return subprocess.run(args, capture_output=True, text=True, pass_fds=child_lock(args))


class Account(NamedTuple):
    id: str
    name: str
    managed: bool
    selector: str = ""

    @property
    def alias(self):
        return re.sub(r"^openai\s+", "", self.name.strip(), flags=re.I).casefold() or self.id

    @property
    def log_id(self):
        return hashlib.sha256(self.id.encode()).hexdigest()[:10]


def matches(accounts, key):
    if key.startswith("id:"):
        return [a for a in accounts if a.id == key[3:]]
    return [a for a in accounts if key == a.id or key.casefold() in (a.name.casefold(), a.alias)]


def selector(accounts, account):
    key = account.alias
    if (key in {"use", "all", "current", "help", "-h", "--help"} or key.startswith("id:")
            or len(matches(accounts, key)) != 1):
        return "id:" + account.id
    return key


def providers():
    """Read only provider metadata. 'provider list' has no JSON or account bindings."""
    override = os.getenv("CC_SWITCH_CONFIG_DIR", "")
    home = Path(os.getenv("CC_SWITCH_TEST_HOME") or Path.home())
    root = Path(override) if override.strip() else home / ".cc-switch"
    try:
        prefs = root / "settings.json"
        local = json.loads(prefs.read_text()).get("currentProviderCodex") if prefs.exists() else None
        uri = (root / "cc-switch.db").absolute().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            rows = db.execute("""
                SELECT id, name, is_current, category = 'official',
                       json_extract(meta, '$.providerType') = 'codex_oauth'
                       AND json_extract(meta, '$.authBinding.source') = 'managed_account'
                       AND json_extract(meta, '$.authBinding.authProvider') = 'codex_oauth'
                       AND length(json_extract(meta, '$.authBinding.accountId')) > 0,
                       json_extract(meta, '$.usage_script.enabled') = 1
                       AND json_extract(meta, '$.usage_script.templateType') = 'official_subscription'
                FROM (
                    -- Keep every ID for current-provider lookup. Bad metadata
                    -- must not disable unrelated accounts or authorize a switch.
                    SELECT id, name, is_current, category, sort_index, created_at,
                           CASE WHEN json_valid(meta) THEN meta END AS meta
                    FROM providers WHERE app_type = 'codex'
                )
                ORDER BY COALESCE(sort_index, 999999), created_at, id
            """).fetchall()
    except (sqlite3.Error, OSError, ValueError, AttributeError) as exc:
        raise Failure(f"无法读取 CC Switch 账号配置（{exc}）") from exc
    current = local if any(r[0] == local for r in rows) else next((r[0] for r in rows if r[2]), None)
    # A native subscription reads the live login, regardless of the card queried.
    accounts = [
        Account(pid, name, bool(managed))
        for pid, name, _, official, managed, native in rows
        if official and (managed or (pid == current and native))
    ]
    return [a._replace(selector=selector(accounts, a)) for a in accounts], current


def gui_closed(action):
    args = ["-f", r"CC Switch[.]app"] if sys.platform == "darwin" else ["-x", "cc-switch"]
    result = capture(["pgrep", *args])
    if result.returncode != 1:
        event("gui_check", outcome="running" if result.returncode == 0 else "failed")
    if result.returncode == 0:
        raise Failure("请先关闭 CC Switch 图形界面，再" + action)
    if result.returncode != 1:
        raise Failure(result.stderr.strip() or "无法确认 CC Switch 图形界面是否已关闭")


def run_visible(args, action, account=None):
    # Keep interactive device login attached to stdin and send its UI to stderr.
    event(action, outcome="started", account=account)
    result = subprocess.run(args, stdout=sys.stderr, pass_fds=child_lock(args))
    event(action, returncode=result.returncode, account=account)
    return result.returncode == 0


class SwitchFailure(Failure):
    def __init__(self, message, switched):
        super().__init__(message)
        self.switched = switched


def restart_server(context, account):
    retry = f"运行 cx use {shlex.quote(account.selector)} 重试"
    try:
        if run_visible(RESTART, "restart"):
            try:
                os.unlink(RESTART_PENDING, dir_fd=_directory)
            except FileNotFoundError:
                pass
            except OSError as exc:
                raise Failure(f"app-server 已重启，但无法清除待重启标记（{exc}）。{retry}。") from exc
            return
    except OSError as exc:
        diagnostic(f"cx: {exc}")
    raise Failure(f"{context}，但 app-server 重启失败（{' '.join(RESTART)}）。{retry}。")


def mark_restart_pending():
    # Record intent before changing settings so an interrupted cx can recover.
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    try:
        os.close(os.open(RESTART_PENDING, flags, 0o600, dir_fd=_directory))
    except FileExistsError:
        pass


def restart_pending():
    try:
        os.stat(RESTART_PENDING, dir_fd=_directory, follow_symlinks=False)
    except FileNotFoundError:
        return False
    return True


def restart_after_switch(account):
    name = account.name
    try:
        restart_server(f"已切换到 {name}", account)
    except Failure as exc:
        raise SwitchFailure(str(exc), switched=True) from exc
    print(f"已切换到 {name}，app-server 已重启")


def switch(account):
    gui_closed("切换服务商")
    mark_restart_pending()
    if not run_visible(PROVIDER + ["switch", "--", account.id], "switch", account.log_id):
        raise SwitchFailure("切换服务商失败：" + account.name, switched=False)
    restart_after_switch(account)


def quota(account):
    start = time.monotonic()
    fields = {"account": account.log_id}
    event("quota", **fields, outcome="started")
    outcome = "query_failed"
    try:
        gui_closed("查询额度")
        result = capture(PROVIDER + ["quota", "--json", "--", account.id])
        fields["returncode"] = result.returncode
        outcome = "invalid_response"
        data = parse_quota(result, account.name)
        reason = error(data)
        if not reason:
            outcome = "ok"
        elif data["status"] == "login_expired":
            outcome = "login_expired"
        elif reason.startswith("Codex OAuth access token expired or rejected."):
            outcome = "access_rejected"
        elif "网络错误" in reason or "network error" in reason.lower() or "timeout" in reason.lower():
            outcome = "network_error"
        else:
            outcome = "query_failed"
        return data
    finally:
        event("quota", **fields, outcome=outcome, duration_ms=int((time.monotonic() - start) * 1000))


def parse_quota(result, name):
    try:
        data = json.loads(result.stdout)
    except ValueError:
        if result.returncode:
            raise Failure(result.stderr.strip() or f"查询 {name} 额度失败")
        raise Failure("无法解析额度响应")
    if not isinstance(data, dict) or not isinstance(data.get("status"), str):
        raise Failure("无法解析额度响应")
    if result.returncode and data["status"] == "ok":
        raise Failure(result.stderr.strip() or f"查询 {name} 额度失败")
    if data["status"] == "ok":
        info = (data.get("result") or {}).get("quota")
        if not isinstance(info, dict) or not isinstance(info.get("success"), bool):
            raise Failure("无法验证额度响应")
    # CC Switch 5.11.4 also maps transport and storage failures to login_expired.
    if (data["status"] == "login_expired"
            and error(data) != "Codex OAuth token unavailable: Refresh Token 失效或已过期"):
        data["status"] = "query_failed"
    return data


def error(data):
    info = (data.get("result") or {}).get("quota") or {}
    if data["status"] != "ok" or info.get("success") is False:
        return " ".join(str(data.get("error") or info.get("error") or "额度查询失败").split())
    return None


def stamp(value, fmt):
    if not value:
        return "—"
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone().strftime(fmt)


def values(data, now):
    info = data["result"]["quota"]
    tiers = {tier["name"]: tier for tier in info.get("tiers") or []}
    fields = []
    for key, width in (("five_hour", 9), ("seven_day", 7)):
        tier = tiers.get(key, {})
        fields.append(percentage(tier.get("utilization"), width))
        fields.append(cell(countdown(tier.get("resetsAt"), now), 6))
    credits = info.get("resetCredits") or {}
    return (*fields, credits.get("availableCount") or 0)


def footer():
    print(f"查询于 {datetime.now():%H:%M:%S} · 本地时间")


def summary(accounts, current):
    width = max(8, 2 + max(display_width(a.selector) for a in accounts))
    failures = []
    print(cell("  账号", width, False), "5小时剩余", "距重置", "7天剩余", "距重置", "重置额度", sep="  ")
    now = time.time()
    for account in accounts:
        key = account.selector
        active = account.id == current
        label = cell(("* " if active else "  ") + key, width, False)
        expired = False
        try:
            data = quota(account)
            if error(data):
                expired = data["status"] == "login_expired"
                raise Failure()
            h5, reset5, d7, reset7, count = values(data, now)
            line = "  ".join((h5, reset5, d7, reset7, cell(count, 8)))
        except (Failure, ValueError, KeyError, TypeError, AttributeError) as exc:
            if not isinstance(exc, Failure):
                event("render", account=account.log_id, outcome="invalid_response")
            line = color("登录已过期", 33) if expired else color("查询失败", 31)
            failures.append((key, expired and account.managed))
        print(color(label, 36) if active else label, line, sep="  ")
    print()
    footer()
    for key, expired in failures:
        action = "重新登录" if expired else "查看错误详情"
        print(f"运行 cx {shlex.quote(key)} 可{action}。")
    return int(bool(failures))


def confirm(name):
    fd = sys.stdin.fileno()
    saved = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        print(f"现在重新登录 {name} 吗？ [y/N] ", file=sys.stderr, end="", flush=True)
        return os.read(fd, 1).lower() == b"y"
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, saved)
        print(file=sys.stderr)


def relogin(account, data, *, active):
    if not account.managed:
        return None
    kind = (data.get("target") or {}).get("kind") or {}
    account_id = kind.get("account_id")
    if data["status"] != "login_expired" or not isinstance(account_id, str) or not account_id.strip():
        return None
    login = ["cc-switch", "auth", "login", "-a", "codex", "--account-id", account_id]
    if not sys.stdin.isatty():
        raise Failure(f"请在交互终端运行 cx {shlex.quote(account.selector)} 重新登录")
    gui_closed("重新登录")
    if not confirm(account.name):
        event("login", account=account.log_id, outcome="declined")
        return None
    gui_closed("重新登录")
    if active:
        mark_restart_pending()
    if not run_visible(login, "login", account.log_id):
        raise Failure("重新登录失败")
    data = quota(account)
    verification = error(data)
    if verification:
        diagnostic("cx: " + verification)
        raise Failure("重新登录已完成，但额度复查失败")
    return data


def detail(account, active):
    name = account.name
    data = quota(account)
    reason = error(data)
    if reason:
        diagnostic("cx: " + reason, 33 if data["status"] == "login_expired" else 31)
        data = relogin(account, data, active=active)
        if data is None:
            return 1
    h5, reset5, d7, reset7, count = values(data, time.time())
    print(color(name + " [当前账号]", 36) if active else name)
    print(f"  5小时剩余{h5}  距重置 {reset5}\n  7天剩余    {d7}  距重置 {reset7}\n  重置额度  {count}")
    credits = data["result"]["quota"].get("resetCredits") or {}
    for credit in credits.get("credits") or []:
        print(f"    - {credit['title']}，到期时间 {stamp(credit.get('expiresAt'), '%Y-%m-%d %H:%M')}")
    if reason and active:
        restart_server("重新登录已验证", account)
        print("app-server 已使用新登录凭据重启")
    footer()
    return 0


def main(args):
    global _lock_fd, _directory, _journal_failed
    if args in (["help"], ["--help"], ["-h"]):
        print(USAGE)
        return 0
    # Each cc-switch quota subprocess may refresh and rewrite the whole account store.
    lock_dir = Path.home() / ".local/state/cx"
    lock_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    started = time.monotonic()
    with ExitStack() as stack:
        directory = os.open(lock_dir, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        stack.callback(os.close, directory)
        if os.fstat(directory).st_uid != os.getuid():
            raise Failure("cx 状态目录的所有者异常")
        os.fchmod(directory, 0o700)
        flags = os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK
        # Concurrent openat(O_CREAT | O_NOFOLLOW) can spuriously fail on macOS.
        try:
            lock_fd = os.open("operation.lock", flags | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=directory)
        except FileExistsError:
            lock_fd = os.open("operation.lock", flags, dir_fd=directory)
        lock = stack.enter_context(os.fdopen(lock_fd, "r+"))
        info = os.fstat(lock.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1:
            raise Failure("cx 锁文件异常")
        os.fchmod(lock.fileno(), 0o600)
        fcntl.flock(lock, fcntl.LOCK_EX)
        _lock_fd = lock.fileno()
        _directory = directory
        _journal_failed = False
        try:
            prune_journal(directory)
        except OSError:
            _journal_failed = True
            diagnostic("cx: 本次诊断日志不可用", 33)
        command = args[0].lower() if args else "all"
        if command not in ("all", "current", "use"):
            command = "detail"
        event("command", command=command, outcome="started",
              wait_ms=int((time.monotonic() - started) * 1000))
        code = 1
        try:
            code = run(args)
            return code
        except KeyboardInterrupt:
            code = 130
            raise
        finally:
            event("command", command=command, returncode=code)
            _lock_fd = None
            _directory = None


def run(args):
    switching = args[:1] == ["use"]
    if switching:
        args = args[1:]
    if len(args) > 1 or (switching and not args):
        print(USAGE, file=sys.stderr)
        return 64

    accounts, current = providers()
    active = next((a for a in accounts if a.id == current), None)
    event("current", account=active.log_id if active else "other")
    key = args[0] if args else "all"
    if not switching and key == "current":
        label = active.name if active else "未选中可用的官方账号"
        if active and active.selector != active.name:
            label += f" ({active.selector})"
        print(f"当前账号：{color(label, 36)}")
        print("可选账号：" + " ".join(shlex.quote(a.selector) for a in accounts))
        return 0
    if not accounts:
        raise Failure("请在 CC Switch 中绑定 Codex 官方账号，或为当前原生登录启用官方订阅用量查询")
    if not switching and key == "all":
        return summary(accounts, current)
    found = matches(accounts, key)
    if len(found) != 1:
        if found:
            diagnostic("cx: 账号重名，请指定供应商 ID：" + " ".join(shlex.quote("id:" + a.id) for a in found))
        else:
            diagnostic("cx: 未知账号，请用 cx current 查看可选账号")
        return 64

    account = found[0]
    active = account.id == current
    if not switching:
        try:
            return detail(account, active)
        except (ValueError, KeyError, TypeError, AttributeError):
            event("render", account=account.log_id, outcome="invalid_response")
            raise
    if active and not restart_pending():
        print(f"当前已是 {account.name}，无需重启 app-server")
        return 0
    try:
        if active:
            gui_closed("重试重启 app-server")
            restart_after_switch(account)
        else:
            switch(account)
    except SwitchFailure as exc:
        diagnostic(f"cx: {exc}")
        data = quota(account)
        if data["status"] != "login_expired":
            reason = error(data)
            if reason:
                diagnostic("cx: " + reason)
            return 1
        diagnostic("cx: 目标账号登录已过期", 33)
        if relogin(account, data, active=exc.switched) is None:
            return 1
        if exc.switched:
            restart_server("重新登录已验证", account)
            print("app-server 已使用新登录凭据重启")
        else:
            switch(account)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (Failure, OSError) as exc:
        message = f"找不到命令 {exc.filename}" if isinstance(exc, FileNotFoundError) else str(exc)
        diagnostic(f"cx: {message}")
    except (KeyError, ValueError, AttributeError, TypeError):
        diagnostic("cx: 无法解析额度响应")
    except KeyboardInterrupt:
        sys.exit(130)
    sys.exit(1)
