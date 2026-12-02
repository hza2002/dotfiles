# Linux Deployment Path

Use this path for Ubuntu, Debian, and WSL2. Treat a remote server as potentially
shared until discovery proves otherwise.

## Audit the Target

Collect read-only evidence for:

- distribution, release, architecture, kernel, WSL status, hostname, timezone,
  disk, memory, and current shell;
- login identity, home ownership, groups, sudo capability, active sessions, and
  whether sudo requires a password;
- for SSH deployments, authentication, authorized-key modes, password-login
  policy, keepalives, and a second usable access path;
- installed packages, user-local binaries, package sources, existing dotfiles,
  shell plugins, Neovim state, tmux sessions, and conflicts;
- outbound access to package and Git hosts and any approved proxy.

Do not expose other users' files, password hashes, private keys, tokens, shell
history, or credentials. For distributions outside Ubuntu or Debian, stop after
the audit and ask before adapting package management.

## Confirm Access and Privilege

State the account, home, login shell, sudo policy, and whether system-wide
effects are allowed. Include the SSH-key and password-login policy for targets
accessed through SSH or when SSH setup is requested.

When account, SSH, sudoers, or daemon changes are approved:

1. Show the exact change and rollback first.
2. Keep the current administrative session open.
3. Install public keys only; never copy a private key.
4. Verify continued access from a fresh session and the approved sudo behavior
   before continuing. Use a second SSH login for remote access or SSH changes.

Do not default to unrestricted passwordless sudo on a shared server.

## Install the Linux Profile

When coding agents are selected, link `agent-config` to install their shared
instructions. The `cx-cli` account commands require cc-switch with configured
Codex providers.

Read the current README contracts before selecting providers. The normal
headless profile is `bat btop cx-cli gnupg nvim starship tmux yazi zsh`; omit `gnupg` on
a host that does not sign commits, and do not deploy macOS-only, GUI-only,
`tools`, `chrome-icon`, Raycast, Yabai, SketchyBar, or Ghostty packages to a
server.

Apply the following package instructions only to modules in the agreed contract.

- Use `apt` for approved stable system dependencies.
- Use the official signed Yazi APT repository described by the current upstream.
- Install Neovim's official stable release under `~/.local`; do not use the
  older Ubuntu or Debian package.
- Use pinned upstream release artifacts under `~/.local` when the repository
  contract rejects or cannot obtain a distribution package.
- Keep shell plugins, editor plugins, caches, and application state user-local.
- Restore Neovim's pinned revisions with `nvim --headless "+Lazy! restore" +qa`
  before any other Neovim launch, then let the plugin builds, Mason packages, and
  tree-sitter parsers it triggers finish. A launch that installs the newest
  revisions instead rewrites `lazy-lock.json` through its Stow link.
- Include SDKs and runtimes when a selected module requires them or when the
  device's contract selects them as optional toolchains. Include databases,
  containers, agents, and GPU tooling only when explicitly selected.

Run `apt update` only when needed for an approved transaction. Show the exact
system package transaction before installing it. Do not incidentally run
`apt upgrade`, `apt autoremove`, restart unrelated services, or reboot.

## Deploy Without Forking the Workstation Config

- Back up conflicting user files with ownership and modes preserved.
- Keep existing Bash startup files unless replacement is explicitly approved.
- Change the login shell only after a fresh Zsh startup succeeds.
- Apply server-specific requirements as a visible downstream patch or machine
  state; do not add a global environment flag or disable shared configuration
  merely to satisfy one host.
- Configure a stable host-reachable proxy when needed. Do not hard-code a
  transient container address.

## Verify Linux

Use a fresh session on the target. Use SSH for a remote deployment and a new
local terminal for local Linux or WSL. Apply these checks to modules and access
methods on the device's acceptance list.

- identity, home ownership, shell, and approved sudo behavior;
- login and interactive Zsh startup without errors;
- PATH ordering and actual command resolution;
- for Zsh, load its configured plugins and verify commands required by the
  README and the selected Linux integrations. An optional abbreviation such
  as `lzd` requires its target only when LazyDocker is included. Verify
  `alias rm='trash-put'` when trash-cli is installed.
- Stow targets and any server-local diff;
- Neovim pins: `git status --porcelain -- nvim/.config/nvim/lazy-lock.json` is
  clean and every installed plugin directory sits on its locked commit;
- GnuPG terminal pinentry on signing hosts, tmux start/detach/reattach, Neovim plugin/tool
  completion, Yazi plugins, Bat theme/cache, Starship, btop transparency, and
  trash behavior;
- proxy name resolution and an end-to-end request when proxying is included;
- a second SSH connection succeeds when remote access or an SSH change is
  part of the deployment.

Report pending service restarts or reboot notices without acting on them.
