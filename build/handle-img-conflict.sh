#!/bin/bash
set -Eeuo pipefail
source "$(dirname -- "$0")/common.sh"

IMAGE="$ARTIFACTS/4TW-OS_RELEASE.img"
WORK_MARKERS=(
    "$WORK/verified.ok"
    "$WORK/verified-image.sha256"
    "$WORK/verified-source.sha256"
    "$WORK/release.ok"
)
ASSOCIATED=(
    "$ARTIFACTS/4TW-OS_RELEASE.img.sha256"
    "$ARTIFACTS/4TW-OS_RELEASE.img.zst"
    "$ARTIFACTS/4TW-OS_RELEASE.img.zst.sha256"
    "$ARTIFACTS/4TW-OS_RELEASE.img.zst.source.sha256"
    "$ARTIFACTS/4TW-OS_RELEASE.img.zst.partial"
    "$ARTIFACTS/RELEASE.txt"
)

usage() {
    echo 'Usage: handle-img-conflict.sh --archive | --delete' >&2
    exit 2
}

validate_target() {
    local path attached
    [[ -f "$IMAGE" && ! -L "$IMAGE" ]] || {
        echo 'The conflicting IMG is absent or is not a safe regular file.' >&2
        return 20
    }
    attached=$(losetup -j "$IMAGE") || {
        echo 'The conflicting IMG attachment state could not be checked; no file was changed.' >&2
        return 20
    }
    if [[ -n $attached ]]; then
        echo 'The conflicting IMG is still attached to a loop device; no file was changed.' >&2
        return 20
    fi
    for path in "${ASSOCIATED[@]}" "${WORK_MARKERS[@]}"; do
        [[ ! -e "$path" || (-f "$path" && ! -L "$path") ]] || {
            echo "An associated release path is not a safe regular file: $path" >&2
            return 20
        }
    done
}

archive_target() {
    local timestamp previous archived path name
    timestamp=$(date -u +%Y-%m-%d-%H%M%S)
    previous="$ARTIFACTS/previous"
    archived="$previous/4TW-OS_RELEASE-$timestamp.img"
    [[ "$previous" == "$ARTIFACTS/previous" && "$previous" != / ]] || return 20
    mkdir -p -- "$previous"
    for path in "$archived" "$archived.sha256" \
            "$previous/4TW-OS_RELEASE-$timestamp.img.zst" \
            "$previous/4TW-OS_RELEASE-$timestamp.img.zst.sha256" \
            "$previous/4TW-OS_RELEASE-$timestamp.img.zst.source.sha256" \
            "$previous/4TW-OS_RELEASE-$timestamp.img.zst.partial" \
            "$previous/4TW-OS_RELEASE-$timestamp-RELEASE.txt"; do
        [[ ! -e "$path" ]] || {
            echo 'An archive with the same timestamp already exists; no file was changed.' >&2
            return 20
        }
    done
    mv -- "$IMAGE" "$archived"
    sha256sum "$archived" | sed "s#  .*#  ${archived##*/}#" > "$archived.sha256"
    for path in "${ASSOCIATED[@]}"; do
        [[ -e "$path" ]] || continue
        name=${path##*/}
        case "$name" in
            4TW-OS_RELEASE.img.sha256) rm -f -- "$path" ;;
            4TW-OS_RELEASE.img.zst)
                mv -- "$path" "$previous/4TW-OS_RELEASE-$timestamp.img.zst"
                sha256sum "$previous/4TW-OS_RELEASE-$timestamp.img.zst" |
                    sed "s#  .*#  4TW-OS_RELEASE-$timestamp.img.zst#" \
                        > "$previous/4TW-OS_RELEASE-$timestamp.img.zst.sha256"
                ;;
            4TW-OS_RELEASE.img.zst.sha256) rm -f -- "$path" ;;
            4TW-OS_RELEASE.img.zst.source.sha256) mv -- "$path" "$previous/4TW-OS_RELEASE-$timestamp.img.zst.source.sha256" ;;
            4TW-OS_RELEASE.img.zst.partial) mv -- "$path" "$previous/4TW-OS_RELEASE-$timestamp.img.zst.partial" ;;
            RELEASE.txt) mv -- "$path" "$previous/4TW-OS_RELEASE-$timestamp-RELEASE.txt" ;;
        esac
    done
    rm -f -- "${WORK_MARKERS[@]}"
    sync
    echo "Archived the existing Release IMG as: $archived"
}

delete_target() {
    rm -f -- "$IMAGE" "${ASSOCIATED[@]}" "${WORK_MARKERS[@]}"
    sync
    echo 'Deleted only the conflicting 4TW-OS Release IMG and its associated release files.'
}

main() {
    [[ $# == 1 ]] || usage
    exec 9>"$WORK/build.lock"
    flock -n 9 || { echo 'Another 4TW-OS build is running; no file was changed.' >&2; exit 20; }
    validate_target || exit $?
    case "$1" in
        --archive) archive_target ;;
        --delete) delete_target ;;
        *) usage ;;
    esac
}

main "$@"
