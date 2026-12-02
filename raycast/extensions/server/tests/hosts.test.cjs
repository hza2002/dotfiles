const assert = require("node:assert/strict");
const test = require("node:test");

function resolved(target, options = new Map()) {
  return { target, options };
}

const RESOLVED = new Map([
  [
    "oracle",
    resolved(
      { user: "ubuntu", hostname: "oracle.nand.fun", port: 22 },
      new Map([["identityfile", ["~/.ssh/oracle"]]]),
    ),
  ],
  ["134.0.0.1", resolved({ user: "ubuntu", hostname: "134.0.0.1", port: 22 })],
  ["github", resolved({ user: "git", hostname: "ssh.github.com", port: 443 })],
  [
    "github.com",
    resolved({ user: "git", hostname: "ssh.github.com", port: 443 }),
  ],
  ["lwsl", resolved({ user: "bill", hostname: "192.168.1.2", port: 6789 })],
]);

function entries(...aliases) {
  return aliases.map((alias) => ({ alias }));
}

function overlay(overrides = {}) {
  return { include: [], exclude: [], hosts: {}, ...overrides };
}

test("hosts follow recency and keep configuration order for the rest", async () => {
  const { buildHosts } = await import("../src/hosts.ts");
  const hosts = buildHosts(
    entries("oracle", "134.0.0.1", "github", "github.com", "lwsl"),
    RESOLVED,
    new Map([["lwsl", 500]]),
    overlay(),
  );

  assert.deepEqual(
    hosts.map((host) => host.alias),
    ["lwsl", "oracle", "134.0.0.1"],
  );
  assert.deepEqual(hosts[1].target, {
    user: "ubuntu",
    hostname: "oracle.nand.fun",
    port: 22,
  });
  assert.equal(hosts[0].lastConnectedAt, 500);
  assert.equal(hosts[1].title, "oracle");
  assert.equal(hosts[1].tmuxSession, "main");
  assert.deepEqual(hosts[1].sshOptions.get("identityfile"), ["~/.ssh/oracle"]);
});

test("ssh config notes travel with their host", async () => {
  const { buildHosts } = await import("../src/hosts.ts");
  const hosts = buildHosts(
    [{ alias: "oracle", note: "生产机" }, { alias: "lwsl" }],
    RESOLVED,
    new Map(),
    overlay(),
  );

  assert.deepEqual(
    hosts.map((host) => host.note),
    ["生产机", undefined],
  );
  assert.equal("note" in hosts[1], false);
});

test("git-only hosts stay hidden unless the overlay includes them", async () => {
  const { buildHosts } = await import("../src/hosts.ts");
  const hidden = buildHosts(
    entries("oracle", "github", "github.com", "lwsl"),
    RESOLVED,
    new Map(),
    overlay(),
  );
  assert.equal(
    hidden.some((host) => host.target.user === "git"),
    false,
  );

  const shown = buildHosts(
    entries("oracle", "github", "github.com", "lwsl"),
    RESOLVED,
    new Map(),
    overlay({ include: ["github"] }),
  );
  assert.deepEqual(
    shown
      .filter((host) => host.target.user === "git")
      .map((host) => host.alias),
    ["github"],
  );
});

test("hosts sharing a target collapse into the first alias", async () => {
  const { buildHosts } = await import("../src/hosts.ts");
  const hosts = buildHosts(
    entries("github.com", "github"),
    RESOLVED,
    new Map([
      ["github", 500],
      ["github.com", 200],
    ]),
    overlay({ include: ["github", "github.com"] }),
  );

  assert.deepEqual(
    hosts.map((host) => host.alias),
    ["github.com"],
  );
  assert.equal(hosts[0].lastConnectedAt, 500);
});

test("aliases keep distinct SSH routes and tmux sessions for a shared target", async () => {
  const { buildHosts } = await import("../src/hosts.ts");
  const { parseSshOutput } = await import("../src/probe.ts");
  const aliases = {
    direct: "",
    duplicate: "proxyjump none\naddressfamily any",
    jump: "proxyjump bastion",
    "same-jump": "proxyjump bastion",
    "other-jump": "proxyjump backup",
    proxy: "proxycommand relay %h %p",
    "alias-proxy": "proxycommand relay %n",
    "another-alias-proxy": "proxycommand relay %n",
    work: "",
  };
  const targets = new Map(
    Object.entries(aliases).map(([alias, options]) => [
      alias,
      parseSshOutput(
        `host ${alias}\nhostname shared.invalid\nuser ubuntu\nport 22\n${options}`,
      ),
    ]),
  );
  const hosts = buildHosts(
    entries(...Object.keys(aliases)),
    targets,
    new Map([
      ["jump", 100],
      ["same-jump", 300],
      ["work", 200],
    ]),
    overlay({
      hosts: { work: { title: "Work", tmuxSession: "work" } },
    }),
  );

  assert.deepEqual(
    hosts.map(({ alias, tmuxSession, lastConnectedAt }) => [
      alias,
      tmuxSession,
      lastConnectedAt,
    ]),
    [
      ["jump", "main", 300],
      ["work", "work", 200],
      ["direct", "main", undefined],
      ["other-jump", "main", undefined],
      ["proxy", "main", undefined],
      ["alias-proxy", "main", undefined],
      ["another-alias-proxy", "main", undefined],
    ],
  );
  assert.equal(hosts[1].title, "Work");
});

test("excluded aliases never appear and unresolved aliases are skipped", async () => {
  const { buildHosts } = await import("../src/hosts.ts");
  const hosts = buildHosts(
    entries("oracle", "lwsl", "ghost"),
    RESOLVED,
    new Map(),
    overlay({ exclude: ["lwsl"] }),
  );

  assert.deepEqual(
    hosts.map((host) => host.alias),
    ["oracle"],
  );
});

test("history credits explicit aliases and only unambiguous bare hostnames", async () => {
  const { buildHosts } = await import("../src/hosts.ts");
  const target = { user: "ubuntu", hostname: "shared.invalid", port: 22 };
  const targets = new Map([
    ["direct", resolved(target)],
    ["duplicate", resolved(target)],
    ["jump", resolved(target, new Map([["proxyjump", ["bastion"]]]))],
    ["hidden", resolved({ ...target, hostname: "direct" })],
  ]);
  const history = [
    { at: 100, command: "ssh direct" },
    { at: 200, command: "ssh duplicate" },
    { at: 300, command: "ssh jump" },
    { at: 400, command: "ssh shared.invalid" },
    { at: 50, command: "ssh hidden" },
  ];
  const result = (names, exclude = []) =>
    buildHosts(
      entries(...names),
      targets,
      new Map(),
      overlay({ exclude }),
      history,
    ).map(({ alias, lastConnectedAt }) => [alias, lastConnectedAt]);
  assert.deepEqual(
    result(["direct", "duplicate", "jump", "hidden"], ["hidden"]),
    [
      ["jump", 300],
      ["direct", 200],
    ],
  );
  assert.deepEqual(result(["direct", "duplicate", "jump"], ["jump"]), [
    ["direct", 400],
  ]);
  assert.deepEqual(result(["direct", "hidden"], ["direct"]), [["hidden", 50]]);
});

test("the overlay renames hosts and picks their tmux session", async () => {
  const { buildHosts } = await import("../src/hosts.ts");
  const hosts = buildHosts(
    entries("oracle"),
    RESOLVED,
    new Map(),
    overlay({
      hosts: { oracle: { title: "Oracle Cloud", tmuxSession: "work" } },
    }),
  );

  assert.equal(hosts[0].title, "Oracle Cloud");
  assert.equal(hosts[0].alias, "oracle");
  assert.equal(hosts[0].tmuxSession, "work");
});
