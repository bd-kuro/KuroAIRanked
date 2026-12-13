#!/usr/bin/env python3
"""Collect the game files the generator reads into one folder (the game's own layout), read-only.

    python3 tools/herodata/fetch_src.py --vpk ".../dota 2 beta/game/dota/pak01_dir.vpk" --out /tmp/herodata_src
    python3 tools/herodata/fetch_src.py --mirror --out /tmp/herodata_src

--vpk reads a local Dota install (nothing in the install is written). --mirror downloads the same files from the
public SteamDatabase game-tracking mirror. Either way every file is checked against manifest_7.42a.txt (hashes of
Will's install); a mismatch means the patch moved: regenerate, check the curated keys, write a new manifest
(--write-manifest) and say so in the report.
"""
import argparse
import hashlib
import os
import re
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from herodata import vpk  # noqa: E402

MANIFEST = os.path.join(HERE, "manifest_7.42a.txt")
MIRROR = "https://raw.githubusercontent.com/SteamDatabase/GameTracking-Dota2/master/game/dota/pak01_dir/"
BASE_FILES = ["scripts/npc/npc_heroes.txt", "scripts/npc/npc_abilities.txt", "scripts/npc/items.txt",
              "scripts/npc/npc_units.txt", "scripts/npc/neutral_items.txt", "scripts/npc/bot_roles.txt",
              "scripts/npc/npc_ability_ids.txt", "resource/localization/abilities_english.txt"]


def norm_hash(path):
    b = open(path, "rb").read().replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    if b.startswith(b"\xef\xbb\xbf"):
        b = b[3:]
    return hashlib.sha256(b).hexdigest()


def manifest():
    out = {}
    for line in open(MANIFEST, encoding="utf-8"):
        if line.strip() and not line.startswith("#"):
            h, p = line.split(None, 1)
            out[p.strip()] = h
    return out


def hero_files(out):
    txt = open(os.path.join(out, "scripts/npc/npc_heroes.txt"), encoding="utf-8", errors="replace").read()
    return ["scripts/npc/" + m for m in re.findall(r'#base\s+"(heroes/[^"]+)"', txt)]


def main(argv=None):
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--vpk", help="path to the game's pak01_dir.vpk")
    g.add_argument("--mirror", action="store_true")
    ap.add_argument("--out", required=True)
    ap.add_argument("--write-manifest", action="store_true")
    a = ap.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    if a.vpk:
        vpk.extract(a.vpk, a.out, set(BASE_FILES) | {"scripts/npc/heroes/"})
    else:
        for rel in BASE_FILES:
            _get(rel, a.out)
        for rel in hero_files(a.out):
            _get(rel, a.out)
    files = BASE_FILES + hero_files(a.out)
    have = {rel: norm_hash(os.path.join(a.out, rel)) for rel in files if os.path.isfile(os.path.join(a.out, rel))}
    if a.write_manifest:
        with open(MANIFEST, "w", encoding="utf-8", newline="\n") as f:
            f.write("# sha256 of each file after CRLF->LF and BOM strip\n")
            for rel in files:
                f.write("%s  %s\n" % (have[rel], rel))
        print("manifest written:", len(have))
        return 0
    want = manifest()
    bad = [rel for rel in set(want) | set(have) if want.get(rel) != have.get(rel)]
    print("%d files, %d differ from the 7.42a manifest" % (len(have), len(bad)))
    for rel in sorted(bad):
        print("  DIFF", rel)
    return 1 if bad else 0


def _get(rel, out):
    dst = os.path.join(out, rel)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with urllib.request.urlopen(MIRROR + rel, timeout=60) as r, open(dst, "wb") as f:
        f.write(r.read())


if __name__ == "__main__":
    sys.exit(main())
