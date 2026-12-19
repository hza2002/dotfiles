const assert = require("node:assert/strict");
const test = require("node:test");

test("rapid actions share the same lock until completion", async () => {
  const { createPendingActions } = await import("../src/pending.ts");
  const snapshots = [];
  const run = createPendingActions((keys) => snapshots.push(keys));
  const toast = Promise.withResolvers();
  const first = run("vpn:work", () => toast.promise);
  await run("vpn:work", () => assert.fail("duplicate action"));
  await run("vpn:school", async () => {});
  toast.resolve();
  await first;
  assert.deepEqual(
    snapshots.map((keys) => [...keys]),
    [["vpn:work"], ["vpn:work", "vpn:school"], ["vpn:work"], []],
  );
});

test("a failed toast or action releases the key for retry", async () => {
  const { createPendingActions } = await import("../src/pending.ts");
  const run = createPendingActions(() => {});
  await assert.rejects(
    run("switch", async () => {
      throw new Error("toast failed");
    }),
    /toast failed/,
  );
  let retried = false;
  await run("switch", async () => {
    retried = true;
  });
  assert.equal(retried, true);
});
