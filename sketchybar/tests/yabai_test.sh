#!/bin/bash
set -eu

REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd -P)"
TEST_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/sketchybar-yabai-test.XXXXXX")"
trap 'rm -rf "$TEST_ROOT"' EXIT

# Disable the scripting addition entirely and give yabairc only stub commands.
sed -e 's@/usr/bin/sudo@/usr/bin/true@g' -e 's@/usr/bin/logger@/usr/bin/true@g' \
  "$REPO_ROOT/yabai/.config/yabai/yabairc" >"$TEST_ROOT/yabairc"
printf '%s\n' '#!/bin/bash' 'echo "$*"' 'exit "${YABAI_EXIT:-0}"' >"$TEST_ROOT/yabai"
chmod +x "$TEST_ROOT/yabai"

# Exercise the actual skhd command, including its continuation lines.
zoom=$(awk '
  /^cmd \+ ctrl \+ alt - f +:/ { sub(/^[^:]+: */, ""); found=1 }
  found { print; if (!/\\$/) exit }
' "$REPO_ROOT/yabai/.config/skhd/skhdrc")

for mode in absent config-only command-only both; do
  home="$TEST_ROOT/$mode"
  mkdir -p "$home/.config/sketchybar"
  if [[ "$mode" == config-only || "$mode" == both ]]; then
    touch "$home/.config/sketchybar/sketchybarrc"
  fi
  if [[ "$mode" == command-only || "$mode" == both ]]; then
    ln -s /bin/echo "$home/sketchybar"
  fi
  sandbox=(/usr/bin/env -i HOME="$home" PATH="$home:$TEST_ROOT")
  "${sandbox[@]}" /bin/bash "$TEST_ROOT/yabairc" >"$TEST_ROOT/calls"
  grep -qx -- '-m rule --apply' "$TEST_ROOT/calls"
  "${sandbox[@]}" /bin/sh -c "$zoom" >"$TEST_ROOT/zoom"
  grep -qx -- '-m window --toggle zoom-fullscreen' "$TEST_ROOT/zoom"
  if [[ "$mode" == both ]]; then
    grep -qx -- '-m config external_bar all:32:0' "$TEST_ROOT/calls"
    grep -q 'action=sketchybar --trigger window_focus' "$TEST_ROOT/calls"
    grep -qx -- '--trigger window_focus' "$TEST_ROOT/zoom"
    "${sandbox[@]}" YABAI_EXIT=1 /bin/sh -c "$zoom" >"$TEST_ROOT/zoom" && exit 1
    if grep -q -- '--trigger' "$TEST_ROOT/zoom"; then exit 1; fi
  elif grep -Eq 'external_bar|window_focus' "$TEST_ROOT/calls" "$TEST_ROOT/zoom"; then
    echo "unexpected SketchyBar integration for $mode" >&2
    exit 1
  fi
done
echo 'ok - Yabai reserves space and emits focus events only with SketchyBar configured'

CONFIG_DIR="$REPO_ROOT/sketchybar/.config/sketchybar"
source "$CONFIG_DIR/icons.sh"
sketchybar() { echo "$*"; }
yabai() { echo '{"has-fullscreen-zoom":true}'; }
subscription=$(PLUGIN_DIR="$CONFIG_DIR/plugins" FONT_ICON=Test source "$CONFIG_DIR/items/yabai.sh")
[[ "$subscription" == *" updates=on "* ]] || exit 1
[[ "$subscription" == *" space_windows_change "* ]] || exit 1
echo 'ok - Space icon updates stay enabled while native fullscreen hides the bar'
[[ "$subscription" == *system_woke* ]] || exit 1
for event in forced system_woke window_focus; do
  call=$(SENDER="$event" NAME=yabai source "$CONFIG_DIR/plugins/yabai.sh")
  [[ "$call" == *"icon=$YABAI_FULLSCREEN_ZOOM"* ]] || exit 1
done
echo 'ok - zoom state refreshes on startup, wake and focus'
