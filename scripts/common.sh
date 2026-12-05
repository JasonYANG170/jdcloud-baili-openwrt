#!/usr/bin/env bash

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
channel=${1:?Select 24.10 or stable}
case "$channel" in
    24.10|stable) ;;
    *) echo "Unknown channel: $channel" >&2; exit 2 ;;
esac
read -r selected tag revision < <(awk -v selected="$channel" '$1 == selected' "$repo/versions.tsv")
workdir=${2:-"${XDG_CACHE_HOME:-$HOME/.cache}/baili-openwrt"}
mkdir -p "$workdir"
workdir=$(cd "$workdir" && pwd)
source_dir="$workdir/$tag"
output_dir="$repo/out/$tag"
case "$source_dir" in
    *[[:space:]]*) echo "OpenWrt build path must have no whitespace: $source_dir" >&2; exit 2 ;;
esac
