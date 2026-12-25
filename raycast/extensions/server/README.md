# Server

Personal Raycast extension for opening SSH hosts in Ghostty. Hosts are
discovered from `~/.ssh/config` on every launch: literal `Host` patterns become
list entries, wildcard and `Match` blocks are ignored, and `Include` files are
followed in place. Quote paths that contain spaces, for example
`Include "work hosts/*.conf"`. Quoted host patterns are unquoted before
passing them to OpenSSH. There is no inventory to maintain.

Fast results appear while slow aliases are pending. Failed aliases show an
error with a retry action. Each alias is resolved with `ssh -G`, so the list shows the effective
`user@hostname:port` without reimplementing SSH configuration semantics. Hosts
whose effective user is `git` are hidden unless included in the overlay.
Aliases with the same target, SSH route, and tmux session share the first
entry and its actions. That entry uses the latest connection time across the
merged aliases. Different routes, such as a jump host, or different tmux
sessions get their own entries.

Write your own annotation for a host as a comment in `~/.ssh/config`: either the
comment block directly above its `Host` line, or a trailing comment on the line
itself, which wins. The annotation replaces the target in the list, while the
target stays in the detail pane. A blank line or any other directive ends the
block. Decorative dividers and commented-out directives are ignored. Notes
are limited to 160 characters. OpenSSH rejects unknown keywords outright (`Bad configuration
option`), so a dedicated `Note` field cannot exist — comments are the only
channel.

The list is ordered by most recent connection. Terminal connections are read
from the timestamps in `~/.zsh_history`. An exact alias takes precedence, and a
bare hostname counts when it identifies a single entry. Connections opened by this extension
are recorded in Raycast LocalStorage, because a window the extension opens
never reaches the shell history. Hosts that were never used keep their
`~/.ssh/config` order. Opening a host attaches to its tmux session when the
remote has tmux, and falls back to a login shell when it does not.
The remote command puts `~/.local/bin` first on PATH. It uses `xterm-ghostty`
when the host can resolve that terminfo entry with `infocmp` and keeps
`xterm-256color` otherwise.

The default action always creates a new desktop on the focused display, even
when the current desktop is empty. It requires yabai and its scripting addition.
Server tries to place the desktop immediately to the right, tracks its stable
space ID through any reordering, and waits for focus before launching Ghostty.
If creation or focus fails, the action reports an error. Press `⌘↵`
(`Open in Current Space`) to connect without yabai.

On Apple Silicon with macOS 26.6 or later, yabai 7.1.25 can report success
without creating a desktop. See [yabai issue #2799](https://github.com/asmvik/yabai/issues/2799).
Use the current-space action until a yabai build with the fix and its matching
scripting addition are installed. Retrying a successful create automatically
could duplicate a delayed desktop.

Before closing Raycast, Server checks that the new Ghostty window reached the
new desktop. If macOS opened it elsewhere, Server can move a single new,
focused Ghostty window and verify its placement. When identification or
placement fails, a HUD reports the problem. Server never destroys a desktop.
An empty desktop can remain after a failed launch or when a session ends.

The list stays minimal: an alias and its note. Everything else lives in the
detail pane — the note, target, address, location, identity file, host key, the
options this host actually changes, last connection, the last measured latency,
and the tmux session, in a label/value grid. That split is deliberate: Raycast
renders titles in a proportional font and exposes no column widths, so a list
column after a variable-length title cannot line up at all, while the metadata
grid is genuinely aligned. The pane is opened with `isShowingDetail`, which is
required for `List.Item.Detail` to render.

Identity files and effective options reuse the `ssh -G` output the list already
needs. Options are compared against a name no `Host` block matches, which
resolves to plain OpenSSH defaults plus your `Host *` block — so only what the
host itself changes survives, and settings already shown as their own row
(target, identity file, known-hosts files) never repeat. Option rows keep the
lowercase names `ssh -G` prints, so they match what a terminal shows. Host keys
are looked up locally with `ssh-keygen -F`, which handles hashed `known_hosts`
files and opens no connection. User and global files follow the paths from
`ssh -G`, including `none`. The lookup uses `HostKeyAlias` when set,
otherwise the effective hostname and port.

Only the selected host triggers address and location lookups. Single-label
names and names under `.local`, `.localhost` or `.home.arpa` use the system
resolver, bypass the address cache and skip geolocation. IP literals skip DNS.
Loopback addresses describe the local endpoint, which may be a tunnel.

Other names use Cloudflare DNS-over-HTTPS. Raycast caches addresses for one
hour by effective hostname and address family, and ipwho.is locations for
thirty days by IP.
Geolocation excludes local, loopback, documentation and reserved addresses.
It also skips scoped and IPv4-mapped IPv6 addresses, even on manual refresh.
The same rules apply to previously cached locations. Use `Refresh SSH Routes and
Location` (Command-R) to reload SSH configuration, re-evaluate routes and
refresh the selected host's address and location after a network change.

`~/.config/server/config.json` is an optional overlay that is never required:
a missing, empty, or unreadable file is ignored, and a broken one degrades to a
toast while the list keeps working. It can only exclude hosts, include hidden
ones, rename them, or pick a different tmux session. Use `config.example.json`
as the schema reference.

Checking the complete non-interactive SSH connection still runs only when
asked. Connection Time measures the full SSH command including route
selection, login and remote command execution. The check has a 15-second
deadline and disables forwards and connection sharing. Refreshing clears it. Nothing is ever
written back to `~/.ssh/config`.

Use Node 24 to match CI. Install the locked dependencies in this directory.

```sh
npm ci --ignore-scripts
npm run dev
npm run build
```

The TypeScript source lives here. `npm run dev` registers or refreshes the local
extension under `~/.config/raycast/extensions/server` and keeps watching;
`npm run build` writes the same bundle once. Both deploy it, because that
directory is where Raycast loads a development extension from — `./check raycast
server` builds into a temporary directory instead, so checking never deploys.
Stow does not manage that generated runtime copy.
