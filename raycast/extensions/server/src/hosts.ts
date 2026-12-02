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

async function resolveTargets(
  aliases: string[],
): Promise<Map<string, ResolvedSshHost>> {
  const resolved: [string, ResolvedSshHost][] = [];
  await Promise.all(
    aliases.map(async (alias) => {
      try {
        resolved.push([alias, await resolveSshTarget(alias)]);
      } catch (error) {
        console.error(`Failed to resolve ${alias}:`, error);
      }
    }),
  );
  return new Map(resolved);
}

export async function loadHosts(
  storedConnected: Map<string, number> = new Map(),
): Promise<HostsResult> {
  const [entries, overlayResult] = await Promise.all([
    loadSshHosts(),
    loadOverlay(),
  ]);
  const resolved = await resolveTargets(entries.map((entry) => entry.alias));

  const hosts = buildHosts(
    entries,
    resolved,
    storedConnected,
    overlayResult.overlay,
    await readHistory(),
  );
  return overlayResult.error === undefined
    ? { hosts }
    : { hosts, overlayError: overlayResult.error };
}
