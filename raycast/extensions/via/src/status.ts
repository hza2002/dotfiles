export type RouteId = "use" | "ai";
export type VpnId = "school" | "work";
export type VpnState =
  "connected" | "disconnected" | "unhealthy" | "not_configured" | "disabled";

export interface Choice {
  name: string;
  resolved: string;
  delayMs?: number;
  testedAt?: string;
}

export interface Route {
  id: RouteId;
  selected: string;
  resolved: string;
  choices: Choice[];
  recommended?: string;
  issue?: string;
}

export interface Routes {
  tun: boolean | null;
  routes: Route[];
}

export interface Vpn {
  id: VpnId;
  state: VpnState;
  action: "" | "on" | "off" | "reconnect";
  issues: { code: string; message: string }[];
  processes: { elapsed: string }[];
  logPath: string;
}

// Validate only fields the view consumes. Keep policy names opaque, including whitespace.
function record(v: unknown): v is Record<string, unknown> {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

function choice(v: unknown): v is Choice {
  return (
    record(v) &&
    typeof v.name === "string" &&
    v.name.length > 0 &&
    !v.name.includes("\0") &&
    typeof v.resolved === "string" &&
    (v.delayMs === undefined ||
      (typeof v.delayMs === "number" &&
        Number.isSafeInteger(v.delayMs) &&
        v.delayMs > 0)) &&
    (v.testedAt === undefined ||
      (typeof v.testedAt === "string" &&
        Number.isFinite(Date.parse(v.testedAt))))
  );
}

function route(v: unknown): v is Route {
  return (
    record(v) &&
    (v.id === "use" || v.id === "ai") &&
    typeof v.selected === "string" &&
    typeof v.resolved === "string" &&
    (v.issue === undefined || typeof v.issue === "string") &&
    Array.isArray(v.choices) &&
    v.choices.every(choice) &&
    new Set(v.choices.map((c) => c.name)).size === v.choices.length &&
    (v.selected === "" || v.choices.some((c) => c.name === v.selected)) &&
    (v.recommended === undefined ||
      v.choices.some(
        (c) => c.name === v.recommended && c.delayMs !== undefined,
      ))
  );
}

const states = new Set([
  "connected",
  "disconnected",
  "unhealthy",
  "not_configured",
  "disabled",
]);
function vpn(v: unknown): v is Vpn {
  return (
    record(v) &&
    v.schemaVersion === 1 &&
    (v.id === "work" || v.id === "school") &&
    typeof v.state === "string" &&
    states.has(v.state) &&
    (v.action === "" ||
      v.action === "on" ||
      v.action === "off" ||
      v.action === "reconnect") &&
    typeof v.logPath === "string" &&
    v.logPath.startsWith("/") &&
    Array.isArray(v.issues) &&
    v.issues.every(
      (i) =>
        record(i) &&
        typeof i.code === "string" &&
        typeof i.message === "string",
    ) &&
    Array.isArray(v.processes) &&
    v.processes.every((p) => record(p) && typeof p.elapsed === "string")
  );
}

function incompatible(): never {
  throw new Error("Update the via CLI to use this version of Via.");
}

export function parseRoutes(value: unknown): Routes {
  if (
    !record(value) ||
    value.schemaVersion !== 1 ||
    (typeof value.tun !== "boolean" && value.tun !== null) ||
    !Array.isArray(value.routes) ||
    !value.routes.every(route) ||
    value.routes.length !== 2 ||
    value.routes[0].id === value.routes[1].id
  )
    incompatible();
  return { tun: value.tun, routes: value.routes };
}

export function parseCheck(value: unknown, id: RouteId): Route {
  if (
    !record(value) ||
    value.schemaVersion !== 1 ||
    !route(value) ||
    value.id !== id
  )
    incompatible();
  return value;
}

export function parseVpns(value: unknown): Vpn[] {
  if (
    !Array.isArray(value) ||
    !value.every(vpn) ||
    new Set(value.map((v) => v.id)).size !== value.length
  )
    incompatible();
  return value
    .filter((v) => v.state !== "disabled")
    .toSorted((a, b) => a.id.localeCompare(b.id));
}
