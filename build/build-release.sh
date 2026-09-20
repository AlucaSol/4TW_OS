#!/bin/bash
set -Eeuo pipefail
source "$(dirname -- "$0")/common.sh"

bash "$PROJECT/build/build-all.sh"
printf '\n[5/6] Compressing release with Zstandard\n'
printf '[%s] START [5/6] Compressing release with Zstandard\n' \
    "$(date -u +%Y-%m-%dT%H:%M:%SZ)" >> "$ARTIFACTS/compress-release.log"
if ! bash "$PROJECT/build/compress-release.sh" 2>&1 | tee -a "$ARTIFACTS/compress-release.log"; then
    printf '[%s] FAILED [5/6] Compressing release with Zstandard\n' \
        "$(date -u +%Y-%m-%dT%H:%M:%SZ)" >> "$ARTIFACTS/compress-release.log"
    echo '4TW-OS release compression or validation failed.' >&2
    echo "Detailed log: $ARTIFACTS/compress-release.log" >&2
    exit 1
fi
printf '[%s] OK [5/6] Compressing release with Zstandard\n' \
    "$(date -u +%Y-%m-%dT%H:%M:%SZ)" >> "$ARTIFACTS/compress-release.log"
echo 'The five native Release stages completed successfully; Windows export is the final stage.'
