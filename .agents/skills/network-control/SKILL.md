---
name: network-control
description: Diagnose and maintain the macOS Via CLI, Raycast Via extension, Clash Verge Rev enhancements, Mihomo routing and local VPN clients. Use for local proxy, AI route, TUN, DNS and VPN issues. Shared subscriptions and remote access belong to their private owners.
---

# Local network control

## Find the owner

| Symptom or change | Start here |
| --- | --- |
| Raycast display, shortcuts or setup window | [Via extension](../../../raycast/extensions/via/README.md) and its tests |
| Status, latency, selections, VPN lifecycle or client updates | The private Via checkout. Read `README.md` and `AGENTS.md`, then `VPN.md` for VPN work. |
| Mac-only DNS, rule order, outbounds or profile overrides | Clash Verge Rev's selected profile and its bound enhancements |
| Shared provider definitions, published subscriptions, remote access or FRP | The private network index in Scratch, then the owning repository |

Use `command -v via` and `~/.local/bin/via --help` to identify the installed
CLI. If the private checkout is unavailable, limit work to local diagnostics
and the public adapter. Keep device inventories and private configuration in
their own repositories.

## Diagnose from the CLI

1. Read `via routes --json` and `via vpn status --json` separately. Keep
   raw data local. A controller outage can leave VPN status available.
2. Use `via use --json` or `via ai --json` only for an active latency check.
   Preserve TUN, profiles, provider subscriptions and selections. Change a
   route only on explicit request. Pass a current exact choice after `--`.
3. For Clash changes, resolve the current bindings in `profiles.yaml` under
   `~/Library/Application Support/io.github.clash-verge-rev.clash-verge-rev`.
   Edit the persistent source, reapply the profile and verify the rendered
   result. Keep private outbounds on loopback with explicit destination rules.
4. Test mutations against isolated fixtures. After a requested live change,
   read the affected state again even on failure. Report anything unverified.
   Never paste credentials, raw logs, controller output or subscription URLs.

Run `./check` in Via for CLI changes, `./check raycast via` in dotfiles for
the extension and `./check repo` for this skill. Treat the installed bundle
and rendered Mihomo configuration as generated files.
