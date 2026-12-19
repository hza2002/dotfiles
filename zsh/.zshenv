# Quiet defaults for all shells, including scripts.
export EDITOR="${EDITOR:-nvim}"
case "$OSTYPE" in
  darwin*) ZSH_OS=Darwin ;;
  linux*) ZSH_OS=Linux ;;
  *) ZSH_OS="$OSTYPE" ;;
esac
export ZSH_OS

# ZSH_EXECUTION_STRING is set for -c (including SSH and GUI agents).
# SSH_CONNECTION also reaches child scripts that must inherit PATH unchanged.
# Login shells load environment.zsh from .zprofile after the system profile.
if [[ -o login && $ZSH_OS == Darwin ]]; then
  # path_helper moves even an explicitly prepended project bin behind /usr/bin.
  _zsh_login_path=("$path[@]")
elif [[ ! -o login && ( -o interactive || -v ZSH_EXECUTION_STRING ) ]]; then
  source "${ZDOTDIR:-$HOME}/.config/zsh/environment.zsh"
fi
