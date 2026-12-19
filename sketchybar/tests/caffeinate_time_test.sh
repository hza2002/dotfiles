#!/bin/bash
set -eu

export CONFIG_DIR="$(cd "$(dirname "$0")/../.config/sketchybar" && pwd -P)"
TEST_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/sketchybar-time-test.XXXXXX")"
trap 'rm -rf "$TEST_ROOT"' EXIT
export CAFFEINATE_TEST_ROOT="$TEST_ROOT"
unset CAFFEINATE_TEST_OBSERVER
plugin() { "$CONFIG_DIR/plugins/caffeinate.sh" __test__ "$@"; }
assert_eq() {
  [ "$1" = "$2" ] || { printf 'expected <%s>, got <%s>\n' "$2" "$1" >&2; exit 1; }
}

# Observe only this test shell. No power assertions or GUI commands are needed.
start=$(TZ=Asia/Taipei plugin __observe-start "$$")
utc=$(TZ=UTC0 LC_ALL=C /bin/ps -p "$$" -o lstart= | awk '{$1=$1; print}')
assert_eq "$start" "UTC $utc"
assert_eq "$(TZ=America/Los_Angeles plugin __observe-start "$$" "$start")" "$start"
legacy=$(TZ=Asia/Taipei LC_ALL=C /bin/ps -p "$$" -o lstart= | awk '{$1=$1; print}')
assert_eq "$(TZ=Asia/Taipei plugin __observe-start "$$" "$legacy")" "$legacy"
echo 'ok - new owners survive timezone changes and local-time records still match'

export TZ=America/Los_Angeles
if plugin __resolve-wall 2026-03-08 02:30 0; then
  echo 'spring DST gap was accepted' >&2
  exit 1
fi
first=$(plugin __resolve-wall 2026-11-01 01:30 0)
second=$(plugin __resolve-wall 2026-11-01 01:30 "$first")
assert_eq "$(date -r "$first" '+%Y-%m-%d %H:%M:%S %z')" '2026-11-01 01:30:00 -0700'
assert_eq "$(date -r "$second" '+%Y-%m-%d %H:%M:%S %z')" '2026-11-01 01:30:00 -0800'
echo 'ok - local deadlines land on the minute and distinguish both DST occurrences'
