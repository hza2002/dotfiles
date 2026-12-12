const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const { mkdirSync, mkdtempSync, rmSync, writeFileSync } = require("node:fs");
const { tmpdir } = require("node:os");
const { join } = require("node:path");
const test = require("node:test");

test("SSH selects remote tools and terminal capabilities", async (t) => {
  const { remoteCommand } = await import("../src/session.ts");
  const home = mkdtempSync(join(tmpdir(), "server-test-"));
  t.after(() => rmSync(home, { recursive: true, force: true }));
  const bin = join(home, ".local/bin");
  mkdirSync(bin, { recursive: true });
  const stub = (file, body) =>
    writeFileSync(file, `#!/bin/sh\n${body}\n`, { mode: 0o755 });
  const shell = join(home, "login");
  stub(shell, 'echo "$TERM login $*"');
  const run = () =>
    execFileSync("/bin/sh", ["-c", remoteCommand("it's here")], {
      env: { HOME: home, PATH: home, TERM: "xterm-256color", SHELL: shell },
      encoding: "utf8",
    }).trim();

  assert.equal(run(), "xterm-256color login -l");
  stub(join(home, "tmux"), 'echo "$TERM system $*"');
  assert.equal(run(), "xterm-256color system new-session -A -s it's here");
  stub(join(bin, "tmux"), 'echo "$TERM local $# $*"');
  stub(join(home, "infocmp"), 'test "$1" = xterm-ghostty');
  assert.equal(run(), "xterm-ghostty local 4 new-session -A -s it's here");
});
