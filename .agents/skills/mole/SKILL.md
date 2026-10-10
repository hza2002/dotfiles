---
name: mole
description: Clean, uninstall, optimize, and analyze disk usage with the Mole CLI (`mo`). Use when the user asks to free disk space, deep-clean caches, remove apps completely, purge project build artifacts, or inspect disk/system health. macOS only.
---

# Mole (macOS cleanup CLI)

Mole is an open-source cleanup toolkit installed via Homebrew (`brew install mole`). The CLI binary is `mo`, not `mole`. macOS only — if `mo` is missing or the platform is not macOS, stop and say so.

## Workflow

0. **Vague requests ("电脑卡", "优化一下"): diagnose first.** Check `mo status --json`, `df -h`, `sysctl vm.swapusage`, and route by bottleneck: disk >85% → clean flow; memory/swap pressure → say plainly that mole can't fix it (suggest restart/reducing load); DNS/icon/Spotlight symptoms → `mo optimize`. Cleaning caches does nothing for a memory-bound machine.
1. **Dry-run before every destructive command** (`clean`, `uninstall`, `purge`, `installer` — `optimize` also supports it). Takes tens of seconds to a few minutes; wait for completion. The detailed list `~/.config/mole/clean-list.txt` is overwritten each run — check its header timestamp. If the plan is only rebuildable caches and known junk, proceed with the real run directly; ask the user once only when the plan contains surprising items (large personal files, unfamiliar targets).
2. **Non-TTY behavior differs per command** — this caused a real incident, so dry-run first, always:
   - `mo clean < /dev/null` executes the real clean immediately, no prompt.
   - `mo uninstall` non-interactive aborts silently on EOF (you won't even see the dry-run report) — feed `echo y |` and expect two prompt layers.
3. **Verify by state, not by logs.** Mole can report success for deletions that were diverted (see Trash section). Confirm with `df -h /System/Volumes/Data` and by checking paths are actually gone. Mole reports decimal GB, `df` shows GiB.
4. Never run mole with sudo; it asks for admin access itself. Respect `~/.config/mole/whitelist` (managed via `mo clean --whitelist`).

## Uninstall specifics

- Zero-arg `mo uninstall` is an interactive picker — unusable without a TTY. Instead: `mo uninstall --list` to get exact names (sizes often show `--`; use `du` for real sizes), then `mo uninstall --dry-run <name>`.
- Never use `--permanent` — it bypasses the Trash gate.
- Mole's dry-run file list can be incomplete (observed: missed a 45MB `~/Library/Application Support/<Vendor>` dir). Cross-check with `mdfind -name <app>` and common residue locations, and tell the user about anything mole missed.
- Finding unused apps: `mdls -name kMDItemLastUsedDate` on `/Applications` and `~/Applications`; `(null)` means Spotlight never tracked it, not "never used".

## Trash is the user's final gate

`~/.local/bin/rm` shadows `/bin/rm` on this machine and routes deletions to macos-trash (intentional): mole's deletions land in `~/.Trash`, space frees only when the Trash is emptied, and mole's own Trash-emptying step is a no-op. Dry-run reports listing Trash contents are normal.

After any cleanup run, close with a Trash report: `du -sh ~/.Trash` before and after the run (the diff is what this run added) plus notable large items. Then let the user empty it themselves, or empty it only with explicit approval. Bypassing the shim entirely (`/bin/rm`, Python `unlink`, ...) is a separate, stronger ask — never do it without the user explicitly requesting permanent deletion.

## Commands

| Command | Purpose | Deletes? |
|---|---|---|
| `mo status` | System health dashboard (TUI; use `mo status --json` without a TTY) | no |
| `mo analyze` | Disk explorer (TUI; use `mo analyze --json <path>` without a TTY) | can — moves items to Trash after confirmation |
| `mo history` | Cleanup activity log | no |
| `mo clean` | Caches, logs, app leftovers | yes |
| `mo uninstall` | Apps + LaunchAgents, prefs, leftovers | yes |
| `mo purge` | Project build artifacts (node_modules, target, ...) | yes |
| `mo installer` | Remove DMG/PKG installer files | yes |
| `mo optimize` | Flush DNS, refresh caches/services — not routine maintenance, suggest only for matching symptoms | mild |

`mo optimize --dry-run` caveats: the summary count can disagree with per-item lines (trust the lines), and individual items (e.g. DNS flush) may actually execute even in dry-run — it is not guaranteed read-only.

Dry-run reports surface informational `⊙` items that often dwarf `mo clean` itself — follow up separately when relevant: Docker reclaimable space (`docker system df`, then `docker system prune`; outside mole), Time Machine local snapshots (`tmutil listlocalsnapshots /`), project build artifacts (`mo purge --dry-run`).

## When uncertain

Don't guess flags or behavior — check the current official docs or the installed source, which is plain readable Bash:

- README: https://github.com/tw93/Mole (releases: https://github.com/tw93/Mole/releases)
- Installed source: `/opt/homebrew/Cellar/mole/<version>/libexec/`

Mole evolves quickly. If the installed version or official docs contradict this skill, trust the current facts and suggest a concrete fix to this skill file.
