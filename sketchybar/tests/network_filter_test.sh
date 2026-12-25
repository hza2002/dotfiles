#!/bin/bash
set -eu

CONFIG_ROOT="$(cd "$(dirname "$0")/../.config/sketchybar" && pwd -P)"
TEST_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/sketchybar-network-test.XXXXXX")"
trap 'rm -rf "$TEST_ROOT"' EXIT

cat > "$TEST_ROOT/network_filter_test.c" <<'EOF'
#include <stdio.h>
#include <assert.h>

#include "network.h"

int main(void) {
  const unsigned active = IFF_UP | IFF_RUNNING;
  struct ifmibdata rows[] = {
    {.ifmd_name = "en0", .ifmd_flags = active},
    {.ifmd_name = "en7", .ifmd_flags = active},
    {.ifmd_name = "utun0", .ifmd_flags = active},
    {.ifmd_name = "utun12", .ifmd_flags = active},
    {.ifmd_name = "bridge0", .ifmd_flags = active},
    {.ifmd_name = "en1", .ifmd_flags = IFF_UP},
    {.ifmd_name = "en2", .ifmd_flags = IFF_RUNNING},
    {.ifmd_name = "en3", .ifmd_flags = active | IFF_LOOPBACK},
  };
  const size_t count = sizeof(rows) / sizeof(rows[0]);
  // Doubling each row's counters gives every subset a distinct total.
  for (size_t i = 0; i < count; i++) {
    rows[i].ifmd_data.ifi_ibytes = 100ULL << i;
    rows[i].ifmd_data.ifi_obytes = 200ULL << i;
  }
  uint64_t in, out;
  network_sum_counters(rows, count, &in, &out);
  assert(in == 300 && out == 600);
  puts("ok - only active physical interfaces contribute");

  rows[0].ifmd_data.ifi_ibytes = UINT32_MAX - 1000;
  rows[0].ifmd_data.ifi_obytes = UINT32_MAX - 2000;
  uint64_t prev_in, prev_out;
  network_sum_counters(rows, count, &prev_in, &prev_out);
  rows[0].ifmd_data.ifi_ibytes += 3000;
  rows[0].ifmd_data.ifi_obytes += 5000;
  network_sum_counters(rows, count, &in, &out);
  assert(in - prev_in == 3000 && out - prev_out == 5000);
  puts("ok - both byte counters cross 4 GiB without wrapping");

  assert(network_collect_counters(&in, &out));
  puts("ok - Darwin interface counters are readable");
  puts("1..3");
  return 0;
}
EOF

/usr/bin/clang -std=c99 -Wall -Wextra -Werror \
  -I "$CONFIG_ROOT/helper" \
  "$TEST_ROOT/network_filter_test.c" \
  -o "$TEST_ROOT/network_filter_test"
"$TEST_ROOT/network_filter_test"
