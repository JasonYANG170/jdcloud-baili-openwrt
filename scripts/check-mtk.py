#!/usr/bin/env python3
"""Validate and collect the pinned MT7986 eMMC builds, without flashing."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

from baili_fit import verify_fit


REVISION = "130415699a8ae9e885f3dcdf637d9a464b251067"
SPLIT = "jdcloud_re-cp-03-legacy"
PROD = "jdcloud_re-cp-03"
KERNEL = "6.12.121"
MIB = 1024**2
REQUIRED = {
    "kernel", "kmod-mt_wifi", "mtwifi-cfg", "luci-app-mtwifi-cfg",
    "luci-app-passwall", "luci-app-openclash", "smartdns", "adguardhome",
    "xray-core", "hysteria", "kmod-conninfra", "kmod-warp", "wifi-dats",
    "luci-app-diskman", "luci-app-adguardhome", "luci-app-smartdns", "luci-app-wechatpush",
    "luci-app-ppe-eqos", "luci-app-homeproxy", "luci-app-ttyd", "luci-app-nlbwmon", "dnsmasq-full",
}


def require(ok, reason):
    if not ok:
        raise SystemExit(f"MTK image check failed: {reason}")


def run(*cmd):
    return subprocess.check_output(cmd, text=True).strip()


def unique(files, kind):
    found = sorted(files)
    require(len(found) == 1, f"expected one {kind}, found {found}")
    return found[0]


def packages(manifest):
    # The build may emit opkg's 'name - version' or an APK manifest.
    result = {}
    for line in manifest.read_text().splitlines():
        fields = re.split(r"\s+(?:-\s+)?|=", line.strip(), maxsplit=1)
        if len(fields) == 2:
            name, version = fields
            result["kmod-mt_wifi" if name == "kmod-mt-wifi" else name] = version
    missing = sorted(REQUIRED - result.keys())
    require(not missing, f"missing from {manifest.name}: {missing}")
    require(not any("mt7915e" in name for name in result), "mt7915e present")
    require(re.match(re.escape(KERNEL) + r"(?:[~+_-]|$)", result["kernel"]),
            f"unexpected kernel package {result['kernel']}")
    require(re.search(r"(?<!\d)7\.6\.6\.1(?!\d)", result["kmod-mt_wifi"]),
            f"unexpected mt_wifi package {result['kmod-mt_wifi']}")
    return {name: result[name] for name in sorted(REQUIRED)}


def check_fit(path, host, layout, recovery=False):
    verify_fit(path.read_bytes(), layout, recovery=recovery)
    info = run(host / "mkimage", "-l", path)
    require("FIT description:" in info and "Kernel Image" in info
            and "Flat Device Tree" in info and re.search(r"Linux-" + re.escape(KERNEL) + r"\b", info),
            f"invalid kernel or device tree in {path.name}")
    return info


def check_archive(image, tmp, host):
    prefix = f"sysupgrade-{SPLIT}"
    sizes = {}
    with tarfile.open(image, "r:") as archive:
        files = {}
        for member in archive:
            if member.isdir() and member.name == prefix:
                continue
            require(member.isfile() and member.name not in files,
                    f"unexpected or duplicate entry {member.name}")
            files[member.name] = member
        require(set(files) == {f"{prefix}/{name}" for name in ("CONTROL", "kernel", "root")},
                f"wrong split image contents: {list(files)}")
        control = archive.extractfile(files[f"{prefix}/CONTROL"]).read(1024)
        require(control.strip() == f"BOARD={SPLIT}".encode(), "incorrect CONTROL")
        for name, limit in (("kernel", 64), ("root", 588)):
            entry = files[f"{prefix}/{name}"]
            require(0 < entry.size <= limit * MIB, f"{name} exceeds {limit} MiB or is empty")
            sizes[name] = entry.size
            with archive.extractfile(entry) as data:
                if name == "root":
                    require(data.read(4) == b"hsqs", "root is not SquashFS")
                else:
                    fit = tmp / "kernel.fit"
                    with fit.open("wb") as out:
                        shutil.copyfileobj(data, out)
                    (tmp / "kernel-info.txt").write_text(check_fit(fit, host, "split") + "\n")
                    fit.unlink()
    return sizes


def main(source, output, layout):
    require(layout in ("split", "production"), "specify split or production")
    split = layout == "split"
    profile = SPLIT if split else PROD
    kind = "bin" if split else "itb"
    require(output.is_absolute(), "output path must be absolute")
    source = source.resolve()
    target = source / "bin/targets/mediatek/filogic"
    host = source / "staging_dir/host/bin"
    require(run("git", "-C", source, "rev-parse", "HEAD") == REVISION, "wrong source commit")
    image = unique(target.glob(f"*-sysupgrade.{kind}"), f"{layout} sysupgrade")
    suffix = f"-{profile}-squashfs-sysupgrade.{kind}"
    require(image.name.endswith(suffix), f"wrong profile: {image.name}")
    stem = image.name[:-len(suffix)]
    manifests = [target / f"{stem}{s}.manifest" for s in (f"-{profile}", "")]
    manifest = unique((p for p in manifests if p.is_file()), "matching target manifest")
    selected = packages(manifest)
    output.mkdir(parents=True, exist_ok=True)
    require(output.resolve() != target.resolve(), "choose a separate output directory")
    with tempfile.TemporaryDirectory(dir=output) as staging:
        tmp = Path(staging)
        meta = tmp / "image-metadata.json"
        run(host / "fwtool", "-i", meta, image)
        metadata = json.loads(meta.read_text())
        devices = metadata.get("new_supported_devices", metadata.get("supported_devices"))
        expected = [n.replace("_", ",") for n in ([SPLIT, PROD] if split else [PROD])]
        require(isinstance(devices, list) and sorted(devices) == sorted(expected), f"wrong supported devices: {devices}")
        require(metadata.get("version", {}).get("board") == profile, "wrong metadata board")
        require(metadata.get("baili_layout") == layout, "wrong eMMC layout metadata")
        if split:
            sizes = check_archive(image, tmp, host)
        else:
            sizes = {"production": image.stat().st_size}
            require(sizes["production"] <= 288 * MIB, "less than 12 MiB free in production")
            info = check_fit(image, host, layout)
            (tmp / "kernel-info.txt").write_text(info + "\n")
        for path in (image, manifest, target / "config.buildinfo"):
            shutil.copyfile(path, tmp / path.name)
        for name in ("version.buildinfo", "feeds.buildinfo", "profiles.json"):
            if (target / name).is_file():
                shutil.copyfile(target / name, tmp / name)
        if split:
            ram = unique(target.glob(f"{stem}-{profile}-initramfs-kernel.bin"), "RAM test image")
            info = check_fit(ram, host, layout, recovery=True)
            (tmp / f"{ram.name}.txt").write_text(info + "\n")
            shutil.copyfile(ram, tmp / ram.name)
        report = {"source_revision": REVISION, "profile": profile, "layout": layout, "sizes_bytes": sizes,
                  "packages": selected, "verification": "Build artifacts only. No boot or runtime test."}
        (tmp / "build-check.json").write_text(json.dumps(report, indent=2) + "\n")
        sums = []
        for path in sorted(tmp.iterdir()):
            digest = hashlib.sha256()
            with path.open("rb") as data:
                for block in iter(lambda: data.read(MIB), b""):
                    digest.update(block)
            sums.append(f"{digest.hexdigest()}  {path.name}\n")
        (tmp / "SHA256SUMS").write_text("".join(sums))
        for path in tmp.iterdir():
            path.replace(output / path.name)
    print(f"Verified {image.name} and {manifest.name} at build time. No runtime test.")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit("Usage: check-mtk.py SOURCE_ROOT ABSOLUTE_OUTPUT_DIR LAYOUT")
    main(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
