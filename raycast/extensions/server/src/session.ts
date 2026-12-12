function quote(value: string): string {
  return `'${value.replaceAll("'", "'\\''")}'`;
}

/**
 * The command the remote shell runs. Hosts without tmux get a login shell
 * instead of a window that closes immediately.
 */
export function remoteCommand(tmuxSession: string): string {
  return (
    // SSH runs this without the login profile that normally adds user tools.
    'export PATH="$HOME/.local/bin:$PATH"; ' +
    "if infocmp xterm-ghostty >/dev/null 2>&1; then export TERM=xterm-ghostty; fi; " +
    "if command -v tmux >/dev/null 2>&1; " +
    `then exec tmux new-session -A -s ${quote(tmuxSession)}; ` +
    'else exec "${SHELL:-/bin/sh}" -l; fi'
  );
}
