# OpenWrt sources this file from platform.sh.
jdcloud_split_layout() {
    # Only accept the exact eMMC layout observed on the split-layout RE-CP-03.
    # Both partitions must be found by label on the same local eMMC.
    local part expected start sectors path
    [ ! -b "$(find_mmc_part production mmcblk0)" ] || return 1
    for part in kernel rootfs; do
        case "$part" in
            kernel) expected="131072 131072" ;;
            rootfs) expected="262144 1228800" ;;
        esac
        path="$(find_mmc_part "$part" mmcblk0)"
        [ -b "$path" ] || return 1
        read -r start < "/sys/class/block/${path##*/}/start" || return 1
        read -r sectors < "/sys/class/block/${path##*/}/size" || return 1
        [ "$start $sectors" = "$expected" ] || return 1
    done
}

jdcloud_split_check() {
    [ "$#" -eq 1 ] || return 1
    jdcloud_split_layout || {
        echo 'Unexpected RE-CP-03 split eMMC layout.' >&2
        return 1
    }
    local dir='sysupgrade-jdcloud_re-cp-03-split'
    # Check type and require both members. Layout and image ID are independently checked.
    tar -tf "$1" "$dir/kernel" "$dir/root" >/dev/null 2>&1 || {
        echo 'Expected the split eMMC sysupgrade tar, containing kernel and root.' >&2
        return 1
    }
}

jdcloud_split_upgrade() {
    jdcloud_split_check "$@" || return 1
    CI_ROOTDEV=mmcblk0
    CI_KERNPART=kernel
    CI_ROOTPART=rootfs
    CI_DATAPART=
    emmc_do_upgrade "$1"
}
