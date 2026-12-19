#!/bin/bash
set -eu

REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd -P)"
TEST_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/sketchybar-yabai-test.XXXXXX")"
trap 'rm -rf "$TEST_ROOT"' EXIT

# Disable the scripting addition entirely and give yabairc only stub commands.
sed -e 's@/usr/bin/sudo@/usr/bin/true@g' -e 's@/usr/bin/logger@/usr/bin/true@g' \
  "$REPO_ROOT/yabai/.config/yabai/yabairc" >"$TEST_ROOT/yabairc"
printf '%s\n' '#!/bin/bash' 'echo "$*"' >"$TEST_ROOT/yabai"
chmod +x "$TEST_ROOT/yabai"

for mode in absent config-only command-only both; do
  home="$TEST_ROOT/$mode"
  mkdir -p "$home/.config/sketchybar"
  if [[ "$mode" == config-only || "$mode" == both ]]; then
    touch "$home/.config/sketchybar/sketchybarrc"
  fi
  if [[ "$mode" == command-only || "$mode" == both ]]; then
    ln -s /usr/bin/true "$home/sketchybar"
  fi
  /usr/bin/env -i HOME="$home" PATH="$home:$TEST_ROOT" /bin/bash "$TEST_ROOT/yabairc" >"$TEST_ROOT/calls"
  grep -qx -- '-m rule --apply' "$TEST_ROOT/calls"
  if [[ "$mode" == both ]]; then
    grep -qx -- '-m config external_bar all:32:0' "$TEST_ROOT/calls"
    grep -q 'action=sketchybar --trigger window_focus' "$TEST_ROOT/calls"
  elif grep -Eq 'external_bar|sketchybar_window_focus' "$TEST_ROOT/calls"; then
    echo "unexpected SketchyBar integration for $mode" >&2
    exit 1
  fi
done
echo 'ok - Yabai reserves space and emits focus events only with SketchyBar configured'
