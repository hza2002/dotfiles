import { execFile } from "node:child_process";
import { existsSync } from "node:fs";
import { userInfo } from "node:os";
import { setTimeout as sleep } from "node:timers/promises";
import { promisify } from "node:util";

const execFileAsync = promisify(execFile);

/** Apple Silicon Homebrew first, then Intel, as the repository's launcher does. */
const YABAI_CANDIDATES = ["/opt/homebrew/bin/yabai", "/usr/local/bin/yabai"];
const GHOSTTY_APP = "Ghostty";
const YABAI_TIMEOUT_MS = 3_000;
const SETTLE_TIMEOUT_MS = 3_000;
const POLL_INTERVAL_MS = 50;

interface SpaceState {
  id: number;
  index: number;
  display: number;
  windows: number[];
  "has-focus": boolean;
  "is-native-fullscreen": boolean;
}

interface ManagedWindow {
  id: number;
  app: string;
  "has-focus": boolean;
}

type Yabai = typeof yabai;

let yabaiBinary: string | undefined;

function yabaiPath(): string {
  yabaiBinary ??= YABAI_CANDIDATES.find((candidate) => existsSync(candidate));
  if (yabaiBinary === undefined) {
    throw new Error("yabai is not installed.");
  }
  return yabaiBinary;
}

function failureDetail(error: unknown): string {
  if (typeof error === "object" && error !== null) {
    const stderr: unknown = Reflect.get(error, "stderr");
    if (typeof stderr === "string") {
      const lastLine = stderr.trim().split("\n").at(-1);
      if (lastLine) return lastLine;
    }
  }
  return error instanceof Error ? error.message : "yabai command failed.";
}

/**
 * yabai finds its daemon socket through `$USER`, and Raycast's extension host
 * runs without it — yabai then aborts with "'env USER' not set". The OS is the
 * authority on who this is, so it does not matter what the host left out.
 */
export function yabaiEnv(): NodeJS.ProcessEnv {
  return { ...process.env, USER: userInfo().username };
}

async function yabai(...args: string[]): Promise<string> {
  try {
    const { stdout } = await execFileAsync(yabaiPath(), ["-m", ...args], {
      env: yabaiEnv(),
      timeout: YABAI_TIMEOUT_MS,
      maxBuffer: 256 * 1024,
      encoding: "utf8",
    });
    return stdout;
  } catch (error) {
    throw new Error(failureDetail(error));
  }
}

async function spaces(run: Yabai): Promise<SpaceState[]> {
  return JSON.parse(
    await run(
      "query",
      "--spaces",
      "id,index,display,windows,has-focus,is-native-fullscreen",
    ),
  );
}

async function windows(run: Yabai): Promise<ManagedWindow[]> {
  return JSON.parse(await run("query", "--windows", "id,app,has-focus"));
}

async function waitFor<T>(
  read: () => Promise<T | undefined>,
  message: string,
): Promise<T> {
  const deadline = Date.now() + SETTLE_TIMEOUT_MS;
  for (;;) {
    const value = await read();
    if (value !== undefined) return value;
    if (Date.now() >= deadline) throw new Error(message);
    await sleep(POLL_INTERVAL_MS);
  }
}

/** Space IDs survive a reorder. Indices are only valid in the latest snapshot. */
function desktop(snapshot: SpaceState[], id: number): SpaceState {
  const target = snapshot.find((space) => space.id === id);
  if (!target || target["is-native-fullscreen"]) {
    throw new Error("The new desktop is no longer available.");
  }
  return target;
}

async function createDesktop(run: Yabai): Promise<number> {
  const { before, origin } = await waitFor(async () => {
    const before = await spaces(run);
    const origin = before.find((space) => space["has-focus"]);
    if (!origin) return;
    try {
      await run("space", "--create", String(origin.display));
      return { before, origin };
    } catch (error) {
      // Only an explicit refusal is safe to retry. A timed-out create may
      // already have succeeded and a retry would leave an extra desktop.
      if (
        error instanceof Error &&
        /cannot create space because the display is in the middle of an animation/i.test(
          error.message,
        )
      )
        return;
      throw error;
    }
  }, "Could not create a desktop while the display was switching spaces.");
  const known = new Set(before.map((space) => space.id));

  const { current, created } = await waitFor(async () => {
    const current = await spaces(run);
    const added = current.filter(
      (space) =>
        space.display === origin.display &&
        !known.has(space.id) &&
        !space["is-native-fullscreen"],
    );
    if (added.length > 1) {
      throw new Error("More than one new desktop appeared.");
    }
    if (added.length === 1) return { current, created: added[0] };
  }, "No new desktop reported by yabai. Press ⌘↵ to open in the current Space.");

  // Adjacency is optional. A fullscreen neighbor can prevent the move.
  const source = current.find((space) => space.id === origin.id);
  if (source?.display !== created.display) {
    throw new Error("The original space changed displays or disappeared.");
  }
  if (created.index > source.index + 1) {
    await run(
      "space",
      String(created.index),
      "--move",
      String(source.index + 1),
    ).catch(() => {});
  }
  return created.id;
}

async function focusDesktop(run: Yabai, id: number): Promise<SpaceState[]> {
  let requested: number | undefined;
  return waitFor(async () => {
    const current = await spaces(run);
    const target = desktop(current, id);
    if (target["has-focus"]) return current;
    if (target.index !== requested) {
      try {
        await run("space", "--focus", String(target.index));
        requested = target.index;
      } catch (error) {
        // During an animation yabai can reject focus, or macOS can win the race.
        if (
          !(error instanceof Error) ||
          !/animation|already focused/i.test(error.message)
        ) {
          throw error;
        }
      }
    }
  }, "Could not focus the new desktop.");
}

/** Confirm the landing before Raycast closes and can suspend the command. */
export async function openInNewSpace(
  open: () => Promise<void>,
  run: Yabai = yabai,
): Promise<void> {
  const id = await createDesktop(run);
  const before = await focusDesktop(run, id);
  // A space can list a window before yabai obtains its accessibility metadata.
  const known = new Set(before.flatMap((space) => space.windows));
  for (const window of await windows(run)) known.add(window.id);
  await open();

  // Ghostty's AppleScript ID and yabai's numeric window ID are unrelated.
  // Never move an existing window or guess between concurrent launches.
  let candidate: number | undefined;
  let moved = false;
  const windowId = await waitFor(async () => {
    const added = (await windows(run)).filter(
      (window) => window.app === GHOSTTY_APP && !known.has(window.id),
    );
    if (added.length > 1) {
      throw new Error("Multiple new Ghostty windows appeared.");
    }
    const window = added[0];
    if (!window) return;
    if (candidate !== undefined && window.id !== candidate) {
      throw new Error("The new Ghostty window changed.");
    }
    const target = desktop(await spaces(run), id);
    if (target.windows.includes(window.id)) return window.id;
    // Allow one more observation for an in-flight transition before intervening.
    if (!moved && candidate === window.id && window["has-focus"]) {
      await run("window", String(window.id), "--space", String(target.index));
      moved = true;
    }
    candidate = window.id;
  }, "Could not verify Ghostty on the new desktop.");
  const focused = desktop(await focusDesktop(run, id), id);
  if (!focused.windows.includes(windowId)) {
    throw new Error("The Ghostty window left the new desktop or closed.");
  }
}
