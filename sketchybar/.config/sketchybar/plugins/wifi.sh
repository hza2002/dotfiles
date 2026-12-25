#!/bin/bash
set -o pipefail

case "$SENDER" in
  mouse.clicked)
    if [ "$(sketchybar --query "$NAME" | jq -r '.popup.drawing')" != off ]; then
      sketchybar --set "$NAME" popup.drawing=off
      exit 0
    fi
    ;;
  wifi_change|system_woke|forced) ;;
  *) exit 0 ;;
esac

source "$CONFIG_DIR/icons.sh"
info="$(networksetup -getinfo Wi-Fi 2>/dev/null)"
ip="$(awk -F ': ' '$1 == "IP address" { print $2; exit }' <<< "$info")"
[ "$ip" = none ] && ip=""
icon=$WIFI_DISCONNECTED
[ -n "$ip" ] && icon=$WIFI_CONNECTED

if [ "$SENDER" != mouse.clicked ]; then
  sketchybar --set "$NAME" icon="$icon" popup.drawing=off
  exit 0
fi

if [ -z "$ip" ]; then
  sketchybar --set wifi.ip label="内网: 未连接" \
             --set wifi.gateway drawing=off \
             --set wifi.public_ip drawing=off \
             --set wifi.country drawing=off \
             --set "$NAME" icon="$icon" popup.drawing=on
  exit 0
fi

router="$(awk -F ': ' '$1 == "Router" { print $2; exit }' <<< "$info")"
[ "$router" = none ] && router=""

# Open at full height before waiting for the public address.
sketchybar --set wifi.ip label="内网: $ip" \
           --set wifi.gateway drawing=on label="网关: ${router:-无网关}" \
           --set wifi.public_ip drawing=on label="公网: 获取中" \
           --set wifi.country drawing=on label="地区: 未知" \
           --set "$NAME" icon="$icon" popup.drawing=on || exit 1

if details="$(curl -fsS --connect-timeout 3 --max-time 5 --max-filesize 4096 \
    'https://ipwho.is/?fields=success,ip,country,country_code' 2>/dev/null |
    jq -er 'select(.success == true) | [.ip, .country, .country_code]
      | select(all(type == "string" and length > 0)) | @tsv' 2>/dev/null)"; then
  IFS=$'\t' read -r public_ip country code <<< "$details"
  country="$country ($code)"
else
  public_ip="获取失败"
  country="未知"
fi

# A late reply may update the labels, but must never reopen a closed popup.
sketchybar --set wifi.public_ip label="公网: $public_ip" \
           --set wifi.country label="地区: $country"
