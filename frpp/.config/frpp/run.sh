#!/bin/bash
set -eu
umask 077
logs="$HOME/Library/Logs/frpp"
exec > >(
  LC_ALL=C /usr/bin/awk '
    {
      gsub(/\033\[[0-9;]*m/, "")
      if (match($0, /start visitor success|login to server success|connect to server error|open tunnel timeout|make hole success|cannot synchronize agent configuration|agent control attempt ended|failed to start|address already in use|wait detect message error|xtcp local listener closed|certificate signed by unknown authority|certificate has expired/)) {
        event=substr($0,RSTART,RLENGTH)
        if (match($0, /[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9] [0-9][0-9]:[0-9][0-9]:[0-9][0-9]/)) print substr($0,RSTART,RLENGTH), event
        else print event
        fflush()
      }
    }' | /usr/sbin/rotatelogs -c -n 3 "$logs/frpp.log" 86400 5M
) 2>&1
exec "$HOME/.local/bin/frpp" agent --env-file "$HOME/.config/frpp/agent.env"
