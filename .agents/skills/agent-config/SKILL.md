---
name: agent-config
description: >-
  Maintains this machine's cross-agent configuration stack: cc-switch providers, authentication and app config; the unified system prompt and Waza rule blocks at ~/.agents/AGENTS.md; the instruction links for Claude Code, Codex, Antigravity CLI, and Pi, plus Kimi Code's native read of the same file; third-party skill updates through cc-switch; third-party agent tools such as MCP servers, plugins, and hooks; self-authored skills tracked in this repository; and the zsh launch abbreviations. Use when asked to switch or repair providers, edit the system prompt or rules, install, update, or remove skills or agent tools, inspect tool state, adjust launch commands, or diagnose agent configuration drift (维护、更新、排查 cc-switch / 供应商切换 / 系统提示词 / rules / skills / agent 工具 / MCP / 启动命令). Not for unrelated dotfiles packages, Claude Code harness internals, or machine bootstrap — use deploy-dotfiles for a new machine.
---

# Agent Config

Maintain every coding agent's configuration on this machine. Read current state
before touching anything, and read it again after every cc-switch write. This
file records only the stable structure — verify volatile facts (versions, flags,
upstream behavior) against the sources below, never from memory.

Maintenance sessions start in `~/dotfiles` by user convention; that is what
makes this project-scoped skill discoverable. Do not add a global skill link or
a unified-prompt pointer.

## Ownership map

| Layer | Owner | Location |
| --- | --- | --- |
| Providers, auth, live config merges, session history, model catalogs | cc-switch (GUI + CLI, shared database) | `~/.cc-switch/`, `~/.codex/model-catalogs/` |
| System prompt and Waza rule blocks | `agent-config` Stow package in this repository | `~/dotfiles/agent-config/.agents/AGENTS.md`; the home paths below are links to it |
| Instruction delivery | Stow link chains from the same package; Kimi Code reads the path natively | `~/.agents/AGENTS.md`, `~/.claude/CLAUDE.md`, `~/.codex/AGENTS.md`, `~/.gemini/AGENTS.md`, `~/.pi/agent/AGENTS.md` |
| Third-party skills (Waza, Kami, …) | cc-switch skills feature | `~/.agents/skills/` plus per-app links |
| Third-party agent tools (MCP servers, plugins, hooks; e.g. LCU) | the tool's own installer and upstream docs; machine state | `~/.claude.json`, `~/.claude/plugins/`, `~/.claude/skills/<tool>`, the tool's own prefix; durable notes in `~/.cc-switch/MAINTENANCE.md` |
| Self-authored skills | this repository | `~/dotfiles/.agents/skills/`, mirrored in `~/dotfiles/.claude/skills/` |
| Launch commands | this repository | `zsh/.zshrc` abbrs; launch abbreviations in `zsh/.config/zsh/cc-switch.zsh` |
| Pi `SYSTEM.md` and `APPEND_SYSTEM.md` | Pi-specific system instructions, configurable through CC Switch | `~/.pi/agent/` |

Split principle: whoever authors the content maintains it; third-party content
flows through its upstream; cc-switch owns machine and account state.
`~/.agents/skills/` is cc-switch's managed SSOT — never edit it directly and
never track it in this repository.

## Step 0 — discover current state

- `~/.cc-switch/MAINTENANCE.md` when present: the machine's decisions,
  boundaries, failure history, and backup recipes. Read only the sections the
  task needs. It does not store live state — discover that with the commands
  below. Update it only when a durable decision, boundary, failure mode, or
  recipe changes.
- On macOS, run `ccswitch-update-check --check` before maintenance that opens the
  shared database. It reports the installed versions, both stable upstream
  releases, their schema versions, the newest eligible pair, Homebrew pins,
  and desktop update policy. An unavailable upstream or unknown schema leaves
  the upgrade unverified. Keep desktop automatic downloads off and both
  packages pinned. For an interactive check and upgrade, run `ccswitch-update-check`
  with both apps closed. The user confirms the target before any package
  replacement. The updater uses fixed, digest-verified releases including
  historical compatible versions, checks the live CLI schema in an isolated
  directory, and verifies both pins. See README → Agent Config.
  If replacement fails, the updater attempts to restore the prior versions
  and pins. On interruption or incomplete recovery, keep both apps closed,
  inspect the installed pair, and use the printed recovery file. Database
  restoration requires separate approval. Never use `brew uninstall --zap`
  or lower SQLite's `user_version`.
- cc-switch: `cc-switch --version`; `cc-switch provider list -a claude` and
  `-a codex` (the default app is claude; never run `provider current` — it
  prints the API key).
- Versions: `claude --version`, `codex --version`, `pi --version`, and the
  tool's own version command (e.g. `~/.local/share/lcu/current/bin/lcu --version`).
- Instructions and Prompts: run `./check agent-config live` from the repository
  root. It checks the five live Stow links, the instruction source against Git
  HEAD, and the Claude, Kimi, and Pi preset policy via read-only SQLite; Codex
  preset counts vary by machine and are not enforced. Report the affected path
  or preset count before taking action.
- Skills and plugins: `cc-switch skills list` (third-party matrix),
  `cc-switch skills scan-unmanaged` (expected: none), `claude plugin list`,
  `claude mcp list`, `codex mcp list`, `~/.codex/hooks.json` when present,
  Pi's `~/.pi/agent/mcp.json` when present, and `ls ~/dotfiles/.agents/skills`
  (self-authored). Codex's native `cua_repl`/`node_repl` are separate from
  LCU's MCP server.
- Agent tools: read the cross-layer notes in MAINTENANCE.md, then confirm live
  state with each tool's own status command (for example its MCP registration
  and `doctor`). LCU is exposed as `~/.local/bin/lcu` (symlink into its
  versioned prefix); the full path `~/.local/share/lcu/current/bin/lcu` always
  works. Do not infer versions, flags, or install steps from this skill.
- Before changing anything: `git status --short` in the repository; report
  uncommitted work and never treat it as approved.
- Before writing CC Switch state through the CLI, confirm the GUI is closed with
  `pgrep -fl "CC Switch.app"` — the process binary is also named `cc-switch`,
  and a bare `pgrep "CC Switch"` misses it.
- In this repository: `README.md` contracts, then `./check repo`. It validates
  the repository layout including the package links, not the live home links.

## Task routing

- **Provider, auth, model config** → cc-switch. Change through the GUI while it
  runs, or through the CLI while it is closed; back up first (recipe in
  MAINTENANCE.md). Live `config.toml` and `settings.json` are generated — never
  hand-edit them. Shared provider settings can take effect immediately,
  including through `cc-switch config common set`. After a live refresh, verify
  the affected tool-owned settings. If LCU hooks have drifted, use LCU's setup
  procedure in MAINTENANCE.md §10. Applying a Profile or restoring a cloud
  snapshot can also change other settings. Check the Profile's prompt selection
  before applying it and run `./check agent-config live` after either operation.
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
- **Antigravity CLI** → select the Agy target in CC Switch for shared skills.
  Use the desktop app if the installed CLI does not list Agy. Keep the global
  instructions and the status-line renderer in the Stow package. For setup,
  see README → Antigravity CLI.
- **DeepSeek Harness TUI** → the native DSH kernel discovers both
  `~/.agents/AGENTS.md` and `~/.agents/skills/` by default. The existing shared
  source covers it without enabling a second skill deployment in CC Switch.
- **Third-party agent tools** (MCP servers, plugins, hooks; e.g. LCU) → inspect
  current state, then install, update, or repair with the tool's own installer
  and current upstream documentation. They are not skills: never put them in
  `.agents/skills/` or track them in this repository. Record durable decisions
  and cross-layer effects in `~/.cc-switch/MAINTENANCE.md`; do not copy their
  manuals into this skill.
- **Self-authored skills** → this repository:
  `~/dotfiles/.agents/skills/<name>/SKILL.md` plus `agents/openai.yaml`, a
  `~/dotfiles/.claude/skills/<name>` mirror link, then `./check repo`. Mole's
  tracked upstream snapshot is refreshed by its own
  `.agents/skills/mole/scripts/upstream.sh`, not cc-switch.
- **Launch commands** → `zsh/.zshrc` and `zsh/.config/zsh/cc-switch.zsh` in this
  repository. Interactive Claude and Codex launches use PaneSkin's default
  theme when installed. Outside tmux, PaneSkin opens a Ghostty window.
  Use `command claude` or `command codex` for direct CLI operations such as
  version checks. Redirected input or output also uses the underlying CLI.
  Account operations live in the Python `cx-cli` Stow package. `cx current`
  lists selectors without querying quotas. `cx` queries the active managed
  account through Codex and the others through CC Switch. Either CLI may
  renew credentials during a live query. A failed query alone cannot prove
  expiry. Only interactive `cx <account>` can offer a confirmed re-login.
  `cx use <account>` switches and restarts the shared server. A failed switch
  or restart never initiates a quota check or login. See the
  [cx guide](../../../cx-cli/.local/share/doc/cx/README.md) for recovery.
  Prefer native cc-switch commands over extracting credentials or generating
  custom provider profiles. Distinguish global `provider switch` from
  per-launch `start`; check each app's implementation before assuming shared
  history, common settings, hooks, or authentication behave alike.
  For Codex, changing live files does not establish which account a running
  server uses. Treat official-account changes as global to clients sharing
  that server; restarting it may interrupt work, and reconnecting is not proof
  that a task continued. `--no-daemon` changes execution mode, not credential
  isolation. Confirm the source session has stopped before cross-provider
  resume. Keep machine-specific launch policy and verification limits in
  `~/.cc-switch/MAINTENANCE.md`.
- **New machine** → the `deploy-dotfiles` skill.

## Change protocol

1. Discover live state; before changing anything, report a short summary:
   agents/providers, instruction links, skills, plugins/MCP, agent tools,
   pending items.
2. Identify the owning layer for every change (Ownership map) and state the
   blast radius; wait for approval on the agreed scope.
3. Back up the affected state first: cc-switch database/live config per
   MAINTENANCE.md; tool config with the tool's backup or a copy next to it.
4. Apply the smallest change through the owning interface, never by
   hand-editing generated files.
5. Verify with the narrowest command in the matrix below.
6. Update the affected MAINTENANCE.md section only if the change alters a
   durable decision, boundary, failure mode, or recipe: date, change,
   verification. Do not record routine live state there.
7. Report what changed, what was verified, and what remains manual.

| Layer | Verify with |
| --- | --- |
| Providers | `cc-switch provider list -a claude` / `-a codex` (never `provider current` — it prints the key) |
| Credentials | `stat -f '%Sp %N' ~/.claude/settings.json ~/.claude.json ~/.cc-switch/cc-switch.db` — expect 600/700; recheck after writes |
| Instructions and Prompts | `./check agent-config live`, including after CC Switch upgrades |
| Third-party skills | `cc-switch skills list`; `cc-switch skills scan-unmanaged` (expect none) |
| Self-authored skills | `./check repo` |
| Claude plugins/MCP | `claude plugin list`; `claude mcp list` |
| Codex MCP/hooks | `codex mcp list`; `~/.codex/hooks.json` when present |
| Agent tools | the tool's version and status (e.g. `~/.local/share/lcu/current/bin/lcu --version`; `~/.local/share/lcu/current/bin/lcu doctor`) |
| Launch commands | `./check zsh` |

Use the explicit `live` selector for this machine. `./check repo` validates
tracked layout and package links.

## Red lines

- Leave Prompts alone for Claude, Codex, Kimi, and Pi. Keep zero presets for
  Claude, Kimi, and Pi; Codex preset counts vary by machine and are not
  enforced by the live check. Desktop v4.0.61 attempts startup import when the
  entire shared `prompts` table is empty; where a machine uses that safeguard,
  keep one inactive Codex preset to prevent the import. Enabling a preset can
  write through a Stow link into the repository. Pi's active state is inferred
  from its native `AGENTS.md`. Disabling an active Pi preset can remove its
  link. See README → Agent Config and MAINTENANCE.md §9.
- Never hand-edit a linked path (`~/.agents/AGENTS.md`, `~/.claude/CLAUDE.md`,
  `~/.codex/AGENTS.md`, `~/.gemini/AGENTS.md`, `~/.pi/agent/AGENTS.md`); edit the repository source.
- No provider switching, history migration, backup restores, or paid-API probes
  without an explicit request; end tasks on the provider the user left active;
  mask credentials in output (prefix and length only). `cc-switch provider
  current` prints the full API key — do not run it or save its output.
- Credential-bearing files and backups stay 0600 with 0700 parent directories;
  cc-switch/tool refreshes may recreate them with the umask, so recheck after
  writes.
- One writer at a time: no CLI or database writes while the CC Switch GUI runs.
- No credentials, tokens, or machine-private state in this repository; no
  commits or pushes unless asked.

## Known failure modes (verify before relying on them)

- If an active preset for Claude, Kimi, or Pi appears, report the counts and
  link status. Leave Prompts untouched. Any repair requires a separate approved
  change with the current CLI and desktop behavior verified first. Use one
  writer and back up the database before the approved repair.
- If the links are intact and the source differs from HEAD, inspect the working
  tree and staged diffs. A deliberate edit also triggers this finding. Confirm
  ownership of the changes before committing or restoring the source.
- cc-switch-cli archive downloads can fail with a decode or timeout error for
  large skill repositories. Confirm against the installed version, fall back to
  the GUI, and record the outcome in MAINTENANCE.md.
- If a live instruction link has drifted, compare its content to the repository
  source. After approval, move the conflicting entry aside as a backup. Preview
  with `stow -nRv -t "$HOME" agent-config` from the repository root, then apply
  `stow -Rv -t "$HOME" agent-config` and verify with `./check agent-config live`.
  Hand-made direct links conflict with later Stow runs. `--adopt` can overwrite
  the tracked source with a stray copy.

## Sources of truth — check current, never hardcode

- cc-switch CLI: github.com/SaladDay/cc-switch-cli · GUI: github.com/farion1231/cc-switch
- Claude Code memory, rules, skills: code.claude.com/docs
- Waza rules and skills: github.com/tw93/Waza (pull from `main`)
- Codex: developers.openai.com/codex · Kimi Code: kimi.com/code/docs · Pi: its package docs
- This machine and this repository: `~/.cc-switch/MAINTENANCE.md`, `README.md`

Keep this skill thin: route to the sources above instead of duplicating them.
Add a `references/` file only for knowledge that has no home elsewhere.
