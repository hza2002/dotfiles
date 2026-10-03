import { spawn } from "node:child_process";
import { chmod, readFile, rename, writeFile } from "node:fs/promises";
import { homedir } from "node:os";
import { join } from "node:path";

export type UsageWindow = { usedPercent: number; resetsAt: number | null };
export type ResetCredit = {
  title: string;
  status: string;
  grantedAt: number | null;
  expiresAt: number | null;
};
export type Usage = {
  email: string;
  planType?: string;
  fiveHour?: UsageWindow;
  weekly?: UsageWindow;
  resetCredits?: number;
  resetCreditDetails?: ResetCredit[];
  ordinaryUsageAllowed?: boolean;
  rateLimitReachedType?: string;
  capturedAt: number;
};

// ── Direct wham/usage path ──────────────────────────────────────────
//
// Primary fetch: a plain GET against the ChatGPT backend with the bearer
// token from ~/.codex/auth.json, refreshing through the OAuth endpoint when
// the token nears expiry. The app-server exchange further down stays as the
// fallback for auth rejections and schema drift.

const WHAM_USAGE_URL = "https://chatgpt.com/backend-api/wham/usage";
const CODEX_TOKEN_URL = "https://auth.openai.com/oauth/token";
// Public OAuth client id of the Codex CLI.
const CODEX_CLIENT_ID = "app_EMoamEEZ73f0CkXaXp7hrann";
const CODEX_AUTH_PATH = join(homedir(), ".codex/auth.json");
// Treat the token as expired this early to avoid racing the server clock.
// auth.json stores no expiry field; it is read from the JWT exp claim.
const TOKEN_EXPIRY_SKEW_SECONDS = 300;

/** Marker: hand off to the app-server path (auth rejection, schema drift). */
export class FallbackError extends Error {}

type CodexAuth = {
  accessToken: string;
  refreshToken?: string;
  idToken?: string;
  accountId?: string;
};

export function parseAuth(raw: string): CodexAuth | undefined {
  try {
    const auth = JSON.parse(raw);
    if (auth?.auth_mode !== "chatgpt" || auth.OPENAI_API_KEY) return undefined;
    const tokens = auth.tokens ?? {};
    const text = (key: string) => {
      const value = tokens[key];
      return typeof value === "string" && value.trim() ? value : undefined;
    };
    const accessToken = text("access_token");
    if (!accessToken) return undefined;
    return {
      accessToken,
      refreshToken: text("refresh_token"),
      idToken: text("id_token"),
      accountId: text("account_id"),
    };
  } catch {
    return undefined;
  }
}

export function jwtExpiration(token: string): number | undefined {
  try {
    const payload = JSON.parse(
      Buffer.from(token.split(".")[1] ?? "", "base64url").toString("utf8"),
    );
    return typeof payload?.exp === "number" ? payload.exp : undefined;
  } catch {
    return undefined;
  }
}

function tokenExpiringSoon(auth: CodexAuth): boolean {
  const exp = jwtExpiration(auth.accessToken);
  // A non-JWT token is treated as usable; a 401 triggers the refresh path.
  return (
    exp !== undefined && exp <= Date.now() / 1000 + TOKEN_EXPIRY_SKEW_SECONDS
  );
}

function jwtEmail(idToken: string | undefined): string | undefined {
  if (!idToken) return undefined;
  try {
    const payload = JSON.parse(
      Buffer.from(idToken.split(".")[1] ?? "", "base64url").toString("utf8"),
    );
    return typeof payload?.email === "string" && payload.email.trim()
      ? payload.email
      : undefined;
  } catch {
    return undefined;
  }
}

/** Pure merge so writeback preserves unknown keys (`auth_mode`, future
 *  fields): only the rotated tokens and `last_refresh` change. */
export function mergeAuthTokens(
  raw: string,
  auth: CodexAuth,
  lastRefresh: string,
): string | undefined {
  try {
    const value = JSON.parse(raw);
    if (typeof value !== "object" || value === null) return undefined;
    const tokens =
      typeof value.tokens === "object" && value.tokens !== null
        ? value.tokens
        : (value.tokens = {});
    tokens.access_token = auth.accessToken;
    if (auth.refreshToken) tokens.refresh_token = auth.refreshToken;
    if (auth.idToken) tokens.id_token = auth.idToken;
    if (auth.accountId) tokens.account_id = auth.accountId;
    value.last_refresh = lastRefresh;
    return JSON.stringify(value);
  } catch {
    return undefined;
  }
}

async function writeCodexAuth(auth: CodexAuth): Promise<void> {
  const raw = await readFile(CODEX_AUTH_PATH, "utf8");
  const merged = mergeAuthTokens(raw, auth, new Date().toISOString());
  if (!merged) throw new FallbackError("auth.json merge failed");
  const tmp = `${CODEX_AUTH_PATH}.tmp`;
  await writeFile(tmp, merged);
  await chmod(tmp, 0o600);
  await rename(tmp, CODEX_AUTH_PATH);
}

async function requestWhamUsage(
  auth: CodexAuth,
  request: typeof fetch,
): Promise<Response> {
  const headers: Record<string, string> = {
    Authorization: `Bearer ${auth.accessToken}`,
    Accept: "application/json",
    "User-Agent": "codex_cli_rs",
  };
  if (auth.accountId) headers["ChatGPT-Account-Id"] = auth.accountId;
  try {
    return await request(WHAM_USAGE_URL, {
      headers,
      redirect: "error",
      signal: AbortSignal.timeout(10_000),
    });
  } catch {
    throw new Error("Codex 额度查询失败或超时，请检查网络后刷新。");
  }
}

async function refreshCodexTokens(
  auth: CodexAuth,
  request: typeof fetch,
): Promise<CodexAuth> {
  if (!auth.refreshToken) throw new FallbackError("no refresh token");
  let response: Response;
  try {
    response = await request(CODEX_TOKEN_URL, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
      },
      body: JSON.stringify({
        client_id: CODEX_CLIENT_ID,
        grant_type: "refresh_token",
        refresh_token: auth.refreshToken,
      }),
      redirect: "error",
      signal: AbortSignal.timeout(10_000),
    });
  } catch {
    throw new FallbackError("refresh transport failed");
  }
  // A rejected refresh means the login itself is stale; the app-server
  // fallback knows how to surface that to the user.
  if (!response.ok)
    throw new FallbackError(`refresh rejected (${response.status})`);
  const body = (await response.json().catch(() => null)) as Record<
    string,
    unknown
  > | null;
  const accessToken =
    typeof body?.access_token === "string" && body.access_token.trim()
      ? body.access_token
      : undefined;
  if (!accessToken) throw new FallbackError("refresh returned no token");
  const text = (key: string) => {
    const value = body?.[key];
    return typeof value === "string" && value.trim() ? value : undefined;
  };
  return {
    accessToken,
    // Refresh tokens rotate; always prefer the fresh one.
    refreshToken: text("refresh_token") ?? auth.refreshToken,
    idToken: text("id_token") ?? auth.idToken,
    accountId: auth.accountId,
  };
}

/** Auth to use once the access token read from disk is expiring. The file
 *  is shared with the Codex CLI and OpenAI rotates refresh tokens, so this
 *  re-reads twice: once before spending our own refresh token (the CLI may
 *  have just written a fresh one) and once before writing ours back
 *  (writing last would strand the CLI's session). */
async function usableCodexAuth(
  auth: CodexAuth,
  read: () => Promise<string | undefined>,
  request: typeof fetch,
  save: (auth: CodexAuth) => Promise<void>,
): Promise<CodexAuth> {
  const newer = (candidate: CodexAuth | undefined) =>
    candidate &&
    candidate.accessToken !== auth.accessToken &&
    !tokenExpiringSoon(candidate)
      ? candidate
      : undefined;
  const latest = newer(parseAuthSafe(await read()));
  if (latest) return latest;
  if (!auth.refreshToken) return auth;
  const refreshed = await refreshCodexTokens(auth, request);
  const winner = newer(parseAuthSafe(await read()));
  if (winner) return winner;
  await save(refreshed);
  return refreshed;
}

function parseAuthSafe(raw: string | undefined): CodexAuth | undefined {
  return raw === undefined ? undefined : parseAuth(raw);
}

function asRecord(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

function asFiniteNumber(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

/** Parse `GET wham/usage`. Windows are classified by `limit_window_seconds`
 *  (18000 = 5h, 604800 = week), not by slot: the weekly window appears in
 *  `primary_window` when no 5h limit applies, and either slot may be null. */
export function parseWhamUsage(
  payload: unknown,
): { fiveHour?: UsageWindow; weekly?: UsageWindow } | undefined {
  const data = asRecord(payload);
  const rateLimit = asRecord(data.rate_limit);
  const usage: { fiveHour?: UsageWindow; weekly?: UsageWindow } = {};
  for (const slot of ["primary_window", "secondary_window"] as const) {
    const window = asRecord(rateLimit[slot]);
    const used = asFiniteNumber(window.used_percent);
    if (used === null || used < 0 || used > 100) continue;
    const resetAt = asFiniteNumber(window.reset_at);
    const value: UsageWindow = {
      usedPercent: used,
      resetsAt: resetAt !== null && resetAt > 0 ? resetAt : null,
    };
    const seconds = asFiniteNumber(window.limit_window_seconds);
    if (seconds === 18_000 && !usage.fiveHour) usage.fiveHour = value;
    if (seconds === 604_800 && !usage.weekly) usage.weekly = value;
  }
  return usage.fiveHour || usage.weekly ? usage : undefined;
}

/** Direct fetch with injectable storage and transport. A `FallbackError`
 *  tells the caller to retry through the app-server exchange; anything else
 *  is a real failure to show the user. */
export async function readUsageDirect(
  read: () => Promise<string | undefined> = async () =>
    readFile(CODEX_AUTH_PATH, "utf8").catch(() => undefined),
  request: typeof fetch = fetch,
  save: (auth: CodexAuth) => Promise<void> = writeCodexAuth,
): Promise<Usage> {
  let auth = parseAuthSafe(await read());
  if (!auth) throw new Error("请先在 Codex 中登录 GPT 账号。");
  if (tokenExpiringSoon(auth) && auth.refreshToken)
    auth = await usableCodexAuth(auth, read, request, save);
  let response = await requestWhamUsage(auth, request);
  if (response.status === 401 || response.status === 403) {
    // The Codex CLI may have just refreshed. Re-read the file before
    // spending our own refresh token.
    const latest = parseAuthSafe(await read());
    auth =
      latest &&
      latest.accessToken !== auth.accessToken &&
      !tokenExpiringSoon(latest)
        ? latest
        : await usableCodexAuth(latest ?? auth, read, request, save);
    response = await requestWhamUsage(auth, request);
    if (response.status === 401 || response.status === 403)
      throw new FallbackError("direct usage request stayed unauthorized");
  }
  if (!response.ok)
    throw new Error(
      `Codex 额度查询失败（HTTP ${response.status}），请稍后刷新。`,
    );
  const payload = await response.json().catch(() => null);
  if (payload === null)
    throw new FallbackError("direct usage returned invalid JSON");
  const windows = parseWhamUsage(payload);
  if (!windows) throw new FallbackError("direct usage schema drifted");
  return {
    email: jwtEmail(auth.idToken) ?? "GPT 登录账号",
    capturedAt: Date.now(),
    ...windows,
  };
}

export function parseUsage(
  result: any,
  email: string,
  expectedAccountId: string,
  planType?: string,
): Usage {
  if (result.accountId && result.accountId !== expectedAccountId)
    throw new Error("返回的额度属于其他账号，请重新登录后刷新。");
  const limits = result.rateLimitsByLimitId
    ? result.rateLimitsByLimitId.codex
    : result.rateLimits;
  const usage: Usage = {
    email,
    ...(typeof planType === "string" && planType ? { planType } : {}),
    capturedAt: Date.now(),
  };
  const availableResetCredits = result.rateLimitResetCredits?.availableCount;
  if (
    typeof availableResetCredits === "number" &&
    Number.isInteger(availableResetCredits) &&
    availableResetCredits >= 0
  )
    usage.resetCredits = availableResetCredits;
  const credits = result.rateLimitResetCredits?.credits;
  if (Array.isArray(credits)) {
    usage.resetCreditDetails = credits
      .filter((credit: any) => credit && typeof credit === "object")
      .map((credit: any) => ({
        title:
          typeof credit.title === "string" && credit.title.trim()
            ? credit.title.trim()
            : typeof credit.name === "string" && credit.name.trim()
              ? credit.name.trim()
              : typeof credit.type === "string" && credit.type.trim()
                ? credit.type.trim()
                : typeof credit.creditType === "string" &&
                    credit.creditType.trim()
                  ? credit.creditType.trim()
                  : "重置额度",
        status:
          typeof credit.status === "string" && credit.status.trim()
            ? credit.status.trim()
            : "未知状态",
        grantedAt: epochSeconds(credit.grantedAt),
        expiresAt: epochSeconds(credit.expiresAt),
      }))
      .sort((a, b) => {
        const statusRank = (status: string) =>
          ({ available: 0, redeeming: 1, redeemed: 2, expired: 3, unknown: 4 })[
            status.toLowerCase()
          ] ?? 5;
        const statusOrder = statusRank(a.status) - statusRank(b.status);
        if (statusOrder) return statusOrder;
        if (a.expiresAt === null) return 1;
        if (b.expiresAt === null) return -1;
        return a.expiresAt - b.expiresAt;
      });
  }
  if (typeof result.ordinaryUsageAllowed === "boolean")
    usage.ordinaryUsageAllowed = result.ordinaryUsageAllowed;
  const reachedType =
    limits?.rateLimitReachedType ?? result.rateLimitReachedType;
  if (typeof reachedType === "string" && reachedType.trim())
    usage.rateLimitReachedType = reachedType.trim();
  if (!limits || (limits.limitId && limits.limitId !== "codex")) return usage;
  for (const window of [limits.primary, limits.secondary]) {
    if (
      !window ||
      !Number.isFinite(window.usedPercent) ||
      window.usedPercent < 0 ||
      window.usedPercent > 100
    )
      continue;
    const value = {
      usedPercent: window.usedPercent,
      resetsAt:
        Number.isFinite(window.resetsAt) && window.resetsAt > 0
          ? window.resetsAt
          : null,
    };
    if (window.windowDurationMins === 300) usage.fiveHour = value;
    if (window.windowDurationMins === 10080) usage.weekly = value;
  }
  return usage;
}

async function localAccountId(): Promise<string | undefined> {
  try {
    return parseAuth(await readFile(CODEX_AUTH_PATH, "utf8"))?.accountId;
  } catch {
    /* Missing authentication is handled as a signed-out state. */
  }
}

export function queryCodex(
  expectedAccountId: string,
  launch: typeof spawn = spawn,
): Promise<Usage> {
  return new Promise((resolve, reject) => {
    const env: NodeJS.ProcessEnv = {
      ...process.env,
      CODEX_HOME: join(homedir(), ".codex"),
    };
    delete env.OPENAI_API_KEY;
    delete env.CODEX_API_KEY;
    delete env.CODEX_ACCESS_TOKEN;
    const child = launch(
      "/opt/homebrew/bin/codex",
      [
        "-c",
        'model_provider="openai"',
        "-c",
        'chatgpt_base_url="https://chatgpt.com/backend-api/"',
        "app-server",
        "--listen",
        "stdio://",
      ],
      { env, stdio: ["pipe", "pipe", "pipe"] },
    );
    let settled = false;
    let buffer = "";
    let email = "";
    let accountPlanType: string | undefined;
    let stage = 1;
    const finish = (error?: Error, usage?: Usage) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      child.stdin?.end();
      child.kill();
      const forceKill = setTimeout(() => child.kill("SIGKILL"), 1000);
      forceKill.unref();
      child.once("close", () => clearTimeout(forceKill));
      if (error) reject(error);
      else resolve(usage!);
    };
    const timer = setTimeout(
      () => finish(new Error("额度查询超时，请稍后刷新。")),
      20000,
    );
    const send = (id: number, method: string, params?: object) =>
      child.stdin?.write(JSON.stringify({ id, method, params }) + "\n");
    child.once("error", () =>
      finish(
        new Error("无法启动 Codex，请确认已通过 Homebrew 安装 Codex CLI。"),
      ),
    );
    child.once("exit", () =>
      finish(new Error("Codex 查询进程已退出，请重试。")),
    );
    child.stdin?.on("error", () =>
      finish(new Error("无法连接 Codex 查询进程。")),
    );
    child.stderr?.on("data", () => {
      /* Do not surface CLI logs or authentication material. */
    });
    child.stdout?.setEncoding("utf8");
    child.stdout?.on("data", (data: string) => {
      buffer += data;
      if (buffer.length > 1024 * 1024)
        return finish(new Error("Codex 返回的数据过大。"));
      let newline: number;
      while (!settled && (newline = buffer.indexOf("\n")) >= 0) {
        const line = buffer.slice(0, newline);
        buffer = buffer.slice(newline + 1);
        try {
          const message = JSON.parse(line);
          if (message.id !== stage || message.method) continue;
          if (message.error)
            return finish(
              new Error("无法获取官方额度，请检查 GPT 登录状态和网络后刷新。"),
            );
          if (stage === 1) {
            child.stdin?.write('{"method":"initialized"}\n');
            stage = 2;
            send(2, "account/read", { refreshToken: false });
          } else if (stage === 2) {
            const account = message.result?.account;
            if (account?.type !== "chatgpt")
              return finish(
                new Error(
                  "请先在 Codex 中登录 GPT 账号，API Key 不支持此额度查询。",
                ),
              );
            email =
              typeof account.email === "string"
                ? account.email
                : "GPT 登录账号";
            accountPlanType =
              typeof account.planType === "string"
                ? account.planType
                : undefined;
            stage = 3;
            send(3, "account/rateLimits/read");
          } else {
            finish(
              undefined,
              parseUsage(
                message.result,
                email,
                expectedAccountId,
                accountPlanType,
              ),
            );
          }
        } catch {
          finish(new Error("额度响应无效或账号不匹配，请重新登录后刷新。"));
        }
      }
    });
    send(1, "initialize", {
      clientInfo: { name: "agent_usage", version: "1.0.0" },
    });
  });
}

export async function readUsage(): Promise<Usage> {
  try {
    return await readUsageDirect();
  } catch (error) {
    if (!(error instanceof FallbackError)) throw error;
    // Auth rejections and schema drift degrade to the app-server exchange,
    // the known-good protocol from before the direct path existed.
  }
  const before = await localAccountId();
  if (!before) throw new Error("请先在 Codex 中登录 GPT 账号。");
  const usage = await queryCodex(before);
  if ((await localAccountId()) !== before)
    throw new Error("查询期间登录账号已变化，请重新刷新。");
  return usage;
}

export function formatLocalTime(
  timestamp: number,
  timeZone = Intl.DateTimeFormat().resolvedOptions().timeZone,
): string {
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(timestamp);
  const value = (type: Intl.DateTimeFormatPartTypes) =>
    parts.find((part) => part.type === type)!.value;
  return `${value("year")}-${value("month")}-${value("day")} ${value("hour")}:${value("minute")}`;
}

export type QuotaRow = {
  title: string;
  remaining: number | null;
  resetsAt: number | null;
};
export type PlanView = {
  title: string;
  subtitle?: string;
  rows: QuotaRow[];
  note?: string;
  noteDetail?: string;
};

export function codexView(usage: Usage): PlanView {
  const row = (title: string, window: UsageWindow | undefined): QuotaRow => ({
    title,
    remaining: window ? Math.max(0, 100 - window.usedPercent) : null,
    resetsAt: window?.resetsAt ?? null,
  });
  const available = (usage.resetCreditDetails ?? []).filter(
    (credit) => credit.status.toLowerCase() === "available",
  );
  const count = usage.resetCredits ?? (available.length || undefined);
  const nearest = available
    .filter((credit) => credit.expiresAt !== null)
    .sort((a, b) => a.expiresAt! - b.expiresAt!)[0];
  const note = count === undefined ? undefined : `重置券 ×${count}`;
  const noteDetail = nearest
    ? `${creditTitle(nearest.title)} · ${shortResetTime(nearest.expiresAt, Date.now(), true)} 过期`
    : undefined;
  return {
    title: `Codex · ${planText(usage.planType)}`,
    subtitle: usage.email,
    rows: [row("5 小时", usage.fiveHour), row("每周", usage.weekly)],
    ...(note ? { note } : {}),
    ...(note && noteDetail ? { noteDetail } : {}),
  };
}

// The API appends the covered windows, which the quota rows already show.
function creditTitle(title: string): string {
  return title.replace(/\s*[(【][^)】]*[)】]\s*$/u, "").trim() || title;
}

function localParts(timestamp: number) {
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(timestamp);
  const value = (type: Intl.DateTimeFormatPartTypes) =>
    parts.find((part) => part.type === type)!.value;
  return {
    date: `${value("year")}-${value("month")}-${value("day")}`,
    short: `${value("month")}-${value("day")}`,
    time: `${value("hour")}:${value("minute")}`,
  };
}

// Same-day resets show only HH:mm; later days show MM-DD HH:mm. No year.
export function shortResetTime(
  resetsAt: number | null,
  now: number,
  alwaysDate = false,
): string {
  if (!resetsAt) return "未提供";
  const target = localParts(resetsAt * 1000);
  return !alwaysDate && target.date === localParts(now).date
    ? target.time
    : `${target.short} ${target.time}`;
}

// Figure-space padding keeps the percentage column aligned in proportional fonts.
export function remainingText(row: QuotaRow): string {
  return row.remaining === null
    ? "未提供"
    : `剩余 ${String(Math.round(row.remaining)).padStart(2, "\u2007")}%`;
}

export function resetDetail(row: QuotaRow, now: number): string {
  if (!row.resetsAt) return "重置时间未提供";
  const countdown = countdownText(
    { usedPercent: 0, resetsAt: row.resetsAt },
    now,
  );
  if (countdown === "已到重置时间，请刷新") return countdown;
  // Countdown leads so the fixed-width reset datetime lines up across rows.
  return `${countdown}后 · 重置 ${shortResetTime(row.resetsAt, now, true)}`;
}

export function rowText(row: QuotaRow, now: number): string {
  return `${remainingText(row)} · ${resetDetail(row, now)}`;
}

export function escapeMarkdown(value: string): string {
  return value.replace(/[\\`*_{}\[\]()<>#|]/g, "\\$&");
}

function planText(planType: string | undefined): string {
  if (!planType) return "OpenAI";
  return planType.length
    ? planType[0].toUpperCase() + planType.slice(1)
    : planType;
}

function epochSeconds(value: unknown): number | null {
  if (typeof value === "number" && Number.isFinite(value) && value > 0)
    return value > 100_000_000_000 ? value / 1000 : value;
  if (typeof value === "string") {
    const numeric = Number(value);
    if (Number.isFinite(numeric) && numeric > 0)
      return numeric > 100_000_000_000 ? numeric / 1000 : numeric;
    const parsed = Date.parse(value);
    if (Number.isFinite(parsed) && parsed > 0) return parsed / 1000;
  }
  return null;
}

export function countdownText(
  window: UsageWindow | undefined,
  now: number,
): string {
  if (!window?.resetsAt) return "未知";
  const minutes = Math.ceil((window.resetsAt * 1000 - now) / 60000);
  if (minutes <= 0) return "已到重置时间，请刷新";
  const days = Math.floor(minutes / 1440);
  const hours = Math.floor((minutes % 1440) / 60);
  const rest = minutes % 60;
  const parts: string[] = [];
  if (days) parts.push(`${days} 天`);
  if (hours) parts.push(`${hours} 小时`);
  if (rest || parts.length === 0) parts.push(`${rest} 分`);
  return parts.join(" ");
}
