# Via

Open **Via** in Raycast for proxy, AI, TUN and VPN status. The overview uses
cached latency. Open Proxy or AI to run a live test. Enter applies the selected
choice. A recommendation never switches a route automatically.

| Shortcut | Action |
| --- | --- |
| ⌘R | Refresh the overview |
| ⌘O | Open Clash Verge |
| ⌘T | Test again in the picker |

## Install

1. Install the CLI from its own repository at `~/.local/bin/via`. Follow the
   CLI README for configuration. Verify `via routes --json` and
   `via vpn status --json` locally. Keep the output private.
2. Use Node 24 or newer and run `npm ci --ignore-scripts` in this directory.
3. Run `./check raycast via` from the dotfiles root. The check builds into a
   temporary directory and runs tests with a substitute CLI.
4. Run `npm run dev` here to register the extension with Raycast. Use
   `npm run build` to refresh an existing installation. The bundle under
   `~/.config/raycast/extensions/via` is generated.

## Integration contract

The CLI owns policy discovery, latency, verification, VPN readiness and
credentials. The extension calls it with argument arrays. Ghostty handles
interactive setup outside Raycast. Keep machine-specific details out of
this repository.

- `src/status.ts` validates the version 1 responses. Routes and VPNs load
  independently. An empty VPN `action` means there is no connection action.
- `src/via.ts` uses `via use --json` or `via ai --json` for live checks.
  A selection passes the exact name after `--`. The CLI validates the live
  profile even when the picker still marks that item as selected.
- `src/index.tsx` refreshes the affected section and closes the picker after
  a selection attempt. A failed verification can follow a successful write.
  Check the updated state before trying again. Raw stderr stays out of toasts.
- `npm test` covers parsing, duplicate shortcuts and command behavior.
  Never use live VPNs or change a real policy as a test fixture.
