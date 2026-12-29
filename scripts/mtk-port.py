#!/usr/bin/env python3
"""Bind the legacy boot layout and make MT7986 AP flags follow LuCI."""
import re
import sys
from pathlib import Path

def once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Upstream changed: {old!r}")
    return text.replace(old, new, 1)

def prepare_layout(soc, layout):
    # Build the two machines independently. Do not alter the boot chain or GPT.
    if layout not in ("split", "production"):
        raise ValueError("Specify split or production")
    images = soc / "image/filogic.mk"
    recipes = images.read_text()
    name = "jdcloud_re-cp-03" + ("-legacy" if layout == "split" else "")
    start = recipes.index(f"define Device/{name}\n")
    end = recipes.index("\nendef", start)
    recipe = recipes[start:end]
    if layout == "split":
        assert "sysupgrade-tar | append-metadata" in recipe
        # Factory 6.6 identifies both revisions as re-cp-03. Keep native
        # -legacy CONTROL and DT identifiers so standard FIT-only devices
        # reject the tar. An old split system needs its split-aware checker.
        recipe += "\n  SUPPORTED_DEVICES += jdcloud,re-cp-03"
    else:
        assert "external-static-with-rootfs" in recipe
        recipe = recipe[:recipe.index("\n  ARTIFACTS :=")]
        # The pinned tree carries legacy bootargs in the shared .dts.
        # The real production bootloader and fitblk both expect /dev/fit0.
        path = soc / "dts/mt7986a-jdcloud-re-cp-03.dts"
        code = once(path.read_text(),
                    'bootargs = "root=PARTLABEL=rootfs rootwait rootfstype=squashfs,f2fs";',
                    'bootargs = "root=/dev/fit0 rootwait";\n\t\tbootargs-override = "root=/dev/fit0 rootwait";')
        assert "rootdisk = <&emmc_rootdisk>;" in code and 'partname = "production";' in code
        path.write_text(code)
    recipe += f'\n  IMAGE_METADATA := "baili_layout":"{layout}"'
    images.write_text(recipes[:start] + recipe + recipes[end:])

    platform = soc / "filogic/base-files/lib/upgrade/platform.sh"
    guard = (Path(__file__).parent / "mtk-layout.sh").read_text()
    hook = '''\tcase "$board" in
\tjdcloud,re-cp-03-legacy|jdcloud,re-cp-03)
\t\tlocal layout
\t\tlayout=$(baili_layout) || return 74
\t\tcase "$board:$layout" in
\t\tjdcloud,re-cp-03-legacy:split|jdcloud,re-cp-03:production) ;;
\t\t*) return 74 ;;
\t\tesac
\t\tbaili_check_layout "$1" "$layout" || return 74
\t\t;;
\tesac
'''
    check = 'platform_check_image() {\n\tlocal board=$(board_name)\n'
    platform.write_text(once(platform.read_text(), check, guard + "\n" + check + hook))

def apply(top, layout):
    soc = top / "target/linux/mediatek"
    if "KERNEL_PATCHVER:=6.12" not in (soc / "Makefile").read_text():
        raise ValueError("Unexpected Mediatek kernel")
    if not re.search(r"^LINUX_VERSION-6\.12\s*=\s*\.121$", (soc.parent / "generic/kernel-6.12").read_text(), re.M):
        raise ValueError("Expected kernel 6.12.121")
    dts = (soc / "dts/mt7986a-jdcloud-re-cp-03-legacy.dts").read_text()
    assert "/delete-property/ rootdisk;" in dts and "jdcloud,re-cp-03-legacy" in dts
    prepare_layout(soc, layout)
    board = soc / "filogic/base-files/etc/board.d/02_network"
    text = board.read_text()
    assert "jdcloud,re-cp-03-legacy)" not in text
    # Both deployments use the first gigabit jack as WAN and 2.5GbE as LAN.
    text = once(text, "mediatek_setup_interfaces()\n{\n\tlocal board=\"$1\"\n\n\tcase $board in\n",
                "mediatek_setup_interfaces()\n{\n\tlocal board=\"$1\"\n\n\tcase $board in\n"
                "\tjdcloud,re-cp-03-legacy)\n"
                "\t\tucidef_set_interfaces_lan_wan \"eth1 lan2 lan3 lan4\" \"lan1\"\n\t\t;;\n")
    if layout == "production":
        text = once(text, "\tjdcloud,re-cp-03|\\\n", "")
        text = once(text, "\tjdcloud,re-cp-03-legacy)\n", "\tjdcloud,re-cp-03)\n")
    board.write_text(text)
    apps = top / "package/mtk/applications"
    lua = apps / "mtwifi-cfg/files/mtwifi-cfg/mtwifi_cfg"
    js = apps / "luci-app-mtwifi-cfg/root/usr/share/luci-app-mtwifi-cfg/wireless-mtk.js"
    radio = apps / "mtwifi-cfg/files/mtwifi.sh"
    defaults = once(radio.read_text(), 'set wireless.${dev}.type=mtwifi',
                    'set wireless.${dev}.type=mtwifi\n\t\t\t\t\tset wireless.${dev}.disabled=1')
    radio.write_text(defaults)
    code, ui = lua.read_text(), js.read_text()
    # Do not dump complete Wi-Fi objects, including passphrases, in debug logs.
    code = once(code, 'utils.log2file("input = " .. inspect(cfg))', '-- Private wireless input omitted.')
    code = once(code, 'utils.log2file("diff = " .. inspect(cfg_diff))', '-- Do not log secret changes.')
    code = once(code, 'nixio.syslog("info", "mtwifi-cfg: dbdc restore_vifs: "..inspect.inspect(restore_vifs))',
                'nixio.syslog("info", "mtwifi-cfg: restoring radio interfaces")')
    # A missing key and a JSON false both mean off. Never treat a string "0" as true.
    code = once(code, 'function cfg2dat(cfg)', 'local function mu_flag(x)\n    return x == true or x == 1 or x == "1"\nend\n\nfunction cfg2dat(cfg)')
    for direction in ("dl", "ul"):
        name = f"MuMimo{direction.title()}Enable"
        gate = "mu_flag(cfg.config.mu_beamformer) and " if direction == "dl" else ""
        code = once(code, f'set_dat(dats, apidx, "{name}",0)',
                    f'set_dat(dats, apidx, "{name}", {gate}mu_flag(v.config.mumimo_{direction}) and 1 or 0)')
        # Unset flags stay off, including existing configurations with no per-SSID fields.
        pattern = rf"('mumimo_{direction}',[^\n]+\n\s+o\.depends\('mode', 'ap'\);\n\s+o\.default = o\.)enabled;"
        ui, count = re.subn(pattern, r"\1disabled; o.rmempty = false;", ui)
        assert count == 1, direction
    ui = once(ui, "'mu_beamformer', _('MU-MIMO')",
              "'mu_beamformer', _('Tx Beamforming (required for MU-MIMO DL)')")
    # Netifd and the driver already parse whnat, but the MT7986 UI omitted it.
    # Match this kernel's default rather than forcing offload on every network.
    ui = once(ui, "if (is_dbdc_main) {", """if (is_dbdc_main) {
                        o = ss.taboption('advanced', form.Flag, 'whnat', _('WARP / Wi-Fi hardware offload'),
                            _('Experimental on MT7986. Applies to both bands. Test routing and traffic rules first.'));
                        o.default = o.disabled;
                        o.rmempty = false;
""")
    lua.write_text(code)
    js.write_text(ui)
    print("Verified 6.12.121, applied port mapping, layout guard and per-AP MU-MIMO options.")

if __name__ == "__main__":
    apply(Path(sys.argv[1]), sys.argv[2])
