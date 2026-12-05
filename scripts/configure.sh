#!/usr/bin/env bash
set -euo pipefail
. "$(dirname -- "$0")/common.sh"

bash "$repo/scripts/prepare.sh" "$channel" "$workdir"
cd "$source_dir"
# Use the exact feed commits published with the corresponding release.
cp "$repo/profiles/feeds-$channel.conf" feeds.conf
./scripts/feeds update -a

# Install the selected recipes and their dependencies. Importing every unrelated
# recipe introduces feed-wide Kconfig conflicts on some releases.
./scripts/feeds uninstall -a
./scripts/feeds install luci adguardhome smartdns luci-app-smartdns \
    luci-app-nlbwmon luci-app-wol luci-app-ddns xray-core curl htop iperf3 mtr-nojson bind-dig

{
    printf '%s\n' 'CONFIG_TARGET_mediatek=y' 'CONFIG_TARGET_mediatek_filogic=y' \
        'CONFIG_TARGET_mediatek_filogic_DEVICE_jdcloud_re-cp-03-split=y' \
        'CONFIG_TARGET_ROOTFS_SQUASHFS=y' 'CONFIG_TARGET_ROOTFS_INITRAMFS=y' \
        '# CONFIG_PACKAGE_dnsmasq is not set' 'CONFIG_LUCI_LANG_zh_Hans=y'
    awk '/^[a-zA-Z0-9]/{print "CONFIG_PACKAGE_" $1 "=y"}' "$repo/profiles/packages.txt"
} > .config
make defconfig
grep -Fx 'CONFIG_TARGET_mediatek_filogic_DEVICE_jdcloud_re-cp-03-split=y' .config
grep -Fx 'CONFIG_TARGET_ROOTFS_INITRAMFS=y' .config
while read -r pkg; do
    if ! grep -Fxq "CONFIG_PACKAGE_$pkg=y" .config; then
        echo "Kconfig did not select required package: $pkg" >&2
        exit 1
    fi
done < <(awk '/^[a-zA-Z0-9]/{print $1}' "$repo/profiles/packages.txt")
if grep -Fxq 'CONFIG_PACKAGE_dnsmasq=y' .config; then
    echo 'dnsmasq conflicts with dnsmasq-full' >&2
    exit 1
fi
