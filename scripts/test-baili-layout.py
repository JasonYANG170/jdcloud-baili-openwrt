#!/usr/bin/env python3
"""Test the partition guards using only synthetic headers and sparse files."""
import io
from pathlib import Path
import subprocess
import tarfile
import tempfile

root = Path(__file__).resolve().parents[1]
script = root / "scripts/mtk-layout.sh"

def test():
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        shell = r'''
. "$1"
get_magic_long() { hexdump -n 4 -e '4/1 "%02x"' "$1"; }
baili_check_layout "$2" "$3"
'''
        def probe(image, layout, accept):
            result = subprocess.run(["sh", "-c", shell, "test", script, image, layout],
                                    capture_output=True)
            assert (result.returncode == 0) == accept, (layout, accept, image.name, result.stderr[-256:])

        fit = d / "header-without-metadata"
        with fit.open("wb") as fw:
            fw.write(bytes.fromhex("d00dfeed"))
            fw.truncate(2 * 1024**2)
        # This is just the format guard. It runs alongside the normal metadata and FIT validators.
        probe(fit, "production", True)
        probe(fit, "split", False)
        probe(fit, "other", False)
        with fit.open("r+b") as fw:
            fw.truncate(288 * 1024**2 + 1)
        probe(fit, "production", False)
        with fit.open("r+b") as fw:
            fw.truncate(1024**2)
        probe(fit, "production", False)
        for invalid in ("", "extra", "wrong-board", "duplicate", "kernel", "root", "prefix", "wrong-order"):
            path = d / "split-test"
            prefix = "sysupgrade-jdcloud_re-cp-03-legacy/" if invalid != "wrong-board" else "sysupgrade-unknown/"
            with tarfile.open(path, "w", format=tarfile.GNU_FORMAT) as tar:
                folder = tarfile.TarInfo(prefix)
                folder.type = tarfile.DIRTYPE
                tar.addfile(folder)
                names = ["CONTROL", "kernel", "root"]
                if invalid == "extra": names.append("u-boot.bin")
                if invalid == "duplicate": names.append("kernel")
                if invalid == "wrong-order": names.reverse()
                for name in names:
                    f = tarfile.TarInfo(prefix + name if invalid != "prefix" else name)
                    data = {"kernel": bytes.fromhex("d00dfeed"), "root": b"hsqs"}.get(name, b"test")
                    if name == invalid: data = b"0000"
                    if name != "CONTROL": data = data.ljust(1024**2 + 512, b"\0")
                    f.size = len(data)
                    tar.addfile(f,io.BytesIO(data))
            probe(path, "split", not invalid)
            probe(path, "production", False)
    print("Layout checks passed on synthetic partitions, cross-layout files, sizes, duplicate entries and bad magic.")


if __name__ == "__main__":
    test()
