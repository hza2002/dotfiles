import { BlockList, isIP } from "node:net";
import type { GeoInfo, HostInfo } from "./types.ts";

const GEO_URL = "https://ipwho.is";
const GEO_TIMEOUT_MS = 5_000;

// BlockList compares address bytes, including IPv4-mapped IPv6 spellings.
const loopback = new BlockList();
loopback.addSubnet("127.0.0.0", 8);
loopback.addAddress("::1", "ipv6");

const local = new BlockList();
local.addSubnet("10.0.0.0", 8);
local.addSubnet("100.64.0.0", 10);
local.addSubnet("169.254.0.0", 16);
local.addSubnet("172.16.0.0", 12);
local.addSubnet("192.168.0.0", 16);
local.addSubnet("fc00::", 7, "ipv6");
local.addSubnet("fe80::", 10, "ipv6");

// Skip IANA special-use blocks, including protocol assignments and documentation,
// without labeling them as LAN. Only native global unicast IPv6 is eligible.
const special = new BlockList();
special.addSubnet("0.0.0.0", 8);
special.addSubnet("192.0.0.0", 24);
special.addSubnet("192.0.2.0", 24);
special.addSubnet("192.88.99.0", 24);
special.addSubnet("198.18.0.0", 15);
special.addSubnet("198.51.100.0", 24);
special.addSubnet("203.0.113.0", 24);
special.addSubnet("224.0.0.0", 3);
special.addSubnet("2001::", 23, "ipv6");
special.addSubnet("2001:db8::", 32, "ipv6");
special.addSubnet("2002::", 16, "ipv6");
special.addSubnet("3fff::", 20, "ipv6");

const globalUnicastV6 = new BlockList();
globalUnicastV6.addSubnet("2000::", 3, "ipv6");

function isLoopback(address: string): boolean {
  return loopback.check(address, isIP(address) === 6 ? "ipv6" : "ipv4");
}

export function isPrivateAddress(address: string): boolean {
  return (
    isLoopback(address) ||
    local.check(address, isIP(address) === 6 ? "ipv6" : "ipv4")
  );
}

export function canGeolocate(address: string): boolean {
  const version = isIP(address);
  if (version === 4)
    return !isPrivateAddress(address) && !special.check(address);
  return (
    version === 6 &&
    !address.includes("%") &&
    globalUnicastV6.check(address, "ipv6") &&
    !special.check(address, "ipv6")
  );
}

export function flagOf(countryCode: string): string {
  const code = countryCode.trim().toUpperCase();
  if (!/^[A-Z]{2}$/.test(code)) return "";

  return String.fromCodePoint(
    ...[...code].map((letter) => 0x1f1e6 + letter.charCodeAt(0) - 65),
  );
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function parseGeoResponse(value: unknown): GeoInfo | undefined {
  if (!isRecord(value) || value.success !== true) return undefined;
  if (typeof value.country_code !== "string" || value.country_code === "") {
    return undefined;
  }

  const connection = isRecord(value.connection) ? value.connection : {};
  return {
    countryCode: value.country_code,
    city: typeof value.city === "string" ? value.city : "",
    isp: typeof connection.isp === "string" ? connection.isp : "",
  };
}

export async function lookupGeo(address: string): Promise<GeoInfo | undefined> {
  if (!canGeolocate(address)) return undefined;
  const url = new URL(`${GEO_URL}/${encodeURIComponent(address)}`);
  url.searchParams.set("fields", "success,country_code,city,connection");

  const response = await fetch(url, {
    signal: AbortSignal.timeout(GEO_TIMEOUT_MS),
  });
  if (!response.ok) {
    throw new Error(`Location lookup returned HTTP ${response.status}.`);
  }
  return parseGeoResponse(await response.json());
}

/** The flag rides with the address so both columns keep their right edge. */
export function formatAddress(info: HostInfo): string | undefined {
  const address = info.addresses[0];
  if (address === undefined) return undefined;
  if (info.private) return `🏠 ${address}`;

  const flag = info.geo === undefined ? "" : flagOf(info.geo.countryCode);
  return flag === "" ? address : `${flag} ${address}`;
}

export function describeLocation(info: HostInfo): string {
  const address = info.addresses[0];
  if (address && isLoopback(address)) return "Loopback";
  if (info.private) return "Local network";

  const parts = [info.geo?.city, info.geo?.isp].filter(
    (part): part is string => part !== undefined && part !== "",
  );
  return parts.length > 0 ? parts.join(" · ") : "Unknown";
}
