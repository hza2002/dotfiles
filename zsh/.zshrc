########################## 🔽 ENV 🔽 ###########################
# EDITOR / ZSH_OS / project *_HOME live in .zshenv (visible to all shells).
# brew shellenv / PATH live in .zprofile (login-time, inherited by tmux).
if GPG_TTY=$(tty 2>/dev/null); then
  export GPG_TTY
else
  unset GPG_TTY
fi
# Ask pinentry-smart for the terminal (curses) UI over SSH/tmux; gpg forwards
# PINENTRY_USER_DATA to the pinentry program. GUI is used otherwise.
if [[ -n "$SSH_TTY" || -n "$SSH_CONNECTION" || -n "$TMUX" ]]; then
  export PINENTRY_USER_DATA=curses
fi
########################## 🔼 ENV 🔼 ###########################

########################## 🔽 OH MY ZSH 🔽 #####################
export ZSH="$HOME/.oh-my-zsh" # Path to oh-my-zsh installation.
ZSH_CACHE_DIR="${ZSH_CACHE_DIR:-$ZSH/cache}"
export ZSH_COMPDUMP="$ZSH_CACHE_DIR/.zcompdump-$HOST-$ZSH_VERSION"
typeset -U fpath
typeset +x FPATH # Function lookup is shell-local; do not duplicate it in nested shells.
zstyle ':omz:update' mode reminder # Updates remain an explicit command.
plugins=( # https://github.com/ohmyzsh/ohmyzsh/wiki/Plugins
  # Silent
  colored-man-pages command-not-found shell-proxy
  # Commands
  extract
  # Disabled commands: copypath perms qrcode
  # Shortcut
  fancy-ctrl-z sudo thefuck tldr
  # Disabled aliases: aliases common-aliases
  git rust zoxide
  # Custom
  autoupdate fzf-tab you-should-use
  zsh-lazyload zsh-vi-mode zsh-abbr zsh-autosuggestions zsh-syntax-highlighting zsh-history-substring-search
)
fpath+="${ZSH_CUSTOM:-"$ZSH/custom"}/plugins/zsh-completions/src" # https://github.com/zsh-users/zsh-completions/issues/603
if whence -p fzf >/dev/null; then
  zvm_after_init_commands+=('source "$HOME/.config/fzf/fzfrc.sh"')
else
  plugins=("${(@)plugins:#fzf-tab}")
fi
zvm_after_init_commands+=( # zvm resets plugin bindings during deferred initialization.
  'zvm_bindkey viins " " abbr-expand-and-insert'
  'zvm_bindkey viins "^ " magic-space'
)
source $ZSH/oh-my-zsh.sh
typeset -U fpath
########################## 🔼 OH MY ZSH 🔼 #####################

########################## 🔽 ZSH-ABBR GUARD 🔽 ################
# zsh-abbr 6.5.2 (889f477, https://github.com/olets/zsh-abbr) pushes a
# job-queue entry only for non-session abbreviations (zsh-abbr.zsh:1123) but
# pops unconditionally (1137). For `abbr -S`, the empty job id reaches
# zsh-job-queue/zsh-job-queue.zsh:100 as `rm -rf $job_queue_tmpdir/$job_id`, so
# every session abbreviation removes the whole queue directory at startup.
# Skip only those empty pops; real pushes and pops still go through. Remove
# this wrapper once upstream guards the empty id.
if (( $+functions[job-queue__zsh-abbr] )); then
  functions[_zsh_abbr_job_queue_original]=$functions[job-queue__zsh-abbr]
  function job-queue__zsh-abbr() {
    emulate -L zsh
    if [[ $1 == pop && -z ${3:-} ]]; then
      return 0
    fi
    _zsh_abbr_job_queue_original "$@"
  }
fi
########################## 🔼 ZSH-ABBR GUARD 🔼 ################

########################## 🔽 BIND KEY 🔽 ######################
function bindkey_zsh_vim() { bindkey -M vicmd $1 $2 && bindkey -M viins $1 $2 }
bindkey_zsh_vim "\e[A" history-substring-search-up # zsh-history-substring-search: Up arrow
bindkey_zsh_vim "\e[B" history-substring-search-down # zsh-history-substring-search: Down arrow
bindkey_zsh_vim "^Z" fancy-ctrl-z # fancy-ctrl-z
bindkey_zsh_vim "\es" sudo-command-line # sudo: alt-s
bindkey_zsh_vim "\ef" fuck-command-line # the fuck: alt-f
bindkey_zsh_vim "\em" tldr-command-line # tldr: alt-m
########################## 🔼 BIND KEY 🔼 ######################

########################## 🔽 NET 🔽 ###########################
# Clash TUN handles traffic by default. Run `proxy enable` only as a manual fallback.
HOST_IP="http://127.0.0.1"
SHELLPROXY_URL="$HOST_IP:7890"
SHELLPROXY_NO_PROXY="localhost,127.0.0.1"
########################## 🔼 NET 🔼 ###########################

########################## 🔽 LOAD OTHER CONFIGS 🔽 ############
setopt HIST_IGNORE_ALL_DUPS # Remove duplicate older commands
setopt HIST_IGNORE_SPACE    # Remove commands with leading space
setopt EXTENDED_HISTORY     # Record timestamps in .zsh_history
function _ignore_unknown_command_history() {
  emulate -L zsh
  setopt extended_glob

  local -a words
  # Split the raw history line the same way zsh parses command words.
  words=(${(z)${1%%$'\n'}}) || return 0

  local cmd
  for cmd in "${words[@]}"; do
    [[ "$cmd" == [[:alpha:]_][[:alnum:]_]#=* ]] && continue
    [[ "$cmd" == (builtin|command|exec|noglob|time|sudo|env) ]] && return 0
    # Reject command-not-found typos before they pollute autosuggestions.
    whence -w -- "$cmd" >/dev/null 2>&1
    return $?
  done

  return 0
}
autoload -Uz add-zsh-hook # Load zsh hook registration helper.
add-zsh-hook zshaddhistory _ignore_unknown_command_history # Filter history before saving.
(( $+commands[starship] )) && eval "$(starship init zsh)" # Customizable prompt for any shell
# Direct non-login shells do not read .zprofile, so restore the uv default Python path.
if whence -p uv >/dev/null; then
  export UV_PYTHON_BIN_DIR="${UV_PYTHON_BIN_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/uv/bin}"
  [[ -d "$UV_PYTHON_BIN_DIR" ]] && path=("$UV_PYTHON_BIN_DIR" $path)
fi
typeset -U path
# .zprofile initializes fnm for login shells; nested interactive shells need their own chpwd hook.
if (( ! $+functions[_fnm_autoload_hook] )) && whence -p fnm >/dev/null; then
  if fnm_env="$(fnm env --use-on-cd --shell zsh)"; then
    eval "$fnm_env"
    path=("$FNM_MULTISHELL_PATH/bin" "${(@)path:#${XDG_STATE_HOME:-$HOME/.local/state}/fnm_multishells/*/bin}")
    _fnm_autoload_hook
  fi
  unset fnm_env
fi
if (( ! $+functions[jenv] && ! $+aliases[jenv] )) && whence -p jenv >/dev/null; then
  function _init_jenv() {
    local init_code
    init_code=$(command jenv init - zsh) || return
    eval "$init_code" || return
    functions[_jenv_original]=$functions[jenv]
    function jenv() {
      _jenv_original "$@"
      local exit_code=$?
      if [[ "${1:-}" == shell ]] && (( exit_code == 0 && $+functions[_jenv_export_hook] )); then
        _jenv_export_hook
      fi
      return $exit_code
    }
  }
  () {
    local tool
    local -a triggers=(jenv)
    for tool in java javac jar javadoc jshell gradle mvn ant; do
      if (( ! $+functions[$tool] && ! $+aliases[$tool] )) && whence -p "$tool" >/dev/null; then
        triggers+=("$tool")
      fi
    done
    lazyload "${triggers[@]}" -- _init_jenv
  }
fi

if [[ -f "$HOME/miniconda3/bin/conda" && -x "$HOME/miniconda3/bin/conda" ]] &&
   (( ! $+functions[conda] && ! $+aliases[conda] )); then
  # Respect a different Conda installation earlier in PATH.
  if ! _conda_on_path=$(whence -p conda) ||
     [[ $_conda_on_path -ef "$HOME/miniconda3/bin/conda" || $_conda_on_path -ef "$HOME/miniconda3/condabin/conda" ]]; then
    function _init_miniconda() {
      local hook
      hook=$("$HOME/miniconda3/bin/conda" shell.zsh hook) && eval "$hook"
    }
    lazyload conda -- _init_miniconda
  fi
  unset _conda_on_path
fi
########################## 🔼 LOAD OTHER CONFIGS 🔼 #############

########################## 🔽 ABBREVIATION 🔽 ###################
# Dotfile-owned abbreviations are session-only and silent at startup.
if whence -p bat >/dev/null; then
  abbr -S -f --quieter cat='bat'
elif whence -p batcat >/dev/null; then
  abbr -S -f --quieter cat='batcat'
fi
whence -p duf >/dev/null && abbr -S -f --quieter df='duf'
whence -p dust >/dev/null && abbr -S -f --quieter du='dust'
# The interactive search honors fd's ignore rules.
if whence -p fd >/dev/null; then
  abbr -S -f --quieter find='fd .'
elif whence -p fdfind >/dev/null; then
  abbr -S -f --quieter find='fdfind .'
fi
unalias l la ll ls lsa 2>/dev/null # Remove Oh My Zsh list aliases.
abbr -S -f --quieter ls='eza --git --group-directories-first --icons=auto'
abbr -S --quieter ll='eza --long --git --group-directories-first --icons=auto'
abbr -S --quieter la='eza --long --all --git --group-directories-first --icons=auto'
abbr -S --quieter lg='lazygit'
abbr -S --quieter lzd='lazydocker'
abbr -S -f --quieter make='make -j10' # Run up to 10 jobs in parallel.
unalias md 2>/dev/null # Remove Oh My Zsh's mkdir shortcut.
abbr -S --quieter md='mkdir -pv'
abbr -S -f --quieter mkdir='mkdir -pv'
abbr -S --quieter nn='nvim'
abbr -S -f --quieter ping='ping -c 5' # Stop after five replies.
if [[ "$ZSH_OS" == "Linux" ]]; then # Ubuntu/Linux settings
  abbr -S --quieter update='sudo apt update && sudo apt upgrade -y'
elif [[ "$ZSH_OS" == "Darwin" ]]; then # macOS settings
  abbr -S --quieter update='brew update && brew upgrade && brew cleanup'
fi
########################## 🔼 ABBREVIATION 🔼 ###################

########################## 🔽 AI AGENT CLI 🔽 ###################
# The CLIs run yolo by default. Plain `codex` does not switch accounts.
# The cx CLI owns quota queries and provider switches.
abbr -S -f --quieter claude='claude --dangerously-skip-permissions'
abbr -S -f --quieter codex='codex --dangerously-bypass-approvals-and-sandbox'
source "${ZDOTDIR:-$HOME}/.config/zsh/cc-switch.zsh"
# agent-bloom: Terminal themes for Claude Code / Codex. Bypass with `command claude`.
# Glyph and light/dark detection are automatic (Ghostty is detected inside tmux).
# Temporary observation: remove this export after the review.
export AGENT_THEME_DEBUG=/tmp/agent-bloom.log
_agent_bloom() {
  local app=$1; shift
  if (( $+commands[agent-bloom] )); then
    # Pick one theme per launch; explicit options below can override it.
    local -a themes
    themes=("${(@f)$(command agent-bloom --list | command awk '/^[a-z][a-z0-9-]*  / {print $1}')}" )
    local theme=huawei
    if (( ${#themes} > 0 )) && [[ -n ${themes[1]} ]]; then
      theme=${themes[RANDOM % ${#themes} + 1]}
    fi
    command agent-bloom --theme "$theme" --animation random "$app" "$@"
    return
  fi
  command "$app" "$@"
}
claude() { _agent_bloom claude "$@"; }
codex() { _agent_bloom codex "$@"; }
########################## 🔼 AI AGENT CLI 🔼 ###################

########################## 🔽 ALIAS 🔽 ##########################
alias c='printf "\e[H\e[2J"' # Sends control characters Esc-C to the console which resets the terminal
if [[ "$ZSH_OS" == "Linux" ]]; then # Ubuntu/Linux settings
  alias rm='trash-put' # Don't ask. Asking is a lesson learned in blood and tears.
elif [[ "$ZSH_OS" == "Darwin" ]]; then # macOS settings
  alias rm='"$HOME/.config/zsh/scripts/trash-rm"'
fi
########################## 🔼 ALIAS 🔼 ##########################

########################## 🔽 FUNCTION 🔽 #######################
function y() {
  local tmp="$(mktemp -t "yazi-cwd.XXXXXX")" cwd
  yazi "$@" --cwd-file="$tmp"
  if cwd="$(command cat -- "$tmp")" && [ -n "$cwd" ] && [ "$cwd" != "$PWD" ]; then
    builtin cd -- "$cwd"
  fi
  /bin/rm -f -- "$tmp"
}
########################## 🔼 FUNCTION 🔼 #######################
