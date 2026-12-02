"""Verify a caffeinate log burst, optionally measuring its end-to-end latency."""

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns


CONFIG = Path(__file__).resolve().parents[1] / ".config/sketchybar"
EVENTS = 20
SAMPLES = 9
BUDGET_MS = 250


def run_burst(root):
    log = root / "logs/caffeinate.log"
    log.write_bytes(b"")
    env = {
        "HOME": str(root),
        "CONFIG_DIR": str(CONFIG),
        "CAFFEINATE_TEST_ROOT": str(root),
        "PATH": os.defpath,
    }
    command = [CONFIG / "plugins/caffeinate.sh", "__test__", "__log__", str(EVENTS)]
    start = perf_counter_ns()
    subprocess.run(command, env=env, check=True)
    elapsed_ms = (perf_counter_ns() - start) / 1_000_000

    lines = log.read_bytes().splitlines(keepends=True)
    if len(lines) != EVENTS:
        sys.exit(f"expected {EVENTS} log records, found {len(lines)}")
    for sequence, line in enumerate(lines, 1):
        match = re.fullmatch(rb"ts=[0-9]+ pid=[0-9]+ event=fixture key=value sequence=([0-9]+)\n", line)
        if not match or int(match[1]) != sequence:
            sys.exit(f"invalid log record at position {sequence}: {line!r}")
    return elapsed_ms


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--benchmark", action="store_true", help="measure the median time per burst")
    args = parser.parse_args()
    if sys.platform != "darwin":
        sys.exit("the caffeinate plugin requires macOS")
    with TemporaryDirectory(prefix="caffeinate-log-") as temp:
        root = Path(temp).resolve()
        (root / "logs").mkdir(mode=0o700)
        run_burst(root)
        if args.benchmark:
            # The first verified burst warms the filesystem and executable caches.
            samples = [run_burst(root) for _ in range(SAMPLES)]
            median_ms = median(samples)
            print(f"{EVENTS} events, {SAMPLES} samples: median {median_ms:.1f} ms, "
                  f"max {max(samples):.1f} ms (median budget {BUDGET_MS} ms)")
            if median_ms > BUDGET_MS:
                sys.exit("caffeinate log burst exceeded its latency budget")


if __name__ == "__main__":
    main()
