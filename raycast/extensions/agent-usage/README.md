# Agent Usage

Open `Agent Usage` in Raycast to query all connected coding plans in one page.
Command-R refreshes every plan. Each source loads independently and displays its
own errors. There is no sidebar or provider switching.

Supports the local Codex ChatGPT account: five-hour and weekly remaining
quotas, reset times and countdowns, reset credits, account and plan type. Dates use
the system timezone and a 24-hour clock. Countdowns update every 30 seconds;
reaching a reset time requires a fresh query. Results remain in memory only.

The extension reads `~/.codex/auth.json` to verify the account, then queries the
official `https://chatgpt.com/backend-api/wham/usage` endpoint directly with the
OAuth access token. Expiring tokens are refreshed against OpenAI's OAuth token
endpoint and written back atomically, re-reading the file first so a concurrent
Codex CLI login is never stranded. If the direct query is rejected or its schema
changes, the extension falls back to the Homebrew Codex CLI at
`/opt/homebrew/bin/codex` using `account/rateLimits/read`. No conversation is
started. API-key login, missing login, changed accounts and unavailable windows
are shown explicitly. Requires macOS and Raycast; the Homebrew Codex CLI is only
needed for the fallback path.

Every source is opt-in through the extension's `额度来源` preference group.
Codex is on by default; Kimi Code starts off. A disabled source runs no queries
and renders no section, and with every source off the command shows an empty
state that links to the settings.

Sources are declared in `src/index.tsx`; each supplies a query, a section
renderer and its on/off preference, so new plans can use their own quota windows
and authentication without changing the page layout.

Kimi Code, when enabled, reads the existing OAuth access token from
`~/.kimi-code/credentials/kimi-code.json` and queries the same official
`https://api.kimi.com/coding/v1/usages` endpoint as Kimi Code 0.41.0's `/usage`.
It shows all returned quota windows and the weekly quota. Credentials are read
only, never copied or logged; redirects are rejected. Expiring tokens are
refreshed and written back atomically, re-reading the file first so a
concurrent Kimi Code refresh is never overwritten. If the refresh itself is
rejected, run `/usage` in Kimi Code (or `/login` when signed out), then refresh
Raycast.
Custom service endpoints and legacy `~/.kimi` logins are not used.

## Development

```sh
npm ci
npm run build
npm test
npm run lint
npm run dev
```

Source lives in `raycast/extensions/agent-usage`. `npm run dev` registers the local
extension with Raycast. Generated bundles, dependencies and credentials stay out
of Git. Run `./check raycast agent-usage` from the repository root.

For migration, register Agent Usage and remove the former CC Switch local extension
in Raycast. Its old menu cache is not used by this extension.

Verify in Raycast: opening immediately queries quotas; all plans share one list;
Command-R refreshes; loading and failures stay within their plan section; plan and
account sit in the section title; quota rows show colored, aligned remaining and
reset columns; the reset-credit row shows the count and nearest expiry; toggling
a source's checkbox adds or removes its section; disabling every source shows the
empty state with the settings link.
