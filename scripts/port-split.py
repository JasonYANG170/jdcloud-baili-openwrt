#!/usr/bin/env python3
"""Port the RE-CP-03 profile to its alternative split eMMC layout."""
import re
import sys
from pathlib import Path

BOARD = "jdcloud,re-cp-03"
SPLIT = f"{BOARD}-split"
DEVICE = "jdcloud_re-cp-03"
SPLIT_DEVICE = f"{DEVICE}-split"
DTS = "mt7986a-jdcloud-re-cp-03"


def replace_once(source, before, after):
    if source.count(before) != 1:
        raise ValueError(f"Expected one match for: {before!r}")
    return source.replace(before, after, 1)


def substitute_once(source, pattern, replacement):
    updated, count = re.subn(pattern, replacement, source, flags=re.M)
    if count != 1:
        raise ValueError(f"Expected one match for: {pattern!r}")
    return updated


def adapt(root):
    mediatek = root / "target/linux/mediatek"
    filogic = mediatek / "filogic/base-files"
    image_mk = mediatek / "image/filogic.mk"
    stock_dts = mediatek / f"dts/{DTS}.dts"
    split_dts = mediatek / f"dts/{DTS}-split.dts"
    platform = filogic / "lib/upgrade/platform.sh"
    handler = filogic / "lib/upgrade/jdcloud-split.sh"

    mk = image_mk.read_text()
    if f"TARGET_DEVICES += {SPLIT_DEVICE}\n" in mk:
        if not split_dts.is_file() or not handler.is_file():
            raise ValueError("Split tree has missing generated files")
        return
    dts = stock_dts.read_text()
    dts = replace_once(dts, f'compatible = "{BOARD}",', f'compatible = "{SPLIT}",')
    dts = replace_once(
        dts,
        'bootargs-override = "root=/dev/fit0 rootwait";',
        'bootargs-override = "root=PARTLABEL=rootfs rootwait rootfstype=squashfs,f2fs";',
    )
    dts = replace_once(dts, '\t\trootdisk = <&emmc_rootdisk>;\n', "")
    dts = substitute_once(
        dts, r"^\s*emmc_rootdisk: block-partition-production \{\n[^{}]+\n\s*\};\n", "\n"
    )

    match = re.search(rf"^define Device/{DEVICE}\n([\s\S]+?)^endef\n", mk, re.M)
    if match is None:
        raise ValueError("Upstream RE-CP-03 profile is missing")
    origin = match[0]
    profile = origin[:origin.index("  KERNEL :=")]
    profile = profile.replace(f"Device/{DEVICE}", f"Device/{SPLIT_DEVICE}")
    profile = replace_once(profile, f"DEVICE_DTS := {DTS}", f"DEVICE_DTS := {DTS}-split")
    profile = replace_once(profile, "  DEVICE_DTC_FLAGS := --pad 4096\n", "")
    profile = replace_once(profile, "  DEVICE_DTS_LOADADDR := 0x43f00000\n", "")
    profile = replace_once(profile, "KERNEL_LOADADDR := 0x44000000", "KERNEL_LOADADDR := 0x48000000")
    # Match the LZMA FIT kernel in the existing kernel partition. Preserve mt76, WED firmware and factory calibration.
    profile += (
        "  DEVICE_VARIANT := split eMMC (kernel + rootfs)\n"
        "  KERNEL := kernel-bin | lzma | fit lzma $$(KDIR)/image-$$(firstword $$(DEVICE_DTS)).dtb\n"
        "  KERNEL_INITRAMFS := kernel-bin | lzma | \\\n"
        "\tfit lzma $$(KDIR)/image-$$(firstword $$(DEVICE_DTS)).dtb with-initrd | pad-to 64k\n"
        "  KERNEL_INITRAMFS_SUFFIX := -recovery.itb\n"
        "  SUPPORTED_DEVICES := jdcloud,re-cp-03-split\n"
        "  IMAGES := sysupgrade.bin\n"
        "  IMAGE/sysupgrade.bin := sysupgrade-tar | append-metadata\n"
        "endef\n"
        f"TARGET_DEVICES += {SPLIT_DEVICE}\n"
    )
    anchor = f"TARGET_DEVICES += {DEVICE}\n"
    mk = replace_once(mk, anchor, anchor + "\n" + profile)

    sh = platform.read_text()
    sh = replace_once(sh, "platform_do_upgrade() {\n", (
        '. /lib/upgrade/jdcloud-split.sh\n\nplatform_do_upgrade() {\n'
        f'\tif [ "$(board_name)" = "{SPLIT}" ]; then\n'
        '\t\tjdcloud_split_upgrade "$1"\n\t\treturn $?\n\tfi\n'
    ))
    sh = replace_once(sh, "platform_check_image() {\n", (
        "platform_check_image() {\n"
        f'\tif [ "$(board_name)" = "{SPLIT}" ]; then\n'
        '\t\tjdcloud_split_check "$@"\n\t\treturn $?\n\tfi\n'
    ))
    # Preserve config only for subsequent sysupgrades on the same custom firmware.
    sh = replace_once(sh, "platform_copy_config() {\n", (
        "platform_copy_config() {\n"
        f'\tif [ "$(board_name)" = "{SPLIT}" ]; then\n'
        '\t\temmc_copy_config\n\t\treturn $?\n\tfi\n'
    ))

    # Keep upstream board.d defaults for port roles, LEDs, etc., under the new board ID.
    board_rules = {}
    board_scripts = list((filogic / "etc/board.d").glob("*"))
    board_scripts.extend((filogic / "etc/hotplug.d").glob("*/*"))
    for path in sorted(board_scripts):
        source = path.read_text()
        if BOARD in source:
            updated = substitute_once(
                source, rf"^(\s*){re.escape(BOARD)}(\||\))",
                rf"\1{SPLIT}|\\\n\1{BOARD}\2",
            ) if source.count(BOARD) == 1 else re.sub(
                rf"^([ \t]*){re.escape(BOARD)}(\||\))",
                rf"\1{SPLIT}|\\\n\1{BOARD}\2", source, flags=re.M,
            )
            if updated.count(SPLIT) != source.count(BOARD):
                raise ValueError(f"Unrecognized board cases in {path}")
            board_rules[path] = updated

    if not any(path.name == "02_network" for path in board_rules):
        raise ValueError("No RE-CP-03 network defaults were found")

    for path, data in board_rules.items():
        path.write_text(data)
    handler.write_text((Path(__file__).resolve().parent / "jdcloud-split.sh").read_text())
    split_dts.write_text(dts)
    platform.write_text(sh)
    image_mk.write_text(mk)


if __name__ == "__main__":
    adapt(Path(sys.argv[1]))
