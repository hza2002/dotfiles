#!/usr/bin/env bash
# Check or update the tracked upstream Mole skill snapshot.
#
# check exit codes:
#   0   up to date, or skipped by the freshness cache
#   10  upstream skill files changed (update available)
#   11  local snapshot missing, drifted, or its metadata is invalid
#   2   check failed (offline, license change, untracked reference, upstream moved)
set -euo pipefail

SCRIPT_DIR=$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd)
SKILL_DIR=$(cd -P "$SCRIPT_DIR/.." && pwd)
UPSTREAM_DIR="$SKILL_DIR/references/upstream"
SKILL_FILE="$UPSTREAM_DIR/upstream-skill.md"
MACOS_FILE="$UPSTREAM_DIR/references/macos.md"
LICENSE_FILE="$UPSTREAM_DIR/LICENSE"
SOURCE_FILE="$UPSTREAM_DIR/SOURCE.md"
CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}/mole-skill"
DIFF_DIR="$CACHE_DIR/last-diff"
REPO="tw93/Mole"
BRANCH="main"
RAW_BASE="https://raw.githubusercontent.com/tw93/Mole"
DEFAULT_STALE_DAYS=7
CLEANUP_DIR=""
DEST_TMP_DIR=""
BACKUP_DIR=""
INSTALL_STARTED=0
INSTALL_COMMITTED=0
KEEP_STAGING=0
CHANGED=0
LICENSE_CHANGED=0

restore_one() {
    local dest=$1 backup=$2
    if [[ -f "$backup" ]]; then
        cp "$backup" "$dest" 2> /dev/null || return 1
    else
        /bin/rm -f -- "$dest" 2> /dev/null || return 1
    fi
}

restore_snapshot() {
    local failed=0
    [[ $INSTALL_STARTED -eq 1 && $INSTALL_COMMITTED -eq 0 ]] || return 0
    restore_one "$SKILL_FILE" "$BACKUP_DIR/upstream-skill.md" || failed=1
    restore_one "$MACOS_FILE" "$BACKUP_DIR/macos.md" || failed=1
    restore_one "$LICENSE_FILE" "$BACKUP_DIR/LICENSE" || failed=1
    restore_one "$SOURCE_FILE" "$BACKUP_DIR/SOURCE.md" || failed=1
    INSTALL_STARTED=0
    if [[ $failed -eq 1 ]]; then
        KEEP_STAGING=1
        printf 'upstream: restore failed; backup kept at %s\n' "$DEST_TMP_DIR" >&2
    fi
    return 0
}

cleanup() {
    restore_snapshot || true
    # Script-owned temp and staging dirs are not user data. Use the real rm so
    # cleaning them does not feed this machine's Trash shim.
    [[ -z "$CLEANUP_DIR" ]] || /bin/rm -rf -- "$CLEANUP_DIR"
    if [[ $KEEP_STAGING -eq 0 && -n "$DEST_TMP_DIR" ]]; then
        /bin/rm -rf -- "$DEST_TMP_DIR"
    fi
    return 0
}
trap cleanup EXIT

die() {
    printf 'upstream: %s\n' "$*" >&2
    exit 2
}

usage() {
    cat <<'EOF'
Usage:
  upstream.sh check [--if-stale DAYS] [--force]
  upstream.sh update --yes [--commit SHA] [--accept-license-change]
  upstream.sh status

check compares the tracked snapshot with the latest Mole main branch.
Exit codes: 0 up to date or cached, 10 upstream changed, 11 local snapshot
missing/drifted, 2 check failed or manual review required.

update replaces references/upstream/ with a snapshot and never touches the local
SKILL.md. It requires --yes. Pass --commit with the full SHA printed by check to
install exactly the reviewed commit. A changed license refuses unless
--accept-license-change is also passed.
EOF
}

short_hash() {
    printf '%s\n' "$1" | cut -c1-12
}

format_epoch() {
    date -r "$1" '+%Y-%m-%d %H:%M' 2> /dev/null ||
        date -d "@$1" '+%Y-%m-%d %H:%M' 2> /dev/null ||
        printf '%s' "$1"
}

hash_string() {
    if command -v shasum > /dev/null 2>&1; then
        shasum -a 256
    elif command -v sha256sum > /dev/null 2>&1; then
        sha256sum
    else
        cksum
    fi
}

cache_file() {
    local key
    key=$(printf '%s' "$SKILL_DIR" | hash_string | cut -c1-16)
    printf '%s/last-check-%s\n' "$CACHE_DIR" "$key"
}

run_with_alarm() {
    local seconds=$1
    shift
    if [[ -x /usr/bin/perl ]]; then
        /usr/bin/perl -e 'alarm shift; exec @ARGV' "$seconds" "$@"
    else
        "$@"
    fi
}

require_tools() {
    command -v git > /dev/null 2>&1 || die 'git is required'
    command -v curl > /dev/null 2>&1 || die 'curl is required'
}

latest_commit() {
    local output commit
    output=$(run_with_alarm 15 env GIT_TERMINAL_PROMPT=0 \
        GIT_HTTP_LOW_SPEED_LIMIT=1 GIT_HTTP_LOW_SPEED_TIME=10 \
        git ls-remote --heads "https://github.com/$REPO.git" "$BRANCH" \
        2> /dev/null || true)
    commit=$(printf '%s\n' "$output" | awk 'NR == 1 { print $1 }')
    [[ "$commit" =~ ^[0-9a-f]{40}$ ]] || return 1
    printf '%s\n' "$commit"
}

pinned_commit() {
    [[ -f "$SOURCE_FILE" ]] || return 1
    local commit
    commit=$(sed -n -e 's/^commit: //p' -e 's/^- commit: //p' "$SOURCE_FILE" |
        head -n 1 | tr -d '[:space:]')
    [[ "$commit" =~ ^[0-9a-f]{40}$ ]] || return 1
    printf '%s\n' "$commit"
}

validate_snapshot() {
    local source_version local_version expected_sha actual_sha
    [[ -f "$SKILL_FILE" && -f "$MACOS_FILE" && -f "$LICENSE_FILE" &&
        -f "$SOURCE_FILE" ]] || return 1
    grep -qx 'name: mole' "$SKILL_FILE" || return 1
    [[ -s "$MACOS_FILE" && -s "$LICENSE_FILE" ]] || return 1
    grep -Fqx -- '- repository: https://github.com/tw93/Mole' "$SOURCE_FILE" ||
        return 1
    grep -Fqx -- '- branch: main' "$SOURCE_FILE" || return 1
    pinned_commit > /dev/null || return 1
    source_version=$(sed -n -e 's/^upstream_skill_reference: //p' \
        -e 's/^- upstream_skill_reference: //p' "$SOURCE_FILE" | head -n 1)
    local_version=$(sed -n 's/.*Written against Mole \([0-9][0-9.]*\).*/\1/p' \
        "$MACOS_FILE" | head -n 1)
    local_version=${local_version%.}
    [[ "$source_version" == "${local_version:-unknown}" ]] || return 1
    expected_sha=$(sed -n -e 's/^content_sha256: //p' \
        -e 's/^- content_sha256: //p' "$SOURCE_FILE" | head -n 1)
    [[ "$expected_sha" =~ ^[0-9a-f]{64}$ ]] || return 1
    actual_sha=$(content_digest "$SKILL_FILE" "$MACOS_FILE" "$LICENSE_FILE")
    [[ "$actual_sha" == "$expected_sha" ]] || return 1
}

snapshot_digest() {
    cat "$SKILL_FILE" "$MACOS_FILE" "$LICENSE_FILE" "$SOURCE_FILE" 2> /dev/null |
        hash_string | awk '{print $1; exit}'
}

content_digest() {
    cat "$1" "$2" "$3" 2> /dev/null | hash_string | awk '{print $1; exit}'
}

cache_is_fresh() {
    local days=$1 pinned=$2 digest=$3 file checked cached_commit cached_digest now age
    file=$(cache_file)
    [[ -f "$file" ]] || return 1
    read -r checked cached_commit cached_digest < "$file" || return 1
    [[ "$checked" =~ ^[0-9]+$ ]] || return 1
    [[ -n "$pinned" && "$cached_commit" == "$pinned" ]] || return 1
    [[ -n "$digest" && "$cached_digest" == "$digest" ]] || return 1
    now=$(date +%s)
    [[ "$checked" -le "$now" ]] || return 1
    age=$(((now - checked) / 86400))
    [[ "$age" -lt "$days" ]]
}

write_cache() {
    local pinned=$1 digest=$2 file dir
    [[ -n "$pinned" && -n "$digest" ]] || return 0
    file=$(cache_file)
    dir=$(dirname "$file")
    mkdir -p "$dir" 2> /dev/null || return 0
    printf '%s %s %s\n' "$(date +%s)" "$pinned" "$digest" \
        > "$file" 2> /dev/null || return 0
    return 0
}

fetch_file() {
    local url=$1 output=$2 label=$3
    curl -fsSL --connect-timeout 5 --max-time 30 "$url" -o "$output" ||
        die "failed to fetch $label"
}

license_looks_gpl() {
    grep -q 'GNU GENERAL PUBLIC LICENSE' "$1"
}

validate_download() {
    local dir=$1 ref refs
    grep -qx 'name: mole' "$dir/upstream-skill.md" ||
        die 'upstream SKILL.md does not look like the Mole skill'
    [[ -s "$dir/macos.md" ]] || die 'upstream macOS reference is empty'
    refs=$(grep -oE 'references/[A-Za-z0-9._/-]+\.md' "$dir/upstream-skill.md" |
        sort -u)
    while IFS= read -r ref; do
        [[ -z "$ref" ]] && continue
        [[ "$ref" == "references/windows.md" ]] && continue
        [[ -f "$dir/$(basename "$ref")" ]] ||
            die "upstream SKILL.md references $ref, which this snapshot does not track; extend scripts/upstream.sh before updating"
    done <<< "$refs"
}

download_snapshot() {
    local commit=$1 dir=$2
    mkdir -p "$dir"
    fetch_file "$RAW_BASE/$commit/skills/mole/SKILL.md" \
        "$dir/upstream-skill.md" 'skills/mole/SKILL.md'
    fetch_file "$RAW_BASE/$commit/skills/mole/references/macos.md" \
        "$dir/macos.md" 'skills/mole/references/macos.md'
    validate_download "$dir"
}

download_license() {
    local commit=$1 dir=$2
    fetch_file "$RAW_BASE/$commit/LICENSE" "$dir/LICENSE" 'LICENSE'
}

diff_one() {
    local local_file=$1 new_file=$2 label=$3 diff_file=$4 added removed
    if [[ ! -f "$local_file" ]]; then
        CHANGED=1
        printf '%s: missing locally\n' "$label"
        return 0
    fi
    if cmp -s "$local_file" "$new_file"; then
        printf '%s: unchanged\n' "$label"
        return 0
    fi
    CHANGED=1
    diff -u "$local_file" "$new_file" > "$diff_file" || true
    added=$(awk '/^\+/ && !/^\+\+\+ /{a++} END{print a+0}' "$diff_file")
    removed=$(awk '/^-/ && !/^--- /{d++} END{print d+0}' "$diff_file")
    printf '%s: changed (upstream +%s/-%s lines vs local)\n' \
        "$label" "$added" "$removed"
    printf '%s\n' "--- diff: $label ---"
    if [[ -d "$DIFF_DIR" ]]; then
        cp "$diff_file" "$DIFF_DIR/$(basename "$diff_file")" 2> /dev/null || true
        printf 'full diff: %s\n' "$DIFF_DIR/$(basename "$diff_file")"
    fi
    cat "$diff_file"
}

diff_license() {
    local new_file=$1 diff_file
    if [[ ! -f "$LICENSE_FILE" ]]; then
        CHANGED=1
        printf 'LICENSE: missing locally\n'
        return 0
    fi
    if cmp -s "$LICENSE_FILE" "$new_file"; then
        printf 'LICENSE: unchanged\n'
        return 0
    fi
    LICENSE_CHANGED=1
    printf 'LICENSE: changed (manual review required)\n'
    diff_file="$CLEANUP_DIR/license.diff"
    diff -u "$LICENSE_FILE" "$new_file" > "$diff_file" || true
    if [[ -d "$DIFF_DIR" ]]; then
        cp "$diff_file" "$DIFF_DIR/LICENSE.diff" 2> /dev/null || true
        printf 'full diff: %s\n' "$DIFF_DIR/LICENSE.diff"
        sed -n '1,80p' "$diff_file"
        if [[ $(wc -l < "$diff_file") -gt 80 ]]; then
            printf '%s\n' '--- license diff truncated at 80 lines ---'
        fi
    else
        cat "$diff_file"
    fi
}

write_source() {
    local commit=$1 macos_file=$2 content_sha=$3 version fetched
    version=$(sed -n 's/.*Written against Mole \([0-9][0-9.]*\).*/\1/p' "$macos_file" |
        head -n 1)
    version=${version%.}
    fetched=$(date -u '+%Y-%m-%dT%H:%M:%SZ')
    cat > "$DEST_TMP_DIR/SOURCE.md" <<EOF
# Upstream Snapshot

- repository: https://github.com/$REPO
- branch: $BRANCH
- commit: $commit
- fetched_at: $fetched
- upstream_skill_reference: ${version:-unknown}
- content_sha256: $content_sha
- license: see LICENSE (upstream copy)
- files:
  - skills/mole/SKILL.md -> upstream-skill.md
  - skills/mole/references/macos.md -> references/macos.md

Refresh with scripts/upstream.sh update --yes --commit <sha>. Do not edit these
files by hand; they are verbatim upstream copies.
EOF
}

prepare_backup() {
    BACKUP_DIR="$DEST_TMP_DIR/backup"
    mkdir -p "$BACKUP_DIR"
    if [[ -f "$SKILL_FILE" ]]; then
        cp "$SKILL_FILE" "$BACKUP_DIR/upstream-skill.md"
    fi
    if [[ -f "$MACOS_FILE" ]]; then
        cp "$MACOS_FILE" "$BACKUP_DIR/macos.md"
    fi
    if [[ -f "$LICENSE_FILE" ]]; then
        cp "$LICENSE_FILE" "$BACKUP_DIR/LICENSE"
    fi
    if [[ -f "$SOURCE_FILE" ]]; then
        cp "$SOURCE_FILE" "$BACKUP_DIR/SOURCE.md"
    fi
}

warn_stale_update_dirs() {
    local dir
    for dir in "$UPSTREAM_DIR"/.update.*; do
        [[ -d "$dir" ]] || continue
        printf 'upstream: stale staging dir from an interrupted update: %s\n' \
            "$dir" >&2
    done
    return 0
}

cmd_check() {
    local stale_days=$DEFAULT_STALE_DAYS force=0 latest pinned digest cache
    local snapshot_valid=0
    while [[ $# -gt 0 ]]; do
        case "$1" in
            --if-stale)
                [[ $# -ge 2 ]] || die '--if-stale needs a value'
                stale_days=$2
                shift 2
                ;;
            --if-stale=*)
                stale_days=${1#*=}
                shift
                ;;
            --force)
                force=1
                shift
                ;;
            -h | --help)
                usage
                exit 0
                ;;
            *)
                die "unknown check option: $1"
                ;;
        esac
    done
    case "$stale_days" in
        '' | *[!0-9]*) die '--if-stale needs a whole number of days' ;;
    esac

    pinned=$(pinned_commit || true)
    digest=""
    if validate_snapshot; then
        snapshot_valid=1
        digest=$(snapshot_digest)
    else
        printf 'upstream: local snapshot is missing or invalid\n' >&2
    fi
    if [[ $force -eq 0 ]] && cache_is_fresh "$stale_days" "$pinned" "$digest"; then
        cache=$(cache_file)
        printf 'upstream: skipped (last checked %s)\n' \
            "$(format_epoch "$(awk 'NR == 1 { print $1 }' "$cache")")"
        exit 0
    fi

    require_tools
    if ! latest=$(latest_commit); then
        die "could not resolve $REPO/$BRANCH (offline or upstream moved)"
    fi

    CLEANUP_DIR=$(mktemp -d "${TMPDIR:-/tmp}/mole-upstream-check.XXXXXX")
    download_snapshot "$latest" "$CLEANUP_DIR"
    download_license "$latest" "$CLEANUP_DIR"
    if ! license_looks_gpl "$CLEANUP_DIR/LICENSE"; then
        printf 'upstream: LICENSE no longer looks like GPL-3.0; manual review required before updating\n' >&2
        exit 2
    fi

    CHANGED=0
    /bin/rm -rf -- "$DIFF_DIR" 2> /dev/null || true
    mkdir -p "$DIFF_DIR" 2> /dev/null || true
    diff_one "$SKILL_FILE" "$CLEANUP_DIR/upstream-skill.md" \
        'upstream-skill.md' "$CLEANUP_DIR/skill.diff"
    diff_one "$MACOS_FILE" "$CLEANUP_DIR/macos.md" \
        'references/macos.md' "$CLEANUP_DIR/macos.diff"

    if [[ $snapshot_valid -eq 0 ]]; then
        if [[ ! -f "$LICENSE_FILE" ]]; then
            printf 'LICENSE: missing locally\n'
        elif ! cmp -s "$LICENSE_FILE" "$CLEANUP_DIR/LICENSE"; then
            printf 'LICENSE: differs from upstream (local snapshot invalid; restore before judging)\n'
        fi
        printf 'upstream: local snapshot is missing or invalid; restore it with update\n'
        printf 'update-commit: %s\n' "$latest"
        exit 11
    fi

    diff_license "$CLEANUP_DIR/LICENSE"
    if [[ $LICENSE_CHANGED -eq 1 ]]; then
        printf 'upstream: LICENSE changed; manual review required before updating\n' >&2
        exit 2
    fi

    if [[ -z "$pinned" ]]; then
        printf 'upstream: snapshot metadata missing or invalid\n'
        printf 'update-commit: %s\n' "$latest"
        exit 11
    fi
    if [[ $CHANGED -eq 1 ]]; then
        if [[ "$latest" == "$pinned" ]]; then
            printf 'upstream: local snapshot differs from pinned %s\n' \
                "$(short_hash "$latest")"
            printf 'update-commit: %s\n' "$latest"
            exit 11
        fi
        printf 'upstream: update available %s -> %s\n' \
            "$(short_hash "$pinned")" "$(short_hash "$latest")"
        printf 'update-commit: %s\n' "$latest"
        exit 10
    fi

    write_cache "$pinned" "$(snapshot_digest)"
    if [[ "$latest" == "$pinned" ]]; then
        printf 'upstream: up to date (%s)\n' "$(short_hash "$latest")"
    else
        printf 'upstream: commit advanced to %s; skill files unchanged\n' \
            "$(short_hash "$latest")"
    fi
    exit 0
}

cmd_update() {
    local confirmed=0 accept_license_change=0 target=""
    while [[ $# -gt 0 ]]; do
        case "$1" in
            --yes)
                confirmed=1
                shift
                ;;
            --accept-license-change)
                accept_license_change=1
                shift
                ;;
            --commit)
                [[ $# -ge 2 ]] || die '--commit needs a value'
                target=$2
                shift 2
                ;;
            --commit=*)
                target=${1#*=}
                shift
                ;;
            -h | --help)
                usage
                exit 0
                ;;
            *)
                die "unknown update option: $1"
                ;;
        esac
    done
    [[ $confirmed -eq 1 ]] ||
        die 'refusing to update without --yes (run: scripts/upstream.sh update --yes --commit <sha>)'
    if [[ -n "$target" ]]; then
        [[ "$target" =~ ^[0-9a-f]{40}$ ]] ||
            die '--commit must be a full 40-character commit SHA'
    else
        if ! target=$(latest_commit); then
            die "could not resolve $REPO/$BRANCH (offline or upstream moved)"
        fi
    fi

    require_tools
    CLEANUP_DIR=$(mktemp -d "${TMPDIR:-/tmp}/mole-upstream-update.XXXXXX")
    download_snapshot "$target" "$CLEANUP_DIR"
    download_license "$target" "$CLEANUP_DIR"
    license_looks_gpl "$CLEANUP_DIR/LICENSE" ||
        die 'upstream LICENSE is not GPL-3.0; refusing to update'
    if [[ -f "$LICENSE_FILE" ]] && ! cmp -s "$LICENSE_FILE" "$CLEANUP_DIR/LICENSE"; then
        [[ $accept_license_change -eq 1 ]] ||
            die 'upstream LICENSE differs from the current snapshot; review it and rerun with --accept-license-change if intended'
    fi

    mkdir -p "$UPSTREAM_DIR/references"
    warn_stale_update_dirs
    DEST_TMP_DIR=$(mktemp -d "$UPSTREAM_DIR/.update.XXXXXX")
    cp "$CLEANUP_DIR/upstream-skill.md" "$DEST_TMP_DIR/upstream-skill.md"
    cp "$CLEANUP_DIR/macos.md" "$DEST_TMP_DIR/macos.md"
    cp "$CLEANUP_DIR/LICENSE" "$DEST_TMP_DIR/LICENSE"
    content_sha=$(content_digest "$DEST_TMP_DIR/upstream-skill.md" \
        "$DEST_TMP_DIR/macos.md" "$DEST_TMP_DIR/LICENSE")
    write_source "$target" "$DEST_TMP_DIR/macos.md" "$content_sha"
    prepare_backup
    INSTALL_STARTED=1
    mv "$DEST_TMP_DIR/upstream-skill.md" "$SKILL_FILE"
    mv "$DEST_TMP_DIR/macos.md" "$MACOS_FILE"
    mv "$DEST_TMP_DIR/LICENSE" "$LICENSE_FILE"
    mv "$DEST_TMP_DIR/SOURCE.md" "$SOURCE_FILE"
    validate_snapshot || die 'snapshot invalid after update'
    INSTALL_COMMITTED=1
    write_cache "$target" "$(snapshot_digest)"
    printf 'upstream: snapshot updated to %s\n' "$(short_hash "$target")"
    printf 'next: run ./check repo\n'
}

cmd_status() {
    local pinned version digest
    validate_snapshot || die 'snapshot missing or invalid; run update --yes'
    pinned=$(pinned_commit)
    version=$(sed -n -e 's/^upstream_skill_reference: //p' \
        -e 's/^- upstream_skill_reference: //p' "$SOURCE_FILE" | head -n 1)
    digest=$(snapshot_digest)
    printf 'snapshot commit: %s\n' "$pinned"
    printf 'upstream reference: %s\n' "${version:-unknown}"
    printf 'snapshot digest: %s\n' "$(printf '%s' "$digest" | cut -c1-16)"
    printf 'snapshot dir: %s\n' "$UPSTREAM_DIR"
}

main() {
    [[ $# -gt 0 ]] || {
        usage
        exit 1
    }
    local command=$1
    shift
    case "$command" in
        check) cmd_check "$@" ;;
        update) cmd_update "$@" ;;
        status) cmd_status "$@" ;;
        -h | --help) usage ;;
        *)
            usage >&2
            exit 1
            ;;
    esac
}

main "$@"
