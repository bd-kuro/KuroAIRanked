"""Builds for the heroes the main pipeline left out (derive.py BLOCKED: Open Hyper AI could not play them; the engine
can). Same source as fetch_od.py (OpenDota explorer, professional matches of 7.42 and 7.41), worked out the same way
in spirit: the start items most players buy, the items most players finish in the order of their median first
purchase, the most common fifteen-point skill order, and the most common talent per tier.

  python3 extra_heroes.py            prints the Lua rows (cached downloads in $KL_BUILDS_DATA/raw/extra_<id>.json)

The rows were pasted into builds_data.lua under "-- extra_heroes.py" (13 Dec 2026, heroes_fix; Lone Druid, Muerta and
Bex added by allheroes the same day).

Bex has too few professional games (3 in 7.41/7.42 on OpenDota), so its rows are not derived here: they are the
high-rank (Immortal bracket) 7.42a builds published by dota2protracker.com (guides/bex-and-bogg-pos4: 1002 games;
pos5: 779 games), copied by hand into BEX below: start items bought by 45%+, the core items in their timing order,
the most common order of the first ten points and the most-picked talent per tier. Points 11-15 are not shown
there: they take the ultimate at points 11 and 15 (levels 12 and 18) and finish the half-levelled spell (marked
"11-15 GUESS" in src)."""
import collections
import json
import os
import statistics as st
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import skill_order  # noqa: E402

DATA = os.environ.get("KL_BUILDS_DATA", "/home/claude/builds_data") + "/raw/"
# hero: (OpenDota id, ability name fixes, groups: position -> filter on a row)
SUP = lambda r: (r.get("obs_placed") or 0) + (r.get("sen_placed") or 0) >= 4
CORE = lambda r: not SUP(r)
LANE = lambda n: (lambda r: CORE(r) and r.get("lane_role") == n)
HEROES = {
    "npc_dota_hero_dark_willow": (119, {}, {4: SUP, 5: SUP}),
    "npc_dota_hero_wisp": (91, {"wisp_tether_break": "wisp_tether"}, {1: CORE, 2: CORE, 3: CORE, 4: SUP, 5: SUP}),
    # allheroes: by lane for the cores (lane_role 1 safe, 2 mid, 3 off); a group under 20 games takes the nearest's
    "npc_dota_hero_lone_druid": (80, {}, {1: LANE(1), 2: LANE(2), 3: LANE(3), 4: SUP, 5: SUP}),
    "npc_dota_hero_muerta": (138, {}, {1: LANE(1), 2: LANE(2), 3: LANE(3), 4: SUP, 5: SUP}),
}
ULT = {"npc_dota_hero_dark_willow": "dark_willow_terrorize", "npc_dota_hero_wisp": "wisp_relocate",
       "npc_dota_hero_lone_druid": "lone_druid_true_form", "npc_dota_hero_muerta": "muerta_pierce_the_veil"}
# Bex (see the top): dota2protracker.com, 7.42a, high-rank games, fetched 13 Dec 2026. Positions 1-3 take pos 4's.
_BH, _BG, _BS, _BU = "bex_cosmic_horrors", "bex_eldritch_grasp", "bex_shriek", "bex_howling_mass"
_BT = ["special_bonus_unique_bex_cosmic_horrors_cooldown", "special_bonus_unique_bex_howling_mass_cooldown",
       "special_bonus_unique_bex_engorge_shield_per_hero", "special_bonus_unique_bex_horror_haste"]
BEX = {
    4: dict(n=1002, start=["item_blood_grenade", "item_tango", "item_magic_stick"],
            build=[("item_boots", "b"), ("item_magic_wand", "e"), ("item_arcane_boots", "b"), ("item_essence_distiller", "c"),
                   ("item_consecrated_wraps", "c"), ("item_blink", "c"), ("item_aghanims_shard", "x")],
            order=[_BH, _BS, _BS, _BG, _BS, _BU, _BS, _BH, _BH, _BH] + [_BU, _BG, _BG, _BG, _BU]),
    5: dict(n=779, start=["item_blood_grenade", "item_tango", "item_magic_stick"],
            build=[("item_boots", "b"), ("item_magic_wand", "e"), ("item_arcane_boots", "b"), ("item_blink", "c"),
                   ("item_ghost", "c"), ("item_aghanims_shard", "x"), ("item_glimmer_cape", "c")],
            order=[_BH, _BG, _BH, _BG, _BH, _BU, _BH, _BG, _BG, _BS] + [_BU, _BS, _BS, _BS, _BU]),
}
CONSUMABLE = {"tango", "flask", "clarity", "faerie_fire", "enchanted_mango", "blood_grenade", "tpscroll", "ward_observer", "ward_sentry",
              "ward_dispenser", "dust", "smoke_of_deceit", "famango", "great_famango", "greater_famango", "gem", "tome_of_knowledge",
              "aegis", "cheese", "refresher_shard", "chasm_stone"}
STANDALONE = {"boots", "blink", "ghost", "wind_lace", "aghanims_shard", "magic_wand", "bottle", "infused_raindrop", "quelling_blade"}
BOOTS = {"boots", "tranquil_boots", "arcane_boots", "phase_boots", "power_treads", "guardian_greaves", "boots_of_bearing", "travel_boots"}


def q(sql):
    url = "https://api.opendota.com/api/explorer?sql=" + urllib.parse.quote(sql)
    for i in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "builds-fetch"}), timeout=150) as r:
                d = json.loads(r.read())
            if d.get("err"):
                raise RuntimeError(str(d["err"])[:300])
            return d["rows"]
        except Exception as e:  # noqa: BLE001
            print("retry", i, repr(e)[:200], file=sys.stderr)
            time.sleep(8 * (i + 1))
    raise SystemExit("failed")


def const(name):
    path = DATA + "const_%s.json" % name
    if not os.path.exists(path):
        with urllib.request.urlopen(urllib.request.Request("https://api.opendota.com/api/constants/" + name,
                                                           headers={"User-Agent": "builds-fetch"}), timeout=60) as r:
            open(path, "wb").write(r.read())
    return json.load(open(path))


def rows_for(hid):
    path = DATA + "extra_%d.json" % hid
    if not os.path.exists(path):
        rows = q("select pm.match_id, pm.player_slot, pm.lane_role, pm.purchase_log, pm.ability_upgrades_arr, pm.obs_placed, "
                 "pm.sen_placed, mp.patch, m.duration from player_matches pm join match_patch mp using(match_id) join matches m "
                 "using(match_id) where pm.hero_id = %d and mp.patch in ('7.42','7.41') and m.duration > 900 "
                 "order by pm.match_id desc limit 300" % hid)
        json.dump(rows, open(path, "w"))
    return [r for r in json.load(open(path)) if r.get("purchase_log") and r.get("ability_upgrades_arr")]


def derive(hero, rows, ids, items, fix, allowed):
    n = len(rows)
    # start: each (item, count) most players buy before the horn
    starts = collections.Counter()
    for r in rows:
        for k, v in collections.Counter(p["key"] for p in r["purchase_log"] if p["time"] <= 0).items():
            starts[(k, v)] += 1
    start = []
    for (k, v), c in starts.most_common():
        if c / n >= 0.45 and "item_" + k in allowed and k not in ("ward_observer", "ward_sentry", "ward_dispenser", "smoke_of_deceit"):
            if not any(s == k for s, _ in start):
                start.append((k, v))
    start_names = []
    for k, v in start:
        start_names.append("item_double_" + k if v == 2 and "item_double_" + k in allowed else "item_" + k)
    # items: finished (composite or standalone), bought by 20%+, in the order of the median first purchase
    first = collections.defaultdict(list)
    for r in rows:
        seen = {}
        for p in r["purchase_log"]:
            if p["time"] > 0 and p["key"] not in seen:
                seen[p["key"]] = p["time"]
        for k, t in seen.items():
            first[k].append(t)
    cands = []
    for k, ts in first.items():
        it = items.get(k, {})
        if k in CONSUMABLE or "item_" + k not in allowed:
            continue
        if it.get("components") or k in STANDALONE:
            cands.append((st.median(ts), len(ts) / n, k))
    comps = set()
    for _, f, k in cands:
        if f < 0.2:
            continue                      # a rare upgrade does not hide the item it is built from
        for c in items.get(k, {}).get("components") or []:
            comps.add(c)
    build = []
    for t, f, k in sorted(cands):
        if f < 0.2 or (k in comps and k not in STANDALONE and k not in BOOTS):
            continue
        if "item_" + k in start_names:
            continue                      # bought before the horn already (Muerta's wand): not a second time
        tag = "b" if k in BOOTS else ("e" if (items.get(k, {}).get("cost") or 0) <= 1000 else ("c" if f >= 0.4 else "s"))
        if k == "aghanims_shard":
            tag = "x"
        build.append(("item_" + k, tag))
    # skill order and talents: the same consensus as derive.py (skill_order.py)
    order, talents, ult, err = skill_order.consensus(hero, [[fix.get(ids.get(str(a)), ids.get(str(a))) for a in r["ability_upgrades_arr"]]
                                                            for r in rows])
    if err or ult != ULT[hero]:
        raise SystemExit("%s: %s" % (hero, err or "ultimate %s, expected %s" % (ult, ULT[hero])))
    return start_names, build, order, talents


def lua_row(pos, n, src, start, build, order, ult, talents):
    ab = []
    for x in order:
        if x != ult and x not in ab:
            ab.append(x)
    ab = ab[:3] + [ult]
    digits = "".join(str(ab.index(x) + 1) for x in order)
    s = lambda xs: ", ".join("'%s'" % x for x in xs)
    b = ", ".join("{ '%s', '%s' }" % (k, t) for k, t in build)
    tl = ", ".join("[%d] = '%s'" % (i + 1, x) for i, x in enumerate(talents) if x)
    big = [k for k, t in build if t in ("c", "s")]
    sell = "'%s', 'item_magic_wand'" % big[min(1, len(big) - 1)] if big else ""     # the wand goes when the second big item is in
    return ("\t\t[%d] = { n = %d, src = '%s', start = { %s }, build = { %s }, alts = {  }, sell = { %s }, ult = '%s', "
            "ab = { %s }, order = '%s', talents = { %s } },") % (pos, n, src, s(start), b, sell, ult, s(ab), digits, tl)


COMMENTS = {
    "npc_dota_hero_dark_willow": [
        "-- extra_heroes.py (heroes_fix, 13 Dec 2026): Dark Willow and Io, left out of the main pipeline while Open Hyper AI could",
        "-- not play them; OpenDota explorer, professional matches of 7.42 and 7.41 (pos 1-3 Io = no wards placed, pos 4-5 = wards)."],
    "npc_dota_hero_lone_druid": [
        "-- extra_heroes.py (allheroes, 13 Dec 2026): Lone Druid and Muerta (OpenDota explorer, professional matches of 7.42 and",
        "-- 7.41, cores by lane), Bex (too few professional games: dota2protracker.com high-rank 7.42a builds, points 11-15 GUESS).",
        "-- Lone Druid's rows are the player's purchases: most of the big items go on the Spirit Bear."],
}


def lua_lines(allowed):
    """The rows of the heroes above, as lines of the heroes table (gen_lua.py puts them first)."""
    ids, items = const("ability_ids"), const("items")
    out = []
    for hero, (hid, fix, groups) in HEROES.items():
        rows = rows_for(hid)
        out += ["\t" + c for c in COMMENTS.get(hero, [])]
        out.append("\t['%s'] = {" % hero)
        ult = ULT[hero]
        made = {}
        for pos in range(1, 6):
            g = groups.get(pos)
            sub = [r for r in rows if g is not None and g(r)]
            src_pos = pos
            if len(sub) < 20:            # no group of its own: the nearest role's (as gen_lua.py marks it)
                big = [p for p in groups if sum(1 for r in rows if groups[p](r)) >= 20]
                near = min(big, key=lambda p: (abs(p - pos), p))
                sub, src_pos = [r for r in rows if groups[near](r)], near
            patches = sorted({r["patch"] for r in sub}, reverse=True)
            src = "+".join(patches) + ("" if src_pos == pos else " (pos %d)" % src_pos)
            key = id(groups.get(src_pos))
            if key not in made:
                made[key] = derive(hero, sub, ids, items, fix, allowed)
            start, build, order, talents = made[key]
            out.append(lua_row(pos, len(sub), src, start, build, order, ult, talents))
        out.append("\t},")
    out.append("\t['npc_dota_hero_bex'] = {")
    for pos in range(1, 6):
        b = BEX[5 if pos == 5 else 4]
        src = "7.42a d2pt high-rank" + ("" if pos >= 4 else " (pos 4)") + ", 11-15 GUESS"
        if not skill_order.valid(b["order"], _BU):
            raise SystemExit("Bex pos %d: not a valid order" % pos)
        out.append(lua_row(pos, b["n"], src, b["start"], b["build"], b["order"], _BU, _BT))
    out.append("\t},")
    return out


def main():
    lua = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "app", "kuroladder", "dota", "overlay", "bots",
                            "kuro", "builds_data.lua")).read()
    import re
    line = next(x for x in lua.splitlines() if x.startswith("items = {"))
    print("\n".join(lua_lines(set(re.findall(r"(item_\w+) = true", line)))))


if __name__ == "__main__":
    main()
