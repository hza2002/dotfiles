import assert from "node:assert/strict";
import test from "node:test";

const choice = { name: "Pool A", resolved: "Leaf", delayMs: 15 };
const route = {
  schemaVersion: 1,
  id: "use",
  selected: choice.name,
  resolved: "Leaf",
  choices: [choice],
};
const vpn = {
  schemaVersion: 1,
  id: "school",
  state: "disconnected",
  action: "on",
  issues: [],
  processes: [],
  logPath: "/tmp/test.log",
};

test("missing policy groups and failed checks are valid, mismatched responses are not", async () => {
  const { parseRoutes, parseCheck } = await import("../src/status.ts");
  const ai = {
    id: "ai",
    selected: "",
    resolved: "",
    choices: [],
    issue: "Unavailable",
  };
  const snapshot = { schemaVersion: 1, tun: null, routes: [route, ai] };
  assert.deepEqual(parseRoutes(snapshot).routes, [route, ai]);
  assert.throws(() => parseRoutes({ ...snapshot, schemaVersion: 2 }));
  assert.throws(() => parseRoutes({ ...snapshot, routes: [route, route] }));
  assert.throws(() => parseCheck(route, "ai"));

  const down = { name: "Pool B", resolved: "Leaf" };
  const checked = {
    ...route,
    choices: [choice, down],
    recommended: choice.name,
  };
  assert.deepEqual(parseCheck(checked, "use"), checked);
  for (const choices of [
    [choice, choice],
    [null],
    [{ ...choice, delayMs: -1 }],
  ]) {
    assert.throws(() => parseCheck({ ...route, choices }, "use"));
  }
  assert.throws(() => parseCheck({ ...route, recommended: "Unknown" }, "use"));
  assert.throws(() =>
    parseCheck({ ...checked, recommended: down.name }, "use"),
  );
  assert.throws(() => parseCheck({ ...checked, selected: "Missing" }, "use"));
  assert.throws(() => parseCheck({ ...checked, schemaVersion: 2 }, "use"));
});

test("VPN responses omit disabled profiles and reject incompatible entries", async () => {
  const { parseVpns } = await import("../src/status.ts");
  const work = { ...vpn, id: "work", state: "disabled", action: "" };
  assert.deepEqual(parseVpns([work, vpn]), [vpn]);
  assert.deepEqual(parseVpns([]), []);
  assert.throws(() => parseVpns([vpn, vpn]));
  for (const change of [
    { schemaVersion: 2 },
    { id: "other" },
    { state: "unknown" },
    { action: "update" },
    { action: undefined },
    { processes: [{ elapsed: 1 }] },
    { issues: [null] },
    { logPath: "relative.log" },
  ]) {
    assert.throws(() => parseVpns([{ ...vpn, ...change }]));
  }
});
