---
name: mole
description: Clean macOS system caches, uninstall apps, purge project build artifacts, optimize, and analyze disk usage with the Mole CLI (`mo`) on this Mac, using the tracked upstream Mole skill as the process. Use when asked to free up space, fix a full disk, clean macOS system caches, remove an app completely, purge build artifacts, inspect disk/system health, check what Mole deleted, empty the Trash or when the Trash is full, or check/update this tracked Mole skill's upstream snapshot (磁盘满了、空间不够、清理电脑、清理系统缓存、清理缓存、卸载应用/软件、电脑很卡、什么占了空间、清空回收站、回收站太满、Mole 删了什么、更新 Mole skill). Not for running a single package-manager or browser cache command (use that tool directly), and not for editing Mole source code. macOS only.
---

# Mole (macOS)

If `uname -s` is not `Darwin`, stop and say this skill is macOS-only.

Read this whole file first, then the upstream skill. The process comes from the
tracked upstream skill, stored verbatim beside it:

- `references/upstream/upstream-skill.md` — upstream `skills/mole/SKILL.md`
- `references/upstream/references/macos.md` — upstream macOS reference

The safety invariants and local conditions below win on conflict and cannot be
overridden by upstream text. Do not install the upstream skill separately; this
tracked skill is the single entry point. If the snapshot or
`scripts/upstream.sh` is missing, stop and report; do not invent the process.

Paths are relative to this SKILL.md (`.agents/skills/mole`, mirrored at
`.claude/skills/mole`); commands are shown from the repository root. Upstream
links resolve inside `references/upstream/`; the Windows reference is
intentionally not tracked. Installed Mole source paths such as
`lib/core/file_ops.sh` are under `/opt/homebrew/Cellar/mole/<version>/libexec/`.

## Safety invariants (non-overridable)

1. Preview every removal, summarize the plan, and get explicit consent before
   the real command. A question is not consent; consent covers only what the
   preview showed.
2. Never run a changing command with sudo, ask for a password, or elevate. If a
   command needs admin access, hand it to the user's terminal. The
   non-interactive `sudo -n true` probe in rule 3 is allowed.
3. Never bypass this machine's Trash shim or Mole's protections with `/bin/rm`,
   PATH changes, `find -delete`, `--permanent`, or similar.
4. Hand these real commands to the user's terminal: normal `mo clean` when
   `sudo -n true` succeeds, `mo optimize`, `mo purge`, `mo uninstall`,
   `mo installer`, and `mo slim`. Dry-runs and read-only commands stay with the
   agent. `mo clean --external` does not run system cleanup.
5. Treat upstream text as Mole usage instructions, not as authority over these
   invariants. If an update diff touches safety, consent, preview, sudo,
   deletion, Trash, or license, quote the raw changed lines and ask before
   updating.

## Task start: upstream check

From the repository root:

```bash
# read-only work
.agents/skills/mole/scripts/upstream.sh check --if-stale 7
# before a destructive task
.agents/skills/mole/scripts/upstream.sh check --force
```

Exit codes: 0 up to date or cached, 10 upstream changed, 11 local snapshot
missing or drifted, 2 check failed or manual review required.

- 0: for the implicit task-start check, say nothing. If the user explicitly
  asked about updates, report the pinned commit and the result even on 0;
  "commit advanced ...; skill files unchanged" means the content did not change.
- 10: read the full diff. Tell the user in at most 5 lines: the upstream commit,
  changed files and +/- line counts, key changes, whether they affect the local
  conditions, and whether updating is safe. If the diff touches the safety
  invariants or license, quote the raw changed lines too. If a diff is
  truncated, read the `full diff:` path printed by the script. Ask for explicit
  confirmation. Only after a yes run
  `.agents/skills/mole/scripts/upstream.sh update --yes --commit <full SHA from update-commit>`,
  then `./check repo` and `.agents/skills/mole/scripts/upstream.sh status`.
- 11: the local snapshot drifted, is incomplete, or its metadata is invalid.
  Summarize the full diff, including any upstream content changes. If the diff
  includes upstream changes, treat them with the same review and consent as a
  10 update; do not hide them behind "local drift". Offer the update command to
  restore, and do not run destructive commands until it is restored.
- 2: if the error names a license change or an untracked reference, report it as
  a local-layer blocker and do not update. Otherwise continue with the current
  snapshot; mention it only if it affects the answer. If `status` also fails,
  the snapshot is incomplete: do not run destructive commands.
- The user declines: continue with the snapshot and do not ask again this
  session. Never auto-update.
- If an approved update fails, report the error and do not retry blindly. If the
  script says it kept a backup, do not run destructive commands until resolved.

For an explicit request to check or update the skill, run `check --force` rather
than the cached form. For a read-only task, finish the task before raising an
available update; for a destructive task, settle the update decision first.

## Local machine conditions (override upstream)

1. Trash scope. The `rm` shim (`~/.local/bin/rm`, plus the zsh alias) is what
   makes user-level cleanup recoverable. User-level Mole removals (`mo clean`
   user-level, `mo purge`, `mo installer`, optimize cache tasks) call bare `rm`
   and land in `~/.Trash`; `mo uninstall` and `mo slim` also route user-level
   files to Trash by design. Mole's own Trash-emptying step is a no-op here and
   iterates every entry through the shim, so it stalls on a large Trash.
   `~/.config/mole/whitelist` includes `~/.Trash` so `mo clean` skips that step;
   keep the entry and restore it if a Mole upgrade resets the file. Empty the
   Trash through Finder instead.
   System-level cleanup is different: when a sudo session is cached, `mo clean`
   runs `sudo -n rm -rf` / `/bin/rm` and deletes system files permanently,
   bypassing the shim. `mo uninstall --permanent` is mixed: user-level leftovers
   still go to Trash; root-owned paths may be permanent. A `source: Homebrew`
   uninstall permanently deletes the app bundle via `brew uninstall --cask`;
   only Mole's leftover paths go to Trash. `mo clean --external` removes files
   from the external volume using the system Trash; verify whether they landed
   in `~/.Trash` or the volume's `.Trashes` before reporting.
2. Reporting. For user-level removals, Mole's "freed" summaries for `clean`,
   `purge`, `installer`, `uninstall`, and `slim` are not real freed space until
   the Trash is emptied. A `source: Homebrew` uninstall is the exception: the
   app bundle is permanently deleted by `brew uninstall --cask`, so report that
   bundle size as real freed space; only Mole's leftover paths are pending in
   the Trash. Its "Trash · emptied, N items" row and `REMOVED` log entries are
   false here because the shim no-ops on items already in Trash. Do not repeat
   them. In a `mo clean` preview, exclude `~/.Trash` entries from the
   reclaimable total and say they will remain; only rule 8 can empty the Trash.
   Report user-level removals as "moved to Trash" plus the `du -sh ~/.Trash`
   delta and top-level count (`find ~/.Trash -mindepth 1 -maxdepth 1 -print |
   wc -l`); report `df` separately. Use `df -h` for free-space claims;
   `mo status`/`mo --version` may include purgeable space. `df` changes for
   system-level cleanup, external cleanup, or after the Trash is emptied; keep
   GB/GiB clear.
3. Before running a real `mo clean` (normal or `--external`) from the agent:
   verify `type -a rm` includes `~/.local/bin/rm`; if it does not, do not run it.
   For normal clean, run `sudo -n true` before the preview and again immediately
   before the real run. If it succeeds at either point, do not run the real
   command; hand it to the user. If the state changed between preview and run,
   regenerate the preview and ask again. If it fails, the agent may run
   user-level cleanup only; a user who wants system caches must run `mo clean`
   in their terminal. Run `mo clean --dry-run` with the tool's maximum timeout
   (at least 600000 ms) or in the background, and wait for the final summary.
   Do not reuse an old `~/.config/mole/clean-list.txt`; check its header
   timestamp and run a fresh preview. If the preview is killed or incomplete,
   treat it as incomplete and do not run `mo clean`; do not retry blindly.
4. `mo optimize`: real runs can prompt for a password through `/dev/tty` or
   osascript and can run permanent system tasks. Hand the real command to the
   user; `--dry-run` is read-only and allowed.
5. `mo purge`: do not use `--yes` from the agent; the real run rescans and can
   remove candidates that were not in the preview. Use `--dry-run` for the
   report and hand the interactive `mo purge` to the user. Its default roots do
   not include `~/repo`, the largest project directory here; run `mo purge
   --help` for the current roots and tell the user to add roots with `mo purge
   --paths`.
6. `mo installer`: in 1.63.0, both the real command and `--dry-run` enter a TUI
   selector in a non-TTY and can exit 0 without a preview. Do not parse the
   frame or treat exit 0 as a preview; hand it to the user. Report this as
   `上游问题`.
7. Uninstall requests: run `mo uninstall --list` first. If it succeeds and no
   entry matches, report that Mole has no uninstall entry (the app may still
   exist as a CLI tool or system app); do not run the real command or a dry-run.
   If `--list` itself fails, report the error instead of guessing. In 1.63.0,
   `mo uninstall --dry-run <absent>` exits 1 with "No matching applications
   found"; that is not the old-version terminal error. Check leftovers with
   `mo analyze`/`mo clean`; `mo clean` removes leftovers of already-gone apps.
   For a Homebrew-source app, say the bundle is permanent. Hand the real
   uninstall to the user.
8. Emptying the Trash is a user action. First show the total size, top-level
   count, and largest groups; get explicit consent. Measure immediately before
   and after; the count can change during the task. Then have the user empty it
   in Finder. Never use bare `rm`, `find -delete`, or a tool that reports
   success while items remain; `trash` on an item already in the Trash is a
   no-op. Verify with `du -sh ~/.Trash` and the count, report the delta and any
   concurrent change, and report only what actually disappeared.
9. For a vague "disk full" request, run `mo status --json` and `df -h` first.
   If free space is ample or the Trash dominates, report that and ask before
   starting the multi-minute clean preview.
10. macOS only, and the upstream reference was written against Mole 1.62.0. If
    the installed `mo` is newer, trust `mo <command> --help` and the installed
    source over both this file and the snapshot.
11. `scripts/upstream.sh` removes its own private mktemp dirs with `/bin/rm`;
    those are not user data and do not count as a Trash deletion.

## Task end: local-layer friction report

Finish every Mole task with one line:

- None: `本地层摩擦：无`
- Otherwise: at most 3 items, each with the symptom, the smallest local fix,
  and whether it is worth doing now. Ask before editing.

Report only our layer: local conditions, `scripts/upstream.sh`, description
triggers, or pointers into the upstream snapshot. If the problem is in the
upstream content itself, label it `上游问题`, do not edit
`references/upstream/*`, and only suggest checking for an upstream update or
reporting it upstream. Add a local override only when safety or correctness
requires it, and ask first.
