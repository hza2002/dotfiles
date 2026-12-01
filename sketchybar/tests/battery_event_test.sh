#!/bin/bash
set -eu

TEST_DIR="$(cd "$(dirname "$0")" && pwd -P)"
TEST_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/sketchybar-battery-event-test.XXXXXX")"
TEST_BINARY="$TEST_ROOT/battery_event_test"
trap 'if [ -f "$TEST_BINARY" ]; then unlink "$TEST_BINARY"; fi; rmdir "$TEST_ROOT"' EXIT

clang -std=c99 -Wall -Wextra -Werror \
  -I "$TEST_DIR/../.config/sketchybar/helper" \
  -framework CoreFoundation -framework IOKit \
  "$TEST_DIR/battery_event_test.c" \
  -o "$TEST_BINARY"

"$TEST_BINARY"
