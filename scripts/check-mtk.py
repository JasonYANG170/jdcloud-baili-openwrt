#!/usr/bin/env python3
"""Validate and collect the pinned MT7986 split-eMMC build, without flashing."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile


REVISION = "130415699a8ae9e885f3dcdf637d9a464b251067"
PROFILE = "jdcloud_re-cp-03-legacy"
BOARD = PROFILE.replace("_", ",")
KERNEL = "6.12.121"
MIB = 1024**2
REQUIRED = {
    "kernel", "kmod-mt_wifi", "mtwifi-cfg", "luci-app-mtwifi-cfg",
    "luci-app-passwall", "luci-app-openclash", "smartdns", "adguardhome",
    "xray-core", "hysteria",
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


def check_fit(path, host):
    with path.open("rb") as f:
        require(f.read(4) == bytes.fromhex("d00dfeed"), f"{path.name} is not FIT")
        require(BOARD.encode() + b"\0" in f.read(), f"missing {BOARD} in FIT device tree")
    info = run(host / "mkimage", "-l", path)
    require("FIT description:" in info and "Kernel Image" in info
            and "Flat Device Tree" in info and re.search(r"Linux-" + re.escape(KERNEL) + r"\b", info),
            f"invalid kernel or device tree in {path.name}")
    return info


def check_archive(image, tmp, host):
    prefix = f"sysupgrade-{PROFILE}"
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
        require(control.strip() == f"BOARD={PROFILE}".encode(), "incorrect CONTROL")
        for name, limit in (("kernel", 64), ("root", 600)):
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
                    (tmp / "kernel-info.txt").write_text(check_fit(fit, host) + "\n")
                    fit.unlink()
    return sizes


def main(source, output):
    require(output.is_absolute(), "output path must be absolute")
    source = source.resolve()
    target = source / "bin/targets/mediatek/filogic"
    host = source / "staging_dir/host/bin"
    require(run("git", "-C", source, "rev-parse", "HEAD") == REVISION, "wrong source commit")
    image = unique(target.glob("*-sysupgrade.bin"), "sysupgrade.bin")
    suffix = f"-{PROFILE}-squashfs-sysupgrade.bin"
    require(image.name.endswith(suffix), f"wrong profile: {image.name}")
    stem = image.name[:-len(suffix)]
    manifests = [target / f"{stem}{s}.manifest" for s in (f"-{PROFILE}", "")]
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
        require(devices == [BOARD], f"wrong supported devices: {devices}")
        require(metadata.get("version", {}).get("board") == PROFILE, "wrong metadata board")
        sizes = check_archive(image, tmp, host)
        for path in (image, manifest, target / "config.buildinfo"):
            shutil.copyfile(path, tmp / path.name)
        for name in ("version.buildinfo", "feeds.buildinfo", "profiles.json"):
            if (target / name).is_file():
                shutil.copyfile(target / name, tmp / name)
        for path in target.glob(f"{stem}-{PROFILE}-initramfs-*"):
            if path.suffix in {".bin", ".itb"}:
                info = check_fit(path, host)
                (tmp / f"{path.name}.txt").write_text(info + "\n")
                shutil.copyfile(path, tmp / path.name)
        report = {"source_revision": REVISION, "profile": PROFILE, "sizes_bytes": sizes,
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
    if len(sys.argv) != 3:
        raise SystemExit("Usage: check-mtk.py SOURCE_ROOT ABSOLUTE_OUTPUT_DIR")
    main(Path(sys.argv[1]), Path(sys.argv[2]))
