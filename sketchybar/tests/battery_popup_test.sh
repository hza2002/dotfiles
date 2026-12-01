#!/bin/bash
set -eu

TEST_DIR="$(cd "$(dirname "$0")" && pwd -P)"
TEST_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/sketchybar-battery-popup-test.XXXXXX")"
trap 'rm -rf "$TEST_ROOT"' EXIT
mkdir -p "$TEST_ROOT/bin" "$TEST_ROOT/helper" "$TEST_ROOT/plugins"
cp "$TEST_DIR/../.config/sketchybar/plugins/battery.sh" "$TEST_ROOT/plugins/"

cat > "$TEST_ROOT/bin/pmset" <<'MOCK'
#!/bin/bash
printf '%s\n' "$BATTERY_INFO_FIXTURE"
MOCK

cat > "$TEST_ROOT/bin/sketchybar" <<'MOCK'
#!/bin/bash
if [ "$1" = "--query" ]; then
  printf '{"popup":{"drawing":"%s"}}\n' "$POPUP_DRAWING"
else
  printf '%s\n' "$@" > "$PRESENTATION_LOG"
fi
MOCK

cat > "$TEST_ROOT/helper/helper" <<'MOCK'
#!/bin/bash
[ "$1" = "--battery-adapter" ] || exit 1
printf '%s\n' "$ADAPTER_DETAIL"
MOCK

chmod +x "$TEST_ROOT/bin/"* "$TEST_ROOT/helper/helper"
export PATH="$TEST_ROOT/bin:$PATH"
export PRESENTATION_LOG="$TEST_ROOT/presentation"
export ADAPTER_DETAIL='USB-PD: 65W · 20V×3.25A'

check_popup() {
  local source="$1" battery="$2" expected_status="$3" expected_drawing="$4"
  local detail=
  if [ "$expected_drawing" = on ]; then
    detail="$ADAPTER_DETAIL"
  fi
  BATTERY_INFO_FIXTURE="$(printf "Now drawing from '%s Power'\n -InternalBattery-0\t%s" "$source" "$battery")" \
    POPUP_DRAWING=off SENDER=mouse.clicked bash "$TEST_ROOT/plugins/battery.sh"
  diff -u <(printf '%s\n' --set battery.status "label=$expected_status" \
    --set battery.adapter "drawing=$expected_drawing" "label=$detail" \
    --set battery popup.drawing=on) "$PRESENTATION_LOG"
}

check_popup AC '100%; charged; 0:00 remaining present: true' '已充满：无需充电' on
check_popup AC '80%; charging; 0:42 remaining present: true' '充电中：0:42 后满' on
check_popup AC '80%; finishing charge; 0:00 remaining present: true' '充电中：即将充满' on
check_popup AC '80%; AC attached; 0:00 remaining present: true' '已接入电源：未充电' on
check_popup AC '80%; not charged; 0:00 remaining present: true' '已接入电源：未充电' on
check_popup Battery '80%; discharging; 4:20 remaining present: true' '电池供电：可用 4:20' off

ADAPTER_DETAIL='' check_popup AC '100%; charged; 0:00 remaining present: true' '已充满：无需充电' off
POPUP_DRAWING=on SENDER=mouse.clicked bash "$TEST_ROOT/plugins/battery.sh"
diff -u <(printf '%s\n' --set battery popup.drawing=off) "$PRESENTATION_LOG"
printf '%s\n' 'battery popup tests passed'
