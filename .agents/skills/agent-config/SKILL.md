---
name: agent-config
description: Maintains this machine's cross-agent configuration stack: cc-switch providers, authentication and app config; the unified system prompt and Waza rule blocks at ~/.agents/AGENTS.md; the instruction links for Claude Code, Codex, and Pi, plus Kimi Code's native read of the same file; third-party skill updates through cc-switch; self-authored skills tracked in this repository; and the zsh launch abbreviations. Use when asked to switch or repair providers, edit the system prompt or rules, install, update, or remove skills, adjust launch commands, or diagnose agent configuration drift (维护、更新、排查 cc-switch / 供应商切换 / 系统提示词 / rules / skills / 启动命令). Not for unrelated dotfiles packages, Claude Code harness settings, or machine bootstrap — use deploy-dotfiles for a new machine.
---

# Agent Config

Maintain every coding agent's configuration on this machine. Read current state
before touching anything, and read it again after every cc-switch write. This
file records only the stable structure — verify volatile facts (versions, flags,
upstream behavior) against the sources below, never from memory.

## Ownership map

| Layer | Owner | Location |
| --- | --- | --- |
| Providers, auth, live config merges, session history, model catalogs | cc-switch (GUI + CLI, shared database) | `~/.cc-switch/`, `~/.codex/model-catalogs/` |
| System prompt and Waza rule blocks | `agent-config` Stow package in this repository | `~/dotfiles/agent-config/.agents/AGENTS.md`; the home paths below are links to it |
| Instruction delivery | Stow link chains from the same package; Kimi Code reads the path natively | `~/.agents/AGENTS.md`, `~/.claude/CLAUDE.md`, `~/.codex/AGENTS.md`, `~/.pi/agent/AGENTS.md` |
| Third-party skills (Waza, Kami, …) | cc-switch skills feature | `~/.agents/skills/` plus per-app links |
| Self-authored skills | this repository | `~/dotfiles/.agents/skills/`, mirrored in `~/dotfiles/.claude/skills/` |
| Launch commands | this repository | `zsh/.zshrc` abbrs |
| Pi `APPEND_SYSTEM.md` | cc-switch (a different file from the shared prompt; only when configured) | `~/.pi/agent/` |

Split principle: whoever authors the content maintains it; third-party content
flows through its upstream; cc-switch owns machine and account state.
`~/.agents/skills/` is cc-switch's managed SSOT — never edit it directly and
never track it in this repository.

## Step 0 — read current state

- `~/.cc-switch/MAINTENANCE.md` when present: the machine's operating model,
  boundaries, backup recipe, and test records. Read it first; update it after
  meaningful changes.
- cc-switch: `cc-switch --version`; `cc-switch provider list -a claude` and
  `-a codex` (the default app is claude); `cc-switch prompts current -a codex`
  (expected: no active preset); `cc-switch prompts list -a codex` (expected:
  at least one inactive preset — if none, the safeguard is gone: run
  `cc-switch prompts import -a codex` to restore it, then report the event).
- Instructions: `ls -l ~/.agents/AGENTS.md ~/.claude/CLAUDE.md
  ~/.codex/AGENTS.md ~/.pi/agent/AGENTS.md` — all four must be links resolving
  to the repository source.
- Before any cc-switch write, confirm the GUI is closed with
  `pgrep -fl "CC Switch.app"` — the process binary is also named `cc-switch`,
  and a bare `pgrep "CC Switch"` misses it.
- In this repository: `README.md` contracts, then `./check repo`. It validates
  the repository layout including the package links, not the live home links.

## Task routing

- **Provider, auth, model config** → cc-switch. Change through the GUI while it
  runs, or through the CLI while it is closed; back up first (recipe in
  MAINTENANCE.md). Live `config.toml` and `settings.json` are generated — never
  hand-edit them.
- **System prompt, Waza rules** → edit `agent-config/.agents/AGENTS.md` in this
  repository only. The links deliver it to every agent, so content edits need
  no re-stow and no commands. Waza is both a cc-switch skills repository and the
  source of these rule blocks — confirm which layer "update Waza" means.
  Update a rule by replacing only the content between its existing
  `<!-- Waza <Name>: start/end -->` lines; the upstream `rules/<name>.md`
  contains no markers — keep them, and add both when introducing a new block.
  Remove a rule by deleting its whole block.
- **Third-party skills** → cc-switch skills commands (`check-updates`,
  `update`); the user normally updates these in the CC Switch GUI. For large
  repositories, verify current download behavior before trusting an error (see
  Known failure modes); fall back to the GUI, and if that also fails, stop and
  report.
- **Self-authored skills** → this repository:
  `~/dotfiles/.agents/skills/<name>/SKILL.md` plus `agents/openai.yaml`, a
  `~/dotfiles/.claude/skills/<name>` mirror link, then `./check repo`.
- **Launch commands** → `zsh/.zshrc` in this repository; keep provider
  switching out of scripts (abbrs expand in interactive shells only).
- **New machine** → the `deploy-dotfiles` skill.

## Red lines

- Keep at least one inactive preset in cc-switch's prompts table and never
  activate a preset. An empty table revives the GUI auto-import; an activation
  makes cc-switch projections overwrite the instruction links. Rationale and
  incident history: MAINTENANCE.md §9.
- Never hand-edit a linked path (`~/.agents/AGENTS.md`, `~/.claude/CLAUDE.md`,
  `~/.codex/AGENTS.md`, `~/.pi/agent/AGENTS.md`); edit the repository source.
- No provider switching, history migration, backup restores, or paid-API probes
  without an explicit request; end tasks on the provider the user left active;
  mask credentials in output (prefix and length only).
- One writer at a time: no CLI or database writes while the CC Switch GUI runs.
- No credentials, tokens, or machine-private state in this repository; no
  commits or pushes unless asked.

## Known failure modes (verify before relying on them)

- The user deleted cc-switch's old prompt row in the GUI and does not use the
  prompts feature. Keep the single inactive safeguard row exactly as it is.
  Never activate a preset and never add presets, with one exception: when
  `prompts list` shows none, restore the safeguard with
  `cc-switch prompts import -a codex` and report the event.
- cc-switch-cli archive downloads can fail with a decode or timeout error for
  large skill repositories. Confirm against the installed version, fall back to
  the GUI, and record the outcome in MAINTENANCE.md.
- If an instruction path appears as a regular file: diff it against the
  repository source first (a difference is drift evidence for MAINTENANCE.md),
  move it aside, then restore with `ln -sfn <repo source> <home path>`. Stow
  refuses plain files, and `--adopt` would overwrite the single source with the
  stray copy — never use it.

## Sources of truth — check current, never hardcode

- cc-switch CLI: github.com/SaladDay/cc-switch-cli · GUI: github.com/farion1231/cc-switch
- Claude Code memory, rules, skills: code.claude.com/docs
- Waza rules and skills: github.com/tw93/Waza (pull from `main`)
- Codex: developers.openai.com/codex · Kimi Code: kimi.com/code/docs · Pi: its package docs
- This machine and this repository: `~/.cc-switch/MAINTENANCE.md`, `README.md`

Keep this skill thin: route to the sources above instead of duplicating them.
Add a `references/` file only for knowledge that has no home elsewhere.
