#!/usr/bin/env bash
set -euo pipefail
. "$(dirname -- "$0")/common.sh"

if [[ ! -e "$source_dir" ]]; then
    git clone --branch "$tag" --depth 1 https://github.com/openwrt/openwrt.git "$source_dir"
fi
cd "$source_dir"
[[ $(git rev-parse HEAD) == "$revision" ]] || {
    echo "Source HEAD must match $tag at $revision: $source_dir" >&2
    exit 1
}
python3 "$repo/scripts/port-split.py" "$source_dir"
