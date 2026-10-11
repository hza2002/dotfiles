import {
  Action,
  ActionPanel,
  Detail,
  Icon,
  List,
  LocalStorage,
  Keyboard,
  getPreferenceValues,
  openExtensionPreferences,
  popToRoot,
  showToast,
  Toast,
  closeMainWindow,
  open,
} from "@raycast/api";
import { usePromise } from "@raycast/utils";
import { useEffect, useRef, useState } from "react";
import { config } from "./config";
import {
  listBookmarks,
  searchBookmarks,
  getBookmark,
  getAssetSignedUrl,
  bookmarkTitle,
  bookmarkWarnings,
  bookmarkForDisplay,
  bookmarkOriginalUrl,
  archiveAssetId,
  bookmarkDetailUrl,
  KarakeepError,
  type Bookmark,
  type Connection,
  type SearchMode,
} from "./karakeep";

function useDelayed<T>(value: T, delay: number) {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), delay);
    return () => clearTimeout(timer);
  }, [value, delay]);
  return settled;
}
function message(error: unknown) {
  if (error instanceof KarakeepError) {
    if (error.status === 401 || error.status === 403)
      return "请检查 API 密钥和读取权限。";
    if (error.status)
      return `Karakeep 请求失败（${error.status}），请稍后重试。`;
    if (error.message === "Invalid Karakeep server URL")
      return "请填写有效的 Karakeep 服务根地址或 /api/v1 地址。";
    return "Karakeep 返回了无法读取的数据，请检查服务状态。";
  }
  if (error instanceof TypeError)
    return "无法连接 Karakeep，请检查服务地址和网络。";
  return error instanceof Error ? error.message : "操作失败";
}
async function perform(action: () => Promise<unknown>) {
  try {
    await action();
    await closeMainWindow();
  } catch (error) {
    await showToast({
      style: Toast.Style.Failure,
      title: "无法打开结果",
      message: message(error),
    });
  }
}
async function editSettings() {
  await openExtensionPreferences();
  await popToRoot();
}

function contentSnippet(bookmark: Bookmark) {
  const source =
    bookmark.summary?.trim() ||
    (bookmark.content.type === "link"
      ? bookmark.content.description
      : bookmark.content.type === "text"
        ? bookmark.content.text
        : undefined);
  return source?.replace(/\s+/g, " ").trim();
}

function preferenceKey(connection: Connection, id: string) {
  return `saved-version:${new URL(connection.url).origin}:${id}`;
}

function BookmarkRow({
  bookmark,
  connection,
  detail,
  selected,
  revision,
  onRefresh,
  togglePreview,
  toggleMode,
}: {
  bookmark: Bookmark;
  connection: Connection;
  detail: boolean;
  selected: boolean;
  revision: number;
  onRefresh: () => void;
  togglePreview: () => void;
  toggleMode: () => void;
}) {
  const key = preferenceKey(connection, bookmark.id);
  const preference = usePromise(
    async (storageKey: string) =>
      Boolean(await LocalStorage.getItem<boolean>(storageKey)),
    [key],
    { onError: () => {} },
  );
  const detailAbort = useRef<AbortController | null>(null);
  const info = usePromise(
    async (url: string, apiKey: string, id: string, revision: number) => ({
      bookmark: await getBookmark(
        { url, apiKey },
        id,
        detailAbort.current?.signal,
      ),
      revision,
    }),
    [connection.url, connection.apiKey, bookmark.id, revision],
    {
      abortable: detailAbort,
      execute: detail && selected,
      onError: () => {},
    },
  );
  useEffect(() => {
    if (!detail || !selected) detailAbort.current?.abort();
  }, [detail, selected]);
  const original = bookmarkOriginalUrl(bookmark);
  const view = bookmarkDetailUrl(connection, bookmark.id);
  const current = bookmarkForDisplay(bookmark, info.data, revision);
  const canOpenSaved = Boolean(archiveAssetId(current));
  const warnings = bookmarkWarnings(current);
  async function saved() {
    const full = await getBookmark(connection, bookmark.id);
    const asset = archiveAssetId(full);
    if (!asset) throw new Error("没有可用的网页存档，请打开 Karakeep 详情。");
    const signed = await getAssetSignedUrl(connection, asset);
    await open(signed);
  }
  async function setPreference(enabled: boolean) {
    try {
      if (
        enabled &&
        !archiveAssetId(await getBookmark(connection, bookmark.id))
      )
        throw new Error("没有可用的网页存档");
      await LocalStorage.setItem(key, enabled);
      await preference.revalidate();
    } catch (error) {
      await showToast({
        style: Toast.Style.Failure,
        title: "无法修改打开偏好",
        message: message(error),
      });
    }
  }
  const snippet = contentSnippet(bookmark);
  const markdown = [
    `# ${bookmarkTitle(current).replace(/[\r\n]+/g, " ")}`,
    warnings.includes("缺标题")
      ? "> 服务器未提供标题，当前使用网址或未命名网页作为回退。"
      : undefined,
    warnings.includes("原网址不可用")
      ? "> 原网址缺失或无效，可尝试打开网页存档或 Karakeep 详情。"
      : undefined,
    current.summary ? `## 摘要\n\n${current.summary}` : undefined,
    current.content.type === "text"
      ? `## 内容\n\n${current.content.text}`
      : current.content.type === "link" && current.content.description
        ? `## 网页描述\n\n${current.content.description}`
        : undefined,
    current.note ? `## 笔记\n\n${current.note}` : undefined,
  ]
    .filter(Boolean)
    .join("\n\n");
  return (
    <List.Item
      id={`karakeep:${bookmark.id}`}
      title={{
        value: bookmarkTitle(current),
        tooltip: bookmarkTitle(current),
      }}
      subtitle={
        !detail && snippet
          ? {
              value:
                snippet.length > config.snippetLength
                  ? `${snippet.slice(0, config.snippetLength)}…`
                  : snippet,
              tooltip: snippet,
            }
          : undefined
      }
      icon={
        bookmark.content.type === "link" &&
        /^https?:\/\//.test(bookmark.content.favicon || "")
          ? { source: bookmark.content.favicon!, fallback: Icon.Bookmark }
          : Icon.Bookmark
      }
      accessories={[
        ...warnings.map((text) => ({
          icon: Icon.Warning,
          text,
          tooltip:
            text === "缺标题"
              ? "服务器未提供标题，可在 Karakeep 中检查并修复。"
              : "原网址缺失或无效，回车将打开 Karakeep 详情（存档优先时打开存档）。",
        })),
        ...(!detail && preference.data
          ? [{ icon: Icon.Document, text: "存档优先" }]
          : []),
      ]}
      detail={
        detail ? (
          <List.Item.Detail
            isLoading={info.isLoading}
            markdown={markdown}
            metadata={
              <Detail.Metadata>
                <Detail.Metadata.Link
                  title="网址"
                  text={original || view}
                  target={original || view}
                />
                <Detail.Metadata.Label
                  title="标签"
                  text={current.tags.map((tag) => tag.name).join(", ")}
                />
                <Detail.Metadata.Label
                  title="回车操作"
                  text={
                    preference.data
                      ? "打开网页存档"
                      : original
                        ? "打开原网页"
                        : "打开 Karakeep 详情"
                  }
                />
                {info.error ? (
                  <Detail.Metadata.Label
                    title="无法获取详情"
                    text={message(info.error)}
                  />
                ) : null}
              </Detail.Metadata>
            }
          />
        ) : undefined
      }
      actions={
        <ActionPanel>
          <Action
            title={
              preference.data
                ? "打开网页存档"
                : original
                  ? "打开原网页"
                  : "打开 Karakeep 详情"
            }
            onAction={() =>
              perform(async () => {
                const persisted = await LocalStorage.getItem<boolean>(key);
                if (persisted) await saved();
                else await open(original || view);
              })
            }
          />
          {original ? (
            <Action.OpenInBrowser title="打开原网页" url={original} />
          ) : null}
          {bookmark.content.type === "link" &&
          (canOpenSaved || preference.data) ? (
            <Action
              title="打开网页存档"
              shortcut={config.archiveShortcut}
              onAction={() => perform(saved)}
            />
          ) : null}
          <Action.OpenInBrowser title="打开 Karakeep 详情" url={view} />
          {bookmark.content.type === "link" &&
          (canOpenSaved || preference.data) ? (
            <Action
              title={preference.data ? "默认打开原网页" : "默认打开网页存档"}
              onAction={() => setPreference(!preference.data)}
            />
          ) : null}
          <Action.CopyToClipboard
            title="复制网址"
            content={original || view}
            shortcut={Keyboard.Shortcut.Common.Copy}
          />
          <Action
            title="切换预览"
            shortcut={config.previewShortcut}
            onAction={togglePreview}
          />
          <Action
            title="刷新结果"
            shortcut={Keyboard.Shortcut.Common.Refresh}
            onAction={onRefresh}
          />
          <Action
            title="切换检索模式"
            shortcut={config.modeShortcut}
            onAction={toggleMode}
          />
          <Action title="扩展设置" onAction={editSettings} />
        </ActionPanel>
      }
    />
  );
}

export default function Command() {
  const prefs = getPreferenceValues<Preferences>();
  const connection: Connection = {
    url: prefs.apiUrl || "",
    apiKey: prefs.apiKey || "",
  };
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState<SearchMode>(config.defaultSearchMode);
  const [preview, setPreview] = useState(false);
  const [selected, setSelected] = useState<string>();
  const [revision, setRevision] = useState(0);
  const remoteQuery = useDelayed(query, config.remoteDebounceMs);
  const [recentReady, setRecentReady] = useState(false);
  const hasTyped = useRef(false);
  useEffect(() => {
    const timer = setTimeout(() => setRecentReady(true), config.recentDelayMs);
    return () => clearTimeout(timer);
  }, []);
  const abortable = useRef<AbortController | null>(null);
  useEffect(() => {
    abortable.current?.abort();
  }, [query, mode]);
  const lastSuccess = useRef<
    { item: Bookmark; query: string; mode: SearchMode }[]
  >([]);
  const remote = usePromise(
    (url: string, apiKey: string, text: string, searchMode: SearchMode) =>
      async ({ cursor }: { cursor?: string }) => {
        const options = {
          limit: config.pageSize,
          cursor,
          signal: abortable.current?.signal,
        };
        const result = text
          ? await searchBookmarks(
              { url, apiKey },
              { ...options, query: text, mode: searchMode },
            )
          : await listBookmarks({ url, apiKey }, options);
        return {
          data: result.bookmarks.map((item) => ({
            item,
            query: text,
            mode: searchMode,
          })),
          hasMore: Boolean(result.nextCursor),
          cursor: result.nextCursor || undefined,
        };
      },
    [connection.url, connection.apiKey, remoteQuery, mode],
    {
      execute:
        Boolean(connection.url && connection.apiKey) &&
        (query ? query === remoteQuery : recentReady),
      abortable,
      onData: (rows, pagination) => {
        lastSuccess.current =
          pagination?.page === 0 ? rows : lastSuccess.current.concat(rows);
      },
      onError: () => {
        if (
          lastSuccess.current.some(
            (row) => row.query === query && row.mode === mode,
          )
        ) {
          void showToast({
            style: Toast.Style.Failure,
            title: "未能更新结果，已保留当前内容",
            message: "按 ⌘R 重新加载。",
          });
        }
      },
    },
  );
  const configured = Boolean(connection.url && connection.apiKey);
  const settled = query === remoteQuery;
  const pending =
    configured && (!settled || remote.isLoading || (!query && !recentReady));
  function refresh() {
    if (configured && settled) {
      setRevision((value) => value + 1);
      remote.revalidate();
    }
  }
  const bookmarks = (remote.data || (remote.error ? lastSuccess.current : []))
    .filter((row) => row.query === query && row.mode === mode)
    .map((row) => row.item);
  const visibleIds = bookmarks.map((item) => `karakeep:${item.id}`);
  const selection =
    selected && visibleIds.includes(selected) ? selected : visibleIds[0];
  const togglePreview = () => setPreview((value) => !value);
  const toggleMode = () => {
    setSelected(undefined);
    setMode((value) => (value === "hybrid" ? "fts" : "hybrid"));
  };
  const common = (
    <ActionPanel>
      <Action
        title="刷新结果"
        shortcut={Keyboard.Shortcut.Common.Refresh}
        onAction={refresh}
      />
      <Action
        title="切换预览"
        shortcut={config.previewShortcut}
        onAction={togglePreview}
      />
      <Action
        title="切换检索模式"
        shortcut={config.modeShortcut}
        onAction={toggleMode}
      />
      <Action title="扩展设置" onAction={editSettings} />
    </ActionPanel>
  );
  return (
    <List
      filtering={false}
      throttle={false}
      searchText={query}
      onSearchTextChange={(text) => {
        setQuery(text);
        if (text) hasTyped.current = true;
        else if (hasTyped.current) setRecentReady(true);
        setSelected(undefined);
      }}
      selectedItemId={selection}
      onSelectionChange={(id) => setSelected(id || undefined)}
      isLoading={pending}
      isShowingDetail={preview}
      pagination={
        configured && settled && !pending && !remote.error
          ? remote.pagination
          : undefined
      }
      searchBarPlaceholder={
        mode === "hybrid" ? "搜索主题、工具或知识…" : "搜索关键词…"
      }
      searchBarAccessory={
        <List.Dropdown
          tooltip="检索方式（⌘⇧M 切换）"
          value={mode}
          onChange={(value) => {
            setSelected(undefined);
            setMode(value as SearchMode);
          }}
        >
          <List.Dropdown.Item title="综合检索" value="hybrid" />
          <List.Dropdown.Item title="关键词检索" value="fts" />
        </List.Dropdown>
      }
    >
      <List.EmptyView
        title={
          !configured
            ? "配置 Karakeep"
            : pending
              ? "正在搜索…"
              : remote.error
                ? "搜索失败"
                : "没有找到结果"
        }
        description={
          !configured
            ? "在扩展设置中填写服务地址和只读 API 密钥。"
            : pending
              ? "正在获取收藏内容，请稍候。"
              : remote.error
                ? message(remote.error)
                : "尝试调整关键词，或刷新结果。"
        }
        actions={common}
      />
      {bookmarks.map((bookmark) => (
        <BookmarkRow
          key={bookmark.id}
          bookmark={bookmark}
          connection={connection}
          detail={preview}
          selected={selection === `karakeep:${bookmark.id}`}
          revision={revision}
          onRefresh={refresh}
          togglePreview={togglePreview}
          toggleMode={toggleMode}
        />
      ))}
    </List>
  );
}
