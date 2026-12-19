#!/bin/bash
# Exercise real tmux target resolution. Never enqueue or deliver anything.
set -euo pipefail
unset TMUX TMUX_PANE
cd "$(dirname "$0")/.."
tmp=$(mktemp -d /tmp/tmux-send-at.XXXXXXXX)
export TEST_SOCKET="$tmp/socket" REAL_TMUX
REAL_TMUX=$(command -v tmux)
cleanup() {
  "$REAL_TMUX" -S "$TEST_SOCKET" kill-server 2>/dev/null || true
  rm -rf "$tmp"
}
trap cleanup EXIT

cat >"$tmp/tmux" <<'EOF'
#!/bin/bash
set -eu
if [[ $1 == -S ]]; then
  [[ $2 == "$TEST_SOCKET" ]] || exit 1
  shift 2
fi
[[ $1 == display-message ]] || exit 1
exec "$REAL_TMUX" -S "$TEST_SOCKET" "$@"
EOF
cat >"$tmp/pueue" <<'EOF'
#!/bin/bash
echo "$1" >>"$TEST_SOCKET.calls"
echo 42
EOF
chmod +x "$tmp/tmux" "$tmp/pueue"
export PATH="$tmp:$PATH"
"$REAL_TMUX" -S "$TEST_SOCKET" -f /dev/null new-session -d -s audit 'sleep 60'
pane=$("$REAL_TMUX" -S "$TEST_SOCKET" split-window -dP -F '#{pane_id}' 'sleep 60')

for target in "$pane" audit:0.1; do
  result=$(.local/bin/tmux-send-at --json -t "$target" +90s test)
  [[ $result == *'"status":"scheduled"'* && $result == *"\"target\":\"$pane\""* ]] || exit 1
done
[[ $(cat "$TEST_SOCKET.calls") == $'group\nadd\ngroup\nadd' ]] || exit 1
: >"$TEST_SOCKET.calls"

for target in audit:0.7 audit:7.0 aud:0.1 %999; do
  if result=$(.local/bin/tmux-send-at --json -t "$target" +90s test 2>/dev/null); then
    echo "Unexpectedly scheduled $target: $result" >&2
    exit 1
  fi
  [[ $result == *'"error":"target-unavailable"'* && ! -s $TEST_SOCKET.calls ]] || exit 1
done
