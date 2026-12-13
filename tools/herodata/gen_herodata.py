#!/usr/bin/env python3
"""Generate the Dota engine's data tables (bots/kl/data/*.lua) and the rich JSON from the game's KV files.

    python3 tools/herodata/gen_herodata.py --src DIR      # DIR = game layout: scripts/npc/..., resource/localization/...
    python3 tools/herodata/gen_herodata.py --from-json    # rebuild the Lua from the committed JSON (no game files)

Get DIR with tools/herodata/fetch_src.py (reads a local Dota install's pak01_dir.vpk, or the public mirror, and
checks every file against manifest_7.42a.txt, the hashes of Will's install).
"""
import argparse
import datetime
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.dirname(HERE))

from herodata import extract as E  # noqa: E402
from herodata import build as B    # noqa: E402

ENGINE = os.path.join(REPO, "app", "kuroladder", "dota", "engine")
LUA_DIR = os.path.join(ENGINE, "bots", "kl", "data")
JSON_PATH = os.path.join(ENGINE, "herodata.json")


# ----------------------------------------------------------------------------------------------- build
def build_all(src):
    S = E.load_sources(src)
    base = S["heroes"].get("npc_dota_hero_base", {})
    cur = B.parse_curated(B.CURATED)
    cur_items = B.parse_curated(B.CURATED_ITEMS)
    problems = []
    heroes, abilities, rich_abil = {}, {}, {}
    used_cur = set()
    for hn in S["hero_order"]:
        h = S["heroes"][hn]
        if hn in ("npc_dota_hero_base", "npc_dota_hero_target_dummy") or not h.get("HeroID"):
            continue
        hr = E.build_hero(hn, h, base, S)
        slots = {}
        for i in range(1, 36):
            a = h.get("Ability%d" % i)
            if isinstance(a, str) and a and not a.startswith("special_bonus"):
                slots[a] = i
        names = [a for a, rec in S["hero_abils"].items() if rec.get("__hero") == hn and not a.endswith("_ad")
                 and not a.startswith("special_bonus")]
        for a in slots:
            if a not in names and not B.FILLER.search(a) and (a in S["hero_abils"] or a in S["generic"]):
                names.append(a)
        bar, innate = [], None
        for an in names:
            raw = E.resolve_inherit(an, S["hero_abils"]) if an in S["hero_abils"] else S["generic"].get(an)
            if not isinstance(raw, dict):
                continue
            rec = E.build_ability(an, raw, S["loc"], hero=hn, slot=slots.get(an))
            if an in abilities:
                problems.append("ability %s defined twice (%s, %s)" % (an, abilities[an]["hero"], hn))
            c = cur.get(an)
            if c:
                used_cur.add(an)
            abilities[an] = B.engine_ability(rec, c, problems)
            rich_abil[an] = rec
        for an, i in sorted(slots.items(), key=lambda x: x[1]):
            if B.FILLER.search(an) or an not in abilities:
                continue
            if abilities[an]["innate"] and innate is None:
                innate = an
                continue
            if abilities[an]["innate"]:
                continue
            bar.append(an)
        if innate is None:
            for an in names:
                if an in abilities and abilities[an]["innate"]:
                    innate = an
                    break
        hr["bar"], hr["innate"] = bar, innate
        heroes[hn] = dict(engine=B.engine_hero(hr), rich=hr)
    for an in cur:
        if an not in used_cur:
            problems.append("curated %s matches no hero ability" % an)
    # items
    recipes = {}
    for iname, it in S["items"].items():
        if iname.startswith("item_recipe_") and isinstance(it, dict):
            res = it.get("ItemResult")
            reqs = it.get("ItemRequirements") or {}
            first = next((v for v in reqs.values() if isinstance(v, str)), None)
            if res and first:
                parts = [p.strip() for p in first.replace("*", "").split(";") if p.strip()]
                cost = E._try_num(it.get("ItemCost"))
                if cost:
                    parts.append(iname)
                recipes[res] = parts
    items, used_items = {}, set()
    for iname, it in S["items"].items():
        if not isinstance(it, dict) or iname.startswith("item_recipe_"):
            continue
        rec = E.build_ability(iname, it, S["loc"], is_item=True)
        if str(it.get("ItemPurchasable", "1")) == "0" and not rec["is_neutral"] and iname not in cur_items:
            # unpurchasable non-neutral items are event/test items, except the few real ones (Aegis, cheese ...)
            if not re.match(r"item_(aegis|cheese|refresher_shard|ultimate_scepter_roshan|ultimate_scepter_2|"
                            r"aghanims_shard_roshan|smoke|gem|tpscroll|famango|great_famango|greater_famango|"
                            r"roshans_banner)", iname):
                continue
        c = cur_items.get(iname)
        if c:
            used_items.add(iname)
        items[iname] = B.engine_item(rec, c, problems, recipes)
    for iname in cur_items:
        if iname not in used_items:
            problems.append("curated item %s not in items.txt" % iname)
    # units
    ur, _ = E.kv.load(os.path.join(src, "scripts", "npc", "npc_units.txt"))
    units = {}
    for un, u in ur.get("DOTAUnits", {}).items():
        if isinstance(u, dict) and B.UNIT_PAT.match(un):
            units[un] = B.engine_unit(un, u)
    meta = dict(version=B.PATCH, built=datetime.date.today().isoformat(),
                source="Dota 2 game files (pak01_dir.vpk scripts/npc, abilities_english), patch %s" % B.PATCH,
                counts=dict(heroes=len(heroes), abilities=len(abilities), items=len(items), units=len(units)))
    return dict(meta=meta, heroes=heroes, abilities=abilities, rich_abilities=rich_abil, items=items, units=units,
                problems=problems)


# ----------------------------------------------------------------------------------------------- Lua writer
LUA_KEYWORDS = {"and", "break", "do", "else", "elseif", "end", "false", "for", "function", "if", "in", "local", "nil",
                "not", "or", "repeat", "return", "then", "true", "until", "while", "goto"}
_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def lua_str(s):
    s = str(s)
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "") + '"'


def lua_num(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    r = repr(round(v, 6))
    return r[:-2] if r.endswith(".0") else r


def lua_key(k):
    if isinstance(k, int) or (isinstance(k, str) and k.isdigit()):
        return "[%s]" % int(k)
    if _IDENT.match(k) and k not in LUA_KEYWORDS:
        return k
    return "[%s]" % lua_str(k)


def lua_val(v, ind=0, inline=False):
    if v is None:
        return "nil"
    if isinstance(v, bool) or isinstance(v, (int, float)):
        return lua_num(v)
    if isinstance(v, str):
        return lua_str(v)
    if isinstance(v, (list, tuple)):
        return "{ " + ", ".join(lua_val(x, ind + 1, True) for x in v) + " }" if v else "{}"
    if isinstance(v, dict):
        items = [(k, x) for k, x in v.items() if x is not None]
        if not items:
            return "{}"
        small = all(not isinstance(x, (dict, list)) or (isinstance(x, list) and len(x) <= 6
                                                        and not any(isinstance(y, (dict, list)) for y in x))
                    for _, x in items)
        scalars = all(not isinstance(x, (dict, list)) for _, x in items)
        if inline or scalars or (small and len(items) <= 6):
            return "{ " + ", ".join("%s = %s" % (lua_key(k), lua_val(x, ind + 1, True)) for k, x in items) + " }"
        pad = "  " * (ind + 1)
        return "{\n" + ",\n".join("%s%s = %s" % (pad, lua_key(k), lua_val(x, ind + 1)) for k, x in items) + \
            "\n" + "  " * ind + "}"
    raise TypeError(type(v))


def lua_file(header, table, top_order=None):
    lines = ["-- " + h for h in header]
    lines.append("-- GENERATED by tools/herodata/gen_herodata.py. Do not edit; change curated.py and regenerate.")
    lines.append("return {")
    keys = list(table.keys())
    if top_order:
        keys = [k for k in top_order if k in table] + [k for k in keys if k not in top_order]
    for k in keys:
        if table[k] is None:
            continue
        lines.append("  %s = %s," % (lua_key(k), lua_val(table[k], 1)))
    lines.append("}")
    return "\n".join(lines) + "\n"


def strip_ability_for_lua(a):
    a = dict(a)
    a.pop("source", None)
    if not a.get("mods"):
        a.pop("mods", None)
    return a


def write_all(data, lua_dir=LUA_DIR, json_path=JSON_PATH):
    data = json.loads(json.dumps(data, sort_keys=True))     # same key order from --src and --from-json
    os.makedirs(lua_dir, exist_ok=True)
    meta = data["meta"]
    hdr = ["Dota 2 %s data for the KuroLadder engine (INTERFACES.md section 6)." % meta["version"],
           "Source: %s." % meta["source"]]
    ab = {"version": meta["version"], "built": meta["built"]}
    for k in sorted(data["abilities"]):
        ab[k] = strip_ability_for_lua(data["abilities"][k])
    he = {"version": meta["version"], "built": meta["built"]}
    for k in sorted(data["heroes"]):
        he[k] = data["heroes"][k]["engine"]
    it = {"version": meta["version"], "built": meta["built"]}
    for k in sorted(data["items"]):
        it[k] = strip_ability_for_lua(data["items"][k])
    un = {"version": meta["version"], "built": meta["built"]}
    for k in sorted(data["units"]):
        un[k] = data["units"][k]
    files = {"abilities.lua": ab, "heroes.lua": he, "items.lua": it, "units.lua": un}
    for fn, t in files.items():
        with open(os.path.join(lua_dir, fn), "w", encoding="utf-8", newline="\n") as f:
            f.write(lua_file(hdr, t, ["version", "built"]))
    js = dict(meta=meta, heroes=data["heroes"], abilities=data["abilities"], rich_abilities=data["rich_abilities"],
              items=data["items"], units=data["units"], problems=data["problems"])
    with open(json_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(js, f, indent=1, sort_keys=True)
        f.write("\n")
    return files


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", help="folder with the game's scripts/npc and resource/localization")
    ap.add_argument("--from-json", action="store_true", help="rebuild Lua from the committed JSON")
    ap.add_argument("--lua-dir", default=LUA_DIR)
    ap.add_argument("--json", default=JSON_PATH)
    a = ap.parse_args(argv)
    if a.from_json:
        data = json.load(open(a.json, encoding="utf-8"))
    elif a.src:
        data = build_all(a.src)
    else:
        ap.error("give --src DIR or --from-json")
    write_all(data, a.lua_dir, a.json)
    m = data["meta"]["counts"]
    print("heroes %(heroes)d  abilities %(abilities)d  items %(items)d  units %(units)d" % m)
    for p in data["problems"]:
        print("PROBLEM", p)
    return 1 if data["problems"] else 0


if __name__ == "__main__":
    sys.exit(main())
