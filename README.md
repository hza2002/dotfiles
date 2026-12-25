# Dotfiles

Personal configuration for initializing a new Apple Silicon Mac, Ubuntu or
Debian host, or WSL2 environment. The repository initializes machines; it is not
a continuous multi-host synchronization system.

## Deployment Model

Complete machine setup is agent-assisted. The tracked `deploy-dotfiles` skill
audits the target, follows the installation contracts in this README, links
explicit GNU Stow packages, and verifies the result. The repository deliberately
does not provide or maintain a standalone bootstrap program.

Deployment verifies the repository modules already installed on the target
and any additions requested for that device. Each Raycast extension counts
as its own module. A missing or partial installation on the agreed list is
reported as incomplete.

The repository includes configuration for multiple workflows. Choose optional
integrations and development toolchains per device. Use the same `main`
branch and link only the chosen packages. A missing optional tool should
leave unrelated commands usable. Install dependencies during deployment,
never during shell startup.

Tracked dotfiles remain configuration source. Module-owned installers handle
the few operations that need deterministic local behavior, while `./check`
provides scoped checks and the repository-wide validation gate. Stow runs from
the repository root. With `--no-folding`, applications can create local files
beside the links. An in-place write changes the linked source. An atomic
replacement can turn the home link into a local file; review any differences
before restoring the link.

Neovim's `~/.config/nvim/plugin/` and `~/.config/nvim/CHEATSHEET.md`, and
Yazi's `~/.config/yazi/plugins/` and `~/.config/yazi/flavors/`, belong to
each device. Stow skips these paths even if a checkout contains generated
files. On an existing installation, inspect the paths and their contents for
old symlinks into this checkout. Restowing leaves those links in place.
Back up any contents you want to keep, unlink only the checkout links, and
restore the contents locally. For Yazi, `ya pkg install` restores the packages
declared in `package.toml`. Preserve local files and links to other locations.

When upgrading an existing Mac from the old `bin` and `automation/chrome-icon`
layout, refresh the packages installed on that machine. For example:

```sh
stow -nRv -t "$HOME" tools chrome-icon zsh nvim sketchybar
stow -Rv -t "$HOME" tools chrome-icon zsh nvim sketchybar
```

Inspect the old Chrome template at
`~/.local/share/automation/com.ghot.chrome-custom-icon.plist.template`,
entries under `~/.config/sketchybar/tests/`, and the former `~/.local/bin/rm`
and `~/.local/bin/bing` shortcuts, plus the old `~/.local/bin/macism-nvim`
entry. Unlink dangling symlinks that still point into the retired paths.
Inspect `~/.config/sketchybar/helper/helper` and
`~/.config/sketchybar/plugins/icon_map.sh` even when they still resolve.
If either is a symlink to the generated file in the checkout, unlink that
symlink and keep any regular local file. Regenerate a missing icon map with
`~/.config/sketchybar/scripts/install-app-font`. Restart SketchyBar to rebuild
a missing helper. Start a new interactive Zsh to load its new `rm` alias.

## Color Policy

Terminal applications use their native Gruvbox themes or plugins rather than a
generated shared theme. Prefer colors from the original Gruvbox palette; use
Gruvbox Material only for roles the original palette does not provide or when a
softer Material variant is intentional. Non-palette colors require a documented
functional reason.

The tmux package keeps tmux-native snapshots of both palettes under
`.config/tmux/palettes`. Each snapshot pins its upstream source revision. Review
the upstream diff before updating a snapshot; palette updates are never applied
automatically.

## Getting Started

Clone the repository, enter it, and start an agent that supports repository
skills:

```bash
git clone https://github.com/hza2002/dotfiles.git ~/dotfiles
cd ~/dotfiles
```

Ask the agent to use `$deploy-dotfiles` to initialize the machine. It presents
the applicable deployment contract and waits for approval before changing the
system. Git and a repository-skill-aware agent are the only entry-point
requirements; the skill handles platform-specific requirements and resumable
deployment.

For ongoing maintenance from this checkout, use the [agent-config skill](.agents/skills/agent-config/SKILL.md)
for providers, instructions, and skills. Use the [Mole skill](.agents/skills/mole/SKILL.md)
for macOS disk inspection, cleanup previews, and updates to its upstream snapshot.

## Zsh

The Zsh package targets Zsh 5.9 or newer on macOS and Linux. macOS uses the
system `/bin/zsh`; installing a second Homebrew Zsh is unnecessary.

- [`.zshenv`](zsh/.zshenv) sets quiet defaults. It loads the shared environment
  for non-login command shells (`-c`) and interactive shells.
- [`.zprofile`](zsh/.zprofile) loads Homebrew and the same environment for
  login shells, after macOS `path_helper`.
- [`environment.zsh`](zsh/.config/zsh/environment.zsh) owns tool discovery,
  PATH precedence and project version selection. When
  `~/.config/zsh/local.zsh` exists, it is sourced at the end for machine-local
  settings such as host credentials or `EDITOR`. Keep this file quiet and
  outside the checkout. Git and Stow ignore the package copy.
- [`.zshrc`](zsh/.zshrc) owns interactive behavior, plugins, aliases, key
  bindings, and completion.
- [`.config/fzf`](zsh/.config/fzf) contains the fzf shell integration and
  preview script.
- [`.config/zsh/cc-switch.zsh`](zsh/.config/zsh/cc-switch.zsh) defines the
  provider launch abbreviations.

### Startup order and inheritance

Login and interactive modes are independent. With normal startup enabled,
Zsh reads the applicable files from left to right.

| Invocation | `.zshenv` | `.zprofile` | `.zshrc` |
| --- | --- | --- | --- |
| `zsh -lic '…'` | yes | yes | yes |
| `zsh -lc '…'` | yes | yes | no |
| `zsh -ic '…'` | yes | no | yes |
| `zsh -c '…'` | yes | no | no |

SSH commands and GUI agents can start `zsh -c` with only system directories
in PATH. They get the same development tools as login shells without loading
interactive abbreviations or launch wrappers. Ordinary `zsh script.zsh`
invocations inherit the caller's PATH. Zsh startup files do not configure
programs launched directly by a GUI.

Keep explicit project paths ahead of defaults. In particular, an active
venv or Conda environment takes precedence over uv's default Python, and
macOS mbx precedes rustup when installed. Homebrew completion files must
be available before Oh My Zsh runs compinit in each interactive shell.

With fnm, install a default Node and the versions your projects declare.
Open a new shell after setting the first default. Until then, interactive
shells initialize fnm without running `fnm use` on every directory change.
Once a default is present they use the native directory hook. For direct commands,
[`fnm-exec/node`](zsh/.config/zsh/fnm-exec/node) and its npm, npx and pnpm
links ask `fnm exec` to resolve the version at the working directory, including
parent directories. A missing version fails the requested Node command
while other commands such as Git keep working. No versions are installed
by startup scripts. Outside a project, direct commands use the fnm default
even if the parent terminal selected another version with `fnm use`.

Run `stow -t "$HOME" zsh` after pulling new files. The startup tests in
`./check zsh` use fixtures. Also check `node -v` from a project subdirectory
in a fresh terminal and via `zsh -c` to verify the installed toolchain.

### Interactive setup

Linking the package before installing Oh My Zsh is safe. The shell still
sets up the trash alias and the shared environment. Abbreviations and
lazy Conda initialization require their plugins. The `ls` abbreviation
also requires Eza. A usable fallback shell does not mean installation is
complete. Verify the tools and plugins selected for the device separately.

The shell initializes Starship when it is installed. Starship
configuration is owned by its separate package because Yazi consumes it too.

Plugin updates display reminders and run when explicitly requested.

Read these files for the current behavior. Plugin names, aliases, key bindings,
and optional tool paths are intentionally not duplicated here.

The deployment contract for this package is:

- use the system Zsh and Homebrew dependencies on macOS, and apt on Ubuntu or
  Debian;
- install Eza as the interactive `ls` replacement;
- install incompatible or unavailable Linux tools from pinned upstream releases
  under `~/.local`, with commands exposed through `~/.local/bin`;
- install [Oh My Zsh](https://github.com/ohmyzsh/ohmyzsh) and the custom plugins
  below by following each upstream repository's current installation and update
  instructions;
- stop for user input instead of replacing an unknown existing installation.

| Plugin | Upstream repository |
| --- | --- |
| `autoupdate` | `https://github.com/TamCore/autoupdate-oh-my-zsh-plugins` |
| `fzf-tab` (when fzf is installed or selected) | `https://github.com/Aloxaf/fzf-tab` |
| `you-should-use` | `https://github.com/MichaelAquilina/zsh-you-should-use` |
| `zsh-abbr` | `https://github.com/olets/zsh-abbr` |
| `zsh-autosuggestions` | `https://github.com/zsh-users/zsh-autosuggestions` |
| `zsh-completions` | `https://github.com/zsh-users/zsh-completions` |
| `zsh-history-substring-search` | `https://github.com/zsh-users/zsh-history-substring-search` |
| `zsh-lazyload` | `https://github.com/qoomon/zsh-lazyload` |
| `zsh-syntax-highlighting` | `https://github.com/zsh-users/zsh-syntax-highlighting` |
| `zsh-vi-mode` | `https://github.com/jeffreytse/zsh-vi-mode` |

These repositories currently follow their upstream default branches; the
dotfiles do not pin their commits. [`.zshrc`](zsh/.zshrc) remains the source of
truth for which plugins are enabled.

Zsh uses native Tab completion on devices without fzf. Install fzf 0.66 or
newer for Ctrl-R history with timestamps. Versions 0.48 through 0.65 keep
their own history widget. Earlier versions lack `fzf --zsh`. Verify Tab
selection and Ctrl-R in a fresh interactive shell.

### Optional development toolchains

Choose the toolchains a device needs and reuse its compatible installations.
One Zsh package contains the integrations for all of them.

| Integration | What to install and verify when selected |
| --- | --- |
| Java | Install the required JDKs. For jenv, register each JDK and run `jenv rehash`. Direct commands use its shims so `.java-version` works without shell hooks. The interactive `jenv` command loads the hook on first use with zsh-lazyload. Check `java -version` as well as `jenv version` after upgrades. A moving Homebrew link can outlive its original version label. |
| CUDA | Linux shells add the toolkit under `/usr/local/cuda` only when its `nvcc` is executable. A driver-only system needs no toolkit paths. |
| Conda | The shell loads the Miniconda hook on first use when the installation under `~/miniconda3` provides the command. An existing Conda function or another executable earlier in PATH takes precedence. Verify activation of a project environment. |
| Node.js | Use fnm when the device needs per-project version selection. Install the required Node versions and verify selection at shell startup and on directory changes. |
| Rust | Install rustup and the project toolchain. On macOS, optionally install mbx and run `mbx setup` after reviewing target protection. Verify with `zsh -lc 'whence -a cargo; cargo -V; mbx doctor'` and `zsh -c 'whence -a cargo'`. |

For Maven, run `jenv enable-plugin maven` and `jenv rehash` once in an
interactive Zsh session. Confirm `command -v mvn` points to the jenv shim.
Check `mvn -o --version` inside a project and outside it. The shim selects the
JDK at invocation time, including after `cd` in a non-interactive shell.

Project wrappers such as `./mvnw` and `./gradlew` bypass the shims. Use
`jenv exec ./mvnw` to pass the project JDK to a wrapper. For Gradle, choose a
[compatible runtime](https://docs.gradle.org/current/userguide/compatibility.html)
for the wrapper version and use a Java toolchain for older compile targets.
For example, with JDK 27 registered and a compatible Gradle version, use
`JENV_VERSION=27 jenv exec ./gradlew build`. This can run Gradle on JDK 27
while the project's toolchain compiles with JDK 8.

Before the first mbx build, add checkouts that run binaries from
`target/release` to [`target.keep`](https://mr-boxington.jdx.dev/managed-targets#keep-or-evict-specific-checkouts).
mbx can move the entire target directory and leave a symlink. Keep per-device
budgets, checkout paths and generated editor settings outside Stow. The login
profile sources `~/.cargo/env` when available. Without mbx,
verify only `cargo -V` in a fresh login shell.

The shell also supports uv-managed Python environments.
Dependencies of a selected module still apply. For example, a Raycast extension
can build with an existing compatible Node and npm installation.

## cx-cli

The [cx-cli package guide](cx-cli/.local/share/doc/cx/README.md) covers
live Codex quota queries, account switching, and local diagnostics. CC Switch
manages logins. For the active managed account, `cx` asks Codex for its own
quota. Other accounts use the CC Switch CLI.

With Python 3, Codex CLI and CC Switch CLI installed, run `stow cx-cli` from
the repository root. The package links the command in `~/.local/bin`, its
reader in `~/.local/lib/cx` and the guide in `~/.local/share/doc/cx`.
Use `cx current` to list configured accounts without a quota request.

## Starship

The Starship package provides the shared Gruvbox prompt configuration used by
Zsh and Yazi. Install Starship before linking the package on macOS, Ubuntu,
Debian, or WSL.

## btop

The btop package selects its built-in `gruvbox_dark_v2` theme and disables the
theme background so terminal transparency remains visible. Its tracked config
also disables automatic saves. Make persistent changes in the dotfiles.

Before linking, verify `btop --version` is at least
[1.4.6](https://github.com/aristocratos/btop/releases/tag/v1.4.6). Older
versions ignore `save_config_on_exit` and can rewrite the tracked file through
the Stow link. Use Homebrew on macOS or apt on Ubuntu or Debian. If apt only
offers an older version, install a pinned upstream release under `~/.local`
or leave the package unlinked.

## Bat

The Bat package keeps the custom Gruvbox Material theme used by the shell and
file previews. Use Homebrew on macOS and apt on Ubuntu 24.04 or newer. Ubuntu's
package may expose only `batcat`; when `bat` is absent, deployment must link
`~/.local/bin/bat` to the installed `batcat` executable.

After linking the package, run `bat cache --build` and verify that
`gruvbox-material-dark` appears in `bat --list-themes`. The generated cache is
runtime data and must not be stored in this repository.

## GnuPG

The GnuPG package configures pinentry for signed Git commits. It uses the native
macOS prompt in a regular local shell and the terminal prompt in tmux, over SSH,
and on Linux or WSL. Install GnuPG plus `pinentry-mac` on macOS, or GnuPG plus
`pinentry-curses` on Ubuntu or Debian.

A host that never signs commits, such as a headless server, does not need this
package: link it only where a signing key exists. The Zsh configuration tolerates
its absence because `GPG_TTY` is exported only when the shell has a terminal.

Before linking the package, create `~/.gnupg` with mode `0700`. After linking,
restart the agent with `gpgconf --kill gpg-agent` and verify a signed commit or
equivalent signing operation. Private keys, trust data, and the selected Git
signing key are machine state and must not be stored in this repository.

## tmux

The tmux package targets tmux 3.8 or newer. Runtime gates retain fallbacks for
older versions: 3.5 adds `extended-keys-format csi-u`, and 3.7 switches to
`message-format` with styled prompt labels and hints. The copy-mode margin
bindings assume tmux 3.8 scroll semantics. [`tmux.conf`](tmux/.config/tmux/tmux.conf)
is an ordered entrypoint; the files in [`conf`](tmux/.config/tmux/conf) own
options, bindings, theme inputs, plugins, and final UI overrides. Ordinary
reloads skip plugin initialization, so restart tmux after changing theme inputs
or plugin declarations. The scripts directory includes a Ghostty-only cursor
sampling helper: when a selected TUI pane hides its hardware cursor, tmux briefly
exposes the pane center so Ghostty can animate the cursor trail to its destination.

TPM declares and loads `hza2002/tmux-agent-sidebar`. On development machines,
`~/.config/tmux/plugins/tmux-agent-sidebar` may instead link to the maintained
local working copy, so source and release builds are available immediately.
While that link is active, update the working copy directly rather than asking
TPM to update the sidebar because TPM follows the link into the checkout. Local
source changes and reviewed upstream merges take effect only after
`cargo build --release`; the runtime never checks or downloads GitHub Releases.

Copy mode targets the clipboard of the attached terminal client through OSC 52,
including through SSH and nested tmux sessions. Unsupported terminal clients
still retain the selection in tmux's paste buffer.

The deployment contract for this package is to install tmux, TPM, the TPM
plugins declared in `conf/plugins.conf`, sesh, and fzf; optionally replace the
TPM sidebar checkout with the maintained local working-copy link for development;
build its release binary with Cargo; then configure sidebar hooks for installed
agents. Macism is required only on macOS.
Clipboard integration does not require platform-specific packages; terminal
clients must permit OSC 52 writes.

## Yazi

The Yazi package targets Yazi 26.8.15 or newer on macOS and Linux. The five
tracked files under [`yazi/.config/yazi`](yazi/.config/yazi) are configuration
source; plugins and flavors are generated runtime data and must not be stored in
the repository.

The deployment contract is to use Homebrew on macOS and Yazi's
official signed stable APT repository on Ubuntu or Debian. Install the complete
integration set: file, Git, Starship, Lazygit, Ouch, FFmpeg, 7-Zip, jq, Poppler,
fd, ripgrep, fzf 0.53 or newer, zoxide, resvg, and ImageMagick 7.1.1 or newer.
After Stow links the package, run `ya pkg install` to install the revisions and
hashes pinned in [`package.toml`](yazi/.config/yazi/package.toml). Linux desktop
systems additionally need a supported clipboard helper; headless hosts do not.

## Neovim

On devices that use this configuration, run `stow -d . -t "$HOME" nvim` from
the repository root. Verify that `~/.config/nvim/init.lua` links to this
checkout's `nvim/.config/nvim/init.lua` and that `stow -nv -d . -t "$HOME" nvim`
reports no pending links or conflicts. Linking works offline and can precede
installation of the editor.

When you are ready to install plugins, start `nvim` with Git and network
access. The configuration bootstraps lazy.nvim, which installs missing
plugins. Use Neovim 0.12 or newer from Homebrew on macOS or the official
stable release archive under `~/.local` on Linux or WSL. Language support and
tooling are configured in [`lazyvim.json`](nvim/.config/nvim/lazyvim.json)
and [`lua/plugins`](nvim/.config/nvim/lua/plugins). [LazyVim installation](https://www.lazyvim.org/installation)

To align an existing installation with `lazy-lock.json`, run `:Lazy restore`
inside Neovim. Editor operations can write through the Stow links, so review
changes to `lazy-lock.json` and `lazyvim.json` before committing them.
[lazy.nvim lockfile](https://lazy.folke.io/usage/lockfile)

LazyVim's startup news popup is disabled to keep its read status out of
`lazyvim.json`. Press `<leader>L` to open the changelog.

Standalone Neovim enables Dart support if it finds Dart or Flutter at
startup. Flutter Tools manages the language server when Flutter is available.
For FVM, start Neovim inside the project so it can resolve
`.fvm/flutter_sdk/bin/flutter`. Restart Neovim after installing the SDK.
The macOS input method plugin requires `macism` on PATH.

Standalone Neovim uses Yazi to browse directories when both `yazi` and `ya`
are available. If either command is missing, `nvim <directory>`,
`<leader>e`, and `<leader>E` open Neo-tree. From a file buffer,
`:edit <directory>` can use Neovim's built-in netrw browser.

## macOS Personal Utilities

The `tools` and `chrome-icon` packages target personal macOS
workstations. From the repository root, run `stow tools` to link
`gruvifier`, `ricon`, `tmux-send-at`, and `ccswitch-update-check` into
`~/.local/bin`. The agent-config skill maintains the CC Switch checker.

Install the Homebrew formulas `uv` for `gruvifier` and `fileicon` for the
icon utilities. Chrome Icon uses the `google-chrome` cask. Running `gruvifier` invokes `gruvbox-factory@latest`
through `uvx`. The directories `~/Pictures/icons` and `~/Pictures/unreviewed`
are user-owned machine state.

For scheduled input to tmux panes, install the Homebrew `pueue` formula and
start its service with `brew services start pueue`. Pass the exact pane ID
or a full `session:window.pane` address with numeric indexes. The scheduler
rejects partial matches and missing targets before it contacts Pueue.

From the repository root, link Chrome Icon with
`stow chrome-icon`, then run
`~/.local/libexec/install-chrome-icon-agent` to render the current home directory
into `~/Library/LaunchAgents/com.ghot.chrome-custom-icon.plist`. Register that
generated plist in the current GUI domain and verify the LaunchAgent. The
generated plist is machine state and is not stored in Git.

Run `gruvifier` and `ricon` only on explicit request. They modify images
and application icons respectively, and `ricon` requests elevated access.

### Optional frp-panel client

Run `stow frpp`, then provision the private frp-panel v2 agent file at
`~/.config/frpp/agent.env` with mode 0600. Run `~/.local/libexec/install-frpp-agent`.
It checks for the agent command and preserves an existing executable. Fresh
installs verify the official alpha binary against the SHA-256 for 0faaaca.
If alpha has moved, verify the new release before updating both digests.
The launcher records only selected events in `~/Library/Logs/frpp`.
Keep binaries, credentials, logs and generated plists outside Git.

For first registration, run `launchctl enable "gui/$(id -u)/com.ghot.frpp"` then
`launchctl bootstrap "gui/$(id -u)" "$HOME/Library/LaunchAgents/com.ghot.frpp.plist"`.
The agent starts at login. Check `launchctl print "gui/$(id -u)/com.ghot.frpp"`
and open a new tunnel session. When using Clash TUN, preserve
`PROCESS-NAME,frpp,DIRECT` in the active profile's prepended rules.

## Yabai

The Yabai package configures the macOS window-management stack. Deployment
requires the Homebrew formulas `asmvik/formulae/yabai`,
`asmvik/formulae/skhd`, `felixkratz/formulae/borders`, and `jq`. The qualified
formulas come from two non-core upstream maintainer taps; the agent must show
their sources and ask before adding them.

Grant Accessibility access to yabai and skhd, and Screen Recording access to
yabai. The scripting addition also requires manually configuring the partial
SIP mode documented for the installed yabai release from macOS Recovery.
Deployment must pause for this step and must not attempt to change SIP.

After linking the Yabai package, run `suyabai` to install the validated,
hash-bound sudoers rule and load the scripting addition. Run it again whenever
Homebrew upgrades yabai; no shell update command calls it automatically. Start
the daemons with `yabai --start-service`, `skhd --start-service`, and
`brew services start borders`.
Apply later configuration changes with
`yabai --restart-service`, `skhd --restart-service`, and
`brew services restart borders` rather than executing `yabairc` directly, which
would append duplicate rules and signals to the running process.

Yabai reserves 32 points and sends focus events only when both the
SketchyBar executable and configuration are present. Restart Yabai after
adding or removing SketchyBar.

## SketchyBar

The SketchyBar package is a macOS-only desktop module built around the configured
Yabai module and SketchyBar. Read the files under
[`sketchybar/.config/sketchybar`](sketchybar/.config/sketchybar) for its current
behavior. Its startup script attempts to disable the standard macOS volume
overlay for the current login session.

Deployment requires Xcode Command Line Tools; the Homebrew formulas
`felixkratz/formulae/sketchybar`, `jq`, `switchaudio-osx`, and `fastfetch`; and
the casks `font-jetbrains-maple-mono` and `swiftdialog`. The qualified formula
comes from a non-core upstream maintainer tap; the agent must show its source
and ask before adding it. The private `XQzhaopaiti0517` font must be installed
manually. Deployment pauses when it is missing.

After installing dependencies and fonts, link the package with Stow, run
[`scripts/install-app-font`](sketchybar/.config/sketchybar/scripts/install-app-font),
start SketchyBar, and verify the bar and helper processes. The installer fetches
`sketchybar-app-font` and generates `plugins/icon_map.sh`. The compiled helper
and generated icon map are local runtime files. Stow excludes both and the
package tests in `sketchybar/tests/`.

The Wi-Fi icon uses local connection status. Opening its popup while connected
shows the local address and gateway immediately, then queries ipwho.is for
the public address and region. Network changes and wake events close the popup.

SketchyBar's Homebrew-managed stdout and stderr remain under
`/opt/homebrew/var/log/sketchybar`. Logs produced by this configuration are
kept together under `~/Library/Logs/sketchybar`, with separate files for config
loading, the helper, and caffeinate. Caches, locks, and persistent state remain
in their owning runtime directories and are not stored in Git.

## Ghostty

Ghostty attaches to the `scratch` tmux session on macOS or creates it on
first launch. Create `~/repo/scratch` to use it as the new session's working
directory. The configuration requires tmux, Ghostty 1.3 or newer, and the Homebrew cask
`font-jetbrains-maple-mono`. Read [`config`](ghostty/.config/ghostty/config) for
the current terminal behavior and tmux key translations. The tracked cursor
shader is configuration source; the combined shader retains the smear shader's
upstream revision and MIT notice in its file header.

## Raycast

Raycast extensions are maintained as source under [`raycast/extensions`](raycast/extensions).
Each extension is bundled with `npm run build` before type checking, tests and lint.
The generated bundle and typings are local runtime output and are not tracked.

[Via](raycast/extensions/via/README.md) uses the local `~/.local/bin/via`
CLI for proxy and AI routing, latency checks, and VPN connections. Install
that CLI first. Its private repository owns the VPN setup guide and the
versioned JSON contract. The [network-control skill](.agents/skills/network-control/SKILL.md)
routes maintenance work. Machine configuration and credentials stay local.

The Server extension discovers hosts from `~/.ssh/config`, orders them by most
recent use, and opens the selected host in Ghostty, attaching to a tmux session
where the remote has one. By default, Server creates a new Space on the
focused display through yabai and verifies that the Ghostty window landed
there. If creation or focus fails, it reports the error. Choose
`Open in Current Space` to skip yabai. Comments above a `Host` line annotate the row.
Recent use comes from `~/.zsh_history` and the extension's own Raycast storage.
When a host is selected, public DNS results from Cloudflare are cached for an
hour. Eligible public IP addresses can be sent to ipwho.is for geolocation.
Those results are cached for 30 days. See the [Server lookup rules](raycast/extensions/server/README.md).
The optional overlay at `~/.config/server/config.json` only excludes or renames
hosts and selects their tmux session. Host addresses, users, ports, and keys
remain in `~/.ssh/config` and are not owned by this repository.

## Agent Config

The `agent-config` package links the unified cross-agent system prompt into
place. The single source `agent-config/.agents/AGENTS.md` is a regular file;
`~/.agents/AGENTS.md`, `~/.claude/CLAUDE.md`, `~/.codex/AGENTS.md`,
`~/.gemini/AGENTS.md` (Antigravity CLI), and
`~/.pi/agent/AGENTS.md` are Stow link chains that resolve to it, and Kimi Code
reads `~/.agents/AGENTS.md` natively. Edit the source only — content changes
propagate to every agent on its next session and need no re-stow.

```bash
stow --no-folding --target "$HOME" agent-config
```

Waza rule blocks live in the same file between `<!-- Waza <Name>: start -->` and
`<!-- Waza <Name>: end -->` markers. Provider switching, authentication, and
third-party skill updates stay with cc-switch; its maintenance entry is
`~/.cc-switch/MAINTENANCE.md`, and the tracked `agent-config` skill maintains
this layer.

### Antigravity CLI

Enable shared third-party skills for **Agy** in CC Switch. The desktop app
and [CLI 5.13.0 or newer](https://github.com/SaladDay/cc-switch-cli/releases/tag/v5.13.0)
deploy them to `~/.gemini/config/skills/`. An additional manifest pointing
to the entire shared skills directory would bypass the per-skill switches.

Stow installs an adaptive status-line adapter for the upstream agy-powerline renderer.
The adapter imports internal rendering functions, so keep the version pinned.
Use Node 20+ and npm to install or update it, then test the adapter from the repository root.

```sh
npm install --prefix "$HOME/.local/share/agy-renderer" --ignore-scripts --no-audit --no-fund --save-exact agy-powerline@3.2.0
sh .agents/skills/agent-config/tests/agy-statusline.sh
```

On a new machine, merge the following key into
`~/.gemini/antigravity-cli/settings.json`, preserving existing keys:

```json
{
  "statusLine": {
    "type": "command",
    "command": "~/.gemini/antigravity-cli/statusline.sh",
    "stack_with_default": false,
    "padding": 0
  }
}
```

When using tmux-agent-sidebar, keep its bridge as the command and pass this
formatter as its argument. The adapter uses agy-powerline's Classic renderer, Dark Neon theme and default
quota rows with per-widget Nerd Font glyphs. The shield shows pending approval,
the reported cycle mode, or the local default policy labeled as such. Narrow
panes hide Git below 90 columns and switch to percentages below 68. Below
34 columns, the quota row shows the limiting window. Adjacent widgets use
the Classic divider. Both rows share one line whenever their rendered widths
fit. Empty startup snapshots show a loading label until agy supplies the model. Use a Nerd Font or Symbols Nerd Font fallback in
the terminal to display the glyphs.
To restore the built-in line, use `/statusline delete` inside agy.

The native DeepSeek Harness kernel used by dsh-TUI reads both the shared
`~/.agents/AGENTS.md` and `~/.agents/skills/` directly with its default
discovery settings. No DSH-specific links are needed for those files.

### Routine maintenance

| Task | Where to do it |
| --- | --- |
| Change shared agent instructions or Waza rules | Edit `agent-config/.agents/AGENTS.md` here. For rules specific to a project, edit that project's `AGENTS.md`. |
| Maintain repository skills | Edit `.agents/skills/<name>/` and run `./check repo`. |
| Manage a provider or third-party skill | Use CC Switch when needed. Use one writer at a time and quit the GUI before CLI account or configuration operations. Use `cx use <account>` for configured Codex accounts. |
| Verify the installed instruction links and prompt policy | Run `./check agent-config live` from the installed checkout after linking, upgrading CC Switch, or making changes that affect instructions. |

Normal agent use requires no GUI session. Leave **Prompts** alone for Claude,
Codex, Kimi, and Pi. Desktop 4.0.61 attempts to import existing instruction
files at startup when the entire prompt table is empty; where a machine uses
that safeguard, keep the inactive Codex preset that prevents the import. Codex
preset counts vary by machine, so the live check does not enforce them.
Enabling a preset can write through a Stow link to the tracked file. Disabling
the last active preset can clear the file or remove the link.
[Startup import](https://github.com/farion1231/cc-switch/blob/v4.0.61/src-tauri/src/lib.rs#L1175-L1205) ·
[Prompt handling](https://github.com/farion1231/cc-switch/blob/v4.0.61/src-tauri/src/services/prompt.rs#L87-L120) ·
[Pi writes and deletes](https://github.com/farion1231/cc-switch/blob/v4.0.61/src-tauri/src/services/pi_prompt_files.rs#L66-L79) ·
[Symlink handling](https://github.com/farion1231/cc-switch/blob/v4.0.61/src-tauri/src/config.rs#L711-L750)

Choose a Profile only if its prompt settings preserve this policy. A Profile
can change providers, prompts, MCP servers, and skills together. A cloud
download or snapshot restore can reapply providers and enabled prompts.
Run the live check afterward. Use the paired updater below for desktop
upgrades, including when the GUI offers a new release.
[Profile application](https://github.com/farion1231/cc-switch/blob/v4.0.61/src-tauri/src/services/profile.rs#L346-L478) ·
[Post-import sync](https://github.com/farion1231/cc-switch/blob/v4.0.61/src-tauri/src/commands/sync_support.rs#L207-L218)

The live check verifies each link's first hop and final destination, compares the
tracked instructions and staged changes with `HEAD`, and reads only prompt
counts and enabled state from SQLite. Intentional edits also produce a finding
until reviewed and committed. All repairs are manual.

### Paired upgrades

On macOS the CC Switch CLI and desktop app share a SQLite database. Each can
migrate it on open. Keep both Homebrew packages pinned and leave automatic
downloads disabled in the desktop app. Use these commands for updates:

```sh
ccswitch-update-check          # check the pair and prompt if an upgrade or pin repair is needed
ccswitch-update-check --check  # report only, including in scripts
```

The checker requires Python 3, Homebrew with cask pinning and per-package trust,
and GitHub CLI access to both upstream release repositories. It selects the
highest eligible stable CLI and then the highest stable desktop release with
the same schema. Both must support the database on disk and stay at or above
the installed versions. A desktop release ahead of the CLI can therefore wait
while a compatible intermediate release is installed.

After confirmation the updater prefetches checksum-pinned upstream packages
for replacement and recovery using fixed recipes in a local Homebrew tap.
It backs up SQLite with its WAL, replaces only the components that changed,
then verifies the actual versions, CLI schema and both pins. Keep the apps
closed throughout the transaction. The backup and recovery instructions are
under `~/.cc-switch/backups/` for the default data directory. Ordinary
`brew upgrade` leaves the pair pinned; use the paired updater for changes.

## Validation

Use the narrowest relevant check for each touched component, including when
committing several components at once. Run the full `./check` only for changes
to shared checking and linking behavior (the `check` script, `.stowrc`), or
when repository-wide validation is explicitly requested.

Stow profile and component checks use temporary homes and this checkout's
`.stowrc`. During deployment, verify the selected modules on the device
using their package instructions.

The [Check workflow](.github/workflows/check.yml) runs on pull requests, pushes
to `main` and `wmu`, and manual dispatch. It has read-only repository access.
Three jobs run independently.

- **Linux** runs `./check` on Ubuntu 24.04 with tmux 3.8a built from a
  checksum-verified release. LuaJIT parses Neovim and Yazi files without
  loading plugins. The job checks the submitted diff for whitespace errors. The
  repository check rejects tracked files matched by repository ignore rules,
  including FRPP credentials and GnuPG key material. It does not inspect
  arbitrary file contents for secrets.
- **macOS** exercises shell startup, personal tools, LaunchAgent installers,
  time zone handling, network counters, the Wi-Fi popup and Yabai integration
  using temporary homes, command doubles and a private tmux socket.
- **Raycast** uses Node 24 and `npm ci --ignore-scripts` in each extension,
  then runs `./check raycast`. The build generates types before `tsc --noEmit`.
  Linux runs ESLint locally. The full macOS check also runs Raycast's online
  author validation. A normal Linux `./check` does not require Node.

Keep desktop integration checks on a configured Mac. CI never deploys
extensions, reads personal SSH inventories or runs `./check agent-config live`.

| Command | Scope |
| --- | --- |
| `./check` | Repository and component checks for the current platform |
| `./check repo` | Cross-package Stow, repository syntax, agent layout |
| `./check agent-config live` | Explicit read-only check of this machine's installed instruction links and CC Switch prompt policy |
| `./check cx-cli` | Codex account CLI tests |
| `./check sketchybar` | All SketchyBar tests |
| `./check sketchybar volume` | Volume classification and plugin boundary tests |
| `./check sketchybar front_app` | Only `front_app_test.sh` |
| `./check tmux` | Startup and copy-mode behavior |
| `./check tmux copy-mode` | Only copy-mode behavior |
| `./check zsh` | Zsh startup, Yazi directory changes and fzf previews |
| `./check ghostty` | Ghostty configuration |
| `./check frpp` | macOS frp-panel client launcher and plist installation |
| `./check chrome-icon` | Chrome icon installer and plist files |
| `./check tools` | Personal commands, tmux target resolution, CC Switch pairing and recovery |
| `./check raycast via` | One extension's build, types, tests, and lint |
| `./check raycast` | All extensions |

Component checks cover scoped syntax and whitespace, plus links for Stow packages. SketchyBar accepts any existing `*_test.sh` stem, such as
`caffeinate`, `temperature`, or `helper_supervisor`; `volume` additionally runs
the shared plugin boundary tests. Use those shared tests when changing input
handling in Yabai or volume plugins. Use `./check sketchybar wifi` for the
Wi-Fi icon and popup. Test scripts remain directly
runnable with `/bin/bash path/to/test.sh` for the smallest iteration loop.

On macOS, `./check sketchybar caffeinate` verifies that all 20 events in a
diagnostic log burst are written in order. To measure latency, run
`python3 sketchybar/tests/caffeinate_log.py --benchmark` on an idle Mac.
After one warm-up, it times nine plugin invocations, checks the records from
each, and reports the median and maximum. The median budget is 250 ms for
plugin startup and all 20 writes together.

TOML syntax checks use Python 3.11 or newer, or the `tomli` package with an
older Python 3. They run offline and do not require the configured applications.

Only selected checks require their tools. Platform-specific runtime checks run
only on supported systems; skipped checks are reported. A failing check does not
stop the run: failures are listed together at its end and it exits non-zero.
Raycast lint includes an online author lookup, so an extension's lint can fail
due to network access. No check installs dependencies, updates plugins, or
rewrites tracked configuration. Run `./check --help` for selectors; unknown
selections fail.
