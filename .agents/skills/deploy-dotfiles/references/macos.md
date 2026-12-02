# macOS Deployment Path

Use this path for a personal Apple Silicon Mac. The repository does not promise
Intel Homebrew paths or unattended configuration of macOS security controls.

## Audit the Mac

Collect read-only evidence for:

- macOS release, Apple Silicon architecture, username, home directory, FileVault
  state, disk space, current shell, Xcode Command Line Tools, and Homebrew;
- existing dotfiles, Stow links, Homebrew formulas/casks/taps, applications,
  fonts, LaunchAgents, services, permissions, and conflicting files;
- if Raycast is installed, its local extensions in Settings → Extensions.
  Match them to repository manifests by name and author, and record which
  commands are enabled. A matching bundle under `~/.config/raycast/extensions/`
  is evidence of a local copy when GUI verification is pending.
- installed agents and private machine state required by selected modules;
- network access to the package and release sources required by the selected
  modules.

Generated LaunchAgent paths must come from the current home directory.
Do not import secrets, private inventories, browser
profiles, SSH keys, GnuPG keys, or licensed fonts without explicit user action.

## Confirm Trust and Manual Gates

Read the current README for the exact dependency and module contracts.

- Install Xcode Command Line Tools and official Homebrew before dependent tools.
- Show every non-core tap and its upstream owner, then wait for approval before
  adding it.
- Keep the system `/bin/zsh`; do not install a second Homebrew Zsh.
- For SketchyBar, check its Yabai dependency and pause if its private
  `XQzhaopaiti0517` font is missing.
- For Yabai, check the installed release's partial-SIP requirement, Accessibility
  for yabai/skhd, and Screen Recording for yabai before starting the service.
  Pause for missing permissions. The user performs any required SIP change
  from Recovery.

Treat restart, logout, and reboot requirements as explicit gates, not incidental
installation steps.

## Install the macOS Profile

Install approved Homebrew dependencies and fonts before linking dependent
packages. Use explicit Stow packages rather than linking the whole repository by
default.

For selected modules, preserve this order:

1. Link shared CLI configuration and install its declared plugins/runtime state.
   Restore Neovim's pinned revisions with `nvim --headless "+Lazy! restore" +qa`
   before any other Neovim launch, then let the plugin builds, Mason packages, and
   tree-sitter parsers it triggers finish; a launch that installs the newest
   revisions instead rewrites `lazy-lock.json` through its Stow link.
2. Run `stow tools` for the personal commands. To use `tmux-send-at`, install
   and start Pueue as described in the README. For Chrome Icon, run
   `stow chrome-icon`, then `~/.local/libexec/install-chrome-icon-agent`;
   register and verify its generated LaunchAgent plist.
3. Link Yabai, run `suyabai` only after SIP and permissions are ready, then start
   yabai, skhd, and borders through their documented service commands.
4. Link SketchyBar after its dependencies and fonts, run its
   `install-app-font`, start SketchyBar, and verify both bar and helper.
5. For each Raycast extension approved for installation, run `npm ci` in its
   source directory, then `npm run dev` to register it. Stop the watcher after
   registration. Raycast keeps the installed copy. [Raycast local extension workflow](https://developers.raycast.com/basics/create-your-first-extension#use-your-extension)

Do not run `gruvifier` or `ricon` during deployment. Do not create browser
profiles, private Raycast inventories, VPN credentials, icon input directories,
GnuPG keys, or SSH inventories on the user's behalf.

## Verify macOS

Use the following checks for modules on the device's acceptance list. Check
shell behavior in a fresh terminal and desktop behavior in the logged-in GUI.

- `/bin/zsh` is the login shell and starts without cache/version errors;
- Zsh loads the configured plugins and resolves the commands required by the
  README and the selected macOS integrations. An abbreviation for an optional
  tool only needs a working target when that tool is included.
- Homebrew PATH ordering, linked packages, Bat cache/theme, btop transparency,
  Starship, GnuPG pinentry, tmux, Neovim, Yazi, Ghostty, and selected personal
  utilities;
- Neovim pins: `git status --porcelain -- nvim/.config/nvim/lazy-lock.json` is
  clean and every installed plugin directory sits on its locked commit;
- the generated Chrome-icon LaunchAgent contains the current home path and is
  registered in the current GUI domain;
- Yabai, skhd, borders, scripting addition, permissions, rules, signals, and
  service restart behavior;
- SketchyBar, its generated icon map, compiled helper, fonts, and Yabai events;
- For each included Raycast extension, run `./check raycast <extension>` from
  the repository root. It builds into a temporary directory and runs tests and
  lint. Confirm registration in Raycast. Open an enabled command to check that
  its view loads. If the user disabled all commands, preserve that choice and
  record the launch check as inapplicable. If the GUI is unavailable, record
  live verification as pending. A device with only the `server` extension
  runs `./check raycast server`.

Report outstanding permissions, fonts, sign-in, or GUI steps against the
specific module that needs them.
