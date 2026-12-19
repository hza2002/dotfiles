const assert = require("node:assert/strict");
const test = require("node:test");

test("SSH configuration parsing extracts user, hostname, and port", async () => {
  const { parseSshOutput } = await import("../src/probe.ts");
  const { target } = parseSshOutput(
    "host example\nuser deploy\nhostname server.example.com\nport 2222\n",
  );
  assert.deepEqual(target, {
    user: "deploy",
    hostname: "server.example.com",
    port: 2222,
  });
});

test("SSH configuration parsing rejects incomplete targets", async () => {
  const { parseSshOutput } = await import("../src/probe.ts");
  assert.throws(() =>
    parseSshOutput("user deploy\nhostname example.com\nport 0\n"),
  );
  assert.throws(() => parseSshOutput("hostname example.com\nport 22\n"));
  assert.throws(() => parseSshOutput("user deploy\nport 22\n"));
});

test("SSH options keep every value of a repeated key", async () => {
  const { identityFiles, parseSshOptions } = await import("../src/probe.ts");
  const options = parseSshOptions(
    "identityfile ~/.ssh/one\nidentityfile ~/.ssh/two\nport 22\n",
  );

  assert.deepEqual(options.get("identityfile"), ["~/.ssh/one", "~/.ssh/two"]);
  assert.deepEqual(options.get("port"), ["22"]);
  assert.deepEqual(identityFiles(options), ["~/.ssh/one", "~/.ssh/two"]);
  assert.deepEqual(identityFiles(new Map()), []);
});

test("non-default options drop whatever the baseline already says", async () => {
  const { nonDefaultOptions, parseSshOptions } =
    await import("../src/probe.ts");
  const options = parseSshOptions(
    [
      "host example",
      "serveraliveinterval 300",
      "compression no",
      "identitiesonly yes",
      "hostname example.com",
      "port 2222",
      "identityfile ~/.ssh/one",
    ].join("\n"),
  );
  const baseline = parseSshOptions(
    [
      "serveraliveinterval 300",
      "compression no",
      "hostname other.invalid",
    ].join("\n"),
  );

  // Only the host's own setting survives: the baseline match, the target
  // fields, and the identity file all have their own rows.
  assert.deepEqual(nonDefaultOptions(options, baseline), [
    { key: "identitiesonly", value: "yes" },
  ]);
});

test("without a baseline nothing is reported as non-default", async () => {
  const { nonDefaultOptions, parseSshOptions } =
    await import("../src/probe.ts");
  assert.deepEqual(
    nonDefaultOptions(parseSshOptions("compression yes\n"), new Map()),
    [],
  );
});

test("host key types are shortened from known_hosts output", async () => {
  const { parseHostKey, shortKeyType } = await import("../src/probe.ts");

  assert.equal(shortKeyType("ssh-ed25519"), "ed25519");
  assert.equal(shortKeyType("ecdsa-sha2-nistp256"), "ecdsa");
  assert.equal(shortKeyType("ssh-rsa"), "rsa");

  assert.equal(
    parseHostKey(
      "# Host 203.0.113.42 found: line 12\n203.0.113.42 ssh-ed25519 AAAAC3Nza\n",
    ),
    "ed25519",
  );
  assert.equal(parseHostKey(""), undefined);
  assert.equal(parseHostKey("# Host example.com is not found\n"), undefined);
});

test("SSH target formatting includes the user and brackets IPv6", async () => {
  const { formatSshTarget } = await import("../src/probe.ts");
  assert.equal(
    formatSshTarget({
      user: "ubuntu",
      hostname: "webbox.example.org",
      port: 22,
    }),
    "ubuntu@webbox.example.org:22",
  );
  assert.equal(
    formatSshTarget({ user: "deploy", hostname: "2001:db8::1", port: 2222 }),
    "deploy@[2001:db8::1]:2222",
  );
});

test("public DNS parsing keeps addresses and rejects Clash fake IPs", async () => {
  const { parsePublicDnsResponse } = await import("../src/probe.ts");
  assert.deepEqual(
    parsePublicDnsResponse({
      Answer: [
        { data: "203.0.113.10" },
        { data: "198.18.0.1" },
        { data: "198.19.255.254" },
        { data: "2001:db8::10" },
        { data: "not-an-address" },
      ],
    }),
    ["203.0.113.10", "2001:db8::10"],
  );
});

test("literal addresses bypass public DNS lookup", async () => {
  const { resolveAddresses } = await import("../src/probe.ts");
  assert.deepEqual(await resolveAddresses("192.0.2.10"), ["192.0.2.10"]);
  assert.deepEqual(await resolveAddresses("2001:db8::10"), ["2001:db8::10"]);
});

test("host key aliases override both hostname and port", async () => {
  const { hostKeyQuery } = await import("../src/probe.ts");
  const target = { user: "dev", hostname: "::1", port: 2300 };
  assert.equal(hostKeyQuery(target, new Map()), "[::1]:2300");
  assert.equal(hostKeyQuery({ ...target, port: 22 }, new Map()), "::1");
  const opts = new Map([["hostkeyalias", ["backend.local"]]]);
  assert.equal(hostKeyQuery(target, opts), "backend.local");
});

test("local names use the system resolver without calling public DNS", async (t) => {
  const { isLocalName, resolveAddresses } = await import("../src/probe.ts");
  for (const host of [
    "build",
    "box.LOCAL.",
    "vm.home.arpa",
    "test.localhost",
  ]) {
    assert.equal(isLocalName(host), true);
  }
  for (const host of ["box.local.example", "notlocal.example", "::1"]) {
    assert.equal(isLocalName(host), false);
  }
  const fetch = t.mock.method(globalThis, "fetch", () => {
    throw new Error("unexpected");
  });
  assert.deepEqual(await resolveAddresses("localhost", "inet"), ["127.0.0.1"]);
  assert.equal(fetch.mock.callCount(), 0);
});

test("public resolution only requests the configured address family", async (t) => {
  const { resolveAddresses } = await import("../src/probe.ts");
  const types = [];
  t.mock.method(global, "fetch", async (url) => {
    types.push(url.searchParams.get("type"));
    return Response.json({
      Answer: [{ data: "203.0.113.2" }, { data: "2001:db8::1" }],
    });
  });
  assert.deepEqual(await resolveAddresses("test.invalid", "inet6"), [
    "2001:db8::1",
  ]);
  assert.deepEqual(await resolveAddresses("test.invalid", "inet"), [
    "203.0.113.2",
  ]);
  assert.deepEqual(types, ["AAAA", "A"]);
});

test("custom known_hosts files and none honor OpenSSH options", async (t) => {
  const { mkdtemp, writeFile, rm } = require("node:fs/promises");
  const { tmpdir } = require("node:os");
  const { join } = require("node:path");
  const { readHostKey } = await import("../src/probe.ts");
  const dir = await mkdtemp(join(tmpdir(), "raycast-ssh-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const file = join(dir, "host keys");
  await writeFile(
    file,
    "demo ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI" + "A".repeat(43) + "\n",
  );
  const options = new Map([
    ["userknownhostsfile", [file]],
    ["globalknownhostsfile", ["none"]],
  ]);
  assert.equal(await readHostKey("demo", options), "ed25519");
  options.set("userknownhostsfile", ["none"]);
  assert.equal(await readHostKey("demo", options), undefined);
});
