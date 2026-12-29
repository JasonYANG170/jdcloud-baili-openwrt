#!/usr/bin/env python3
"""Test the port on throwaway fixtures, without a router or cross compilation."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile


def test_calibration(top):
    hook = top / "files/lib/preinit/90_baili_caldata"
    with tempfile.TemporaryDirectory() as d:
        p = Path(d)
        (p / "uevent").write_text("PARTNAME=factory\n")
        (p / "start").write_text("9216\n")
        (p / "size").write_text("4096\n")
        good = bytes.fromhex("86790000020102030405").ljust(4096, b"\0")
        other = good[:-1] + b"\x01"
        out = p / "radio.bin"

        def run(image, want):
            (p / "partition").write_bytes(image)
            a = subprocess.run(["sh", "-c", 'boot_hook_add() { :; }; . "$1"; '
                                'baili_stage_eeprom radio.bin partition .', "test", str(hook)], cwd=p)
            assert (a.returncode == 0) == want, a
            assert (p / "partition").read_bytes() == image
            assert not list(p.glob("*.tmp.*"))

        run(good + bytes(4096), True)
        assert out.read_bytes() == good
        assert out.stat().st_mode & 0o777 == 0o600
        inode = out.stat().st_ino
        run(good, True)
        assert out.stat().st_ino == inode
        for bad in (good[:128], bytes(4096), good[:4] + bytes(4092), b"\0\0" + good[2:]):
            run(bad, False)
        for name in ("uevent", "start", "size"):
            old = (p / name).read_bytes()
            (p / name).write_text("bad\n")
            run(other, False)
            (p / name).write_bytes(old)
        assert out.read_bytes() == good
        run(other, True)
        assert out.read_bytes() == other
    print("Calibration checks passed: identity, bounds, read-only input, atomic update and no redundant writes.")


def test_radio(top):
    apps = top / "package/mtk/applications"
    driver = apps / "mtwifi-cfg/files"
    script = (driver / "mtwifi-cfg/mtwifi_cfg").read_text()
    assert "utils.log2file(" not in script
    assert ".disabled=1" in (driver / "mtwifi.sh").read_text()
    lines = [s.strip() for s in script.splitlines() if 'set_dat(dats, apidx, "MuMimo' in s]
    assert len(lines) == 2
    # Execute the real config transformations without running netifd or loading a driver.
    lua = script[script.index("local function mu_flag("):script.index("function set_idx_dat(")]
    lua += """
utils = dofile("mtwifi-cfg/mtwifi_utils.lua")
local function check(bf, down, up, d, u)
    local cfg = {config={mu_beamformer=bf}}
    local v = {config={mumimo_dl=down, mumimo_ul=up}}
    local dats = {MuMimoDlEnable="1;1", MuMimoUlEnable="1;1"}
    local apidx = 2
""" + "\n".join(lines) + """
    assert(dats.MuMimoDlEnable == "1;" .. d)
    assert(dats.MuMimoUlEnable == "1;" .. u)
end
check(true, nil, nil, 0, 0)
check(true, true, false, 1, 0)
check(false, true, true, 0, 1)
check(true, true, true, 1, 1)
check(true, "0", 0, 0, 0)
check(1, 1, "1", 1, 1)
"""
    subprocess.run(["lua5.1", "-"], input=lua, text=True, cwd=driver, check=True)
    js = apps / "luci-app-mtwifi-cfg/root/usr/share/luci-app-mtwifi-cfg/wireless-mtk.js"
    for opt in ("mumimo_dl", "mumimo_ul"):
        assert re.search(r"'" + opt + r"',.*\n.*\n\s+o\.default = o.disabled; o.rmempty = false;", js.read_text())
    print("Radio checks passed: MU-MIMO off, single direction, both, beamformer gate and per-SSID isolation.")


def test_layout(top, layout):
    mediatek = top / "target/linux/mediatek"
    board = "jdcloud,re-cp-03" + ("-legacy" if layout == "split" else "")
    images = (mediatek / "image/filogic.mk").read_text()
    recipe = images.split("define Device/" + board.replace(",", "_") + "\n", 1)[1].split("\nendef")[0]
    assert f'IMAGE_METADATA := "baili_layout":"{layout}"' in recipe
    assert "ARTIFACTS" not in recipe
    net = (mediatek / "filogic/base-files/etc/board.d/02_network").read_text()
    assert board + ')\n\t\tucidef_set_interfaces_lan_wan "eth1 lan2 lan3 lan4" "lan1"' in net
    upgrade = (mediatek / "filogic/base-files/lib/upgrade/platform.sh").read_text()
    assert "baili_check_layout" in upgrade and 'fit_check_image "$1"' in upgrade
    dts = (mediatek / "dts/mt7986a-jdcloud-re-cp-03.dts").read_text()
    if layout == "split":
        assert "SUPPORTED_DEVICES += jdcloud,re-cp-03" in recipe
        assert "sysupgrade-tar" in recipe and "root=PARTLABEL=rootfs" in dts
    else:
        assert "external-static-with-rootfs" in recipe and "0x44000000" in recipe
        assert "root=PARTLABEL=rootfs" not in dts
        assert dts.count("root=/dev/fit0 rootwait") == 2
    print("Verified", layout, "port map, upgrade recipe, kernel root and absence of bootloader artifacts.")


if __name__ == "__main__":
    source = Path(sys.argv[1]).resolve()
    test_layout(source, sys.argv[2])
    test_calibration(source)
    test_radio(source)
