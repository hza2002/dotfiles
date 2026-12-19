const assert = require("node:assert/strict");
const test = require("node:test");
const { mkdtemp, rm, writeFile } = require("node:fs/promises");
const { tmpdir } = require("node:os");
const { join } = require("node:path");

test("host lines yield aliases and wildcard patterns are ignored", async () => {
  const { parseSshConfig } = await import("../src/sshconfig.ts");
  assert.deepEqual(
    parseSshConfig(
      [
        "# github over 443",
        "Host github github.com",
        "  HostName ssh.github.com",
        "  Port 443",
        "",
        "Host *",
        "  ServerAliveInterval 300",
        "",
        "Host webbox   # cloud box",
        "  HostName webbox.example.org",
      ].join("\n"),
    ),
    [
      { kind: "alias", alias: "github", note: "github over 443" },
      { kind: "alias", alias: "github.com", note: "github over 443" },
      { kind: "alias", alias: "webbox", note: "cloud box" },
    ],
  );
});

test("match blocks, negated patterns, and key=value syntax", async () => {
  const { parseSshConfig } = await import("../src/sshconfig.ts");
  assert.deepEqual(
    parseSshConfig(
      [
        "Host=first",
        "Match host *.internal",
        "  User deploy",
        "Host second !excluded *",
        "  Port 22",
      ].join("\n"),
    ),
    [
      { kind: "alias", alias: "first" },
      { kind: "alias", alias: "second" },
    ],
  );
});

test("a note block ends at a blank line or another directive", async () => {
  const { parseSshConfig } = await import("../src/sshconfig.ts");
  assert.deepEqual(
    parseSshConfig(
      [
        "# detached by a blank line",
        "",
        "Host detached",
        "  HostName one.example.com",
        "# trailing the previous block, not the next host",
        "  Port 22",
        "Host attached",
        "  HostName two.example.com",
      ].join("\n"),
    ),
    [
      { kind: "alias", alias: "detached" },
      { kind: "alias", alias: "attached" },
    ],
  );
});

test("commented-out directives never become notes", async () => {
  const { parseSshConfig } = await import("../src/sshconfig.ts");
  assert.deepEqual(
    parseSshConfig(
      [
        "# Host git-team git.example.org",
        "#   HostName git.example.org",
        "#   Port 2222",
        "Host gitlab",
        "  HostName gitlab.example.com",
      ].join("\n"),
    ),
    [{ kind: "alias", alias: "gitlab" }],
  );
});

test("multi-line note blocks are joined and trimmed", async () => {
  const { parseSshConfig } = await import("../src/sshconfig.ts");
  const [entry] = parseSshConfig(
    ["# Staging environment", "#   用于集成测试   ", "Host staging"].join("\n"),
  );

  assert.deepEqual(entry, {
    kind: "alias",
    alias: "staging",
    note: "Staging environment · 用于集成测试",
  });
});

test("long notes are cut and the whole block still wins over nothing", async () => {
  const { parseSshConfig } = await import("../src/sshconfig.ts");
  const [entry] = parseSshConfig(`# ${"x".repeat(300)}\nHost long`);
  assert.equal(entry.note.length, 160);
  assert.equal(entry.note.endsWith("…"), true);
});

test("include directives keep their position", async () => {
  const { parseSshConfig } = await import("../src/sshconfig.ts");
  assert.deepEqual(
    parseSshConfig(
      ["Host top", "Include conf.d/*.conf", "Host bottom"].join("\n"),
    ),
    [
      { kind: "alias", alias: "top" },
      { kind: "include", value: "conf.d/*.conf" },
      { kind: "alias", alias: "bottom" },
    ],
  );
});

test("quoted arguments keep spaces, hashes and equals signs", async () => {
  const { parseSshConfig } = await import("../src/sshconfig.ts");
  assert.deepEqual(
    parseSshConfig(
      [
        'Host = "alpha" "team box" "*.invalid" # two hosts',
        'Include "work #1/a=b.conf" "more hosts/*.conf" # hidden.conf',
        'Include "unterminated path',
        'Host "broken',
        "Host beta",
      ].join("\n"),
    ),
    [
      { kind: "alias", alias: "alpha", note: "two hosts" },
      { kind: "alias", alias: "team box", note: "two hosts" },
      { kind: "include", value: "work #1/a=b.conf" },
      { kind: "include", value: "more hosts/*.conf" },
      { kind: "alias", alias: "beta" },
    ],
  );
});

test("aliases load from quoted include paths in place and deduplicate", async (t) => {
  const { loadSshHosts } = await import("../src/sshconfig.ts");
  const directory = await mkdtemp(join(tmpdir(), "sshconfig-"));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const included = join(directory, "work #1=extra.conf");
  await writeFile(
    included,
    '# deploy target\nHost "included"\n  User deploy\n',
  );

  const config = join(directory, "config");
  await writeFile(
    config,
    ["Host first", `Include="${included}"`, "Host second", "Host first"].join(
      "\n",
    ),
  );

  assert.deepEqual(await loadSshHosts(config), [
    { alias: "first" },
    { alias: "included", note: "deploy target" },
    { alias: "second" },
  ]);
});

test("wildcard includes load every match and a missing file yields nothing", async (t) => {
  const { loadSshHosts } = await import("../src/sshconfig.ts");
  const directory = await mkdtemp(join(tmpdir(), "ssh config-"));
  t.after(() => rm(directory, { recursive: true, force: true }));
  await writeFile(join(directory, "a.conf"), "Host alpha\n");
  await writeFile(join(directory, "b.conf"), "Host beta\n");

  const config = join(directory, "config");
  await writeFile(config, `Include "${directory}/*.conf"\n`);

  assert.deepEqual(await loadSshHosts(config), [
    { alias: "alpha" },
    { alias: "beta" },
  ]);
  assert.deepEqual(await loadSshHosts(join(directory, "missing")), []);
});

test("section dividers separate notes without becoming subtitles", async () => {
  const { parseSshConfig } = await import("../src/sshconfig.ts");
  const text = [
    "# old note",
    "##### 🧰 Engineering #####",
    "# Production VM",
    "Host app",
    "# === Backups ===",
    "Host backup",
    "# ---",
    "Host worker # batch jobs",
  ].join("\n");
  assert.deepEqual(parseSshConfig(text), [
    { kind: "alias", alias: "app", note: "Production VM" },
    { kind: "alias", alias: "backup" },
    { kind: "alias", alias: "worker", note: "batch jobs" },
  ]);
});
