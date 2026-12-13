"""Read-only reader for Valve VPK v1/v2 directory files (pak01_dir.vpk + pak01_NNN.vpk). No dependencies."""
import os
import struct


def read_dir(path):
    """-> (entries {path: (archive, offset, length, preload)}, data_offset, open file)"""
    f = open(path, "rb")
    sig, ver, tree = struct.unpack("<III", f.read(12))
    if sig != 0x55AA1234:
        raise ValueError("not a VPK: %s" % path)
    if ver == 2:
        f.read(16)
    header = 12 + (16 if ver == 2 else 0)
    ents = {}

    def cstr():
        b = bytearray()
        while True:
            c = f.read(1)
            if c in (b"\0", b""):
                return b.decode("utf-8", "replace")
            b += c

    while True:
        ext = cstr()
        if not ext:
            break
        while True:
            p = cstr()
            if not p:
                break
            while True:
                n = cstr()
                if not n:
                    break
                _crc, pre, arc, off, ln, _term = struct.unpack("<IHHIIH", f.read(18))
                predata = f.read(pre)
                full = (p + "/" if p != " " else "") + n + ("." + ext if ext != " " else "")
                ents[full] = (arc, off, ln, predata)
    return ents, header + tree, f


def read_file(dir_path, ents, data_offset, f, name):
    arc, off, ln, pre = ents[name]
    if arc == 0x7FFF:
        f.seek(data_offset + off)
        return pre + f.read(ln)
    base = dir_path[: -len("_dir.vpk")]
    with open("%s_%03d.vpk" % (base, arc), "rb") as g:
        g.seek(off)
        return pre + g.read(ln)


def extract(dir_path, out_dir, wanted):
    """Copy the files whose path is in `wanted` (or starts with an entry ending in '/') to out_dir."""
    ents, doff, f = read_dir(dir_path)
    done = []
    try:
        for k in ents:
            if k in wanted or any(w.endswith("/") and k.startswith(w) for w in wanted):
                o = os.path.join(out_dir, k)
                os.makedirs(os.path.dirname(o), exist_ok=True)
                with open(o, "wb") as g:
                    g.write(read_file(dir_path, ents, doff, f, k))
                done.append(k)
    finally:
        f.close()
    return done
