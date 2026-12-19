import { execFile } from "node:child_process";
import { homedir } from "node:os";
import { join } from "node:path";
import { promisify } from "node:util";
import {
  parseCheck,
  parseRoutes,
  parseVpns,
  type Route,
  type RouteId,
  type Vpn,
} from "./status.ts";

const exec = promisify(execFile);

async function run(args: string[], timeout = 12_000): Promise<string> {
  const bin = join(homedir(), ".local/bin");
  try {
    const { stdout } = await exec(join(bin, "via"), args, {
      timeout,
      maxBuffer: 512 * 1024,
      encoding: "utf8",
      env: {
        ...process.env,
        PATH:
          bin +
          ":/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
      },
    });
    return stdout;
  } catch (error) {
    // VPN clients can write logs to stderr. Keep them out of Raycast notifications.
    const { code, killed } = error as NodeJS.ErrnoException & {
      killed?: boolean;
    };
    if (code === "ENOENT")
      throw new Error("Install the via CLI at ~/.local/bin/via.");
    if (code === "EACCES")
      throw new Error("Check the permissions on ~/.local/bin/via.");
    if (killed)
      throw new Error("Via timed out. Refresh to check the current state.");
    if (args[0] === "routes")
      throw new Error(
        "Check Clash Verge and run via routes --json in Terminal.",
      );
    if (args[0] === "gui") throw new Error("Could not open Clash Verge.");
    if (args[0] === "use" || args[0] === "ai")
      throw new Error("Refresh routes and check Clash Verge.");
    throw new Error("Check via vpn status in Terminal.");
  }
}

async function json(args: string[], timeout?: number): Promise<unknown> {
  const stdout = await run([...args, "--json"], timeout);
  try {
    return JSON.parse(stdout);
  } catch {
    throw new Error(
      "Via returned invalid status data. Check your CLI version.",
    );
  }
}

type Section<T> = { data: T; error?: never } | { data?: never; error: string };

async function section<T>(load: () => Promise<T>): Promise<Section<T>> {
  try {
    return { data: await load() };
  } catch (error) {
    return {
      error: error instanceof Error ? error.message : "Via is unavailable.",
    };
  }
}

export function loadRoutes() {
  return section(async () => parseRoutes(await json(["routes"])));
}

export function loadVpns() {
  return section(async () => parseVpns(await json(["vpn", "status"])));
}

export async function checkRoute(id: RouteId) {
  // Allow time for discovery and the CLI's probes, including slow or failed choices.
  return parseCheck(await json([id], 30_000), id);
}

// A write can succeed before the CLI fails its verification. Refresh only
// the affected section, even after an error, and never retry a mutation.
async function applyAndRead<T>(
  args: string[],
  timeout: number,
  refresh: () => Promise<Section<T>>,
) {
  let failure: Error | undefined;
  try {
    await run(args, timeout);
  } catch (error) {
    failure = error instanceof Error ? error : new Error("Via failed.");
  }
  const result = await refresh();
  if (!result?.data)
    throw new Error("Could not confirm the current state. Refresh Via.");
  return { data: result.data, failure };
}

export async function selectRoute(
  route: Route,
  name: string,
  refresh: typeof loadRoutes,
) {
  if (!route.choices.some((c) => c.name === name))
    throw new Error("Refresh the list of choices.");
  const { data, failure } = await applyAndRead(
    [route.id, "--", name],
    30_000,
    refresh,
  );
  const current = data.routes.find((r) => r.id === route.id);
  if (current?.selected !== name)
    throw failure ?? new Error("The requested route is not selected.");
  if (failure)
    throw new Error(
      "Route selected, but verification failed. Check Via in Terminal.",
    );
}

export function openClash() {
  return run(["gui"]);
}

export async function toggleVpn(vpn: Vpn, refresh: typeof loadVpns) {
  const { action } = vpn;
  if (!action) throw new Error("No VPN action is available.");
  const args: string[] = [vpn.id, action];
  if (vpn.id === "school" && action !== "off") args.push("--non-interactive");
  const { data, failure } = await applyAndRead(args, 90_000, refresh);
  if (failure) throw failure;
  const current = data.find((v) => v.id === vpn.id);
  const expected = action === "off" ? "disconnected" : "connected";
  if (
    action === "off" &&
    current?.state === "not_configured" &&
    !current.processes.length
  )
    return;
  if (current?.state !== expected)
    throw new Error("The VPN did not reach the requested state. Check Via.");
}
