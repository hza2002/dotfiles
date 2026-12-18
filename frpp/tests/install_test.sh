#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export HOME
HOME=$(mktemp -d)
trap 'rm -rf "$HOME"' EXIT
stow --dir . --target "$HOME" frpp
installer="$HOME/.local/libexec/install-frpp-agent"
plist="$HOME/Library/LaunchAgents/com.ghot.frpp.plist"
mkdir -p "$HOME/.local/bin"
cat > "$HOME/.local/bin/frpp" <<'STUB'
#!/bin/sh
set -eu
test "$1" = client
test "$TEST_FRPP" = loaded
test "$LOGGER_DEFAULT_LOGGER_LEVEL" = warn
test "$LOGGER_FRP_LOGGER_LEVEL" = warn
echo 'update frpc, req: dummy'
echo 'secretKey: hidden' >&2
echo '  Secret: do-not-log'
echo '2026-01-01 01:00:00 [info] pull client config success, secretKey=hidden' >&2
echo '2026-01-01 01:00:01 [warn] [client/rpc.go:13] private details' >&2
STUB
chmod 700 "$HOME/.local/bin/frpp"
envfile="$HOME/.config/frpp/client.env"
echo TEST_FRPP=loaded > "$envfile"
chmod 644 "$envfile"
if "$installer" 2>/dev/null; then exit 1; fi
[[ ! -e "$plist" ]]
chmod 600 "$envfile"
"$installer"
"$installer"
plutil -lint "$plist"
[[ $(plutil -extract ProgramArguments raw "$plist") == 2 ]]
[[ $(plutil -extract ProgramArguments.0 raw "$plist") == /bin/bash ]]
[[ $(plutil -extract ProgramArguments.1 raw "$plist") == "$HOME/.config/frpp/run.sh" ]]
[[ $(plutil -extract Label raw "$plist") == com.ghot.frpp ]]
[[ $(plutil -extract KeepAlive raw "$plist") == true ]]
[[ $(plutil -extract RunAtLoad raw "$plist") == true ]]
logs="$HOME/Library/Logs/frpp"
[[ $(stat -f %Lp "$logs") == 700 ]]
/bin/bash "$(plutil -extract ProgramArguments.1 raw "$plist")"
for i in {1..50}; do
  [[ -s "$logs/frpp.log" ]] && break
  sleep 0.05
done
[[ $(stat -f %Lp "$logs/frpp.log") == 600 ]]
[[ $(cat "$logs/frpp.log") == $'2026-01-01 01:00:00 pull client config success\n2026-01-01 01:00:01 [warn] [client/rpc.go:13]'  ]]
