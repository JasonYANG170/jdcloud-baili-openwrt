#!/usr/bin/env python3
"""Stage pinned LuCI sources after feeds update and before feeds install."""
import hashlib
import io
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile


# GitHub repository, revision, SHA-256 of the codeload tarball, package subdir.
SOURCES = (
    ("eamonxg/luci-theme-aurora", "84c27b66952e6fc4be60128067a6b88bfd34afb5",
     "22e8c460f9a485245d1851f2755768702bb91a15fda9a2cdb76d560c2ade1c0c", ""),
    ("eamonxg/luci-app-aurora-config", "a5299ce0144859f47683ec3bc40805bf616f534f",
     "cd0645c1dd47f4e3ffdbb7d980ae2a47c34dee6d4d159a88901bd2aa0c8f0139", ""),
    ("sakura-builder1/luci-app-wolplus", "476193b6a17c67f675a39d67417aa338581563d6",
     "ea964f8032bd4f9603ab5788b839e8e2d27ec458cfc1bcb47c851012e49b60f9", ""),
    ("sirpdboy/luci-app-partexp", "ef79d6b8c7f1e4d476be55dabb4c34d5b7f334c5",
     "f525ef1aa0f29b3d0593eb1390d07b6a1a4817abad7a8aa42ddda7d7498a059b",
     "luci-app-partexp/"),
    ("muink/luci-app-netspeedtest", "a78c230b6a06a66378ac628b0f5852515f4677ec",
     "6f94ceb94653ba44fb7a3f93186a63a33b34452545b0ec4d404fb0326c7353d3", ""),
)


def stage(base, repo, revision, expected, subdir):
    name = repo.split("/")[-1]
    print(f"Staging {repo}@{revision}", flush=True)
    url = f"https://codeload.github.com/{repo}/tar.gz/{revision}"
    data = subprocess.check_output([
        "curl", "-q", "--fail", "--silent", "--show-error", "--retry", "3",
        "--connect-timeout", "15", "--max-time", "120", url,
    ])
    if hashlib.sha256(data).hexdigest() != expected:
        raise SystemExit(f"SHA-256 mismatch for {repo}@{revision}")

    dest = base / name
    prefix = f"{name}-{revision}/{subdir}"
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for member in archive:
            if not member.isfile() or not member.name.startswith(prefix):
                continue
            rel = Path(member.name[len(prefix):])
            if rel.is_absolute() or ".." in rel.parts:
                raise SystemExit(f"Unsafe archive path: {member.name}")
            if rel.parts[0] not in {"Makefile", "LICENSE", "htdocs", "po", "root", "ucode"}:
                continue
            path = dest / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            with archive.extractfile(member) as src, path.open("xb") as out:
                shutil.copyfileobj(src, out)
            path.chmod(0o755 if member.mode & 0o111 else 0o644)

    makefile = dest / "Makefile"
    rules = makefile.read_text()
    include = "include $(TOPDIR)/feeds/luci/luci.mk"
    if include not in rules or not (dest / "root").is_dir():
        raise SystemExit(f"Incomplete LuCI package: {name}")
    if name == "luci-app-netspeedtest":
        # The upstream hook inspects Git remotes. No hook or checkout is needed.
        hook = "PKG_UNPACK=$(CURDIR)/.prepare.sh $(PKG_NAME) $(CURDIR) $(PKG_BUILD_DIR)"
        if hook not in rules:
            raise SystemExit("Unexpected netspeedtest unpack hook")
        rules = rules.replace(hook, "PKG_VERSION:=2026.12.11")
    if name == "luci-app-wolplus":
        rules = rules.replace(include, "LUCI_DEPENDS += +rpcd-mod-ucode\n" + include)
    # Retain the prebuilt JS assets. Old jsmin versions can damage ES6 syntax.
    makefile.write_text(rules.replace(include, "LUCI_MINIFY_JS:=0\n" + include))
    return name


def main(root):
    target = root / "package/baili-extra"
    listing = root / "baili-extra.list"
    if not (root / "feeds/luci/luci.mk").is_file() or not target.parent.is_dir():
        raise SystemExit("Expected an OpenWrt source tree after feeds update")
    if target.exists() or target.is_symlink():
        raise SystemExit(f"Refusing to replace existing sources: {target}")
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        staged = Path(tmp) / "packages"
        names = [stage(staged, *source) for source in SOURCES]
        manifest = Path(tmp) / "packages.list"
        manifest.write_text("".join(name + "\n" for name in names))
        staged.rename(target)
        manifest.replace(listing)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(f"Usage: {sys.argv[0]} <ImmortalWrt source directory>")
    main(Path(sys.argv[1]).resolve())
