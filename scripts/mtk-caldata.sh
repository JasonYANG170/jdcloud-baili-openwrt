# Source from /lib/preinit. Only the local router can supply its calibration.
# These boards have no "factory" MTD. Read the eMMC partition, never write it.
baili_stage_eeprom() {
	local out="$1" dev="$2" part="$3" first mac tmp
	[ -d "$part" ] && grep -qx 'PARTNAME=factory' "$part/uevent" || return 1
	[ "$(cat "$part/start")" = 9216 ] && [ "$(cat "$part/size")" = 4096 ] || return 1
	[ ! -L "$out" ] || return 1
	tmp=$(mktemp "$out.tmp.XXXXXX") || return 1
	if ! dd if="$dev" of="$tmp" bs=4096 count=1 2>/dev/null || [ "$(wc -c < "$tmp")" -ne 4096 ]; then
		rm -f "$tmp"
		return 1
	fi
	first=$(hexdump -v -n 2 -e '2/1 "%02x"' "$tmp")
	mac=$(hexdump -v -n 6 -s 4 -e '6/1 "%02x"' "$tmp")
	case "$first:$mac" in
		8679:000000000000|8679:ffffffffffff) ;;
		8679:????????????)
			if [ -f "$out" ] && cmp -s "$tmp" "$out"; then
				rm -f "$tmp"
				return 0
			fi
			if chmod 600 "$tmp" && mv -f "$tmp" "$out"; then
				return 0
			fi
			;;
	esac
	rm -f "$tmp"
	return 1
}

baili_caldata() {
	local dev=/dev/mmcblk0p2
	case "$(board_name)" in
	jdcloud,re-cp-03-legacy|jdcloud,re-cp-03) ;;
	*) return 0 ;;
	esac
	if [ -b "$dev" ] && baili_stage_eeprom \
		/lib/firmware/MT7986_ePAeLNA_EEPROM_AX6000.bin "$dev" /sys/class/block/mmcblk0p2; then
		echo "Baili: local factory Wi-Fi calibration ready" > /dev/kmsg
	else
		echo "Baili: invalid factory partition or EEPROM, keep Wi-Fi disabled" > /dev/kmsg
	fi
	return 0
}
boot_hook_add initramfs baili_caldata
boot_hook_add preinit_main baili_caldata
