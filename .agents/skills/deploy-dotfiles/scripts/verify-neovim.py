#!/usr/bin/env python3
"""Restore and verify the linked Neovim deployment in a bounded headless run."""

import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

TIMEOUT_SECONDS = 900
PREPARE = """
local ok, err = pcall(dofile, vim.env.DOTFILES_NVIM_DEPLOY_SCRIPT)
if not ok then
    vim.api.nvim_err_writeln(tostring(err))
    vim.cmd("cquit 1")
end
"""


def main():
    script = Path(__file__).with_suffix(".lua").resolve()
    deadline = time.monotonic() + TIMEOUT_SECONDS
    with tempfile.TemporaryDirectory(prefix="dotfiles-neovim-") as directory:
        env = dict(os.environ, DOTFILES_NVIM_DEPLOY_DIR=directory, DOTFILES_NVIM_DEPLOY_SCRIPT=str(script))
        for stage in ("install", "ready", "recheck"):
            if stage == "recheck" and not (Path(directory) / "restored").is_file():
                break
            env["DOTFILES_NVIM_DEPLOY_STAGE"] = stage
            with subprocess.Popen(
                ["nvim", "--headless", "-i", "NONE", "--cmd", "lua " + PREPARE],
                env=env,
                stdin=subprocess.DEVNULL,
                start_new_session=True,
            ) as process:
                try:
                    status = process.wait(timeout=max(0, deadline - time.monotonic()))
                except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    process.wait()
                    if isinstance(exc, KeyboardInterrupt):
                        return 130
                    print(f"Neovim deployment exceeded {TIMEOUT_SECONDS} seconds.", file=sys.stderr)
                    return 1
            if status != 0 or not (Path(directory) / stage).is_file():
                print(f"Neovim deployment failed in the {stage} stage.", file=sys.stderr)
                return 1
    print("Neovim deployment verified")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except OSError as exc:
        print(f"Neovim deployment could not run: {exc}", file=sys.stderr)
        sys.exit(1)
