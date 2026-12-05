#!/usr/bin/env python3
"""Reject an image that does not match the split eMMC profile."""
import json
import sys
import tarfile
from pathlib import Path

board = "jdcloud,re-cp-03-split"
directory = "sysupgrade-jdcloud_re-cp-03-split"
image, metadata = map(Path, sys.argv[1:])
identified = json.loads(metadata.read_text()).get("supported_devices")
if identified != [board]:
    sys.exit(f"Wrong supported_devices: {identified!r}")

with tarfile.open(image, "r:") as archive:
    for name, magic, max_size in (
        ("kernel", bytes.fromhex("d00dfeed"), 64 * 1024**2),
        ("root", b"hsqs", 600 * 1024**2 - 1024**2),
    ):
        member = archive.getmember(f"{directory}/{name}")
        if not member.isfile() or not 0 < member.size <= max_size:
            sys.exit(f"Invalid {name} entry: {member}")
        if archive.extractfile(member).read(4) != magic:
            sys.exit(f"Wrong {name} format")
print(f"{image.name}: split board metadata, kernel FIT and SquashFS verified")
