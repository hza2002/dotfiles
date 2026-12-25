#!/bin/bash
set -eu

export CONFIG_DIR="$(cd "$(dirname "$0")/../.config/sketchybar" && pwd -P)" NAME=wifi
source "$CONFIG_DIR/icons.sh"
TEST_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/sketchybar-wifi-test.XXXXXX")"
trap 'rm -rf "$TEST_ROOT"' EXIT
export HOME="$TEST_ROOT" PATH="$TEST_ROOT:$PATH"

cat > "$HOME/networksetup" <<'EOF'
#!/bin/bash
printf 'IP address: %s\nRouter: 192.0.2.254\n' "${ADDRESS:-192.0.2.1}"
EOF
cat > "$HOME/sketchybar" <<'EOF'
#!/bin/bash
if [ "$1" = --query ]; then
  printf '{"popup":{"drawing":"%s"}}\n' "${DRAWING:-off}"
else
  echo "$*" >> "$HOME/events"
fi
EOF
cat > "$HOME/curl" <<'EOF'
#!/bin/bash
echo "curl $*" >> "$HOME/events"
case "$RESPONSE" in
  offline) exit 28 ;;
  error) echo '{"success":false}' ;;
  *) echo '{"success":true,"ip":"203.0.113.1","country":"New Zealand","country_code":"NZ"}' ;;
esac
EOF
chmod +x "$HOME"/{networksetup,sketchybar,curl}

event() {
  : > "$HOME/events"
  SENDER="$1" "$CONFIG_DIR/plugins/wifi.sh"
}

for sender in forced system_woke wifi_change; do
  event "$sender"
  grep -Fq "icon=$WIFI_CONNECTED" "$HOME/events"
  grep -Fq 'popup.drawing=off' "$HOME/events"
  if grep -q '^curl ' "$HOME/events"; then exit 1; fi
done
echo 'ok - startup, wake and network changes only update the icon and dismiss the popup'

ADDRESS=none event mouse.clicked
grep -Fq "icon=$WIFI_DISCONNECTED" "$HOME/events"
grep -Fq '内网: 未连接' "$HOME/events"
grep -Fq 'wifi.public_ip drawing=off' "$HOME/events"
if grep -q '^curl ' "$HOME/events"; then exit 1; fi
DRAWING=on event mouse.clicked
[ "$(cat "$HOME/events")" = '--set wifi popup.drawing=off' ]
echo 'ok - disconnected clicks and closing the popup skip the public lookup'

event mouse.clicked
{
  read -r first
  read -r request
  read -r last
} < "$HOME/events"
[[ "$first" == *"内网: 192.0.2.1"*"网关: 192.0.2.254"* ]] || exit 1
[[ "$first" == *"公网: 获取中"*"地区: 未知"*"icon=$WIFI_CONNECTED"*"popup.drawing=on"* ]] || exit 1
[[ "$request" == 'curl '*https://ipwho.is/* ]] || exit 1
[[ "$last" == *"公网: 203.0.113.1"*"地区: New Zealand (NZ)"* ]] || exit 1
[[ "$last" != *drawing=* ]] || exit 1
[ "$(wc -l < "$HOME/events")" -eq 3 ]
echo 'ok - the four rows open before one HTTPS lookup fills in the public details'

for response in offline error; do
  RESPONSE="$response" event mouse.clicked
  grep -Fq '公网: 获取失败' "$HOME/events"
  grep -Fq '地区: 未知' "$HOME/events"
done
echo 'ok - a failed request or API error leaves local details visible'
echo '1..4'
