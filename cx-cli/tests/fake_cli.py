#!/usr/bin/env python3
"""Stand in for pgrep, Codex and CC Switch in the test's temporary PATH."""
import json
import os
import signal
import sys
import time
from pathlib import Path

MODE = os.environ.get("MODE")
LOG = Path(os.environ["LOG"])
LOGIN = LOG.with_suffix(".login")
ROOT = Path(os.environ.get("CC_SWITCH_CONFIG_DIR") or Path.home() / ".cc-switch")
SETTINGS = ROOT / "settings.json"
MARKER = ROOT / "codex_managed_oauth_live_auth.json"


def record(*args):
    with LOG.open("a") as out:
        print(*args, file=out)


def send(data):
    print(json.dumps(data), flush=True)


def select_card(card):
    SETTINGS.write_text(json.dumps({"currentProviderCodex": card}))


def owner(marker, number):
    result = {
        "account": {"type": "chatgpt", "email": marker["account_id"] + "@example.invalid"},
        "requiresOpenaiAuth": True,
        "userId": "sample-user",
        "workspaceRouting": {"chatgptAccountId": marker["chatgpt_account_id"]},
    }
    if MODE == "wrong-workspace":
        result["workspaceRouting"]["chatgptAccountId"] = "other"
    if MODE == "wrong-user":
        result["account"]["email"] = "other@example.invalid"
    if MODE == "identity-changed" and number == 4:
        result["userId"] = "new-user"
    if MODE == "signed-out":
        result["account"] = None
    return result


def codex_limits(marker, details):
    rates = {
        "limitId": "codex",
        "primary": {"windowDurationMins": 10080, "usedPercent": 83, "resetsAt": int(time.time()) + 7200},
    }
    result = {
        "accountId": marker["chatgpt_account_id"],
        "rateLimitsByLimitId": {"codex": rates},
        "rateLimitResetCredits": {"availableCount": 1},
    }
    if details:
        result["rateLimitResetCredits"]["credits"] = [
            {"resetType": "codexRateLimits", "status": "available", "title": "Weekly", "expiresAt": None}
        ]
    if MODE == "legacy-rates":
        result.pop("accountId")
        rates["secondary"] = {"windowDurationMins": 300, "usedPercent": 65}
        result["rateLimits"] = rates
        result.pop("rateLimitsByLimitId")
    if MODE == "wrong-owner":
        result["accountId"] = "other"
    if MODE == "marker-changed":
        MARKER.write_text("{}")
    if MODE == "card-changed":
        select_card("provider-Plus")
    if MODE == "wrong-bucket":
        result["rateLimitsByLimitId"] = {"other": rates}
        result["rateLimits"] = rates
    return result


def codex(args):
    if args == ["app-server", "daemon", "restart"]:
        sys.exit(int(MODE == "restart-error"))
    assert args == ["app-server", "--listen", "stdio://", "-c", "features.plugins=false"]
    marker = json.loads(MARKER.read_bytes())
    for line in sys.stdin:
        msg = json.loads(line)
        method = msg["method"]
        params = msg.get("params") or {}
        record("rpc", method, json.dumps(params, sort_keys=True))
        if method == "initialize":
            assert params["capabilities"]["experimentalApi"]
            result = {}
        elif method == "initialized":
            continue
        elif method == "account/read":
            assert params == {"refreshToken": False}
            send({"method": "account/updated", "params": {}})
            if MODE == "oversize":
                print("x" * 2200000, flush=True)
                continue
            result = owner(marker, msg["id"])
        elif method == "account/rateLimits/read":
            if MODE == "expired" and not LOGIN.exists():
                send({"id": msg["id"], "error": {"message": "refresh_token_reused"}})
                continue
            if MODE == "codex-error":
                message = "failed to fetch codex rate limits: GET /usage failed: 403 Forbidden; body=SECRET"
                send({"id": msg["id"], "error": {"message": message}})
                continue
            if MODE == "codex-exit":
                sys.exit(4)
            if MODE == "bad-codex":
                print("malformed SECRET", flush=True)
                continue
            result = codex_limits(marker, not params["excludeResetCreditDetails"])
        else:
            sys.exit(99)
        send({"id": msg["id"], "result": result})


def wait_for_other_process():
    # An overlapping invocation fails at mkdir instead of silently racing.
    guard = LOG.with_suffix(".busy")
    guard.mkdir()
    try:
        if MODE == "kill-overlap":
            release = LOG.with_suffix(".release")
            deadline = time.monotonic() + 10
            while not release.exists() and time.monotonic() < deadline:
                time.sleep(0.02)
        else:
            time.sleep(0.15)
    finally:
        guard.rmdir()


def cc_quota(card):
    if MODE in ("overlap", "kill-overlap"):
        wait_for_other_process()
    kind = {"kind": "codexOAuth", "account_id": "auth-" + card}
    if card == "native":
        kind = {"kind": "subscriptionTool", "tool": "codex"}
    info = {
        "success": True,
        "tiers": [{"name": "five_hour", "utilization": 25.5}, {"name": "seven_day", "utilization": 101}],
        "resetCredits": {"availableCount": 0},
    }
    reply = {
        "app": "codex", "status": "ok", "providerId": card,
        "target": {"appType": "codex", "providerId": card, "kind": kind},
        "result": {"type": "subscription", "quota": info},
    }
    errors = {
        "network": "Codex OAuth token unavailable: 网络错误: timeout",
        "access-rejected": "Codex OAuth access token expired or rejected. (HTTP 401 Unauthorized)",
        "ambiguous": "SECRET token expired?",
        "missing": "Codex OAuth token unavailable: 账号不存在: SECRET",
    }
    if MODE in errors:
        reply.update(status="login_expired", error=errors[MODE])
    if MODE in ("expired", "bad-verification", "bad-binding", "login-race") and not LOGIN.exists():
        reply.update(status="login_expired", error="Codex OAuth token unavailable: Refresh Token 失效或已过期")
    if MODE == "malformed-quota":
        info["tiers"] = [{}]
    if MODE == "malformed-one" and card == "provider-Plus":
        info["tiers"] = [{"name": "seven_day", "utilization": True}]
    if MODE == "missing-credits":
        info.pop("resetCredits")
    if MODE == "credits-error":
        info["resetCredits"]["inspectionError"] = "private upstream error"
    if MODE == "no-quota":
        reply.update(status="not_available", result=None)
    if MODE == "bad-card":
        reply["providerId"] = "other"
    if MODE == "bad-binding":
        kind["account_id"] = "untrusted"
    if MODE == "bad-verification" and LOGIN.exists():
        reply["result"] = None
    if MODE == "wrong-app":
        reply["target"]["appType"] = "other"
    if MODE == "wrong-type":
        reply["result"]["type"] = "script"
    if MODE == "throttled":
        reply.update(status="query_failed", error="API error (HTTP 429): refresh_token_expired")
    print("progress noise", file=sys.stderr)
    send(reply)
    if MODE == "exit-error":
        sys.exit(1)


def cc_switch(args):
    if args == ["auth", "list", "-a", "codex", "--json"]:
        account = json.loads(MARKER.read_bytes())["account_id"]
        send([] if MODE == "no-binding" else [{
            "id": account, "provider": "codex_oauth", "login": account + "@example.invalid",
            "reauth_required": MODE == "managed-warning",
        }])
    elif args[:4] == ["--app", "codex", "provider", "quota"]:
        cc_quota(args[-1])
    elif args[:2] == ["auth", "login"]:
        LOGIN.touch()
        if MODE == "login-race":
            select_card("provider-Plus")
    elif args[:4] == ["--app", "codex", "provider", "switch"]:
        print("switch progress")
        if MODE == "switch-error":
            sys.exit(1)
        if MODE == "no-switch":
            return
        select_card(args[-1])
        MARKER.write_text(json.dumps({
            "version": 3, "account_id": "auth-" + args[-1],
            "chatgpt_account_id": "sample-workspace", "user_identity": "sample-owner",
        }))
        if MODE == "stale-switch":
            MARKER.write_text("{}")
        if MODE == "interrupt-switch":
            os.kill(os.getppid(), signal.SIGKILL)
    else:
        sys.exit(99)


if __name__ == "__main__":
    cmd = Path(sys.argv[0]).name
    record(cmd, *sys.argv[1:])
    if cmd == "pgrep":
        sys.exit(0 if MODE == "gui" else 2 if MODE == "pgrep-error" else 1)
    if cmd == "codex":
        codex(sys.argv[1:])
    elif cmd == "cc-switch":
        cc_switch(sys.argv[1:])
    else:
        sys.exit(99)
