"""Read-only verification of the two RE-CP-03 FIT formats."""
import gzip
import hashlib
import lzma
import struct
import zlib


def require(ok, what):
    if not ok:
        raise ValueError(what)


def tree(blob):
    """Read FDT properties without interpreting or executing any payload."""
    magic, size, start, strings, _, _, _, _, slen, length = struct.unpack_from(">10I", blob)
    end = start + length
    require(magic == 0xd00dfeed and len(blob) >= size >= strings + slen and end <= size,
            "bad device tree header")
    names, nodes, pos = [], {}, start
    while pos + 4 <= end:
        token, = struct.unpack_from(">I", blob, pos)
        pos += 4
        if token == 1:
            stop = blob.index(b"\0", pos, end)
            names.append(blob[pos:stop].decode())
            key = "/".join(names) or "/"
            require(key not in nodes, "duplicate node " + key)
            nodes[key] = {}
            pos = (stop + 4) & ~3
        elif token == 2:
            names.pop()
        elif token == 3:
            n, index = struct.unpack_from(">II", blob, pos)
            pos += 8
            off = strings + index
            field = blob[off:blob.index(b"\0", off, strings + slen)].decode()
            node = nodes["/".join(names) or "/"]
            require(pos + n <= end and field not in node, "invalid field " + field)
            node[field] = blob[pos:pos + n]
            pos = (pos + n + 3) & ~3
        elif token == 4:
            continue
        elif token == 9:
            require(not names, "incomplete device tree")
            return nodes
        else:
            raise ValueError("bad device tree token")
    raise ValueError("missing end of device tree")


def verify_fit(blob, layout, *, recovery=False, version="6.12.121"):
    """Validate the active configuration, hashes and OS payload of one FIT."""
    require(layout in ("split", "production"), "unknown storage layout")
    split = layout == "split"
    require(split or not recovery, "production recovery is not an upgrade image")
    fit = tree(blob)
    config = fit["/configurations"]["default"].rstrip(b"\0").decode()
    require(config == "config-1", "unexpected boot profile")
    chosen = fit["/configurations/" + config]
    require(("ramdisk" in chosen) == recovery, "unexpected initramfs setting")
    require(("loadables" in chosen) == (not split), "incorrect FIT type")
    kinds = {"kernel": "kernel", "fdt": "flat_dt"}
    if recovery:
        kinds["ramdisk"] = "ramdisk"
    if not split:
        kinds["loadables"] = "filesystem"
    components = {}
    last = struct.unpack_from(">I", blob, 4)[0]
    for key, kind in kinds.items():
        node = "/images/" + chosen[key].rstrip(b"\0").decode()
        props = fit[node]
        require(props["type"] == kind.encode() + b"\0" and props["arch"] == b"arm64\0",
                "invalid component " + node)
        if split:
            data = props["data"]
        else:
            pos = int.from_bytes(props["data-position"], "big")
            size = int.from_bytes(props["data-size"], "big")
            require(pos >= last and size and pos % 4096 == 0 and pos + size <= len(blob),
                    "invalid external extent " + node)
            data = blob[pos:pos + size]
            last = pos + size
        hashes = set()
        for path, child in fit.items():
            if not path.startswith(node + "/hash"):
                continue
            alg = child["algo"].rstrip(b"\0").decode()
            require(alg in {"crc32", "sha1", "sha256"}, "unknown FIT hash")
            check = (struct.pack(">I", zlib.crc32(data)) if alg == "crc32"
                     else hashlib.new(alg, data).digest())
            require(child["value"] == check, node + " FIT " + alg + " failed")
            hashes.add(alg)
        require("crc32" in hashes and hashes & {"sha1", "sha256"}, "missing FIT integrity checks")
        if key == "kernel":
            addr = 0x48000000 if split else 0x44000000
            require(props["load"] == props["entry"] == addr.to_bytes(4, "big"), "wrong load or entry")
            require(props["compression"] == (b"lzma\0" if split else b"gzip\0"), "wrong compression")
            kernel = lzma.decompress(data) if split else gzip.decompress(data)
            require(kernel[56:60] == b"ARMd" and b"Linux version " + version.encode() + b" " in kernel,
                    "incorrect kernel binary")
            if not split:
                require(len(kernel) < 0x46000000 - addr, "kernel overlaps production bootloader input")
        if key == "fdt" and not split:
            require(props["load"] == bytes.fromhex("43f00000"), "invalid production DTB load address")
        if key == "loadables":
            require(data.startswith(b"hsqs"), "missing FIT SquashFS")
        components[key] = data

    dt = tree(components["fdt"])
    compatible = dt["/"]["compatible"].split(b"\0")
    board = b"jdcloud,re-cp-03-legacy" if split else b"jdcloud,re-cp-03"
    require(compatible[0] == board and b"mediatek,mt7986a" in compatible, "incorrect board")
    chosen = dt["/chosen"]
    root = b"root=PARTLABEL=rootfs" if split else b"root=/dev/fit0"
    args = [x.rstrip(b"\0").split() for k, x in chosen.items() if k in ("bootargs-override", "bootargs")]
    require(args and all(root in a and b"rootwait" in a for a in args), "wrong kernel boot arguments")
    labels = {path: node for path, node in dt.items() if "partname" in node}
    require(any(v["partname"] == b"factory\0" for v in labels.values()), "missing factory partition")
    production = [v for v in labels.values() if v["partname"] == b"production\0"]
    if split:
        require(not production and "rootdisk" not in chosen, "unexpected production partition")
    else:
        require(len(production) == 1 and production[0]["phandle"] == chosen["rootdisk"],
                "rootdisk is not production")
    for n in range(1, 5):
        require(any(path.endswith(f"/ports/port@{n}") and props.get("label") == f"lan{n}\0".encode()
                    for path, props in dt.items()), f"wrong label for port {n}")
    return components
