export interface Connection {
  url: string;
  apiKey: string;
}

export interface Asset {
  id: string;
  assetType: string;
  fileName?: string | null;
}

export type BookmarkContent =
  | {
      type: "link";
      url: string;
      title?: string | null;
      description?: string | null;
      favicon?: string | null;
      fullPageArchiveAssetId?: string | null;
      precrawledArchiveAssetId?: string | null;
      crawlStatus?: string | null;
    }
  | { type: "text"; text: string; sourceUrl?: string | null }
  | {
      type: "asset";
      assetId: string;
      assetType: "image" | "pdf";
      fileName?: string | null;
      sourceUrl?: string | null;
    }
  | { type: "unknown" };

export interface Bookmark {
  id: string;
  title?: string | null;
  createdAt?: string;
  note?: string | null;
  summary?: string | null;
  archived?: boolean;
  tags: { id: string; name: string }[];
  assets: Asset[];
  content: BookmarkContent;
}

export interface BookmarkPage {
  bookmarks: Bookmark[];
  nextCursor: string | null;
}

export interface BookmarkSnapshot {
  bookmark: Bookmark;
  revision: number;
}

export function bookmarkForDisplay(
  bookmark: Bookmark,
  detail: BookmarkSnapshot | undefined,
  revision: number,
): Bookmark {
  return detail?.revision === revision && detail.bookmark.id === bookmark.id
    ? detail.bookmark
    : bookmark;
}

export class KarakeepError extends Error {
  readonly status?: number;
  constructor(message: string, status?: number) {
    super(message);
    this.name = "KarakeepError";
    this.status = status;
  }
}

function record(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value))
    throw new KarakeepError("Invalid Karakeep response");
  return value as Record<string, unknown>;
}

function string(value: unknown): string {
  if (typeof value !== "string")
    throw new KarakeepError("Invalid Karakeep response");
  return value;
}

function optionalString(value: unknown): string | null | undefined {
  return value == null ? value : string(value);
}

function parseBookmark(value: unknown): Bookmark {
  const item = record(value);
  const content = record(item.content);
  let parsedContent: BookmarkContent;
  switch (content.type) {
    case "link":
      parsedContent = {
        type: "link",
        url: optionalString(content.url) || "",
        title: optionalString(content.title),
        description: optionalString(content.description),
        favicon: optionalString(content.favicon),
        fullPageArchiveAssetId: optionalString(content.fullPageArchiveAssetId),
        precrawledArchiveAssetId: optionalString(
          content.precrawledArchiveAssetId,
        ),
        crawlStatus: optionalString(content.crawlStatus),
      };
      break;
    case "text":
      parsedContent = {
        type: "text",
        text: string(content.text),
        sourceUrl: optionalString(content.sourceUrl),
      };
      break;
    case "asset":
      if (content.assetType !== "image" && content.assetType !== "pdf")
        throw new KarakeepError("Invalid Karakeep asset type");
      parsedContent = {
        type: "asset",
        assetId: string(content.assetId),
        assetType: content.assetType,
        fileName: optionalString(content.fileName),
        sourceUrl: optionalString(content.sourceUrl),
      };
      break;
    case "unknown":
      parsedContent = { type: "unknown" };
      break;
    default:
      throw new KarakeepError("Invalid Karakeep bookmark type");
  }
  if (!Array.isArray(item.assets) || !Array.isArray(item.tags))
    throw new KarakeepError("Invalid Karakeep response");
  return {
    id: string(item.id),
    title: optionalString(item.title),
    note: optionalString(item.note),
    summary: optionalString(item.summary),
    createdAt:
      item.createdAt === undefined ? undefined : string(item.createdAt),
    archived: typeof item.archived === "boolean" ? item.archived : undefined,
    content: parsedContent,
    assets: item.assets.map((value) => {
      const asset = record(value);
      return {
        id: string(asset.id),
        assetType: string(asset.assetType),
        fileName: optionalString(asset.fileName),
      };
    }),
    tags: item.tags.map((value) => {
      const tag = record(value);
      return { id: string(tag.id), name: string(tag.name) };
    }),
  };
}

function baseUrl(connection: Connection): string {
  const url = new URL(connection.url);
  if (
    !["http:", "https:"].includes(url.protocol) ||
    url.username ||
    url.password ||
    url.search ||
    url.hash ||
    !["/", "/api/v1", "/api/v1/"].includes(url.pathname)
  )
    throw new KarakeepError("Invalid Karakeep server URL");
  return url.origin;
}

async function request(
  connection: Connection,
  path: string,
  params: Record<string, string>,
  signal?: AbortSignal,
): Promise<unknown> {
  const url = new URL(`${baseUrl(connection)}/api/v1/${path}`);
  for (const [name, value] of Object.entries(params))
    url.searchParams.set(name, value);
  const response = await fetch(url, {
    headers: {
      Authorization: `Bearer ${connection.apiKey}`,
      Accept: "application/json",
    },
    signal,
    redirect: "error",
  });
  if (!response.ok)
    throw new KarakeepError(
      `Karakeep request failed (${response.status})`,
      response.status,
    );
  try {
    return await response.json();
  } catch {
    signal?.throwIfAborted();
    throw new KarakeepError("Invalid Karakeep JSON response");
  }
}

interface PageOptions {
  limit: number;
  cursor?: string | null;
  signal?: AbortSignal;
}

function pageParams(options: PageOptions): Record<string, string> {
  if (
    !Number.isInteger(options.limit) ||
    options.limit < 1 ||
    options.limit > 100
  )
    throw new KarakeepError("Karakeep page size must be between 1 and 100");
  return {
    limit: String(options.limit),
    includeContent: "false",
    ...(options.cursor ? { cursor: options.cursor } : {}),
  };
}

function parsePage(value: unknown): BookmarkPage {
  const page = record(value);
  if (
    !Array.isArray(page.bookmarks) ||
    !(page.nextCursor === null || typeof page.nextCursor === "string")
  )
    throw new KarakeepError("Invalid Karakeep page response");
  return {
    bookmarks: page.bookmarks.map(parseBookmark),
    nextCursor: page.nextCursor,
  };
}

export async function listBookmarks(
  connection: Connection,
  options: PageOptions,
): Promise<BookmarkPage> {
  return parsePage(
    await request(
      connection,
      "bookmarks",
      { ...pageParams(options), sortOrder: "desc" },
      options.signal,
    ),
  );
}

export type SearchMode = "hybrid" | "fts";

export async function searchBookmarks(
  connection: Connection,
  options: PageOptions & { query: string; mode?: SearchMode },
): Promise<BookmarkPage> {
  return parsePage(
    await request(
      connection,
      "bookmarks/search",
      {
        ...pageParams(options),
        q: options.query,
        searchMode: options.mode || "hybrid",
        sortOrder: "relevance",
      },
      options.signal,
    ),
  );
}

export async function getBookmark(
  connection: Connection,
  id: string,
  signal?: AbortSignal,
): Promise<Bookmark> {
  return parseBookmark(
    await request(
      connection,
      `bookmarks/${encodeURIComponent(id)}`,
      { includeContent: "true" },
      signal,
    ),
  );
}

export async function getAssetSignedUrl(
  connection: Connection,
  id: string,
  signal?: AbortSignal,
): Promise<string> {
  const result = record(
    await request(
      connection,
      `assets/${encodeURIComponent(id)}/signed-url`,
      {},
      signal,
    ),
  );
  if (string(result.assetId) !== id)
    throw new KarakeepError("Karakeep returned a different asset");
  const url = string(result.signedUrl);
  if (!["http:", "https:"].includes(new URL(url).protocol))
    throw new KarakeepError("Invalid saved-version URL");
  return url;
}

export function bookmarkTitle(bookmark: Bookmark): string {
  if (bookmark.title?.trim()) return bookmark.title.trim();
  if (bookmark.content.type === "link") {
    if (bookmark.content.title?.trim()) return bookmark.content.title.trim();
    const original = bookmarkOriginalUrl(bookmark);
    if (!original) return "未命名网页";
    const url = new URL(original);
    return `${url.hostname}${url.pathname === "/" ? "" : url.pathname}`;
  }
  if (bookmark.content.type === "text")
    return bookmark.content.text.trim().split(/\r?\n/)[0] || "未命名笔记";
  if (bookmark.content.type === "asset")
    return bookmark.content.fileName?.trim() || "未命名附件";
  return "未命名收藏";
}

export function bookmarkWarnings(bookmark: Bookmark): string[] {
  if (bookmark.content.type !== "link") return [];
  const warnings: string[] = [];
  if (!bookmark.title?.trim() && !bookmark.content.title?.trim())
    warnings.push("缺标题");
  if (!bookmarkOriginalUrl(bookmark)) warnings.push("原网址不可用");
  return warnings;
}

export function bookmarkOriginalUrl(bookmark: Bookmark): string | undefined {
  const value =
    bookmark.content.type === "link"
      ? bookmark.content.url
      : bookmark.content.type === "text"
        ? bookmark.content.sourceUrl
        : undefined;
  if (!value) return undefined;
  try {
    return ["http:", "https:"].includes(new URL(value).protocol)
      ? value
      : undefined;
  } catch {
    return undefined;
  }
}

export function archiveAssetId(bookmark: Bookmark): string | undefined {
  if (bookmark.content.type !== "link") return undefined;
  return (
    bookmark.content.fullPageArchiveAssetId ||
    bookmark.assets.find((asset) => asset.assetType === "fullPageArchive")
      ?.id ||
    bookmark.content.precrawledArchiveAssetId ||
    bookmark.assets.find((asset) => asset.assetType === "precrawledArchive")?.id
  );
}

export function bookmarkDetailUrl(connection: Connection, id: string): string {
  return `${baseUrl(connection)}/dashboard/preview/${encodeURIComponent(id)}`;
}
