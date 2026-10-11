> 当前范围：仅 Karakeep。以下浏览器及多来源研究为历史记录，已不对应当前实现；以 [当前设计](design.md) 为准。

# Research and validation

Updated: 2026-10-10. Evidence below distinguishes source inspection from runtime
verification. Subagents reviewed browser extensions, search libraries, and the
proposed architecture. The first BrowseSeek implementation now follows these decisions.

## Comparable products and lessons

- [Chrome Search All](https://www.raycast.com/Codely/google-chrome) already combines
  tabs, history and browser bookmarks. This is the main product reference, not
  evidence that BrowseSeek invents a new product category.
- [RexiOry](https://github.com/blue0513/raycast-rexiory) is another nearby browser
  search extension; its matching/presentation merits comparison, not automatic adoption.
- [Surfed](https://surfed.app/) combines browsing history and bookmark management.
  Its collection/sync surface exceeds BrowseSeek's needs.
- [Algolia sources](https://www.algolia.com/doc/ui-libraries/autocomplete/core-concepts/sources)
  supports independent result sources; borrow the boundary, not its Web UI library.
- [Elastic RRF](https://www.elastic.co/docs/reference/elasticsearch/rest-apis/reciprocal-rank-fusion)
  combines ranked sets without requiring comparable scores. Future experiment only;
  browser and semantic sources may differ in candidate quality.

BrowseSeek's reason to exist is the specific combination of Karakeep remote search,
private local history, Chrome focus, and per-bookmark saved-version opening.
No exact ready-made replacement was found in the reviewed products. This is not
an exhaustive market claim. BrowseSeek had no matching Raycast directory or
identifiable same-name product in the name searches; uniqueness is not guaranteed.

## Reviewed extension source

Revision: `568794f3991c2c19b8eee47de2bad2f8f7b8c7b8` of raycast/extensions.

| Source | Lesson |
| --- | --- |
| [Chrome composition](https://github.com/raycast/extensions/blob/568794f3991c2c19b8eee47de2bad2f8f7b8c7b8/extensions/google-chrome/src/search-all.tsx) | Compose independent source hooks; do not wait for every source before presenting candidates. |
| [Chrome tab hook](https://github.com/raycast/extensions/blob/568794f3991c2c19b8eee47de2bad2f8f7b8c7b8/extensions/google-chrome/src/hooks/useTabSearch.tsx) | Avoid its query-triggered repeated tab I/O and data-hook dependence on error UI. |
| [Chrome actions](https://github.com/raycast/extensions/blob/568794f3991c2c19b8eee47de2bad2f8f7b8c7b8/extensions/google-chrome/src/actions/index.tsx) | AppleScript can enumerate/focus without browser plugin. Do not swallow errors as empty arrays or focus stale tab indexes. |
| [Browser History query](https://github.com/raycast/extensions/blob/568794f3991c2c19b8eee47de2bad2f8f7b8c7b8/extensions/browser-history/src/hooks/useHistorySearch.tsx) | Local SQL pattern; do not directly interpolate untrusted query terms. Handle literal LIKE wildcard characters. |
| [Safari composition](https://github.com/raycast/extensions/blob/568794f3991c2c19b8eee47de2bad2f8f7b8c7b8/extensions/safari/src/search-all.tsx) | Read tabs independently from local query filtering. Do not replace the whole page for one source's permission failure. |
| [Karakeep API](https://github.com/raycast/extensions/blob/568794f3991c2c19b8eee47de2bad2f8f7b8c7b8/extensions/karakeep/src/apis/index.ts) | Separate transport from React; only copy needed API operations. Existing search uses tRPC, not the REST contract selected for BrowseSeek. |
| [Karakeep list hook](https://github.com/raycast/extensions/blob/568794f3991c2c19b8eee47de2bad2f8f7b8c7b8/extensions/karakeep/src/hooks/useGetAllBookmarks.ts) | Declaring abortable is insufficient if the transport never receives its signal. Avoid persistent cache/live-state complexity. |

## Official API guidance

- [Raycast List](https://developers.raycast.com/api-reference/user-interface/list):
  custom filtering prevents keyword filtering from suppressing semantic hits;
  native dropdown uses Cmd-P. Pagination belongs to the whole List, not Section.
- [usePromise](https://developers.raycast.com/utilities/react-hooks/usepromise):
  execute, abortable, revalidate and independent async state are sufficient.
  Override default error notification for in-view source errors.
- [Keyboard shortcuts](https://manual.raycast.com/keyboard-shortcuts): Cmd-K is
  actions; Cmd-Y is Quick Look, not inherently a list-detail toggle.
- [Browser Extension API](https://developers.raycast.com/api-reference/browser-extension):
  can list tabs, requires browser extension; reviewed API provides no focus operation.
- [Algolia debounce](https://www.algolia.com/doc/ui-libraries/autocomplete/guides/debouncing-sources):
  recommends 200 ms and warns longer than 300 ms can degrade experience. It is
  guidance, not a measured optimum for Karakeep. The 400 ms empty-load delay is ours.
- [Query cancellation](https://tanstack.com/query/latest/docs/framework/react/guides/query-cancellation)
  and [query keys](https://tanstack.com/query/latest/docs/framework/react/guides/query-keys):
  borrow transport signal propagation and complete request identity, not the library.
- [React derived state](https://react.dev/learn/you-might-not-need-an-effect):
  derive visible items/counts rather than effect-synchronizing duplicate state.

## Karakeep server handoff

User-provided server-agent findings for v0.33.2:

- **Online read-only SQLite verification:** no permanent-link-failure or opening
  preference field exists. Broken state comes from crawlStatus/crawlStatusCode.
- **Upstream schema confirmation:** GET bookmark detail includes assets; assets
  can identify linkFullPageArchive. GET asset signed-url accepts bearer auth and
  yields a temporary URL. Browser rendering through the deployed API host remains
  an end-to-end test, not verified by schema alone.
- `archiveDisplayBehaviour` controls inclusion of archived collection items, not
  whether to open a saved web page.
- No server modification required by the present plan. API credentials are filled
  manually in Raycast, never in code/documents. Do not operate server infrastructure.
- URL PATCH is supported by the inspected upstream update schema but not tested
  on the instance. Migration updates must not be replaced by a local URL overlay.

The brief supplies trusted deployment endpoints, version and confirmed remote
semantic-search behavior. Do not infer REST search cursor/score/total semantics
from the community extension's tRPC implementation.

## Local favicon evidence

**Local runtime read-only test:** direct Chrome Default/Favicons access was locked;
a temporary main-file copy was readable. It contained 1,785 nonempty bitmaps, all
with PNG signatures. Copy plus schema/count queries took approximately 24 ms in
one run. No browsing URLs were included in reported output.

[Chromium implementation](https://chromium.googlesource.com/chromium/src/+/8fd9217bb48ea036c53211fb1ec0ba6c3573ec06/components/favicon/core/favicon_database.cc)
documents page mapping, icon records and PNG bitmap storage. Native Chrome scripting
dictionary inspection confirmed tab IDs, window mode and active-tab index; no
profile identity was found. Automation and actual tab focus remain untested.

One readable copy does not prove a consistent snapshot during concurrent writes
or WAL usage. No icon retrieval/display hit-rate test has run.

## Required validation before implementation decisions are final

### Latest API review (2026-10-10)

Three subagents rechecked current official docs, package distributions and source.
[API registry](https://registry.npmjs.org/@raycast/api/latest) reports 2.7.3;
[utils registry](https://registry.npmjs.org/@raycast/utils/latest) reports 2.3.2.
Current CLI requires Node >=22.22.2 and the toolchain uses React 19. Do not copy
older extension versions or add compatibility branches; resolve stable versions
again when implementing and commit the resulting dependency lockfile.

- [usePromise source](https://github.com/raycast/utils/blob/master/src/usePromise.ts)
  already handles superseded calls. Add raw-query identity protection for the
  debounce gap rather than duplicate its async state machine.
- [useCachedPromise](https://developers.raycast.com/utilities/react-hooks/usecachedpromise)
  persists cache across command runs and does not match this design.
- [Preferences](https://developers.raycast.com/api-reference/preferences) marked
  required prevent command entry. Use optional Karakeep credentials to preserve
  local-source availability, plus manifest-generated preference types.
- Current API types expose no command re-show callback. Follow native
  [lifecycle](https://developers.raycast.com/information/lifecycle), mount and
  manual refresh; no external visibility listener.
- [executeSQL](https://developers.raycast.com/utilities/functions/executesql)
  provides the plain-data SQL entry point. Latest utils distribution uses a
  read-only SQL path and a locked-database copy fallback. That fallback copies
  the main file and empties copied WAL/SHM, so recent uncheckpointed data visibility
  is not guaranteed. Prefer testing upstream before adding a snapshot subsystem.
- Native runAppleScript avoids a separate run-applescript dependency. Favicons
  can be queried as hex(image_data) and exported as PNG; validate this approach
  instead of introducing a second database library or icon-refresh service.
- Do not double debounce with List throttle plus a custom timer. Use native
  common shortcuts and nonpersistent dropdown selection. Keep each source hook
  the sole owner of async state, with derived presentation in the command.

### Acceptance checks

1. Verify REST search response fields, semantic behavior, archive inclusion,
   cursor/pagination and count availability with supplied runtime credentials.
2. Measure remote request cost/latency and continuous-input request counts. Compare
   timing presets; verify Chinese input composition does not issue unintended queries.
3. Open real archive signed URLs in browser and verify useful rendering/resources.
   Exercise no-archive, expired URL and permission/failure paths. Never log tokens.
4. Verify text sourceUrl, media detail URLs and original-URL action behavior.
5. Test Chrome enumeration/focus by tab ID: reordered/moved/closed tabs, multiple
   windows/Spaces, incognito exclusion, denied automation, Chrome not running.
6. Verify selected profile discovery/path and new-URL opening behavior.
7. Test history and favicon snapshots during active browser writes, preserving
   database consistency; measure candidate icon hit rate and PNG display.
8. Test actual Raycast hide/reopen lifecycle. Do not assume mount equals re-show.
9. Verify List section counts, source dropdown labels, detail toggle, pagination
   and selection/scroll behavior when an earlier source arrives.
10. Exercise out-of-order search/detail/page responses, one-source failure, query
    change during debounce, manual refresh, bounded same-query reuse and config changes.

Future implementation checks should target these behavioral risks plus scoped
build/tests/lint, not mechanical component-call assertions. Run no unrelated
component checks for these documents. No code, deployment, commit or push occurred.

## First-version validation

The implemented REST client successfully validated list pagination, bookmark
details, and hybrid search against the configured server using read-only
credentials. Raycast displayed Chrome tabs and history and matched a typed query
with source counts. Scoped build/lint and 17 behavior tests pass; TypeScript
checking also passes. No signed-URL opening was verified against a real archive
asset; tests cover fresh requests and invalid destinations. Credentials remain
in Raycast Preferences and are not copied from `.env` automatically.

## Scope reduction

Chrome tab/history I/O, favicon exports, profile preference, source dropdown,
sections, local matching and their tests have been removed. Karakeep transport,
server ranking, pagination, detail preview and local opening preferences remain.
