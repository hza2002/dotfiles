# Service

Personal Raycast extension for checking, opening, and managing web services.

The extension reads its private inventory from `~/.config/service/config.json`.
That file owns machine-specific URLs and paths and must not be committed to this
public repository. Use `services.example.json` as the schema reference.

Set `healthUrl` to an endpoint that returns HTTP 2xx directly when ready.
The check reports redirects as HTTP errors, including redirects to sign-in
pages. Start and restart wait for a direct 2xx response.
Without `healthUrl`, the check follows redirects from `url` and accepts a
final 2xx or 3xx response.

Service definitions stay in memory for the current command. Each start, stop
or restart re-reads the file and checks that the selected service is unchanged.
When a restart uses separate stop and start commands, the second check happens
after the service stops. If its configuration changed, refresh the list and
review the service before starting it again.

Use Node 24 to match CI. Install the locked dependencies in this directory.

```sh
npm ci --ignore-scripts
npm run dev
npm run build
```

The TypeScript source lives here. `npm run dev` registers or refreshes the local
extension under `~/.config/raycast/extensions/service`. `npm run build` writes
the bundle once. Use `./check raycast service` from the repository root to
validate the extension in a temporary directory without deploying it.
