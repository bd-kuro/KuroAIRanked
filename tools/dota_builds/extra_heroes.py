"""Builds for the heroes the main pipeline left out (derive.py BLOCKED: Open Hyper AI could not play them; the engine
can). Same source as fetch_od.py (OpenDota explorer, professional matches of 7.42 and 7.41), worked out the same way
in spirit: the start items most players buy, the items most players finish in the order of their median first
purchase, the most common fifteen-point skill order, and the most common talent per tier.

  python3 extra_heroes.py            prints the Lua rows (cached downloads in $KL_BUILDS_DATA/raw/extra_<id>.json)

The rows were pasted into builds_data.lua under "-- extra_heroes.py" (13 Dec 2026, heroes_fix)."""
import collections
import json
import os
import statistics as st
import sys
import time
import urllib.parse
import urllib.request

DATA = os.environ.get("KL_BUILDS_DATA", "/home/claude/builds_data") + "/raw/"
# hero: (OpenDota id, ability name fixes, groups: position -> filter on a row)
SUP = lambda r: (r.get("obs_placed") or 0) + (r.get("sen_placed") or 0) >= 4
CORE = lambda r: not SUP(r)
HEROES = {
    "npc_dota_hero_dark_willow": (119, {}, {4: SUP, 5: SUP}),
    "npc_dota_hero_wisp": (91, {"wisp_tether_break": "wisp_tether"}, {1: CORE, 2: CORE, 3: CORE, 4: SUP, 5: SUP}),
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


def derive(rows, ids, items, fix, allowed):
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
        tag = "b" if k in BOOTS else ("e" if (items.get(k, {}).get("cost") or 0) <= 1000 else ("c" if f >= 0.4 else "s"))
        if k == "aghanims_shard":
            tag = "x"
        build.append(("item_" + k, tag))
    # skill order and talents
    seqs, tal = collections.Counter(), collections.defaultdict(collections.Counter)
    for r in rows:
        names = [fix.get(ids.get(str(a)), ids.get(str(a))) for a in r["ability_upgrades_arr"]]
        basic = [x for x in names if x and not x.startswith("special_bonus")]
        if len(basic) >= 15:
            seqs[tuple(basic[:15])] += 1
        for i, x in enumerate([x for x in names if x and x.startswith("special_bonus")][:4]):
            tal[i][x] += 1
    order = list(seqs.most_common(1)[0][0])
    talents = [tal[i].most_common(1)[0][0] for i in range(4) if tal[i] and tal[i].most_common(1)[0][1] >= 0.15 * n]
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
    tl = ", ".join("[%d] = '%s'" % (i + 1, x) for i, x in enumerate(talents))
    big = [k for k, t in build if t in ("c", "s")]
    sell = "'%s', 'item_magic_wand'" % big[min(1, len(big) - 1)] if big else ""     # the wand goes when the second big item is in
    return ("\t\t[%d] = { n = %d, src = '%s', start = { %s }, build = { %s }, alts = {  }, sell = { %s }, ult = '%s', "
            "ab = { %s }, order = '%s', talents = { %s } },") % (pos, n, src, s(start), b, sell, ult, s(ab), digits, tl)


def main():
    ids, items = const("ability_ids"), const("items")
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    lua = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "app", "kuroladder", "dota", "overlay", "bots",
                            "kuro", "builds_data.lua")).read()
    import re
    line = next(x for x in lua.splitlines() if x.startswith("items = {"))
    allowed = set(re.findall(r"(item_\w+) = true", line))
    for hero, (hid, fix, groups) in HEROES.items():
        rows = rows_for(hid)
        print("\t['%s'] = {" % hero)
        ult = {"npc_dota_hero_dark_willow": "dark_willow_terrorize", "npc_dota_hero_wisp": "wisp_relocate"}[hero]
        made = {}
        for pos in range(1, 6):
            g = groups.get(pos)
            sub = [r for r in rows if g is not None and g(r)]
            src_pos = pos
            if len(sub) < 20:            # no group of its own: the nearest role's (as gen_lua.py marks it)
                near = min(groups, key=lambda p: abs(p - pos))
                sub, src_pos = [r for r in rows if groups[near](r)], near
            patches = sorted({r["patch"] for r in sub}, reverse=True)
            src = "+".join(patches) + ("" if src_pos == pos else " (pos %d)" % src_pos)
            key = id(groups.get(src_pos))
            if key not in made:
                made[key] = derive(sub, ids, items, fix, allowed)
            start, build, order, talents = made[key]
            print(lua_row(pos, len(sub), src, start, build, order, ult, talents))
        print("\t},")


if __name__ == "__main__":
    main()
