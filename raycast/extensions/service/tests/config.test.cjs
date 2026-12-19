const assert = require("node:assert/strict");
const { mkdtemp, rm, writeFile } = require("node:fs/promises");
const { tmpdir } = require("node:os");
const { join } = require("node:path");
const test = require("node:test");

function service(overrides = {}) {
  return {
    id: "example",
    title: "Example",
    group: "local",
    url: "http://127.0.0.1:3000",
    icon: "terminal",
    ...overrides,
  };
}

test("configuration restricts actions to compatible operation slots", async () => {
  const { ConfigError, parseConfig } = await import("../src/config.ts");
  const listener = {
    type: "listener",
    host: "127.0.0.1",
    port: 3000,
    process: "node",
  };
  const background = {
    type: "background",
    cwd: "/tmp",
    executable: "node",
    logPath: "/tmp/example.log",
  };

  assert.doesNotThrow(() =>
    parseConfig({ services: [service({ start: background, stop: listener })] }),
  );
  assert.throws(
    () => parseConfig({ services: [service({ start: listener })] }),
    ConfigError,
  );
  assert.throws(
    () => parseConfig({ services: [service({ restart: background })] }),
    ConfigError,
  );
});

test("only an unchanged local service can supply an action", async (t) => {
  const { ConfigError, loadCurrentAction, parseConfig } =
    await import("../src/config.ts");
  const directory = await mkdtemp(join(tmpdir(), "service-config-"));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const path = join(directory, "config.json");
  const save = (...services) => writeFile(path, JSON.stringify({ services }));
  const command = { type: "command", cwd: "~/example", executable: "make" };
  const app = service({
    start: { ...command, args: ["start"] },
    stop: { ...command, args: ["stop"] },
  });
  const [selected] = parseConfig({ services: [app] });

  await assert.rejects(loadCurrentAction(selected, "stop", path), ConfigError);
  await writeFile(path, "{ broken");
  await assert.rejects(loadCurrentAction(selected, "stop", path), ConfigError);
  await save();
  await assert.rejects(loadCurrentAction(selected, "stop", path), ConfigError);
  await save(service({ group: "remote" }));
  await assert.rejects(loadCurrentAction(selected, "stop", path), ConfigError);
  await save({ ...app, stop: { ...command, args: ["other"] } });
  await assert.rejects(loadCurrentAction(selected, "stop", path), ConfigError);

  await save(service({ id: "unrelated" }), app);
  assert.deepEqual(
    await loadCurrentAction(selected, "stop", path),
    selected.stop,
  );
  // A stop/start restart must not run a stale start after the stop wait.
  await save({ ...app, url: "http://127.0.0.1:3001" });
  await assert.rejects(loadCurrentAction(selected, "start", path), ConfigError);
});
