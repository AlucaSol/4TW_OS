#!/bin/bash
set -Eeuo pipefail
SOURCE=$(cd -- "$(dirname -- "$0")/.." && pwd -P)
TEST_ROOT=$(mktemp -d /tmp/4tw-img-conflict-test.XXXXXX)
case "$TEST_ROOT" in
    /tmp/4tw-img-conflict-test.*) ;;
    *) echo 'Unsafe test directory.' >&2; exit 1 ;;
esac
trap 'rm -rf -- "$TEST_ROOT"' EXIT

mkdir -p "$TEST_ROOT/build" "$TEST_ROOT/artifacts"
cp -- "$SOURCE/build/common.sh" "$SOURCE/build/handle-img-conflict.sh" "$TEST_ROOT/build/"

printf 'mock unverified raw image\n' > "$TEST_ROOT/artifacts/4TW-OS_RELEASE.img"
printf 'stale checksum\n' > "$TEST_ROOT/artifacts/4TW-OS_RELEASE.img.sha256"
printf 'mock compressed release\n' > "$TEST_ROOT/artifacts/4TW-OS_RELEASE.img.zst"
bash "$TEST_ROOT/build/handle-img-conflict.sh" --archive >/dev/null
[[ ! -e "$TEST_ROOT/artifacts/4TW-OS_RELEASE.img" ]]
archived=$(find "$TEST_ROOT/artifacts/previous" -maxdepth 1 -type f \
    -name '4TW-OS_RELEASE-*.img' -print -quit)
[[ -n "$archived" && -f "$archived.sha256" ]]
(cd "${archived%/*}" && sha256sum --check "${archived##*/}.sha256") >/dev/null
[[ -n $(find "$TEST_ROOT/artifacts/previous" -maxdepth 1 -type f \
    -name '4TW-OS_RELEASE-*.img.zst' -print -quit) ]]

printf 'second mock raw image\n' > "$TEST_ROOT/artifacts/4TW-OS_RELEASE.img"
printf 'second mock release\n' > "$TEST_ROOT/artifacts/4TW-OS_RELEASE.img.zst"
bash "$TEST_ROOT/build/handle-img-conflict.sh" --delete >/dev/null
[[ ! -e "$TEST_ROOT/artifacts/4TW-OS_RELEASE.img" \
    && ! -e "$TEST_ROOT/artifacts/4TW-OS_RELEASE.img.zst" ]]

ln -s /etc/passwd "$TEST_ROOT/artifacts/4TW-OS_RELEASE.img"
if bash "$TEST_ROOT/build/handle-img-conflict.sh" --delete >/dev/null 2>&1; then
    echo 'The conflict helper accepted a symlink IMG.' >&2
    exit 1
fi
[[ -L "$TEST_ROOT/artifacts/4TW-OS_RELEASE.img" && -f /etc/passwd ]]

echo 'IMG conflict tests passed: archive, delete, unsafe-path refusal'
