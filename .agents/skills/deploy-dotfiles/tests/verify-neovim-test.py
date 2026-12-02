#!/usr/bin/env python3
"""Exercise deployment with real Lazy and an offline Git plugin that fails once."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "verify-neovim.py"


def main(lazy_checkout):
    with tempfile.TemporaryDirectory(prefix="dotfiles-neovim-test-") as temporary:
        directory = Path(temporary)
        config = directory / "config" / "nvim"
        manager = directory / "data" / "nvim" / "lazy" / "lazy.nvim"
        origin = directory / "plugin"
        artifact = directory / "built"
        config.mkdir(parents=True)
        manager.parent.mkdir(parents=True)
        origin.mkdir()
        env = dict(
            os.environ,
            HOME=temporary,
            XDG_CONFIG_HOME=str(config.parent),
            XDG_DATA_HOME=str(directory / "data"),
            XDG_CACHE_HOME=str(directory / "cache"),
            XDG_STATE_HOME=str(directory / "state"),
            GIT_CONFIG_GLOBAL="/dev/null",
            GIT_CONFIG_SYSTEM="/dev/null",
            GIT_TERMINAL_PROMPT="0",
            BUILD_ARTIFACT=str(artifact),
        )
        env.pop("NVIM_APPNAME", None)

        def git(repo, *arguments):
            return subprocess.check_output(
                ["git", "-C", repo, *arguments], env=env, text=True, stderr=subprocess.STDOUT
            ).strip()

        git(directory, "clone", "--quiet", "--local", lazy_checkout, manager)
        git(origin, "init", "--initial-branch=main")
        (origin / "README").write_text("Deployment fixture\n")
        git(origin, "add", "README")
        git(origin, "-c", "user.email=fixture@example.invalid", "-c", "user.name=Fixture", "commit", "-m", "Initial")
        lockfile = config / "lazy-lock.json"
        pins = {
            "lazy.nvim": {"branch": "main", "commit": git(manager, "rev-parse", "HEAD")},
            "fixture": {"branch": "main", "commit": git(origin, "rev-parse", "HEAD")},
        }
        lockfile.write_text(json.dumps(pins, indent=2) + "\n")
        initial_lock = lockfile.read_bytes()
        lazyvim_json = config / "lazyvim.json"
        lazyvim_json.write_text('{"version": 1}\n')
        initial_lazyvim = lazyvim_json.read_bytes()
        (config / "init.lua").write_text(
            """
vim.opt.rtp:prepend(vim.fn.stdpath("data") .. "/lazy/lazy.nvim")
local json = vim.g.lazyvim_json or vim.fn.stdpath("config") .. "/lazyvim.json"
assert(vim.fn.readfile(json)[1] == '{"version": 1}', "LazyVim state carried over from previous run")
vim.fn.writefile({ '{"version": 2}' }, json)
LazyVim = { has = function() return false end }
require("lazy").setup({
  lockfile = vim.g.dotfiles_deploy_lockfile,
  spec = {
    { "fixtures/fixture", url = vim.env.FIXTURE_ORIGIN, branch = "main", lazy = true, build = function()
      if vim.env.BUILD_FAIL == "1" then error("fixture failed to build", 0) end
      vim.fn.writefile({ "built" }, vim.env.BUILD_ARTIFACT)
    end },
  },
  install = { colorscheme = {} },
  pkg = { enabled = false },
  rocks = { enabled = false },
})
"""
        )
        env["FIXTURE_ORIGIN"] = origin.as_uri()
        for fail in (True, False):
            result = subprocess.run(
                [sys.executable, SCRIPT], env=dict(env, BUILD_FAIL=str(int(fail))), cwd=directory,
                capture_output=True, text=True, timeout=30,
            )
            output = result.stdout + result.stderr
            assert lockfile.read_bytes() == initial_lock, "Deployment modified its source lockfile"
            assert lazyvim_json.read_bytes() == initial_lazyvim, "Deployment modified its source lazyvim.json"
            assert result.returncode == int(fail), output
            if fail:
                assert "fixture failed to build" in output, output
            assert artifact.is_file() != fail, output
        lockfile.write_text("{invalid")
        (config / "init.lua").write_text('vim.fn.writefile({"unexpected"}, vim.env.BUILD_ARTIFACT)\n')
        artifact.unlink()
        result = subprocess.run([sys.executable, SCRIPT], env=env, cwd=directory, capture_output=True, timeout=30)
        assert result.returncode == 1, result.stdout + result.stderr
        assert not artifact.exists(), "Neovim initialized after the lockfile failed validation"
        print("Neovim deployment detected a cold build failure, rebuilt on retry, and rejected a damaged lockfile before startup.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: verify-neovim-test.py /path/to/lazy.nvim")
    main(Path(sys.argv[1]).resolve())
