# BrowseSeek

A personal Raycast search entry point for Karakeep, Chrome history, and open
Chrome tabs. Select a result to open its URL, focus its tab, or open its saved
version. This directory currently contains design documents only.

- [Original brief](docs/brief.md): initial context, known server facts, constraints.
- [Design](docs/design.md): accepted product and architecture decisions.
- [Research and validation](docs/research.md): evidence, limitations, runtime checks.

## Repository ownership

BrowseSeek belongs to the parent dotfiles Git repository. Do not initialize a
nested Git repository. Keep implementation, dependencies, documentation, and
component checks scoped to this extension when implementation is approved.

Credentials, browser databases, exported favicon images, generated bundles,
typings, caches, and local preferences are machine state and must stay outside
Git. API credentials belong in Raycast Preferences, not these documents.

The parent repository instructions apply. Do not commit or push without an
explicit request. The existing `./check raycast <extension>` convention should
be extended for BrowseSeek during implementation; that check is not available
for this documentation-only directory yet.

If the extension later needs an independent release or collaboration lifecycle,
extract its directory and history into a standalone repository. Prefer keeping
that checkout outside dotfiles; consider a submodule only if dotfiles must pin
its revision. Neither extraction nor a submodule is needed now.
