#!/usr/bin/env python3
"""Stage pinned ARM64 releases after feeds install, before make defconfig."""
import hashlib
import io
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

# SHA-256 of the published archives, before extracting any member.
RELEASES = {
    "xray-core": (
        "26.12.22",
        "https://github.com/XTLS/Xray-core/releases/download/v26.12.22/Xray-linux-arm64-v8a.zip",
        "8285bb6947cd549abdee391ec022860bdf1230a410b4fc57bd2ecbedbe9c4bd6",
    ),
    "hysteria": (
        "2.14.1",
        "https://github.com/HyNetworks/hysteria/releases/download/app%2Fv2.14.1/hysteria-linux-arm64",
        "01dc94b66fbe0b59e8ccfcc9884bf86436f705aa85d5ad91b41e4392edc2ac18",
    ),
    # The OpenClash core branch records this version in dev/core_version.
    "clash_meta": (
        "alpha-smart-gdaf3ad0",
        "https://raw.githubusercontent.com/vernesong/OpenClash/"
        "35c4b1933f0161df3b1d3fff226a7a8a61d52922/dev/smart/clash-linux-arm64.tar.gz",
        "91c362196adb5862a73d6b77652838cab5d10e6611cb579c7223d31c6aac22f9",
    ),
}


def download(name):
    version, url, digest = RELEASES[name]
    print(f"Fetching {name} {version}", flush=True)
    data = subprocess.check_output([
        "curl", "--disable", "--fail", "--silent", "--show-error", "--location",
        "--proto", "=https", "--retry", "3", "--connect-timeout", "20",
        "--max-time", "240", url,
    ])
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"{name} {version}: SHA-256 mismatch")
    if name == "xray-core":
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            data = archive.read("xray")
    elif name == "clash_meta":
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
            member = archive.getmember("clash")
            if not member.isfile():
                raise ValueError("Invalid OpenClash archive")
            data = archive.extractfile(member).read()
    if data[:7] != b"\x7fELF\x02\x01\x01" or data[18:20] != b"\xb7\x00":
        raise ValueError(f"{name}: expected little-endian AArch64 ELF")
    print(f"Verified {name} {version} ({len(data)} bytes)", flush=True)
    return data


def recipe(name):
    """Retain the 25.12 feed's paths and Xray service without a Go build."""
    version = RELEASES[name][0]
    binary, license_id, homepage = {
        "xray-core": ("xray", "MPL-2.0", "https://github.com/XTLS/Xray-core"),
        "hysteria": ("hysteria", "MIT", "https://github.com/HyNetworks/hysteria"),
    }[name]
    text = f"""include $(TOPDIR)/rules.mk

PKG_NAME:={name}
PKG_VERSION:={version}
PKG_RELEASE:=1
PKG_LICENSE:={license_id}

include $(INCLUDE_DIR)/package.mk

# Keep the upstream executable byte-for-byte.
RSTRIP:=:

define Package/{name}
  SECTION:=net
  CATEGORY:=Network
  TITLE:={name} (upstream Linux ARM64 release)
  URL:={homepage}
  DEPENDS:=@aarch64 +ca-bundle
endef

define Build/Prepare
\t$(INSTALL_DIR) $(PKG_BUILD_DIR)
endef

define Build/Configure
endef

define Build/Compile
endef

define Package/{name}/install
\t$(INSTALL_DIR) $(1)/usr/bin
\t$(INSTALL_BIN) $(CURDIR)/files/{binary} $(1)/usr/bin/{binary}
"""
    if name == "xray-core":
        text += """\t$(INSTALL_DIR) $(1)/etc/xray $(1)/etc/config $(1)/etc/init.d
\t$(INSTALL_DATA) $(CURDIR)/files/config.json.example $(1)/etc/xray/
\t$(INSTALL_CONF) $(CURDIR)/files/xray.conf $(1)/etc/config/xray
\t$(INSTALL_BIN) $(CURDIR)/files/xray.init $(1)/etc/init.d/xray
endef

define Package/xray-core/conffiles
/etc/xray/
/etc/config/xray
"""
    return text + f"""endef

$(eval $(call BuildPackage,{name}))
"""


def write(path, data, mode):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        stream.write(data)
    temp = Path(stream.name)
    try:
        temp.chmod(mode)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def main(root):
    net = root / "feeds/packages/net"
    for name in ("xray-core", "hysteria"):
        if not (net / name / "Makefile").is_file():
            sys.exit(f"Missing feed recipe for {name}, install the packages feed first")
    for filename in ("xray.init", "xray.conf", "config.json.example"):
        if not (net / "xray-core/files" / filename).is_file():
            sys.exit(f"Missing Xray service file: {filename}")

    # Validate every download before changing any recipe.
    with ThreadPoolExecutor(max_workers=3) as pool:
        blobs = dict(zip(RELEASES, pool.map(download, RELEASES)))
    for name, binary in (("xray-core", "xray"), ("hysteria", "hysteria")):
        write(net / name / "files" / binary, blobs[name], 0o755)
        write(net / name / "Makefile", recipe(name).encode(), 0o644)
    write(root / "files/etc/openclash/core/clash_meta", blobs["clash_meta"], 0o755)


if __name__ == "__main__":
    if len(sys.argv) != 2 or not Path(sys.argv[1]).is_absolute():
        sys.exit(f"Usage: {sys.argv[0]} /absolute/path/to/immortalwrt")
    main(Path(sys.argv[1]))
