# Login toolchains and PATH, after macOS path_helper and before interactive setup.
# Child processes inherit the result, including agents and new tmux servers.

########################## 🔽 BREW 🔽 ##########################
if [[ "$ZSH_OS" == "Darwin" ]]; then
  if [[ -x /opt/homebrew/bin/brew ]]; then
    eval "$(/opt/homebrew/bin/brew shellenv)"
  elif [[ -x /usr/local/bin/brew ]]; then
    eval "$(/usr/local/bin/brew shellenv)"
  fi
  if [[ -n "${HOMEBREW_PREFIX:-}" ]]; then
    fpath=("${HOMEBREW_PREFIX}/share/zsh/functions" $fpath)
    typeset -U fpath
  fi
fi
########################## 🔼 BREW 🔼 ##########################

########################## 🔽 PATH 🔽 ##########################
path=("$HOME/.local/bin" $path)

[[ -r "$HOME/.cargo/env" ]] && . "$HOME/.cargo/env" # Rust
if [[ $ZSH_OS == Darwin && -x "$HOME/Library/Application Support/mbx/bin/cargo" ]]; then
  path=("$HOME/Library/Application Support/mbx/bin" $path)
fi

if whence -p uv >/dev/null; then
  export UV_PYTHON_BIN_DIR="${UV_PYTHON_BIN_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/uv/bin}"
  path=("$UV_PYTHON_BIN_DIR" $path) # uv-managed default Python for humans and agents
fi

if [[ "$ZSH_OS" == "Linux" ]]; then
  for bin_dir in \
    "$HOME/bin" \
    /usr/local/bin \
    /usr/local/go/bin \
    /snap/bin; do
    [[ -d "$bin_dir" ]] && path+=("$bin_dir")
  done
  # Search standalone fnm installs after the normal command directories.
  for bin_dir in "${XDG_DATA_HOME:-$HOME/.local/share}/fnm" "$HOME/.fnm"; do
    [[ -f "$bin_dir/fnm" && -x "$bin_dir/fnm" ]] && path+=("$bin_dir")
  done
  unset bin_dir
elif [[ "$ZSH_OS" == "Darwin" ]]; then
  export PATH="$PATH:$HOME/Library/Application Support/JetBrains/Toolbox/scripts" # JetBrains Toolbox
fi

if whence -p fnm >/dev/null; then
  if fnm_env="$(fnm env --use-on-cd --shell zsh)"; then
    eval "$fnm_env" # Node.js, including non-interactive login shells
    path=("$FNM_MULTISHELL_PATH/bin" "${(@)path:#${XDG_STATE_HOME:-$HOME/.local/state}/fnm_multishells/*/bin}")
    _fnm_autoload_hook
  fi
  unset fnm_env
fi

if [[ -x "$HOME/miniconda3/bin/conda" && -x "$HOME/miniconda3/condabin/conda" ]]; then
  path+=("$HOME/miniconda3/condabin")
fi
typeset -U path
########################## 🔼 PATH 🔼 ##########################
