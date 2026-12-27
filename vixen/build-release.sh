#!/usr/bin/env bash
set -euo pipefail
recipe=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
if [[ $# -lt 1 || $# -gt 3 ]]; then
    echo 'Usage: bash vixen/build-release.sh VERSION [INPUT_DIRECTORY] [OUTPUT_DIRECTORY]' >&2
    exit 2
fi
python3 "$recipe/build_package.py" check-lock "$1"
exec python3 "$recipe/build_package.py" release "$1" "${2:-$recipe/../inputs}" "${3:-$recipe/../dist}"
