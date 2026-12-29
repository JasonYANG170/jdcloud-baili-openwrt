#!/usr/bin/env python3
"""Bind the legacy boot layout and make MT7986 AP flags follow LuCI."""
import re
import sys
from pathlib import Path

def once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Upstream changed: {old!r}")
    return text.replace(old, new, 1)

def apply(top):
    soc = top / "target/linux/mediatek"
    if "KERNEL_PATCHVER:=6.12" not in (soc / "Makefile").read_text():
        raise ValueError("Unexpected Mediatek kernel")
    if not re.search(r"^LINUX_VERSION-6\.12\s*=\s*\.121$", (soc.parent / "generic/kernel-6.12").read_text(), re.M):
        raise ValueError("Expected kernel 6.12.121")
    dts = (soc / "dts/mt7986a-jdcloud-re-cp-03-legacy.dts").read_text()
    assert "/delete-property/ rootdisk;" in dts and "jdcloud,re-cp-03-legacy" in dts
    board = soc / "filogic/base-files/etc/board.d/02_network"
    text = board.read_text()
    assert "jdcloud,re-cp-03-legacy)" not in text
    # The current deployment uses the first gigabit jack as WAN and 2.5GbE as LAN.
    text = once(text, "mediatek_setup_interfaces()\n{\n\tlocal board=\"$1\"\n\n\tcase $board in\n",
                "mediatek_setup_interfaces()\n{\n\tlocal board=\"$1\"\n\n\tcase $board in\n"
                "\tjdcloud,re-cp-03-legacy)\n"
                "\t\tucidef_set_interfaces_lan_wan \"eth1 lan2 lan3 lan4\" \"lan1\"\n\t\t;;\n")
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
    lua.write_text(code)
    js.write_text(ui)
    print("Verified 6.12.121, applied legacy port mapping and per-AP MU-MIMO options.")

if __name__ == "__main__":
    apply(Path(sys.argv[1]))
