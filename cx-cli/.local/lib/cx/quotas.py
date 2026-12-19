"""Read Codex and CC Switch quota responses without owning login credentials."""
import asyncio
import json
import math
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple, Optional


class QuotaError(Exception):
    """Only fixed descriptions and outcome codes cross the CLI boundary."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class Window(NamedTuple):
    used: float
    reset: Optional[float]


class Quota(NamedTuple):
    five_hour: Optional[Window]
    seven_day: Optional[Window]
    count: Optional[int]
    credits: tuple


def invalid():
    return QuotaError("invalid_response", "无法解析额度响应")


def mismatch():
    return QuotaError("account_mismatch", "账号与本机登录不一致，已跳过")


def rejected(message, *, status=None):
    # Both transport and OAuth errors can have status=login_expired and exit 0.
    # Never print the upstream body, which can contain account or request data.
    text = message.strip().casefold().partition("; body=")[0] if isinstance(message, str) else ""
    if "timeout" in text or "timed out" in text or "超时" in text:
        return QuotaError("network_error", "查询超时")
    if any(key in text for key in ("网络错误", "network error", "error sending request")):
        return QuotaError("network_error", "网络连接失败")
    if "账号不存在" in text or "account not found" in text:
        return QuotaError("account_missing", "找不到绑定的账号")
    if text == "workspace routing discovery failed":
        return QuotaError("query_failed", "Codex 未能确认工作区")
    http = re.search(r"\b(?:http(?: status)?|status(?: code)?|failed:)\s*[:=]?\s*(\d{3})\b", text)
    code = http[1] if http else None
    if code == "429" or "too many requests" in text:
        return QuotaError("rate_limited", "查询过于频繁")
    if code in ("401", "403") or "access token expired or rejected" in text:
        return QuotaError("access_rejected", "额度请求被拒")
    if status == "login_expired":
        if text == "codex oauth token unavailable: refresh token 失效或已过期":
            return QuotaError("refresh_failed", "CC Switch 登录续期失败")
        if text.startswith("codex oauth token unavailable:") and text.endswith("请重新认证"):
            return QuotaError("auth_unavailable", "CC Switch 要求重新登录")
        return QuotaError("query_failed", "CC Switch 无法取得登录信息，原因未明")
    if status is None:
        if (text in {"refresh_token_expired", "refresh_token_reused", "refresh_token_invalidated"}
                or "could not be refreshed because your refresh token" in text):
            return QuotaError("refresh_failed", "Codex 登录续期失败")
        if "authentication required to read rate limits" in text:
            return QuotaError("auth_unavailable", "Codex 需要登录才能查询额度")
    return QuotaError("query_failed", "额度查询失败")


def timestamp(value):
    if value is None:
        return None
    if isinstance(value, str):
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            raise invalid()
        return dt.timestamp()
    if type(value) is int:
        return datetime.fromtimestamp(value, timezone.utc).timestamp()
    raise invalid()


def window(used, reset):
    if type(used) not in (float, int) or not math.isfinite(used) or used < 0:
        raise invalid()
    return Window(used, timestamp(reset))


def quota(windows, summary):
    if not windows:
        raise QuotaError("not_available", "暂无可用额度数据")
    count, credits = None, []
    if summary is not None:
        count = summary.get("availableCount")
        if count is not None and (type(count) is not int or count < 0):
            raise invalid()
        # CC Switch may synthesize a zero when it cannot inspect reset credits.
        if summary.get("inspectionError") and count == 0:
            count = None
        for item in summary.get("credits") or []:
            if item.get("status") not in (None, "available"):
                continue
            if item.get("resetType") not in (None, "codexRateLimits", "codex_rate_limits"):
                continue
            title = item.get("title") or "重置券"
            credits.append((title if title.isprintable() else "重置券", timestamp(item.get("expiresAt"))))
    return Quota(windows.get(300), windows.get(10080), count, tuple(credits))


def cc_quota(data, provider_id, binding):
    """Validate the card and its local OAuth binding before using a CC Switch result."""
    status = data.get("status")
    if not isinstance(status, str):
        raise invalid()
    if data.get("providerId") != provider_id or data.get("app") != "codex":
        raise mismatch()
    if status == "not_available":
        raise QuotaError("not_available", "暂无可用额度数据")
    target = data.get("target") or {}
    kind = target.get("kind") or {}
    if target.get("providerId") != provider_id or target.get("appType") != "codex":
        raise mismatch()
    if binding:
        if kind.get("kind") != "codexOAuth" or kind.get("account_id") != binding:
            raise mismatch()
    elif kind.get("kind") != "subscriptionTool" or kind.get("tool") != "codex":
        raise mismatch()
    result = data.get("result") or {}
    if result and result.get("type") != "subscription":
        raise invalid()
    info = result.get("quota") or {}
    if status != "ok" or info.get("success") is False:
        raise rejected(data.get("error") or info.get("error"), status=status)
    if info.get("success") is not True:
        raise invalid()
    durations = {"five_hour": 300, "seven_day": 10080}
    windows = {}
    for tier in info.get("tiers") or []:
        duration = durations.get(tier["name"])
        if duration is not None:
            if duration in windows:
                raise invalid()
            windows[duration] = window(tier["utilization"], tier.get("resetsAt"))
    return quota(windows, info.get("resetCredits"))


def codex_quota(data, workspace):
    # Older backends omit accountId. The caller verifies the owner on both reads.
    if data.get("accountId") not in (None, workspace):
        raise mismatch()
    by_id = data.get("rateLimitsByLimitId")
    rates = by_id.get("codex") if by_id is not None else data.get("rateLimits")
    if not rates or rates.get("limitId") not in (None, "codex"):
        raise QuotaError("not_available", "暂无 Codex 额度数据")
    windows = {}
    # A plan with only a weekly allocation can report it in the primary slot.
    for slot in ("primary", "secondary"):
        item = rates.get(slot)
        if item is None:
            continue
        duration = item.get("windowDurationMins")
        if type(duration) is int and duration in (300, 10080):
            if duration in windows:
                raise invalid()
            windows[duration] = window(item["usedPercent"], item.get("resetsAt"))
    return quota(windows, data.get("rateLimitResetCredits"))


async def _read(proc, workspace, login, details):
    """One JSONL connection. Ignore notifications, never execute server requests."""
    async def request(number, method, params):
        payload = {"id": number, "method": method, "params": params}
        proc.stdin.write(json.dumps(payload).encode() + b"\n")
        await proc.stdin.drain()
        while True:
            line = await proc.stdout.readline()
            if not line:
                raise QuotaError("query_failed", "Codex 提前结束了额度查询")
            response = json.loads(line)
            if not isinstance(response, dict):
                raise invalid()
            if "method" in response or response.get("id") != number:
                continue
            if "error" in response:
                raise rejected(response["error"].get("message"))
            if not isinstance(response.get("result"), dict):
                raise invalid()
            return response["result"]

    async def owner(number):
        data = await request(number, "account/read", {"refreshToken": False})
        account = data.get("account") or {}
        if not account:
            raise QuotaError("auth_unavailable", "Codex 没有可用的登录")
        if (account.get("type") != "chatgpt" or data.get("requiresOpenaiAuth") is not True
                or (data.get("workspaceRouting") or {}).get("chatgptAccountId") != workspace
                or (account.get("email") or "").casefold() != login.casefold()):
            raise mismatch()
        return data.get("userId")

    await request(1, "initialize", {
        "clientInfo": {"name": "cx_cli", "title": "cx", "version": "1"},
        # account/read.workspaceRouting binds the login to the selected workspace.
        "capabilities": {"experimentalApi": True},
    })
    proc.stdin.write(b'{"method":"initialized"}\n')
    before = await owner(2)
    result = await request(3, "account/rateLimits/read", {"excludeResetCreditDetails": not details})
    if await owner(4) != before:
        raise mismatch()
    return codex_quota(result, workspace)


async def current_quota(workspace, login, details, codex_home, lock_fds):
    # Keep this short-lived client independent of the user's running daemon.
    # Disable plugin sync only for this invocation and ignore project-local config.
    env = dict(os.environ, CODEX_HOME=str(codex_home))
    proc = await asyncio.create_subprocess_exec(
        "codex", "app-server", "--listen", "stdio://", "-c", "features.plugins=false",
        env=env, cwd=Path.home(), pass_fds=lock_fds, limit=1024 * 1024,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        return await asyncio.wait_for(_read(proc, workspace, login, details), timeout=25)
    finally:
        proc.stdin.close()
        try:
            await asyncio.wait_for(proc.communicate(), timeout=1)
        except asyncio.TimeoutError:
            if proc.returncode is None:
                proc.kill()
            await proc.communicate()
