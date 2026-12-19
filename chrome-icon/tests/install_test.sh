#!/bin/bash

set -euo pipefail

REPO_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
TEST_HOME=$(mktemp -d "${TMPDIR:-/tmp}/chrome-icon-install-test.XXXXXX")
trap 'rm -rf "$TEST_HOME"' EXIT

cd "$REPO_ROOT"
HOME="$TEST_HOME" stow --dir . --target "$TEST_HOME" chrome-icon

HOME="$TEST_HOME" "$TEST_HOME/.local/libexec/install-chrome-icon-agent" >/dev/null

destination="$TEST_HOME/Library/LaunchAgents/com.ghot.chrome-custom-icon.plist"
expected="$TEST_HOME/.local/libexec/chrome-icon"
actual=$(/usr/bin/plutil -extract ProgramArguments.0 raw "$destination")

[[ -f "$destination" && ! -L "$destination" ]] || exit 1
[[ "$actual" == "$expected" ]] || exit 1
/usr/bin/plutil -lint "$destination" >/dev/null

HOME="$TEST_HOME" "$TEST_HOME/.local/libexec/install-chrome-icon-agent" >/dev/null
[[ "$(/usr/bin/plutil -extract ProgramArguments.0 raw "$destination")" == "$expected" ]] || exit 1

echo "chrome_icon_install_test: ok"
