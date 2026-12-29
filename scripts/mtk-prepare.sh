#!/usr/bin/env bash
set -euo pipefail
repo=$(cd "$(dirname "$0")/.." && pwd)
src=${1:?Specify a new source directory}
layout=${2:?Specify split or production}
case "$layout" in
    split) profile=jdcloud_re-cp-03-legacy; partsize=512 ;;
    production) profile=jdcloud_re-cp-03; partsize=224 ;;
    *) echo "Invalid layout" >&2; exit 2 ;;
esac
ver=130415699a8ae9e885f3dcdf637d9a464b251067
fetch() {
    local url=$1 sha=$2 dest=$3
    git init -q "$dest"
    git -C "$dest" remote add origin "$url"
    for n in 1 2 3; do
        if git -C "$dest" fetch --no-tags --depth 1 origin "$sha"; then break; fi
        sleep "$((n*4))"
    done
    git -C "$dest" checkout -q --detach "$sha"
    test "$(git -C "$dest" rev-parse HEAD)" = "$sha"
}
test ! -e "$src"
fetch https://github.com/padavanonly/immortalwrt-mt798x-mtwifi.git "$ver" "$src"
cd "$src"
python3 "$repo/scripts/mtk-port.py" "$src" "$layout"
install -Dm644 "$repo/scripts/mtk-caldata.sh" files/lib/preinit/90_baili_caldata
sh -n files/lib/preinit/90_baili_caldata
python3 "$repo/scripts/mtk-tests.py" "$src" "$layout"
luac -p package/mtk/applications/mtwifi-cfg/files/mtwifi-cfg/mtwifi_cfg
sh -n target/linux/mediatek/filogic/base-files/etc/board.d/02_network
sh -n target/linux/mediatek/filogic/base-files/lib/upgrade/platform.sh
cp "$repo/profiles/mtk-feeds.conf" feeds.conf
while read -r kind feed url; do
    fetch "${url%^*}" "${url#*^}" "feeds/$feed"
done <feeds.conf
fetch https://github.com/Openwrt-Passwall/openwrt-passwall.git e32f9c4320fb316afb6c32cef9b5882f667a67f1 "$src/tmp-passwall"
mv feeds/luci/applications/luci-app-passwall "$src/tmp-passwall/old-feed-pw"
mv tmp-passwall/luci-app-passwall feeds/luci/applications/
python3 "$repo/scripts/mtk-apps.py" "$src"
python3 "$repo/scripts/mtk-binaries.py" "$src"
# These unrequested optional recipes generate self-referential Kconfig symbols in this snapshot.
mkdir -p tmp-unselected
for path in packages/net/{dnsdist,snort3,knot-resolver,openappid} luci/applications/luci-app-weechat; do
    mv "feeds/$path" tmp-unselected/
done
./scripts/feeds update -i
./scripts/feeds install -a
cat "$repo/profiles/mtk-packages.txt" baili-extra.list | awk '/^[a-zA-Z0-9]/{print $1}' | sort -u > requested.list
cat > .config <<'CONFIG'
CONFIG_TARGET_mediatek=y
CONFIG_TARGET_mediatek_filogic=y
CONFIG_TARGET_ROOTFS_SQUASHFS=y
CONFIG_LUCI_LANG_zh_Hans=y
CONFIG_CCACHE=y
CONFIG_DEVEL=y
CONFIG_KERNEL_BUILD_DOMAIN="local"
CONFIG_KERNEL_BUILD_USER="builder"
# CONFIG_PACKAGE_dnsmasq is not set
# CONFIG_PACKAGE_ip-tiny is not set
# CONFIG_PACKAGE_nftables-nojson is not set
# CONFIG_PACKAGE_luci-app-passwall_Iptables_Transparent_Proxy is not set
CONFIG_PACKAGE_luci-app-passwall_Nftables_Transparent_Proxy=y
CONFIG_PACKAGE_luci-app-passwall_INCLUDE_Hysteria=y
CONFIG_PACKAGE_luci-app-passwall_INCLUDE_Xray=y
CONFIG_PACKAGE_luci-app-passwall_INCLUDE_SmartDNS=y
CONFIG_PACKAGE_luci-app-passwall_INCLUDE_SingBox=y
CONFIG_PACKAGE_luci-app-passwall_INCLUDE_V2ray_Geodata=y
CONFIG_PACKAGE_luci-app-passwall_INCLUDE_Geoview=y
# CONFIG_PACKAGE_luci-app-passwall_INCLUDE_Haproxy is not set
# CONFIG_PACKAGE_luci-app-passwall_INCLUDE_NaiveProxy is not set
# CONFIG_PACKAGE_luci-app-passwall_INCLUDE_Shadowsocks_Rust_Client is not set
# CONFIG_PACKAGE_luci-app-passwall_INCLUDE_Shadowsocks_Rust_Server is not set
# CONFIG_PACKAGE_luci-app-passwall_INCLUDE_ShadowsocksR_Libev_Client is not set
# CONFIG_PACKAGE_luci-app-passwall_INCLUDE_ShadowsocksR_Libev_Server is not set
# CONFIG_PACKAGE_luci-app-passwall_INCLUDE_Shadow_TLS is not set
# CONFIG_PACKAGE_luci-app-passwall_INCLUDE_Simple_Obfs is not set
# CONFIG_PACKAGE_luci-app-passwall_INCLUDE_V2ray_Plugin is not set
# CONFIG_PACKAGE_luci-app-passwall_INCLUDE_Xray_Plugin is not set
CONFIG
printf 'CONFIG_TARGET_mediatek_filogic_DEVICE_%s=y\nCONFIG_TARGET_ROOTFS_PARTSIZE=%s\n' "$profile" "$partsize" >>.config
if [ "$layout" = split ]; then
    printf 'CONFIG_TARGET_ROOTFS_INITRAMFS=y\nCONFIG_TARGET_ROOTFS_INITRAMFS_SEPARATE=y\n' >>.config
else
    printf '# CONFIG_TARGET_ROOTFS_INITRAMFS is not set\n' >>.config
fi
awk '{print "CONFIG_PACKAGE_" $1 "=y"}' requested.list >>.config
make defconfig
sh mtwifi_config/import-mtwifi-config.sh mt7986
for item in "TARGET_mediatek_filogic_DEVICE_$profile" LINUX_6_12 MTK_CHIP_MT7986 MTK_MUMIMO_SUPPORT MTK_DOT11_HE_AX TARGET_ROOTFS_SQUASHFS; do
    grep -Fx "CONFIG_$item=y" .config || { echo "::error::Missing CONFIG_$item"; exit 1; }
done
grep -Fx "CONFIG_TARGET_ROOTFS_PARTSIZE=$partsize" .config
if [ "$layout" = split ]; then
    grep -Fx 'CONFIG_TARGET_ROOTFS_INITRAMFS_SEPARATE=y' .config
fi
grep -Fx 'CONFIG_MTK_WIFI_SKU_TYPE="AX6000"' .config
if grep -Eq '^CONFIG_PACKAGE_(kmod-mt76-core|kmod-mt7915e|dnsmasq)=[ym]$' .config; then exit 1; fi
sed -n 's/^CONFIG_PACKAGE_\(.*\)=y$/\1/p' .config | sort -u > selected.list
comm -23 requested.list selected.list > omitted.list
while read -r pkg; do echo "::warning::Kconfig did not select $pkg"; done <omitted.list
for pkg in kmod-mt_wifi kmod-warp wifi-dats mtwifi-cfg luci-app-mtwifi-cfg dnsmasq-full luci-app-smartdns smartdns adguardhome luci-app-adguardhome luci-app-passwall luci-app-openclash luci-app-homeproxy xray-core hysteria sing-box luci-app-wechatpush luci-app-nlbwmon luci-app-ttyd; do
    grep -Fx "$pkg" selected.list || { echo "::error::Missing essential $pkg"; exit 1; }
done
./scripts/diffconfig.sh > baili.diffconfig
test -s baili.diffconfig
du -sh .; df -h .
