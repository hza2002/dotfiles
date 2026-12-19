import assert from "node:assert/strict";
import { mkdir, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { homedir, tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";

// Install the double before importing the adapter. Never invoke a local via.
async function fixture(t, script = "exit 0") {
  const home = await mkdtemp(join(tmpdir(), "raycast-via-"));
  const previous = process.env.HOME;
  t.after(async () => {
    if (previous === undefined) delete process.env.HOME;
    else process.env.HOME = previous;
    await rm(home, { recursive: true, force: true });
  });
  process.env.HOME = home;
  assert.equal(homedir(), home);
  const bin = join(home, ".local/bin");
  await mkdir(bin, { recursive: true });
  if (script !== null) {
    await writeFile(
      join(bin, "via"),
      `#!/bin/sh
printf '%s %s\\n' "$#" "$*" >> "$HOME/args"
${script}
`,
      { mode: 0o700 },
    );
  }
  return {
    via: await import("../src/via.ts"),
    args: async () =>
      (await readFile(join(home, "args"), "utf8")).trimEnd().split("\n"),
  };
}

test("a failed controller leaves VPN status usable and hides stderr", async (t) => {
  const { via } = await fixture(
    t,
    `
case "$*" in
  "vpn status --json") echo '[]' ;;
  *) echo "private diagnostic" >&2; exit 1 ;;
esac`,
  );
  const [routing, vpns] = await Promise.all([via.loadRoutes(), via.loadVpns()]);
  assert.deepEqual(vpns.data, []);
  assert.match(routing.error, /Clash Verge/);
  assert.doesNotMatch(routing.error, /private diagnostic/);
});

test("malformed VPN output leaves routing usable", async (t) => {
  const { via } = await fixture(
    t,
    `
case "$*" in
  "routes --json") echo '{"schemaVersion":1,"tun":true,"routes":[{"id":"use","selected":"","resolved":"","choices":[]},{"id":"ai","selected":"","resolved":"","choices":[]}]}' ;;
  *) echo "invalid output" ;;
esac`,
  );
  const [routing, vpns] = await Promise.all([via.loadRoutes(), via.loadVpns()]);
  assert.equal(routing.data.tun, true);
  assert.match(vpns.error, /invalid status/);
});

test("the picker checks without switching and sends an exact choice as one argument", async (t) => {
  const { via, args } = await fixture(
    t,
    `
if [ "$*" = "ai --json" ]; then
  echo '{"schemaVersion":1,"id":"ai","selected":"A","resolved":"A","choices":[{"name":"A","resolved":"A"},{"name":"--other $HOME","resolved":"B"}]}'
fi`,
  );
  const route = await via.checkRoute("ai");
  const selected = (name) => async () => ({
    data: { routes: [{ ...route, selected: name }] },
  });
  await via.selectRoute(route, "A", selected("A"));
  await assert.rejects(
    via.selectRoute(route, "unknown", selected("A")),
    /Refresh/,
  );
  await via.selectRoute(route, "--other $HOME", selected("--other $HOME"));
  assert.deepEqual(await args(), [
    "2 ai --json",
    "3 ai -- A",
    "3 ai -- --other $HOME",
  ]);
});

test("a failed verification refreshes the actual route, then a stale picker can select A again", async (t) => {
  const { via, args } = await fixture(
    t,
    `
case "$*" in
  "ai -- B") echo B > "$HOME/selected"; echo "private diagnostic" >&2; exit 1 ;;
  "ai -- A") echo A > "$HOME/selected" ;;
  "routes --json")
    name=$(cat "$HOME/selected")
    echo '{"schemaVersion":1,"tun":true,"routes":[{"id":"ai","selected":"'"$name"'","resolved":"'"$name"'","choices":[{"name":"A","resolved":"A"},{"name":"B","resolved":"B"}]},{"id":"use","selected":"","resolved":"","choices":[]}]}'
    ;;
  *) exit 1 ;;
esac`,
  );
  const initial = {
    id: "ai",
    selected: "A",
    choices: [{ name: "A" }, { name: "B" }],
  };
  await assert.rejects(
    via.selectRoute(initial, "B", via.loadRoutes),
    /selected, but verification failed/,
  );
  await via.selectRoute(initial, "A", via.loadRoutes);
  assert.deepEqual(await args(), [
    "3 ai -- B",
    "2 routes --json",
    "3 ai -- A",
    "2 routes --json",
  ]);
});

test("no success after a failed readback or an unchanged route", async (t) => {
  const { via } = await fixture(t);
  const route = { id: "use", selected: "A", choices: [{ name: "B" }] };
  await assert.rejects(via.selectRoute(route, "B", via.loadRoutes), /confirm/);
  await assert.rejects(
    via.selectRoute(route, "B", async () => ({
      data: { routes: [route] },
    })),
    /not selected/,
  );
});

test("only School VPN starts and reconnects request non-interactive mode", async (t) => {
  const { via, args } = await fixture(t);
  const school = {
    id: "school",
    state: "disconnected",
    action: "on",
  };
  const status = (id, state) => async () => ({ data: [{ id, state }] });
  for (const action of ["on", "reconnect", "off"]) {
    await via.toggleVpn(
      { ...school, action },
      status("school", action === "off" ? "disconnected" : "connected"),
    );
  }
  await via.toggleVpn({ ...school, id: "work" }, status("work", "connected"));
  await assert.rejects(
    via.toggleVpn({ ...school, action: "" }),
    /No VPN action/,
  );
  assert.deepEqual(await args(), [
    "3 school on --non-interactive",
    "3 school reconnect --non-interactive",
    "2 school off",
    "2 work on",
  ]);
});

test("VPN actions verify the affected profile and refresh even on client failure", async (t) => {
  const { via, args } = await fixture(
    t,
    `
case "$*" in
  "work on") exit 1 ;;
esac`,
  );
  const vpn = {
    id: "school",
    action: "on",
    state: "disconnected",
  };
  await assert.rejects(
    via.toggleVpn(vpn, async () => ({ data: [vpn] })),
    /requested state/,
  );
  await assert.rejects(
    via.toggleVpn(vpn, async () => ({ data: [] })),
    /requested state/,
  );
  await assert.rejects(
    via.toggleVpn({ ...vpn, id: "work" }, via.loadVpns),
    /confirm/,
  );
  assert.deepEqual((await args()).slice(-2), [
    "2 work on",
    "3 vpn status --json",
  ]);
});

test("a missing CLI returns installation guidance for both sections", async (t) => {
  const { via } = await fixture(t, null);
  const [routing, vpns] = await Promise.all([via.loadRoutes(), via.loadVpns()]);
  assert.match(routing.error, /Install.*via/);
  assert.equal(vpns.error, routing.error);
});
