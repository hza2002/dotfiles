#!/usr/bin/env python3
"""Query Codex quotas and switch CC Switch providers."""
import asyncio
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
from typing import NamedTuple, Optional

# Resolve Stow links so a checkout and its installed command use the same reader.
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib/cx"))
from quotas import QuotaError, cc_quota, current_quota, invalid, mismatch

PROVIDER = ["cc-switch", "--app", "codex", "provider"]
RESTART = ["codex", "app-server", "daemon", "restart"]
USAGE = """用法：
  cx [账号]             实时查询额度，默认查询全部账号
  cx current            查看当前账号
  cx use <账号>         切换账号并重启 app-server

账号可用 CC Switch 供应商名、去掉 OpenAI 前缀的简称或 id:<供应商 ID>。
当前托管账号由 Codex 查询，其余账号由 CC Switch 查询。
查询和切换前请关闭 CC Switch 图形界面。
诊断日志：~/.local/state/cx/events-*.jsonl"""


RETENTION_DAYS = 14
MAX_FILE_BYTES = 1024 * 1024
JOURNAL_NAME = re.compile(r"events-(\d{4}-\d{2}-\d{2})(?:\.previous)?\.jsonl")
RESTART_PENDING = re.compile(r"app-server-restart(?:\.[0-9a-f]{64})?\.pending")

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


def writer_fds():
    # A surviving credential writer must retain the lock if cx is killed.
    # Do not pass it to the shared daemon, which can outlive the command.
    return (_lock_fd,) if _lock_fd is not None else ()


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
    if reset is None:
        return "—"
    minutes = math.ceil((reset - now) / 60)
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


def capture(args, timeout=5):
    try:
        return subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, timeout=timeout,
                              pass_fds=writer_fds() if args[0] == "cc-switch" else ())
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError(f"{args[0]} 执行超时") from exc


class Account(NamedTuple):
    id: str
    name: str
    binding: Optional[str]
    selector: str = ""

    @property
    def managed(self):
        return self.binding is not None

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


def cc_root():
    override = os.getenv("CC_SWITCH_CONFIG_DIR", "")
    home = Path(os.getenv("CC_SWITCH_TEST_HOME") or Path.home())
    return Path(override) if override.strip() else home / ".cc-switch"


def preferences():
    path = cc_root() / "settings.json"
    return json.loads(path.read_bytes()) if path.exists() else {}


def providers():
    """Read only provider metadata. 'provider list' has no JSON or account bindings."""
    root = cc_root()
    try:
        local = preferences().get("currentProviderCodex")
        uri = (root / "cc-switch.db").absolute().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            rows = db.execute("""
                SELECT id, name, is_current, category = 'official',
                       CASE WHEN json_extract(meta, '$.providerType') = 'codex_oauth'
                            AND json_extract(meta, '$.authBinding.source') = 'managed_account'
                            AND json_extract(meta, '$.authBinding.authProvider') = 'codex_oauth'
                            AND json_type(meta, '$.authBinding.accountId') = 'text'
                            THEN json_extract(meta, '$.authBinding.accountId')
                       END,
                       coalesce(json_extract(meta, '$.providerType'), '') != 'codex_oauth'
                       AND json_extract(meta, '$.usage_script.enabled') = 1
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
        Account(pid, name, binding)
        for pid, name, _, official, binding, native in rows
        if official and (binding or (pid == current and native))
        and all(isinstance(x, str) and x.strip() and x.isprintable() for x in (pid, name))
        and (binding is None or (binding.isprintable() and binding == binding.strip()
                                 and not binding.startswith("-")))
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
        raise Failure("无法确认 CC Switch 图形界面是否已关闭")


def run_visible(args, action, account=None):
    # Keep interactive device login attached to stdin and send its UI to stderr.
    event(action, outcome="started", account=account)
    result = subprocess.run(args, stdout=sys.stderr,
                            pass_fds=writer_fds() if args[0] == "cc-switch" else ())
    event(action, returncode=result.returncode, account=account)
    return result.returncode == 0


def restart_marker(account):
    # A card may be rebound. Keep its identity out of the filename.
    identity = json.dumps([account.id, account.binding]).encode()
    return f"app-server-restart.{hashlib.sha256(identity).hexdigest()}.pending"


def finish_switch(account, *, switched):
    # A selected card alone does not establish ownership of the live login.
    if account.managed:
        active_marker(account)
    marker = restart_marker(account)
    entries = os.listdir(_directory)
    # A verified selection supersedes stale intents, including the old unscoped flag.
    for name in entries:
        if name != marker and RESTART_PENDING.fullmatch(name):
            os.unlink(name, dir_fd=_directory)
    if not switched:
        if marker not in entries:
            print(f"CC Switch 已选中 {account.name}，无需重启 app-server")
            return
        gui_closed("重试重启 app-server")

    retry = f"运行 cx use {shlex.quote(account.selector)} 重试"
    try:
        if run_visible(RESTART, "restart"):
            try:
                os.unlink(marker, dir_fd=_directory)
            except FileNotFoundError:
                pass
            except OSError as exc:
                raise Failure(f"app-server 已重启，但无法清除待重启标记（{exc}）。{retry}。") from exc
            print(f"已切换到 {account.name}，app-server 已重启")
            return
    except OSError as exc:
        diagnostic(f"cx: {exc}")
    raise Failure(f"已切换到 {account.name}，但 app-server 重启失败（{' '.join(RESTART)}）。{retry}。")


def switch(account):
    gui_closed("切换服务商")
    # Record intent before changing settings so an interrupted cx can recover.
    marker = restart_marker(account)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    try:
        os.close(os.open(marker, flags, 0o600, dir_fd=_directory))
    except FileExistsError:
        pass
    switched = run_visible(PROVIDER + ["switch", "--", account.id], "switch", account.log_id)
    cards, selected = providers()
    # A rejected switch must not force a restart of the unchanged account.
    if selected != account.id:
        os.unlink(marker, dir_fd=_directory)
    if not switched:
        raise Failure("切换服务商失败：" + account.name)
    if selected != account.id or account not in cards:
        raise Failure("无法确认切换结果，未重启 app-server。请用 cx current 检查")
    finish_switch(account, switched=True)


def live_marker():
    # This ownership marker contains account metadata, not login tokens.
    try:
        data = json.loads((cc_root() / "codex_managed_oauth_live_auth.json").read_bytes())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def active_marker(account):
    data = live_marker()
    if (data.get("version") != 3 or data.get("account_id") != account.binding
            or not all(isinstance(data.get(k), str) and data[k].strip()
                       for k in ("chatgpt_account_id", "user_identity"))):
        raise mismatch()
    return data


def codex_home():
    override = preferences().get("codexConfigDir")
    if isinstance(override, str) and override.strip():
        return Path(override).expanduser().absolute()
    home = Path(os.getenv("CC_SWITCH_TEST_HOME") or Path.home())
    return Path(os.getenv("CODEX_HOME") or home / ".codex").absolute()


def managed_login(account):
    # The account id is local to CC Switch. Workspace ids alone can be shared.
    result = capture(["cc-switch", "auth", "list", "-a", "codex", "--json"])
    if result.returncode:
        raise QuotaError("query_failed", "无法读取 CC Switch 账号列表")
    matches = [row for row in json.loads(result.stdout)
               if row.get("id") == account.binding and row.get("provider") == "codex_oauth"]
    if len(matches) != 1:
        raise QuotaError("account_missing", "找不到绑定的账号")
    # reauth_required describes the managed store. Codex verifies its own login.
    login = matches[0].get("login")
    if not isinstance(login, str) or not login.strip():
        raise mismatch()
    return login


def check_selection(account, active):
    cards, selected = providers()
    current = next((card for card in cards if card.id == selected), None)
    if account not in cards or (account == current) != active:
        raise mismatch()
    # A stale selection or a second card must not refresh the live login through CC Switch.
    if not active and ((current and account.binding == current.binding)
                       or account.binding == live_marker().get("account_id")):
        raise mismatch()


def quota(account, active, *, details=False):
    start = time.monotonic()
    native = active and account.managed
    fields = {"account": account.log_id, "source": "codex" if native else "cc-switch"}
    event("quota", **fields, outcome="started")
    outcome = "query_failed"
    try:
        gui_closed("查询额度")
        check_selection(account, active)
        if native:
            marker = active_marker(account)
            login = managed_login(account)
            result = asyncio.run(current_quota(
                marker["chatgpt_account_id"], login, details, codex_home(), writer_fds(),
            ))
            if marker != active_marker(account):
                raise mismatch()
        else:
            reply = capture(PROVIDER + ["quota", "--json", "--", account.id], timeout=60)
            fields["returncode"] = reply.returncode
            if reply.returncode:
                raise QuotaError("query_failed", "CC Switch 查询失败")
            result = cc_quota(json.loads(reply.stdout), account.id, account.binding)
        check_selection(account, active)
        outcome = "ok"
        return result
    except QuotaError as exc:
        outcome = exc.code
        raise
    except (TimeoutError, asyncio.TimeoutError) as exc:
        outcome = "network_error"
        raise QuotaError(outcome, "查询超时") from exc
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError) as exc:
        outcome = "invalid_response"
        raise invalid() from exc
    except FileNotFoundError as exc:
        raise QuotaError(outcome, f"找不到命令 {exc.filename}") from exc
    except OSError as exc:
        raise QuotaError(outcome, "无法完成额度查询") from exc
    finally:
        event("quota", **fields, outcome=outcome, duration_ms=int((time.monotonic() - start) * 1000))


def values(data):
    now = time.time()
    fields = []
    for tier, width in ((data.five_hour, 9), (data.seven_day, 7)):
        fields.append(percentage(tier.used if tier else None, width))
        fields.append(cell(countdown(tier.reset if tier else None, now), 6))
    return (*fields, "—" if data.count is None else data.count)


def footer():
    print(f"查询于 {datetime.now():%H:%M:%S} · 本地时间")


def summary(accounts, active):
    width = max(8, 2 + max(display_width(a.selector) for a in accounts))
    print(cell("  账号", width, False), "5小时剩余", "距重置", "7天剩余", "距重置", "重置额度", sep="  ")
    failed = False
    retry = []
    results = {}
    for account in accounts:
        label = ("* " if account == active else "  ") + account.selector
        label = cell(label, width, False)
        # Two cards may point to one login. Never refresh the live login via its alias.
        key = account.binding
        if key not in results:
            source = active if active and active.binding == key else account
            try:
                h5, reset5, d7, reset7, count = values(quota(source, source == active))
                results[key] = "  ".join((h5, reset5, d7, reset7, cell(count, 8)))
            except (Failure, QuotaError) as exc:
                failed = True
                results[key] = color(str(exc), 33)
                if can_login(source, exc):
                    retry.append(shlex.quote(source.selector))
        print(color(label, 36) if account == active else label, results[key], sep="  ", flush=True)
    print()
    footer()
    for key in retry:
        print(f"运行 cx {key} 查看详情，必要时可确认重新登录。")
    return int(failed)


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


def can_login(account, error):
    return (account.managed and isinstance(error, QuotaError)
            and error.code in ("refresh_failed", "auth_unavailable"))


def relogin(account, active):
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise Failure(f"如需重新登录，请在交互终端运行 cx {shlex.quote(account.selector)}")
    gui_closed("重新登录")
    if active:
        diagnostic("重新登录当前账号将重启共享的 app-server，可能中断会话。", 33)
    if not confirm(account.name):
        event("login", account=account.log_id, outcome="declined")
        return False
    gui_closed("重新登录")
    # Never derive the login target from a quota response or stale prompt.
    check_selection(account, active)
    if active:
        active_marker(account)
    login = ["cc-switch", "auth", "login", "-a", "codex", "--account-id", account.binding]
    if not run_visible(login, "login", account.log_id):
        raise Failure("重新登录失败")
    check_selection(account, active)
    if active:
        # Targeted login updates the store. Selecting the same card publishes it to Codex.
        switch(account)
    return True


def detail(account, active):
    source = active if active and active.binding == account.binding else account
    try:
        data = quota(source, source == active, details=True)
    except QuotaError as exc:
        if not can_login(source, exc):
            raise
        diagnostic("cx: " + str(exc), 33)
        if not relogin(source, source == active):
            return 1
        try:
            data = quota(source, source == active, details=True)
        except (Failure, QuotaError) as verify:
            raise Failure(f"已完成登录，额度复查失败（{verify}）") from verify
    h5, reset5, d7, reset7, count = values(data)
    print(color(account.name + " [当前账号]", 36) if account == active else account.name)
    print(f"  5小时剩余{h5}  距重置 {reset5}\n  7天剩余    {d7}  距重置 {reset7}\n  重置额度  {count}")
    for title, expires in data.credits:
        stamp = datetime.fromtimestamp(expires).strftime("%Y-%m-%d %H:%M") if expires is not None else "—"
        print(f"    - {title}，到期时间 {stamp}")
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
        return summary(accounts, active)
    found = matches(accounts, key)
    if len(found) != 1:
        if found:
            diagnostic("cx: 账号重名，请指定供应商 ID：" + " ".join(shlex.quote("id:" + a.id) for a in found))
        else:
            diagnostic("cx: 未知账号，请用 cx current 查看可选账号")
        return 64

    account = found[0]
    if not switching:
        return detail(account, active)
    if account != active:
        switch(account)
    else:
        finish_switch(account, switched=False)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (Failure, QuotaError, OSError) as exc:
        message = f"找不到命令 {exc.filename}" if isinstance(exc, FileNotFoundError) else str(exc)
        diagnostic(f"cx: {message}")
    except (KeyError, ValueError, AttributeError, TypeError):
        diagnostic("cx: 无法解析额度响应")
    except KeyboardInterrupt:
        sys.exit(130)
    sys.exit(1)
