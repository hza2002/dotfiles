# BrowseSeek design

Status: discussion decisions accepted; implementation not authorized.
Updated: 2026-10-10.

The original brief is context, not an implementation specification. This file
records the subsequent accepted decisions. Research limitations are recorded in
[research.md](research.md). Do not interpret unverified capabilities as promises.

## Goal and scope

One Raycast command searches three sources: self-hosted Karakeep, Chrome history,
and currently open Chrome tabs. Opening an existing tab means focusing it.
Karakeep replaces browser bookmarks as the collection source of truth.

First version targets Chrome and one selected profile. Preserve browser/profile
identity where available without implementing a multi-browser framework. Chrome
AppleScript does not expose a profile identifier for windows, so tab enumeration
covers ordinary Chrome windows; history uses the configured profile.

Excluded: browser bookmarks, local Markdown, web search, page-body collection,
local embedding models, automatic dead-link probes, scheduled tasks, background
browser listeners, collection CRUD, server operations, and server changes.

## Search and defaults

- Karakeep uses the existing remote search API and its full-text/semantic
  capabilities. Preserve server ranking and do not apply a title-only filter.
- History and tabs match title plus URL locally: case-insensitive, trimmed,
  order-independent words, all words present across either field. No synonym,
  pinyin, typo correction, or advanced query syntax in the initial design.
- Tabs are read once on command entry and filtered without repeated AppleScript
  calls. History querying strategy must avoid loading an entire unbounded database.
- Empty input shows current tabs, recent Karakeep saves, and recent history.
- Karakeep search includes archived bookmarks. No archive filter or row marker.
- Remote search debounce starts at 200 ms. Empty-input recent-bookmark loading
  delay starts at 400 ms. Local matching has no artificial delay. The first
  value has upstream guidance; the second is a project hypothesis to measure.
- Starting input invalidates the previous query immediately; debounce delays only
  the new request. Cancel where supported and reject obsolete responses regardless.
- Clear input restores already available defaults; if defaults were never loaded,
  request them immediately. Default requests must not overwrite active searches.

## List, filtering, ranking, and pagination

Use native Raycast sections in order: tabs, Karakeep, history. Rows use all
available list space; there is no five-row-per-section display cap or extra
"more" result row. Each pageable source returns a bounded first batch in All.
Filtering to one source enables its pagination where its API supports it.
Batch sizes remain to be selected from API contracts and measurements.

Section headers identify source and current-query count. Show exact counts only
when known; otherwise show loaded count plus `+` when more exists. Loading and
failure must not be represented as zero. Do not fetch every page for counts.
The native source dropdown is accessible with Cmd-P and preserves input.
Single-source views omit redundant section headers. Counts for inactive sources
must not trigger extra retrieval or present an old query's count as current.

Tabs prioritize exact title/domain matches, then local matching quality; history
prioritizes exact title/domain matches, then recency. Precise comparison rules
need concrete fixtures before implementation. Karakeep preserves server order.
Keep arrangement pure so future mixing can replace it. RRF is a candidate for a
later measured experiment, not an initial dependency or user setting.

No cross-source deduplication, correlation, or repeated other-source badges.
Duplicate URLs in different sections are independent results. History represents
one row per URL. Do not introduce tab collapsing without a demonstrated need;
separate tab identities matter for correct focus.

Use stable source-prefixed entity IDs, not array positions. Preserve the selected
entity during same-query updates where it remains valid. Visual scroll stability
when an earlier section arrives still needs native UI verification.

## Rows and preview

Left: native site favicon when available, title or meaningful text description;
URL when no usable title exists. Right: concise action information such as focus
or saved version. Sections already identify sources; no repeated source icons.
If mixing is later adopted, right-side source icons can become useful.

Preview is off by default and toggled through an action with a verified shortcut.
Use native list detail. Show full URL, existing description/summary/note/tags and
relevant source metadata. Fetch missing detail only for the selected item while
preview is open. No page-body fetching, large screenshot preloading, or signed
URL generation during search/preview. Do not assign Cmd-Y solely by analogy with
Quick Look; native Quick Look and list detail are different features.

## Open actions and saved-version preference

| Result | Default action |
| --- | --- |
| Chrome tab | Focus that specific tab |
| History | Open URL in Chrome; selected-profile behavior requires verification |
| Karakeep link | Open original URL |
| Karakeep link with saved-version preference | Obtain fresh signed URL and open saved version |
| Karakeep text with sourceUrl | Open sourceUrl |
| Karakeep text without sourceUrl | Open Karakeep detail |
| Other Karakeep types | Open Karakeep detail |

Karakeep original URLs use the default browser. Browser actions must not treat
issuing an open request as proof the destination loaded successfully.

Enter executes the primary action. Cmd-K opens the native action menu, including
applicable original URL, saved version, detail, copy URL, and preference actions.
"Open saved version" is one-time; "Default to saved version" persists a choice.
Verify an applicable archive before offering/accepting the latter. Restore-original
action reverses it. No dedicated shortcut for modifying preference initially.
Successful preference updates change row state silently.

Store preference by Karakeep instance identity plus bookmark ID in Raycast local
storage. Preserve original URL. No tag protocol, note duplication, replacement
URL overlay, or permanent-dead-link classification. Preference is Mac-local and
does not follow other clients. Do not store signed URLs; get one at open time.
Preference remains set on temporary retrieval failure; show failure and alternatives
instead of silently switching target. Separate tab results always focus their tab.

Before focus, locate the tab by stable tab ID and resolve its current position.
If closed, explain, refresh, and offer opening its URL as an explicit alternative.
Do not silently create a tab. Exclude incognito windows by default.

## Lifecycle, failures, and caching

Let Raycast own page lifecycle and ephemeral query/filter/preview state. Read local
sources on mount and offer manual refresh. No verified window-resume event exists
in the researched implementation; do not simulate one with polling. Revalidate
target existence on focus. Never start Chrome merely to enumerate tabs.

Manual refresh applies to the selected source, or all three in All. Sources have
independent pending/data/error state. A failed source does not remove others.
Differentiate unavailable, permission denied, unconfigured, and empty results.
Configuration/retry actions belong in UI, not I/O modules. Search failures remain
in-view; action failures may notify. Success is silent; no automatic retry loop.

Use usePromise without persistent candidate caching or a full local index. Start
with each source's last successful response and request identity, not a multi-query
TTL/LRU cache. Reuse only when identity still matches; manual refresh revalidates.
Add broader command-lifetime caching only if measurements justify it. Old-query
results never stand in for a new query. No signed URL caching.

## Favicon

Reuse browser capability: Chrome discovers, downloads, and updates site icons.
Read its local Favicons database for history/tabs. Export only needed PNGs if
Raycast requires files. No separate icon refresh/TTL service, HTML discovery,
page JavaScript, or third-party favicon requests. Missing icons use a generic
icon. Karakeep uses existing icon resources when access is verified.

Icon work is asynchronous and never gates candidates, selection or opening.
Snapshots/exports are runtime files, not repository artifacts. Correct database
snapshot behavior during active writes must be validated, not inferred from one
successful copy.

## Architecture and dependency direction

```text
Command / rows / action menu
    -> source query hooks -> Chrome / SQLite / Karakeep I/O
    -> explicit open actions -> corresponding I/O
    -> local preference operations -> Raycast LocalStorage
    -> pure candidate presentation / matching / arrangement

All may depend on plain types and configuration.
Lower-level modules never import UI or higher-level orchestration.
```

Use three explicit sources, not a provider registry, class hierarchy, event bus,
dependency injection container, or generic action engine. Thin source hooks own
request state; top-level composition owns query/filter and combines presentation.
Use Raycast usePromise where appropriate, with explicit execution and error policy.
Do not add Redux, Zustand, TanStack Query, Algolia UI, RxJS or XState for this scope.

Candidates share presentation fields but use a discriminated source type to
retain tab ID, history identity, or bookmark ID. Do not use a universal object
filled with optional fields. I/O receives explicit connection/profile parameters,
returns plain data and errors, and passes cancellation signals to actual transport.
No source-to-source imports; share a small SQLite helper only where justified.

Use current stable Raycast API/utils and their supported Node/React toolchain;
no old-version compatibility branches. Registry verification on 2026-10-10 found
API 2.7.3 and utils 2.3.2; resolve again at implementation and lock the installed
versions. Current CLI requires Node >=22.22.2.

Prefer official executeSQL/useSQL before adding a SQLite dependency or snapshot
layer. Its lock fallback copies the main file and does not guarantee pending WAL
contents; verify current data visibility under Chrome writes before choosing it.
An I/O adapter may use Raycast utility functions but never React/UI components.
If useSQL is selected, handle permissionView at the hook/UI boundary.

Each source hook alone owns its async state; command state must not duplicate it.
usePromise already protects against superseded calls. Retain explicit result
identity for the raw-input versus debounced-input gap without building another
universal async state machine.

Use List filtering=false for remote semantic results and throttle=false because
only the remote source has explicit debounce. Do not stack native throttle with
custom debounce. Use native common Refresh/Copy shortcuts where available, and
do not persist source dropdown selection with storeValue.

Store only essential state; derive sections, counts and primary-action labels.
Search, detail and icon responses must be associated with their request identity.
Pagination must validate source/query/cursor before appending. Cancellation is
an optimization; response identity protects correctness.

## Configuration and ownership

Raycast Preferences: API host, password-type API key, Chrome profile path.
Karakeep connection fields must be optional in the manifest so missing credentials
do not block the whole command. Validate the pair when executing that source and
provide a setup action. Use manifest-generated Preferences types and a native
directory preference for the profile path, not a duplicate hand-written schema.
Source configuration: timing, batch sizes, bounded cache parameters, shortcuts.
Local storage: per-bookmark open preferences. Runtime IDs are not configuration.
Correctness rules (obsolete response rejection, credential handling, focus target
validation) are invariants, not switches users can disable.

Maintain this extension in the parent dotfiles Git repository. No nested .git.
Implementation will get scoped build/tests/lint following repository conventions.
No commit, push, implementation or server modification is implied by design approval.
