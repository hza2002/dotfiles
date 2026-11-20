#!/usr/bin/env python3
"""Query Codex quotas and switch CC Switch providers."""
import json
import math
import os
import shlex
import subprocess
import sys
import termios
import time
import tty
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

ACCOUNTS = {key: "OpenAI " + key.title() for key in ("pro", "plus", "apple")}
PROVIDER = ["cc-switch", "--app", "codex", "provider"]
RESTART = ["codex", "app-server", "daemon", "restart"]
USAGE = """用法：
  cx [pro|plus|apple]   查询额度，默认显示全部账号
  cx current            查看当前账号
  cx use <账号>         切换账号并重启 app-server"""


def color(text, code, stream=sys.stdout):
    if stream.isatty() and "NO_COLOR" not in os.environ and os.getenv("TERM") != "dumb":
        return f"\033[{code}m{text}\033[0m"
    return text


def diagnostic(text, code=31):
    print(color(text, code, sys.stderr), file=sys.stderr)


def cell(value, width, right=True):
    text = str(value)
    used = sum(2 if unicodedata.east_asian_width(c) in ("W", "F") else 1 for c in text)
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
    return subprocess.run(args, capture_output=True, text=True)


def providers():
    result = capture(PROVIDER + ["list"])
    if result.returncode:
        raise Failure(result.stderr.strip() or "读取服务商列表失败")
    ids = {}
    current = None
    for line in result.stdout.splitlines():
        fields = line.split("┆")
        if len(fields) >= 4:
            ids[fields[2].strip()] = fields[1].strip()
        if line.startswith("→ Current:"):
            current = line.partition(":")[2].strip()
    return ids, current


def gui_closed(action):
    args = ["-f", r"CC Switch[.]app"] if sys.platform == "darwin" else ["-x", "cc-switch"]
    result = capture(["pgrep", *args])
    if result.returncode == 0:
        raise Failure("请先关闭 CC Switch 图形界面，再" + action)
    if result.returncode != 1:
        raise Failure(result.stderr.strip() or "无法确认 CC Switch 图形界面是否已关闭")


def run_visible(args):
    # Keep interactive device login attached to stdin and send its UI to stderr.
    return subprocess.run(args, stdout=sys.stderr).returncode == 0


class SwitchFailure(Failure):
    def __init__(self, message, switched):
        super().__init__(message)
        self.switched = switched


def restart_server(context):
    try:
        if run_visible(RESTART):
            return
    except OSError as exc:
        diagnostic(f"cx: {exc}")
    raise Failure(f"{context}，但 app-server 重启失败。可运行：{' '.join(RESTART)}")


def switch(name, restart):
    gui_closed("切换服务商")
    if not run_visible(PROVIDER + ["switch", name]):
        raise SwitchFailure("切换服务商失败：" + name, switched=False)
    if restart:
        try:
            restart_server(f"已切换到 {name}")
        except Failure as exc:
            raise SwitchFailure(str(exc), switched=True) from exc
        print(f"已切换到 {name}，app-server 已重启")


def quota(provider_id, name):
    result = capture(PROVIDER + ["quota", provider_id, "--json"])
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


def summary(ids, current):
    failures = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs = {key: pool.submit(quota, ids[name], name) for key, name in ACCOUNTS.items()}
        print(cell("  账号", 8, False), "5小时剩余", "距重置", "7天剩余", "距重置", "重置额度", sep="  ")
        now = time.time()
        for key, job in jobs.items():
            active = ids[ACCOUNTS[key]] == current
            label = cell(("* " if active else "  ") + key, 8, False)
            expired = False
            try:
                data = job.result()
                if error(data):
                    expired = data["status"] == "login_expired"
                    raise Failure()
                h5, reset5, d7, reset7, count = values(data, now)
                line = "  ".join((h5, reset5, d7, reset7, cell(count, 8)))
            except (Failure, ValueError, KeyError, TypeError, AttributeError):
                line = color("登录已过期", 33) if expired else color("查询失败", 31)
                failures.append((key, expired))
            print(color(label, 36) if active else label, line, sep="  ")
    print()
    footer()
    for key, expired in failures:
        action = "重新登录" if expired else "查看错误详情"
        print(f"运行 cx {key} 可{action}。")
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


def relogin(name, provider_id, data):
    kind = (data.get("target") or {}).get("kind") or {}
    account_id = kind.get("account_id")
    if data["status"] != "login_expired" or not isinstance(account_id, str) or not account_id.strip():
        return None
    login = ["cc-switch", "auth", "login", "-a", "codex", "--account-id", account_id]
    if not sys.stdin.isatty():
        raise Failure("请运行：" + shlex.join(login))
    gui_closed("重新登录")
    if not confirm(name):
        return None
    gui_closed("重新登录")
    if not run_visible(login):
        raise Failure("重新登录失败")
    data = quota(provider_id, name)
    verification = error(data)
    if verification:
        diagnostic("cx: " + verification)
        raise Failure("重新登录已完成，但额度复查失败")
    return data


def detail(name, provider_id, active):
    data = quota(provider_id, name)
    reason = error(data)
    if reason:
        diagnostic("cx: " + reason, 33 if data["status"] == "login_expired" else 31)
        data = relogin(name, provider_id, data)
        if data is None:
            return 1
    h5, reset5, d7, reset7, count = values(data, time.time())
    print(color(name + " [当前账号]", 36) if active else name)
    print(f"  5小时剩余{h5}  距重置 {reset5}\n  7天剩余    {d7}  距重置 {reset7}\n  重置额度  {count}")
    credits = data["result"]["quota"].get("resetCredits") or {}
    for credit in credits.get("credits") or []:
        print(f"    - {credit['title']}，到期时间 {stamp(credit.get('expiresAt'), '%Y-%m-%d %H:%M')}")
    if reason and active:
        restart_server("重新登录已验证")
        print("app-server 已使用新登录凭据重启")
    footer()
    return 0


def main(args):
    if args in (["help"], ["--help"], ["-h"]):
        print(USAGE)
        return 0
    if len(args) == 2 and args[0] == "use-provider" and args[1] in ("DeepSeek", "Rutaceae", "h3c"):
        switch(args[1], restart=False)
        return 0
    switching = args[:1] == ["use"]
    if switching:
        args = args[1:]
        if not args:
            print(USAGE, file=sys.stderr)
            return 64
    if len(args) > 1:
        print(USAGE, file=sys.stderr)
        return 64
    key = args[0].lower() if args else ""
    show_current = not switching and key == "current"
    show_all = not switching and key in ("", "all")
    if key.startswith("openai "):
        key = key[7:]
    if not (show_current or show_all or key in ACCOUNTS):
        diagnostic(f"cx: 未知账号 {args[0]}（可选 pro、plus、apple）")
        return 64
    ids, current = providers()
    if show_current:
        label = next((f"{name} ({key})" for key, name in ACCOUNTS.items()
                      if name in ids and ids[name] == current), "未知（不属于 pro、plus、apple）")
        print(f"当前账号：{color(label, 36)}\n可选账号：pro plus apple")
        return 0
    for name in ACCOUNTS.values() if show_all else [ACCOUNTS[key]]:
        if name not in ids:
            raise Failure("找不到服务商：" + name)
    if show_all:
        return summary(ids, current)
    name = ACCOUNTS[key]
    active = ids[name] == current
    if not switching:
        return detail(name, ids[name], active)
    if active:
        print(f"当前已是 {name}，无需重启 app-server")
    else:
        try:
            switch(name, restart=True)
        except SwitchFailure as exc:
            diagnostic(f"cx: {exc}")
            data = quota(ids[name], name)
            if data["status"] != "login_expired":
                reason = error(data)
                if reason:
                    diagnostic("cx: " + reason)
                return 1
            diagnostic("cx: 目标账号登录已过期", 33)
            if relogin(name, ids[name], data) is None:
                return 1
            if exc.switched:
                restart_server("重新登录已验证")
                print("app-server 已使用新登录凭据重启")
            else:
                switch(name, restart=True)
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
