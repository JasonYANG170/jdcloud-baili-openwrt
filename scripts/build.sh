#!/usr/bin/env bash
set -euo pipefail
. "$(dirname -- "$0")/common.sh"
if [[ $(id -u) == 0 ]]; then
    echo 'Build as an ordinary Linux user.' >&2
    exit 2
fi

bash "$repo/scripts/configure.sh" "$channel" "$workdir"
cd "$source_dir"
jobs=${JOBS:-$(nproc)}
make -j"$jobs" download V=s
make -j"$jobs" V=s

target=bin/targets/mediatek/filogic
shopt -s nullglob
images=("$target"/*-jdcloud_re-cp-03-split-squashfs-sysupgrade.bin)
[[ ${#images[@]} == 1 ]] || { echo "Expected exactly one split-layout SquashFS image" >&2; exit 1; }
image=${images[0]}
recoveries=("$target"/*-jdcloud_re-cp-03-split-initramfs-recovery.itb)
[[ ${#recoveries[@]} == 1 ]] || { echo "Expected exactly one split-layout recovery FIT" >&2; exit 1; }
recovery=${recoveries[0]}
mkdir -p "$output_dir"
tmp=$(mktemp -d "$output_dir/.build.XXXXXXXX")
trap 'cd /; rm -rf -- "$tmp"' EXIT
fwtool=staging_dir/host/bin/fwtool
"$fwtool" -i "$tmp/image-metadata.json" "$image"
python3 "$repo/scripts/check-image.py" "$image" "$tmp/image-metadata.json"
staging_dir/host/bin/mkimage -l "$recovery" > "$tmp/recovery-info.txt"
cp "$image" "$recovery" "$target"/{version.buildinfo,feeds.buildinfo,config.buildinfo,profiles.json} "$tmp/"
cp "$target"/*.manifest "$tmp/"
(
    cd "$tmp"
    sha256sum -- * > SHA256SUMS
)
mv -f -- "$tmp"/* "$output_dir/"
printf '\nVerified build output: %s\n' "$output_dir"
