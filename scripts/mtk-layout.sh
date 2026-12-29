# Read-only check for the two RE-CP-03 partition maps. Leave the normal
# signature, device metadata, NAND/tar and FIT validators in place.
baili_part() {
	local dir="/sys/class/block/mmcblk0p$1"
	[ -b "/dev/mmcblk0p$1" ] &&
		grep -qx "PARTNAME=$2" "$dir/uevent" &&
		[ "$(cat "$dir/start")" = "$3" ] &&
		[ "$(cat "$dir/size")" = "$4" ]
}

baili_layout() {
	baili_part 2 factory 9216 4096 || return 1
	if baili_part 5 kernel 131072 131072 && baili_part 6 rootfs 262144 1228800 &&
	   [ ! -e /sys/firmware/devicetree/base/chosen/rootdisk ] &&
	   [ "$(find_mmc_part kernel)" = /dev/mmcblk0p5 ] &&
	   [ "$(find_mmc_part rootfs)" = /dev/mmcblk0p6 ]; then
		echo split
	elif baili_part 4 recovery 24576 65536 && baili_part 5 production 131072 614400 &&
	     [ -e /sys/firmware/devicetree/base/chosen/rootdisk ] &&
	     [ "$(find_mmc_part production)" = /dev/mmcblk0p5 ] &&
	     (unset CI_METHOD EMMC_KERN_DEV; export_fitblk_bootdev &&
	      [ "$CI_METHOD:$EMMC_KERN_DEV" = "emmc:/dev/mmcblk0p5" ]); then
		echo production
	else
		return 1
	fi
}

baili_check_layout() {
	local file="$1" layout="$2" size magic prefix entries klen rlen
	[ -f "$file" ] || return 1
	size=$(wc -c < "$file") || return 1
	[ "$size" -gt 1048576 ] || return 1
	magic=$(get_magic_long "$file")
	case "$layout" in
	production)
		# Reserve space for the writable area and upgrade marker on p5.
		[ "$magic" = d00dfeed ] && [ "$size" -le 301989888 ] || return 1
		;;
	split)
		[ "$magic" != d00dfeed ] && [ "$size" -lt 696254464 ] || return 1
		entries=$(tar tf "$file" 2>/dev/null) || return 1
		prefix=$(printf '%s\n' "$entries" | head -n 1)
		case "$prefix" in
		sysupgrade-jdcloud_re-cp-03-legacy/|sysupgrade-jdcloud_re-cp-03/) ;;
		*) return 1 ;;
		esac
		[ "$entries" = "$(printf '%s\n' "$prefix" "$prefix"CONTROL "$prefix"kernel "$prefix"root)" ] || return 1
		[ "$(tar xOf "$file" "$prefix"kernel 2>/dev/null | hexdump -v -n 4 -e '4/1 "%02x"')" = d00dfeed ] || return 1
		[ "$(tar xOf "$file" "$prefix"root 2>/dev/null | hexdump -v -n 4 -e '4/1 "%02x"')" = 68737173 ] || return 1
		klen=$(tar xOf "$file" "$prefix"kernel | wc -c)
		rlen=$(tar xOf "$file" "$prefix"root | wc -c)
		[ "$klen" -gt 1048576 ] && [ "$klen" -le 67108864 ] &&
			[ "$rlen" -gt 1048576 ] && [ "$rlen" -le 616562688 ] || return 1
		;;
	*) return 1 ;;
	esac
	echo "RE-CP-03: verified $layout eMMC partition layout and image type." >&2
	return 0
}
