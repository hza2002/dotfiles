if command -v cc-switch >/dev/null 2>&1; then
  abbr -S --quieter dclaude='cc-switch start claude DeepSeek -- --dangerously-skip-permissions'
fi
if (( $+commands[cx] && $+commands[cc-switch] )); then
  for p in 'dcodex:DeepSeek' 'rcodex:Rutaceae' 'hcodex:h3c'; do
    abbr -S -f --quieter "${p%%:*}=cx use-provider \"${p#*:}\" && codex --no-daemon --dangerously-bypass-approvals-and-sandbox"
  done
fi
