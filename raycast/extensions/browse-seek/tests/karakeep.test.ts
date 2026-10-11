import assert from "node:assert/strict";
import { afterEach, test } from "node:test";
import {
  archiveAssetId,
  bookmarkDetailUrl,
  bookmarkOriginalUrl,
  bookmarkTitle,
  bookmarkWarnings,
  bookmarkForDisplay,
  getAssetSignedUrl,
  getBookmark,
  listBookmarks,
  searchBookmarks,
  type Bookmark,
} from "../src/karakeep.ts";

const connection = { url: "https://knowledge.example", apiKey: "test-secret" };
const originalFetch = globalThis.fetch;
afterEach(() => {
  globalThis.fetch = originalFetch;
});

test("origin and API URL preferences resolve identical API and detail locations", async () => {
  globalThis.fetch = async (input) => {
    assert.equal(new URL(String(input)).pathname, "/api/v1/bookmarks");
    return Response.json({ bookmarks: [], nextCursor: null });
  };
  for (const url of [
    "https://knowledge.example",
    "https://knowledge.example/",
    "https://knowledge.example/api/v1",
    "https://knowledge.example/api/v1/",
  ]) {
    await listBookmarks({ ...connection, url }, { limit: 20 });
    assert.equal(
      bookmarkDetailUrl({ ...connection, url }, "saved"),
      "https://knowledge.example/dashboard/preview/saved",
    );
  }
  await assert.rejects(
    listBookmarks(
      { ...connection, url: "https://knowledge.example/unexpected" },
      { limit: 20 },
    ),
    /Invalid Karakeep server URL/,
  );
});

test("original URLs only expose valid HTTP and HTTPS destinations", () => {
  for (const url of [
    "javascript:alert(1)",
    "file:///private/test",
    "data:text/html,test",
    "not a URL",
  ]) {
    assert.equal(
      bookmarkOriginalUrl({ ...link, content: { type: "link", url } }),
      undefined,
    );
    assert.equal(
      bookmarkOriginalUrl({
        ...link,
        content: { type: "text", text: "Note", sourceUrl: url },
      }),
      undefined,
    );
  }
  assert.equal(bookmarkOriginalUrl(link), "https://original.example");
});
const link: Bookmark = {
  id: "saved",
  title: "Title",
  tags: [],
  assets: [{ id: "archive", assetType: "fullPageArchive" }],
  content: {
    type: "link",
    url: "https://original.example",
    favicon: "https://original.example/icon.png",
  },
};

test("refresh rejects stale preview metadata even when the bookmark ID is unchanged", () => {
  const old: Bookmark = {
    ...link,
    title: null,
    summary: "旧摘要",
    assets: [],
  };
  const repaired = { ...link, summary: "修复后的摘要" };
  const stale = { bookmark: old, revision: 0 };
  assert.equal(bookmarkForDisplay(repaired, stale, 0), old);
  const refreshing = bookmarkForDisplay(repaired, stale, 1);
  assert.equal(bookmarkTitle(refreshing), "Title");
  assert.deepEqual(bookmarkWarnings(refreshing), []);
  assert.equal(refreshing.summary, "修复后的摘要");
  assert.equal(archiveAssetId(refreshing), "archive");
  assert.equal(bookmarkForDisplay(repaired, undefined, 1), repaired);
  assert.equal(
    bookmarkForDisplay(repaired, { bookmark: old, revision: 1 }, 1),
    old,
  );
  assert.equal(
    bookmarkForDisplay(
      repaired,
      { bookmark: { ...old, id: "other" }, revision: 1 },
      1,
    ),
    repaired,
  );
});

test("missing link titles remain identifiable and visibly distinguishable from optional metadata", () => {
  const untitled: Bookmark = {
    ...link,
    title: " ",
    summary: null,
    content: {
      type: "link",
      title: null,
      url: "https://cannoneyed.com/projects/isometric-nyc?tracking=1#section",
    },
  };
  assert.equal(
    bookmarkTitle(untitled),
    "cannoneyed.com/projects/isometric-nyc",
  );
  assert.deepEqual(bookmarkWarnings(untitled), ["缺标题"]);
  const titled = { ...untitled, title: "用户标题" };
  assert.equal(bookmarkTitle(titled), "用户标题");
  assert.deepEqual(bookmarkWarnings(titled), []);
  const extracted: Bookmark = {
    ...untitled,
    content: {
      ...untitled.content,
      type: "link",
      url: "https://example.com",
      title: "网页标题",
    },
  };
  assert.equal(bookmarkTitle(extracted), "网页标题");
  assert.deepEqual(bookmarkWarnings(extracted), []);
  const invalid: Bookmark = {
    ...untitled,
    content: { type: "link", url: "javascript:alert(1)" },
  };
  assert.equal(bookmarkTitle(invalid), "未命名网页");
  assert.deepEqual(bookmarkWarnings(invalid), ["缺标题", "原网址不可用"]);
  assert.deepEqual(
    bookmarkWarnings({ ...untitled, content: { type: "text", text: "笔记" } }),
    [],
  );
});

test("archive availability distinguishes missing archives and supports both stored archive types", () => {
  assert.equal(archiveAssetId({ ...link, assets: [] }), undefined);
  assert.equal(archiveAssetId(link), "archive");
  assert.equal(
    archiveAssetId({
      ...link,
      assets: [{ id: "precrawled", assetType: "precrawledArchive" }],
    }),
    "precrawled",
  );
  assert.equal(
    archiveAssetId({
      ...link,
      content: {
        type: "link",
        url: "https://example.com",
        fullPageArchiveAssetId: "full",
        precrawledArchiveAssetId: "old",
      },
    }),
    "full",
  );
});

test("a missing original URL does not discard the other search results", async () => {
  globalThis.fetch = async () =>
    Response.json({
      bookmarks: [
        {
          ...link,
          id: "incomplete",
          title: null,
          content: { type: "link", url: null },
        },
        link,
      ],
      nextCursor: null,
    });
  const page = await searchBookmarks(connection, { query: "theme", limit: 30 });
  assert.equal(page.bookmarks.length, 2);
  assert.equal(bookmarkOriginalUrl(page.bookmarks[0]), undefined);
  assert.deepEqual(bookmarkWarnings(page.bookmarks[0]), [
    "缺标题",
    "原网址不可用",
  ]);
  assert.equal(bookmarkTitle(page.bookmarks[1]), "Title");
});

test("hybrid search preserves opaque cursors and cancellation without embedding credentials in URL", async () => {
  const controller = new AbortController();
  globalThis.fetch = async (input, init) => {
    const url = new URL(String(input));
    assert.equal(url.pathname, "/api/v1/bookmarks/search");
    assert.equal(url.searchParams.get("q"), "中文 & title");
    assert.equal(url.searchParams.get("searchMode"), "hybrid");
    assert.equal(url.searchParams.get("limit"), "20");
    assert.equal(url.searchParams.get("cursor"), "opaque+/=");
    assert.equal(url.searchParams.get("includeContent"), "false");
    assert.equal(init?.signal, controller.signal);
    assert.equal(
      (init?.headers as Record<string, string>).Authorization,
      "Bearer test-secret",
    );
    assert.equal(url.href.includes("test-secret"), false);
    return Response.json({ bookmarks: [link], nextCursor: "next" });
  };
  const result = await searchBookmarks(connection, {
    query: "中文 & title",
    limit: 20,
    cursor: "opaque+/=",
    signal: controller.signal,
  });
  assert.equal(result.nextCursor, "next");
  assert.equal(result.bookmarks[0].content.type, "link");
  assert.equal(archiveAssetId(result.bookmarks[0]), "archive");
});

test("list retains archived inclusion while requesting bounded newest results", async () => {
  globalThis.fetch = async (input) => {
    const url = new URL(String(input));
    assert.equal(url.searchParams.has("archived"), false);
    assert.equal(url.searchParams.get("sortOrder"), "desc");
    return Response.json({ bookmarks: [], nextCursor: null });
  };
  assert.deepEqual(await listBookmarks(connection, { limit: 30 }), {
    bookmarks: [],
    nextCursor: null,
  });
});

test("details preserve text source URL and display its first line", async () => {
  globalThis.fetch = async (input) => {
    const url = new URL(String(input));
    assert.equal(url.pathname, "/api/v1/bookmarks/id%2Fsegment");
    assert.equal(url.searchParams.get("includeContent"), "true");
    return Response.json({
      id: "id/segment",
      tags: [],
      assets: [],
      content: {
        type: "text",
        text: "Description\nMore text",
        sourceUrl: "https://source.example",
      },
    });
  };
  const result = await getBookmark(connection, "id/segment");
  assert.equal(bookmarkTitle(result), "Description");
  assert.equal(bookmarkOriginalUrl(result), "https://source.example");
});

test("signed URL is fetched afresh for each opening and validates asset identity", async () => {
  let calls = 0;
  globalThis.fetch = async () =>
    Response.json({
      assetId: "archive",
      signedUrl: `https://knowledge.example/asset?token=${++calls}`,
      expiresAt: "2030-01-01T00:00:00Z",
    });
  assert.notEqual(
    await getAssetSignedUrl(connection, "archive"),
    await getAssetSignedUrl(connection, "archive"),
  );
  assert.equal(calls, 2);
  globalThis.fetch = async () =>
    Response.json({
      assetId: "wrong",
      signedUrl: "https://knowledge.example/asset",
    });
  await assert.rejects(
    getAssetSignedUrl(connection, "archive"),
    /different asset/,
  );
});

test("malformed pagination and HTTP errors cannot become empty results or expose response bodies", async () => {
  globalThis.fetch = async () =>
    Response.json({ bookmarks: [], nextCursor: 12 });
  await assert.rejects(
    listBookmarks(connection, { limit: 20 }),
    /Invalid Karakeep page/,
  );
  globalThis.fetch = async () =>
    new Response("test-secret private error", { status: 401 });
  await assert.rejects(
    listBookmarks(connection, { limit: 20 }),
    (error: Error & { status?: number }) =>
      error.status === 401 && !error.message.includes("test-secret"),
  );
});

test("transport abort remains an abort rather than a source response", async () => {
  globalThis.fetch = async (_input, init) => {
    init?.signal?.throwIfAborted();
    throw new Error("unexpected request");
  };
  const controller = new AbortController();
  controller.abort();
  await assert.rejects(
    searchBookmarks(connection, {
      query: "x",
      limit: 20,
      signal: controller.signal,
    }),
    { name: "AbortError" },
  );
});

test("keyword search explicitly selects FTS and preserves server ranking", async () => {
  globalThis.fetch = async (input) => {
    const url = new URL(String(input));
    assert.equal(url.searchParams.get("searchMode"), "fts");
    assert.equal(url.searchParams.get("sortOrder"), "relevance");
    return Response.json({
      bookmarks: [
        { ...link, id: "second" },
        { ...link, id: "first" },
      ],
      nextCursor: null,
    });
  };
  const result = await searchBookmarks(connection, {
    query: "软件设计",
    mode: "fts",
    limit: 30,
  });
  assert.deepEqual(
    result.bookmarks.map((item) => item.id),
    ["second", "first"],
  );
});
