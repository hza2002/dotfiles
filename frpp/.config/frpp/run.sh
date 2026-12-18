#!/bin/bash
set -eu
umask 077
logs="$HOME/Library/Logs/frpp"
# Keep the client as launchd's main process. Start the log pipe before
# exporting credentials so its children never inherit client.env.
exec > >(
  LC_ALL=C /usr/bin/awk '
    # v0.1.37 can print multiline credentials even with warn configured.
    # Persist only a timestamp and a fixed diagnostic, never a raw line.
    /^[0-9-]+ [0-9:.]+ / {
      gsub(/\033\[[0-9;]*m/, "")
      if (match($0, /pull client config success|config is empty|cannot pull client config|start visitor success|make hole success|open tunnel timeout|wait detect message error|login to server failed|login to server success/))
        print $1, $2, substr($0, RSTART, RLENGTH)
      else if ($3 ~ /^\[(warn|error|fatal|E|W)\]$/ && $4 ~ /^\[[A-Za-z0-9_\/-]+\.go:[0-9]+\]$/)
        print $1, $2, $3, $4
      else next
      fflush()
    }' |
    /usr/sbin/rotatelogs -c -n 3 "$logs/frpp.log" 86400 5M
) 2>&1

set -a
. "$HOME/.config/frpp/client.env"
set +a
export LOGGER_DEFAULT_LOGGER_LEVEL=warn LOGGER_FRP_LOGGER_LEVEL=warn
exec "$HOME/.local/bin/frpp" client
