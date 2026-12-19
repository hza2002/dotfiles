const assert = require("node:assert/strict");
const test = require("node:test");

test("extended history entries carry their timestamps", async () => {
  const { parseHistory } = await import("../src/recency.ts");
  assert.deepEqual(
    parseHistory(": 1700000000:0;ssh webbox\n: 1700000060:0;ls\n"),
    [
      { at: 1700000000000, command: "ssh webbox" },
      { at: 1700000060000, command: "ls" },
    ],
  );
});

test("history without timestamps contributes nothing", async () => {
  const { parseHistory } = await import("../src/recency.ts");
  assert.deepEqual(parseHistory("ssh webbox\n: 1700000000:0;ssh labbox\n"), [
    { at: 1700000000000, command: "ssh labbox" },
  ]);
});

test("the first positional argument is the connection target", async () => {
  const { sshTargetOf } = await import("../src/recency.ts");
  const commands = [
    ["ssh webbox", "webbox"],
    ["ssh -v webbox", "webbox"],
    ["ssh -p 2222 dev@host.example.com", "host.example.com"],
    ["ssh -oProxyCommand=nc%h%p webbox", "webbox"],
    [
      "ssh -i ~/.ssh/webbox -o IdentitiesOnly=yes ubuntu@203.0.113.42",
      "203.0.113.42",
    ],
    ["ssh -- webbox true", "webbox"],
    ["ssh webbox 'exec tmux new-session -A -s main'", "webbox"],
    ["mosh webbox", "webbox"],
    ["sftp -P 2222 webbox", "webbox"],
    ["sftp -p webbox", "webbox"],
    ["/usr/bin/ssh webbox", "webbox"],
  ];

  for (const [command, expected] of commands) {
    assert.equal(sshTargetOf(command), expected, command);
  }
});

test("commands that are not remote sessions have no target", async () => {
  const { sshTargetOf } = await import("../src/recency.ts");
  const commands = [
    "ssh-keygen -R api.example.org",
    "ssh-copy-id -i key.pub dev@192.0.2.10",
    "ssh-add --apple-use-keychain ~/.ssh/id_ed25519",
    "scp report.pdf webbox:/tmp",
    "ssh",
    "ssh -v",
  ];

  for (const command of commands) {
    assert.equal(sshTargetOf(command), undefined, command);
  }
});

test("the newest matching entry wins and hostnames match their alias", async () => {
  const { lastConnectedFromHistory } = await import("../src/recency.ts");
  const entries = [
    { at: 1000, command: "ssh webbox" },
    { at: 5000, command: "ssh -v webbox" },
    { at: 3000, command: "ssh webbox.example.org" },
    { at: 9000, command: "ssh retired-host" },
  ];

  assert.deepEqual(
    [
      ...lastConnectedFromHistory(entries, [
        { alias: "webbox", hostname: "webbox.example.org" },
      ]),
    ],
    [["webbox", 5000]],
  );
});

test("an explicit alias takes precedence over another host's hostname", async () => {
  const { lastConnectedFromHistory } = await import("../src/recency.ts");
  const hosts = [
    { alias: "demo", hostname: "demo" },
    { alias: "backup", hostname: "demo" },
  ];
  for (const order of [hosts, hosts.toReversed()]) {
    assert.deepEqual(
      [...lastConnectedFromHistory([{ at: 1000, command: "ssh demo" }], order)],
      [["demo", 1000]],
    );
  }
});

test("column text stays short and tooltips spell out the recency", async () => {
  const { describeLastConnected } = await import("../src/recency.ts");
  const now = 1_700_000_000_000;
  const minute = 60_000;
  const hour = 60 * minute;
  const day = 24 * hour;

  assert.deepEqual(describeLastConnected(undefined, now), {
    text: "—",
    description: "Never",
    tooltip: "Never connected",
  });
  assert.deepEqual(describeLastConnected(now - 30_000, now), {
    text: "1m",
    description: "1 minute ago",
    tooltip: "Last connected 1 minute ago",
  });
  assert.deepEqual(describeLastConnected(now - 5 * minute, now), {
    text: "5m",
    description: "5 minutes ago",
    tooltip: "Last connected 5 minutes ago",
  });
  assert.deepEqual(describeLastConnected(now - 3 * hour, now), {
    text: "3h",
    description: "3 hours ago",
    tooltip: "Last connected 3 hours ago",
  });
  assert.deepEqual(describeLastConnected(now - 5 * day, now), {
    text: "5d",
    description: "5 days ago",
    tooltip: "Last connected 5 days ago",
  });
  assert.deepEqual(describeLastConnected(now - 60 * day, now), {
    text: "2mo",
    description: "2 months ago",
    tooltip: "Last connected 2 months ago",
  });
  assert.deepEqual(describeLastConnected(now - 800 * day, now), {
    text: "2y",
    description: "2 years ago",
    tooltip: "Last connected 2 years ago",
  });
});
