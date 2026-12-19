# Shared by login shells, interactive shells and direct commands. Keep stdout
# clean for SSH. Local variables disappear when initialization finishes.
typeset -U path
() {
  emulate -L zsh
  local dir data=${XDG_DATA_HOME:-$HOME/.local/share}
  local dispatch=${ZDOTDIR:-$HOME}/.config/zsh/fnm-exec
  local jenv_shims="${JENV_ROOT:-$HOME/.jenv}/shims"
  local mbx="$HOME/Library/Application Support/mbx/bin"
  local uv_bin=${UV_PYTHON_BIN_DIR:-$data/uv/bin}
  local fnm_dir=${FNM_DIR:-$data/fnm} fnm_env
  if [[ -z ${FNM_DIR:-} && ! -d $fnm_dir && -d $HOME/.fnm ]]; then
    fnm_dir=$HOME/.fnm
  fi
  local default_node=$fnm_dir/aliases/default/bin
  local -a inherited tools

  ########################## 🔽 PATH 🔽 ##########################
  # Zsh's unique path array keeps the first occurrence. Save only the prefix
  # before the first managed directory and restore it after adding defaults.
  # Include new prepended tool directories in this boundary so nested shells
  # don't mistake a previous shell's defaults for explicit project overrides.
  if (( ${+_zsh_login_path} )); then
    path=("$_zsh_login_path[@]" "$path[@]")
    unset _zsh_login_path
  fi
  for dir in "$path[@]"; do
    case $dir in
      /bin|/sbin|/usr/*|/opt/homebrew/*|"$HOME/.local/bin"|"$HOME/.cargo/bin") break ;;
      "$jenv_shims"|"$mbx"|"$uv_bin"|"$dispatch"|"$default_node"|"${FNM_MULTISHELL_PATH:-}/bin") break ;;
    esac
    inherited+=("$dir")
  done

  [[ -d $HOME/.local/bin ]] && tools+=("$HOME/.local/bin")
  if [[ $ZSH_OS == Darwin ]]; then
    # Non-login commands may start without Homebrew's bin directory.
    for dir in /opt/homebrew/bin /opt/homebrew/sbin /usr/local/bin; do
      [[ -d $dir ]] && tools+=("$dir")
    done
    dir="$HOME/Library/Application Support/JetBrains/Toolbox/scripts"
    [[ -d $dir ]] && path+=("$dir")
  elif [[ $ZSH_OS == Linux ]]; then
    for dir in "$HOME/bin" /usr/local/bin /usr/local/go/bin "$HOME/.jenv/bin" /snap/bin; do
      [[ -d $dir ]] && path+=("$dir")
    done
  fi
  path=("$tools[@]" "$path[@]")
  ########################## 🔼 PATH 🔼 ##########################

  # Keep the optional CUDA toolkit separate from the driver-only setup.
  if [[ $ZSH_OS == Linux ]]; then
    [[ -d /usr/local/cuda/bin ]] && path+=(/usr/local/cuda/bin)
    if [[ -d /usr/local/cuda/lib64 && :${LD_LIBRARY_PATH:-}: != *:/usr/local/cuda/lib64:* ]]; then
      export LD_LIBRARY_PATH="${LD_LIBRARY_PATH:+$LD_LIBRARY_PATH:}/usr/local/cuda/lib64"
    fi
  fi

  # jenv shims also serve direct commands. The interactive hook lives in .zshrc.
  if [[ -d $jenv_shims ]] && whence -p jenv >/dev/null; then
    path=("$jenv_shims" "$path[@]")
  fi

  ########################## 🔽 RUST 🔽 ##########################
  if [[ -r $HOME/.cargo/env ]]; then
    source "$HOME/.cargo/env"
    path=("${CARGO_HOME:-$HOME/.cargo}/bin" "$path[@]")
  fi
  if [[ $ZSH_OS == Darwin && -x $mbx/cargo ]]; then
    path=("$mbx" "$path[@]")
  fi
  ########################## 🔼 RUST 🔼 ##########################

  ########################## 🔽 PYTHON 🔽 ########################
  if (( $+commands[uv] )); then
    export UV_PYTHON_BIN_DIR="$uv_bin"
    [[ -d $UV_PYTHON_BIN_DIR ]] && path=("$UV_PYTHON_BIN_DIR" "$path[@]")
  fi
  [[ -x $HOME/miniconda3/condabin/conda ]] && path+=("$HOME/miniconda3/condabin")
  ########################## 🔼 PYTHON 🔼 ########################

  ########################## 🔽 NODE.JS 🔽 #######################
  [[ -x $fnm_dir/fnm ]] && path+=("$fnm_dir")
  # A command shell may start an interactive child (e.g. tmux), or vice versa.
  path=("${(@)path:#${(b)dispatch}}")
  if (( $+commands[fnm] )); then
    local old=${FNM_MULTISHELL_PATH:-}
    if [[ -o interactive ]]; then
      if fnm_env="$(fnm env --use-on-cd --version-file-strategy recursive --shell zsh)"; then
        eval "$fnm_env"
        path=("${(@)path:#${(b)default_node}}")
      fi
    elif [[ -x $default_node/node ]]; then
      # fnm's cd hook can leave the previous Node active on a failed switch.
      # fnm exec reports the failure only to the command that needs Node.
      path=("$dispatch" "$default_node" "$path[@]")
      unset FNM_MULTISHELL_PATH
    fi
    # fnm can use a runtime or state directory. Remove the exact old bin
    # only after a successful handoff so a failed init keeps the parent's Node.
    if [[ -n $old && $old != ${FNM_MULTISHELL_PATH:-} ]]; then
      path=("${(@)path:#${(b)old}/bin}")
    fi
  fi
  ########################## 🔼 NODE.JS 🔼 #######################

  # macOS path_helper and global Python defaults can move an active env back.
  path=("$inherited[@]" "$path[@]")
  for dir in "${CONDA_PREFIX:-}" "${VIRTUAL_ENV:-}"; do
    [[ -n $dir && -d $dir/bin ]] && path=("$dir/bin" "$path[@]")
  done
  return 0
}
