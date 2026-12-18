import { loadOverlay } from "./config.ts";
import { resolveSshTarget, type ResolvedSshHost } from "./probe.ts";
import {
  lastConnectedFromHistory,
  readHistory,
  type HistoryEntry,
} from "./recency.ts";
import { loadSshHosts, type SshHostEntry } from "./sshconfig.ts";
import type { Host, KnownHost, Overlay } from "./types.ts";

export const DEFAULT_TMUX_SESSION = "main";

export interface HostsResult {
  hosts: Host[];
  failures: { alias: string; reason: string }[];
  pending: string[];
  overlayError?: string;
}

function connectionKey(
  alias: string,
  host: ResolvedSshHost,
  tmuxSession: string,
): string {
  const { target, options } = host;
  const proxyJump = options.get("proxyjump")?.[0];
  const proxyCommand = options.get("proxycommand")?.[0];
  const routingDirectives = [proxyJump, proxyCommand].map((value) =>
    value?.toLowerCase() === "none" ? undefined : value,
  );
  // ssh -G leaves proxy tokens unexpanded. %n uses the original alias.
  const usesAlias = routingDirectives.some((value) =>
    value?.match(/%[%n]/g)?.includes("%n"),
  );
  return JSON.stringify([
    target.user,
    target.hostname,
    target.port,
    options.get("hostkeyalias")?.[0],
    tmuxSession,
    ...routingDirectives,
    usesAlias ? alias : undefined,
    options.get("addressfamily")?.[0] ?? "any",
    options.get("bindaddress")?.[0],
    options.get("bindinterface")?.[0],
    routingDirectives[1]
      ? (options.get("proxyusefdpass")?.[0] ?? "no")
      : undefined,
  ]);
}

export function buildHosts(
  entries: SshHostEntry[],
  resolved: Map<string, ResolvedSshHost>,
  lastConnected: Map<string, number>,
  overlay: Overlay,
  history: HistoryEntry[] = [],
): Host[] {
  const excluded = new Set(overlay.exclude);
  const included = new Set(overlay.include);
  const hosts = new Map<string, Host>();
  const displayedAliases = new Map<string, string>();
  const known: KnownHost[] = [];

  for (const entry of entries) {
    const alias = entry.alias;
    const resolvedHost = resolved.get(alias);
    if (resolvedHost === undefined) continue;

    const { target, options } = resolvedHost;
    known.push({ alias, hostname: target.hostname });
    if (excluded.has(alias)) continue;

    // Git-only hosts exist for `git push`, not for opening a shell.
    if (target.user === "git" && !included.has(alias)) continue;

    const override = overlay.hosts[alias];
    const tmuxSession = override?.tmuxSession ?? DEFAULT_TMUX_SESSION;
    const identity = connectionKey(alias, resolvedHost, tmuxSession);
    const connectedAt = lastConnected.get(alias);
    const existing = hosts.get(identity);
    displayedAliases.set(alias, existing?.alias ?? alias);
    if (existing) {
      if (
        connectedAt !== undefined &&
        (existing.lastConnectedAt === undefined ||
          connectedAt > existing.lastConnectedAt)
      ) {
        existing.lastConnectedAt = connectedAt;
      }
      continue;
    }

    hosts.set(identity, {
      alias,
      title: override?.title ?? alias,
      ...(entry.note === undefined ? {} : { note: entry.note }),
      target,
      sshOptions: options,
      tmuxSession,
      lastConnectedAt: connectedAt,
    });
  }

  const historyTimes = lastConnectedFromHistory(
    history,
    known,
    displayedAliases,
  );
  for (const host of hosts.values()) {
    const at = historyTimes.get(host.alias);
    if (at !== undefined)
      host.lastConnectedAt = Math.max(host.lastConnectedAt ?? 0, at);
  }

  // Stable sort, so hosts that were never used keep their configuration order.
  return [...hosts.values()].sort(
    (left, right) => (right.lastConnectedAt ?? 0) - (left.lastConnectedAt ?? 0),
  );
}

export async function resolveEntries(
  entries: SshHostEntry[],
  overlay: Overlay,
  stored: Map<string, number>,
  history: HistoryEntry[],
  progress?: (result: HostsResult) => void,
  resolve = resolveSshTarget,
): Promise<HostsResult> {
  const visible = entries.filter(
    ({ alias }) => !overlay.exclude.includes(alias),
  );
  const pending = new Set(visible.map((entry) => entry.alias));
  const failures: HostsResult["failures"] = [];
  const resolved = new Map<string, ResolvedSshHost>();
  const snapshot = (): HostsResult => ({
    hosts: buildHosts(visible, resolved, stored, overlay, history),
    pending: [...pending],
    failures: [...failures],
  });
  // Batch fast aliases and show the rest while Match exec probes finish.
  let previous = -1;
  const timer =
    progress &&
    setInterval(() => {
      if (previous === pending.size) return;
      previous = pending.size;
      progress(snapshot());
    }, 100);
  try {
    await Promise.all(
      visible.map(async ({ alias }) => {
        try {
          resolved.set(alias, await resolve(alias));
        } catch (error) {
          const reason =
            error instanceof Error && "killed" in error && error.killed
              ? "SSH configuration timed out"
              : error instanceof Error &&
                  "stderr" in error &&
                  typeof error.stderr === "string" &&
                  error.stderr.trim()
                ? error.stderr.trim().split("\n")[0]
                : "Invalid SSH configuration";
          failures.push({ alias, reason });
        } finally {
          pending.delete(alias);
        }
      }),
    );
  } finally {
    if (timer) clearInterval(timer);
  }
  return snapshot();
}

export async function loadHosts(
  storedConnected: Map<string, number> = new Map(),
  progress?: (result: HostsResult) => void,
): Promise<HostsResult> {
  const [entries, overlayResult, history] = await Promise.all([
    loadSshHosts(),
    loadOverlay(),
    readHistory(),
  ]);
  const result = await resolveEntries(
    entries,
    overlayResult.overlay,
    storedConnected,
    history,
    progress,
  );
  return { ...result, overlayError: overlayResult.error };
}
