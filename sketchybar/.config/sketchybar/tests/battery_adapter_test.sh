#!/bin/bash
set -eu

TEST_DIR="$(cd "$(dirname "$0")" && pwd -P)"
TEST_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/sketchybar-battery-adapter-test.XXXXXX")"
trap 'rm -rf "$TEST_ROOT"' EXIT

clang -std=c99 -Wall -Wextra -Werror \
  -framework CoreFoundation -framework IOKit \
  "$TEST_DIR/battery_adapter_test.c" \
  -o "$TEST_ROOT/battery_adapter_test"

"$TEST_ROOT/battery_adapter_test"
