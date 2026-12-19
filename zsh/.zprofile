# macOS runs path_helper before this file. Initialize Homebrew once per login.
if [[ $ZSH_OS == Darwin ]]; then
  if [[ -x /opt/homebrew/bin/brew ]]; then
    eval "$(/opt/homebrew/bin/brew shellenv zsh)"
  elif [[ -x /usr/local/bin/brew ]]; then
    eval "$(/usr/local/bin/brew shellenv zsh)"
  fi
fi

source "${ZDOTDIR:-$HOME}/.config/zsh/environment.zsh"
