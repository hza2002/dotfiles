# Shared defaults for all Zsh invocations. Keep scripts quiet and inherit PATH.
# Login shells initialize toolchains in .zprofile after macOS path_helper.

export EDITOR="${EDITOR:-nvim}"
case "$OSTYPE" in
  darwin*) ZSH_OS=Darwin ;;
  linux*) ZSH_OS=Linux ;;
  *) ZSH_OS="$OSTYPE" ;;
esac
export ZSH_OS

# Direct zsh -c from an agent can inherit rustup without the mbx shim.
if [[ $ZSH_OS == Darwin && ! -o login &&
      -x "$HOME/Library/Application Support/mbx/bin/cargo" &&
      ${commands[cargo]-} != "$HOME/Library/Application Support/mbx/bin/cargo" ]]; then
  [[ -r "$HOME/.cargo/env" ]] && . "$HOME/.cargo/env"
  path=("$HOME/Library/Application Support/mbx/bin" "${(@)path:#$HOME/Library/Application Support/mbx/bin}")
fi
