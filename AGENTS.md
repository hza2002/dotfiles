# Repository Instructions

Act like a senior engineer: be concise, direct, and execution-focused. Prefer
small, maintainable solutions over abstractions and extra dependencies.

Read `README.md` and the relevant package sources before acting. This repository
uses GNU Stow packages with `--no-folding`; preserve package boundaries and keep
generated files, caches, credentials, private inventories, and other machine
state out of Git.

Review and discuss proposed changes before modifying files. After approval,
change only the agreed scope and run the narrowest relevant checks for each
touched component, such as `./check sketchybar volume` or `./check tmux`, even
when committing several components at once. Existing test scripts can also run
directly during iteration. Do not run unrelated component checks after each
local edit. Run the full `./check` only when changing shared checking or
linking behavior (the `check` script, `.stowrc`), or when the user explicitly
asks for repository-wide validation. Do not commit or push unless explicitly
asked.

**Zsh startup ownership.** Keep `.zshenv` quiet. Put shared PATH and toolchain
changes in `zsh/.config/zsh/environment.zsh`. Login shells load it from
`.zprofile` after macOS `path_helper`. Non-login interactive shells and
`zsh -c` load it from `.zshenv`. Keep aliases, plugins, completion and key
bindings in `.zshrc`. Test both direct commands and login shells.
Before adding an exception, reproduce the missing environment in a specific
launch mode, document it beside the guard and in the README, and cover it in
`./check zsh`. Preserve an already correct inherited PATH and tolerate absent
optional tools.

For tmux tests, clear inherited `TMUX` and `TMUX_PANE` and select a private
test socket explicitly on every tmux invocation, including cleanup. A
temporary `HOME` alone still allows access to the user's active server.

Installation tooling is a consumer of the dotfiles. It may install external
dependencies, link selected packages, pause for manual steps, and verify the
result, but it must not rewrite tracked configuration to make a machine pass.
Keep macOS-only behavior out of Linux and headless profiles.

Use `.agents/skills/deploy-dotfiles` for a complete macOS, Ubuntu, Debian, or
WSL2 initialization or migration. Read only its matching platform reference
unless one request spans both platform families.

Use `.agents/skills/agent-config` to maintain the cross-agent configuration
stack: cc-switch providers, the unified system prompt and Waza rules, skills,
and launch commands. Tracked skills live in `.agents/skills/`, mirrored in
`.claude/skills/`.

Use `.agents/skills/mole` for macOS cleanup, disk inspection, and maintenance
of the tracked Mole skill snapshot.
