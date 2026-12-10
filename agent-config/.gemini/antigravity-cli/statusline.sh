#!/bin/sh
for node in /opt/homebrew/bin/node /usr/local/bin/node node; do
    command -v "$node" >/dev/null 2>&1 || continue
    exec "$node" "${0%/*}/statusline.cjs" "$@"
done
exit 1
