import {
  usableAddresses,
  addressCacheKey,
  usableGeo,
  type AddressRecord,
  type GeoRecord,
} from "./cache.ts";
import { isPrivateAddress, lookupGeo } from "./geo.ts";
import { isLiteralAddress, isLocalName, resolveAddresses } from "./probe.ts";
import {
  ADDRESS_CACHE_KEY,
  GEO_CACHE_KEY,
  readCache,
  writeCache,
} from "./store.ts";
import type { GeoInfo, Host, HostInfo } from "./types.ts";

function cachedAddresses(host: Host, cache: Record<string, AddressRecord>) {
  const { hostname } = host.target;
  if (isLiteralAddress(hostname)) return [hostname];
  if (isLocalName(hostname)) return undefined;
  return usableAddresses(
    cache[addressCacheKey(hostname, host.sshOptions.get("addressfamily")?.[0])],
  );
}

function buildInfo(addresses: string[], geo: GeoInfo | undefined): HostInfo {
  const isPrivate = addresses.length > 0 && isPrivateAddress(addresses[0]);
  return { addresses, private: isPrivate, geo: isPrivate ? undefined : geo };
}

async function readCaches(): Promise<
  [Record<string, AddressRecord>, Record<string, GeoRecord>]
> {
  return Promise.all([
    readCache<AddressRecord>(ADDRESS_CACHE_KEY),
    readCache<GeoRecord>(GEO_CACHE_KEY),
  ]);
}

/** What the caches and literal addresses already know, without any network. */
export async function readCachedInfo(
  hosts: Host[],
): Promise<Map<string, HostInfo>> {
  const [addresses, geo] = await readCaches();
  const infos = new Map<string, HostInfo>();

  for (const host of hosts) {
    const known = cachedAddresses(host, addresses);
    if (known === undefined) continue;
    infos.set(host.alias, buildInfo(known, usableGeo(geo[known[0]])));
  }

  return infos;
}

/** Fetches what is missing or stale, then writes the refreshed caches back. */
export async function refreshInfo(
  hosts: Host[],
  force: boolean = false,
): Promise<Map<string, HostInfo>> {
  const [addresses, geo] = await readCaches();
  const infos = new Map<string, HostInfo>();

  const newAddresses: Record<string, AddressRecord> = {};
  const newGeo: Record<string, GeoRecord> = {};
  await Promise.all(
    hosts.map(async (host) => {
      let known = cachedAddresses(host, addresses);
      if (known === undefined || force) {
        const { hostname } = host.target;
        const resolved = await resolveAddresses(
          hostname,
          host.sshOptions.get("addressfamily")?.[0],
        ).catch((error: unknown) => {
          console.error(`Failed to resolve ${host.alias}:`, error);
          return undefined;
        });
        if (resolved && !isLiteralAddress(hostname) && !isLocalName(hostname)) {
          newAddresses[
            addressCacheKey(hostname, host.sshOptions.get("addressfamily")?.[0])
          ] = { addresses: resolved, at: Date.now() };
        }
        known = resolved;
      }
      if (!known?.length || isLocalName(host.target.hostname)) {
        infos.set(host.alias, buildInfo(known ?? [], undefined));
        return;
      }

      const address = known[0];
      const isPrivate = isPrivateAddress(address);
      let location = isPrivate ? undefined : usableGeo(geo[address]);
      if (!isPrivate && (location === undefined || force)) {
        const looked = await lookupGeo(address).catch((error: unknown) => {
          console.error(`Failed to locate ${address}:`, error);
          return undefined;
        });
        if (looked !== undefined) {
          newGeo[address] = { ...looked, at: Date.now() };
          location = looked;
        }
      }

      infos.set(host.alias, buildInfo(known, location));
    }),
  );

  await Promise.all([
    writeCache(ADDRESS_CACHE_KEY, newAddresses),
    writeCache(GEO_CACHE_KEY, newGeo),
  ]);

  return infos;
}
