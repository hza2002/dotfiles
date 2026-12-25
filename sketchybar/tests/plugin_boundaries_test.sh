#!/bin/bash
set -eu

CONFIG_ROOT="$(cd "$(dirname "$0")/../.config/sketchybar" && pwd -P)"
TEST_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/sketchybar-plugin-test.XXXXXX")"
trap 'rm -rf "$TEST_ROOT"' EXIT

fail() {
  printf 'not ok - %s\n' "$1" >&2
  exit 1
}

fake_bin="$TEST_ROOT/bin"
mkdir "$fake_bin"

# Volume deltas are external event input. Only canonical values from -10 to 10
# may reach AppleScript.
printf '#!/bin/bash\nprintf "%%s\\n" "$*" >> "$OSASCRIPT_CALLS"\n' > "$fake_bin/osascript"
chmod +x "$fake_bin/osascript"
volume_calls="$TEST_ROOT/volume.calls"
: > "$volume_calls"

for delta in - 1-2 --1 08 11 -11 999999999999999999999; do
  PATH="$fake_bin:$PATH" OSASCRIPT_CALLS="$volume_calls" \
    SENDER=mouse.scrolled SCROLL_DELTA="$delta" MODIFIER=ctrl INFO= \
    "$CONFIG_ROOT/plugins/volume_click.sh"
done
[ ! -s "$volume_calls" ] || fail "invalid volume delta reached osascript"

PATH="$fake_bin:$PATH" OSASCRIPT_CALLS="$volume_calls" \
  SENDER=mouse.scrolled SCROLL_DELTA=-10 MODIFIER=ctrl INFO= \
  "$CONFIG_ROOT/plugins/volume_click.sh"
[ "$(wc -l < "$volume_calls" | tr -d ' ')" = 1 ] \
  || fail "valid volume delta was rejected"
printf 'ok - bounded volume input\n'

# Slider percentages become AppleScript source and must be canonical integers.
slider_calls="$TEST_ROOT/volume-slider.calls"
: > "$slider_calls"
for percentage in "" -1 1.5 101 00 01 999999999999999999999 \
  $'0\ndo shell script "false"'; do
  PATH="$fake_bin:$PATH" OSASCRIPT_CALLS="$slider_calls" \
    SENDER=mouse.clicked PERCENTAGE="$percentage" \
    "$CONFIG_ROOT/plugins/volume.sh"
done
[ ! -s "$slider_calls" ] || fail "invalid slider percentage reached osascript"

for percentage in 0 42 100; do
  PATH="$fake_bin:$PATH" OSASCRIPT_CALLS="$slider_calls" \
    SENDER=mouse.clicked PERCENTAGE="$percentage" \
    "$CONFIG_ROOT/plugins/volume.sh"
done
[ "$(cat "$slider_calls")" = $'-e set volume output volume 0\n-e set volume output volume 42\n-e set volume output volume 100' ] \
  || fail "valid slider percentage was rejected or altered"
printf 'ok - bounded volume slider input\n'

# App counts come from SketchyBar events. Reject one oversized count before
# invoking either icon_map or SketchyBar.
printf '#!/bin/bash\n[ -n "${SKETCHYBAR_CALLS:-}" ] && printf "%%s\\n" "$*" >> "$SKETCHYBAR_CALLS"\nexit 0\n' \
  > "$fake_bin/sketchybar"
chmod +x "$fake_bin/sketchybar"
yabai_calls="$TEST_ROOT/yabai.calls"
: > "$yabai_calls"

PATH="$fake_bin:$PATH" SKETCHYBAR_CALLS="$yabai_calls" \
  CONFIG_DIR="$CONFIG_ROOT" NAME=yabai SENDER=space_windows_change \
  INFO='{"space":1,"apps":{"Ghostty":17}}' \
  "$CONFIG_ROOT/plugins/yabai.sh"
[ ! -s "$yabai_calls" ] || fail "oversized yabai count reached sketchybar"

long_app="$(printf 'a%.0s' {1..257})"
long_app_info="$(jq -cn --arg app "$long_app" '{space: 1, apps: {($app): 1}}')"
PATH="$fake_bin:$PATH" SKETCHYBAR_CALLS="$yabai_calls" \
  CONFIG_DIR="$CONFIG_ROOT" NAME=yabai SENDER=space_windows_change \
  INFO="$long_app_info" "$CONFIG_ROOT/plugins/yabai.sh"
[ ! -s "$yabai_calls" ] || fail "oversized yabai app name reached sketchybar"

PATH="$fake_bin:$PATH" SKETCHYBAR_CALLS="$yabai_calls" \
  CONFIG_DIR="$CONFIG_ROOT" NAME=yabai SENDER=space_windows_change \
  INFO='{"space":999999999999999999,"apps":{}}' \
  "$CONFIG_ROOT/plugins/yabai.sh"
[ ! -s "$yabai_calls" ] || fail "oversized yabai space reached sketchybar"
printf 'ok - bounded yabai input\n'

space_config="$TEST_ROOT/space-config"
mkdir -p "$space_config/plugins"
printf '%s\n' \
  '#!/bin/bash' \
  '[ "${ICON_MAP_FAIL:-0}" = 0 ] || exit 1' \
  '[ "${1:-}" = --batch ] || exit 1' \
  'shift' \
  'for app in "$@"; do printf ":%s:\n" "$app"; done' \
  > "$space_config/plugins/icon_map.sh"
printf '%s\n' \
  '#!/bin/bash' \
  '[ "${YABAI_FAIL:-0}" = 0 ] || exit 1' \
  '[ "$*" = "-m query --windows --space 1" ] || exit 1' \
  'printf "%s\n" "${YABAI_WINDOWS:-[]}"' \
  > "$fake_bin/yabai"
chmod +x "$space_config/plugins/icon_map.sh" "$fake_bin/yabai"

window_json='[{"app":"Ghostty","role":"AXWindow","has-ax-reference":true,"is-minimized":false,"is-hidden":false,"is-visible":false}]'
fullscreen=$(jq -c '.[0]."is-native-fullscreen" = true' <<< "$window_json")
: > "$yabai_calls"
PATH="$fake_bin:$PATH" SKETCHYBAR_CALLS="$yabai_calls" \
  YABAI_WINDOWS="$fullscreen" CONFIG_DIR="$space_config" NAME=yabai \
  SENDER=space_windows_change INFO='{"space":1,"apps":{}}' \
  "$CONFIG_ROOT/plugins/yabai.sh"
grep -Fq -- '--set space.1 label=  :Ghostty:' "$yabai_calls" \
  || fail "empty native snapshot erased a fullscreen window on another Space"

: > "$yabai_calls"
PATH="$fake_bin:$PATH" SKETCHYBAR_CALLS="$yabai_calls" \
  YABAI_WINDOWS='[]' CONFIG_DIR="$space_config" NAME=yabai \
  SENDER=space_windows_change INFO='{"space":1,"apps":{}}' \
  "$CONFIG_ROOT/plugins/yabai.sh"
grep -Fq -- '--set space.1 label=  label.drawing=on' "$yabai_calls" \
  || fail "valid empty yabai space did not clear its label"

for failure in command malformed; do
  : > "$yabai_calls"
  if [ "$failure" = command ]; then
    PATH="$fake_bin:$PATH" SKETCHYBAR_CALLS="$yabai_calls" YABAI_FAIL=1 \
      CONFIG_DIR="$space_config" NAME=yabai SENDER=space_windows_change \
      INFO='{"space":1,"apps":{}}' "$CONFIG_ROOT/plugins/yabai.sh"
  else
    PATH="$fake_bin:$PATH" SKETCHYBAR_CALLS="$yabai_calls" \
      YABAI_WINDOWS='{}' CONFIG_DIR="$space_config" NAME=yabai \
      SENDER=space_windows_change INFO='{"space":1,"apps":{}}' \
      "$CONFIG_ROOT/plugins/yabai.sh"
  fi
  [ ! -s "$yabai_calls" ] || fail "$failure yabai result cleared the label"
done

: > "$yabai_calls"
PATH="$fake_bin:$PATH" SKETCHYBAR_CALLS="$yabai_calls" ICON_MAP_FAIL=1 \
  CONFIG_DIR="$space_config" NAME=yabai SENDER=space_windows_change \
  INFO='{"space":1,"apps":{"Ghostty":1}}' "$CONFIG_ROOT/plugins/yabai.sh"
[ ! -s "$yabai_calls" ] || fail "icon map failure wrote a partial label"
printf 'ok - empty space snapshots are verified\n'

mixed_windows=$(jq -c '.[0] | [., (.app = "Discord"), .]' <<< "$window_json")
for apps in '{"Ghostty":2,"Discord":1}' '{"Discord":1,"Ghostty":2}' '{}'; do
  : > "$yabai_calls"
  PATH="$fake_bin:$PATH" SKETCHYBAR_CALLS="$yabai_calls" \
    YABAI_WINDOWS="$mixed_windows" CONFIG_DIR="$space_config" NAME=yabai \
    SENDER=space_windows_change INFO="{\"space\":1,\"apps\":$apps}" \
    "$CONFIG_ROOT/plugins/yabai.sh"
  grep -Fqx -- '--set space.1 label=  :Discord: :Ghostty: :Ghostty: label.drawing=on background.drawing=on' "$yabai_calls" \
    || fail "unexpected Space icon order or window count for $apps"
done
printf 'ok - native and fallback Space icons are sorted by app name, one per window\n'

printf '1..5\n'
