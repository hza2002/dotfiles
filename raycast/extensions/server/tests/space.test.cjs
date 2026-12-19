const assert = require("node:assert/strict");
const { userInfo } = require("node:os");
const test = require("node:test");

test("yabai is handed the USER variable the extension host omits", async () => {
  const { yabaiEnv } = await import("../src/space.ts");
  const original = process.env.USER;
  delete process.env.USER;
  try {
    // yabai aborts with "'env USER' not set" without this, and Raycast's
    // extension host runs without it.
    assert.equal(yabaiEnv().USER, userInfo().username);
  } finally {
    if (original !== undefined) process.env.USER = original;
  }
});

const origin = { id: 91, index: 1, display: 1, windows: [], "has-focus": true };
const created = {
  id: 63,
  index: 2,
  display: 1,
  windows: [],
  "has-focus": false,
};
const focused = { ...created, "has-focus": true };
const originalWindow = { id: 8, app: "Ghostty", "has-focus": false };
const newWindow = { id: 12, app: "Ghostty", "has-focus": true };
const landed = { ...focused, windows: [newWindow.id] };

// Each query advances one snapshot. A repeated final snapshot models a stall.
function scenario(spaces, windows = [], onCommand = () => {}) {
  const actions = [];
  async function run(command, option, ...args) {
    if (command === "query") {
      const queue = option === "--spaces" ? spaces : windows;
      assert.ok(queue.length, "Unexpected " + option + " query");
      return JSON.stringify(queue.length === 1 ? queue[0] : queue.shift());
    }
    const action = [command, option, ...args].join(" ");
    actions.push(action);
    onCommand(action);
    return "";
  }
  async function open() {
    const { openInNewSpace } = await import("../src/space.ts");
    await openInNewSpace(async () => {
      actions.push("open");
    }, run);
  }
  return { actions, open };
}

test("an empty desktop still gets a new space; reindexing the next display never selects its old space", async () => {
  const fullscreen = { ...created, id: 21, "is-native-fullscreen": true };
  const other = { ...created, id: 42, index: 3, display: 2 };
  const initial = [origin, fullscreen, other];
  const reordered = [
    { ...origin, "has-focus": false },
    created,
    { ...fullscreen, index: 3 },
    { ...other, index: 4 },
  ];
  const { open, actions } = scenario(
    [
      initial,
      initial, // creation is asynchronous
      [origin, fullscreen, { ...created, index: 3 }, { ...other, index: 4 }],
      reordered,
      reordered, // focus is asynchronous too
      [focused],
      [landed],
    ],
    [[originalWindow], [originalWindow, newWindow]],
  );
  await open();
  assert.deepEqual(actions, [
    "space --create 1",
    "space 3 --move 2",
    "space --focus 2",
    "open",
  ]);
});

test("a display transition can briefly hide focus and reject creation", async () => {
  let animating = true;
  const { open, actions } = scenario(
    [
      [{ ...origin, "has-focus": false }],
      [origin],
      [origin],
      [origin, created],
      [focused],
      [landed],
    ],
    [[], [newWindow]],
    (command) => {
      if (command.includes("--create") && animating) {
        animating = false;
        throw new Error(
          "cannot create space because the display is in the middle of an animation.",
        );
      }
    },
  );
  await open();
  assert.deepEqual(actions, ["space --create 1", "space --create 1", "open"]);
});

test("a creation failure with an uncertain outcome is never retried", async () => {
  const { open, actions } = scenario([[origin]], [], () => {
    throw new Error("yabai timed out");
  });
  await assert.rejects(open, /timed out/);
  assert.deepEqual(actions, ["space --create 1"]);
});

test("a successful create with no new desktop offers a manual fallback", async (t) => {
  let now = 0;
  t.mock.method(Date, "now", () => (now += 10000));
  const { open, actions } = scenario([[origin]]);
  await assert.rejects(open, /No new desktop.*⌘↵/);
  assert.deepEqual(actions, ["space --create 1"]);
});

test("an unavailable adjacent slot and a transient focus failure still use the new desktop", async () => {
  const next = { ...created, id: 54, "is-native-fullscreen": true };
  const end = { ...created, index: 3 };
  let animating = true;
  const { open, actions } = scenario(
    [
      [origin, next],
      [origin, next, end],
      [origin, next, end],
      [origin, next, end],
      [{ ...focused, index: 3 }],
      [{ ...landed, index: 3 }],
    ],
    [[], [newWindow]],
    (command) => {
      if (command.includes("--move"))
        throw new Error("Cannot reorder full screen");
      if (command.includes("--focus") && animating) {
        animating = false;
        throw new Error("Display is in the middle of an animation.");
      }
    },
  );
  await open();
  assert.deepEqual(actions, [
    "space --create 1",
    "space 3 --move 2",
    "space --focus 3",
    "space --focus 3",
    "open",
  ]);
});

test("only the single new Ghostty window can be moved, using the latest desktop index", async () => {
  const shifted = { ...created, index: 4 };
  const { open, actions } = scenario(
    [
      [origin],
      [origin, created],
      [focused],
      [created],
      [shifted],
      [shifted],
      [{ ...shifted, windows: [newWindow.id] }],
      [shifted],
      [{ ...shifted, "has-focus": true, windows: [newWindow.id] }],
    ],
    [[originalWindow], [originalWindow], [originalWindow, newWindow]],
  );
  await open();
  assert.deepEqual(actions, [
    "space --create 1",
    "open",
    "window 12 --space 4",
    "space --focus 4",
  ]);
});

test("more than one new desktop never moves a space or opens a host", async () => {
  const { open, actions } = scenario([
    [origin],
    [origin, created, { ...created, id: 64, index: 3 }],
  ]);
  await assert.rejects(open, /More than one new desktop/);
  assert.deepEqual(actions, ["space --create 1"]);
});

test("failure to focus never silently opens on the original desktop", async (t) => {
  let now = 0;
  t.mock.method(Date, "now", () => (now += 10000));
  const { open, actions } = scenario([[origin], [origin, created]]);
  await assert.rejects(open, /Could not focus/);
  assert.deepEqual(actions, ["space --create 1", "space --focus 2"]);
});

test("a lost desktop cannot be replaced by another at its old index", async () => {
  const { open, actions } = scenario(
    [[origin], [origin, created], [focused], [{ ...focused, id: 45 }]],
    [[], [newWindow]],
  );
  await assert.rejects(open, /no longer available/);
  assert.deepEqual(actions, ["space --create 1", "open"]);
});

test("concurrent Ghostty windows are never guessed or moved", async () => {
  const { open, actions } = scenario(
    [[origin], [origin, created], [focused]],
    [[], [newWindow, { ...newWindow, id: 13 }]],
  );
  await assert.rejects(open, /Multiple new Ghostty/);
  assert.deepEqual(actions, ["space --create 1", "open"]);
});

test("an existing window missing from the first window query is never moved", async (t) => {
  let now = 0;
  t.mock.method(Date, "now", () => (now += 1500));
  const existing = { ...origin, windows: [originalWindow.id] };
  const { open, actions } = scenario(
    [
      [existing],
      [existing, created],
      [{ ...existing, "has-focus": false }, focused],
    ],
    [[], [{ ...originalWindow, "has-focus": true }]],
  );
  await assert.rejects(open, /Could not verify/);
  assert.deepEqual(actions, ["space --create 1", "open"]);
});

test("focus returning after a move cannot hide a disappearing window", async () => {
  const { open, actions } = scenario(
    [
      [origin],
      [origin, created],
      [focused],
      [{ ...landed, "has-focus": false }],
      [created],
      [focused],
    ],
    [[], [newWindow]],
  );
  await assert.rejects(open, /left the new desktop or closed/);
  assert.deepEqual(actions, ["space --create 1", "open", "space --focus 2"]);
});

test("a reported successful move still needs verified window membership", async (t) => {
  let now = 0;
  t.mock.method(Date, "now", () => (now += 1500));
  const { open, actions } = scenario(
    [[origin], [origin, created], [focused]],
    [[], [newWindow]],
  );
  await assert.rejects(open, /Could not verify/);
  assert.deepEqual(actions, [
    "space --create 1",
    "open",
    "window 12 --space 2",
  ]);
});
