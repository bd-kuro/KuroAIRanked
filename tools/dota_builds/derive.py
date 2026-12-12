"""Real builds per hero and role from professional matches (OpenDota explorer rows in builds_data/raw/pm_*.json).
Writes builds_data/builds.json (everything, with sample sizes and timings) for gen_lua.py."""
import os as _os
DATA = _os.environ.get("KL_BUILDS_DATA", "/home/claude/builds_data") + "/"          # raw downloads and what is worked out from them
CRAWL = _os.environ.get("KL_CRAWL", "/home/claude/crawl") + "/"                     # the earlier replay crawl (by medal)
REPO = _os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
DOTA = _os.path.join(REPO, "app", "kuroladder", "dota")
import json, glob, collections, statistics as st, sys, os
sys.path.insert(0, os.path.dirname(__file__))
from known_items import known
RAW = DATA + "raw/"
BOTS = _os.path.join(DOTA, "upstream", "bots")
HEROES = {v["id"]: v["name"] for v in json.load(open(RAW + "const_heroes.json")).values()}
ITEMS = json.load(open(RAW + "const_items.json"))
ABIL = json.load(open(RAW + "const_ability_ids.json"))
HAB = json.load(open(RAW + "const_hero_abilities.json"))
POOL = json.load(open(_os.path.join(DOTA, "heroes.json")))
BLOCKED = ["npc_dota_hero_dark_willow", "npc_dota_hero_wisp", "npc_dota_hero_lone_druid", "npc_dota_hero_muerta"]
UP = json.load(open(DATA + "upstream_builds.json"))
COMPOSITE, BASIC, USED = known(BOTS)
PSEUDO = {n for n in COMPOSITE if "outfit" in n or "broken" in n or "double" in n or "_new_" in n or n in ("item_four_branches", "item_six_branches") or n.startswith("item_power_treads_") or "necronomicon" in n}
NOBUY = {"item_aegis", "item_cheese", "item_refresher_shard", "item_tome_of_knowledge", "item_tango_single", "item_chasm_stone", "item_holy_locket",
         "item_rapier", "item_gem"}        # dropped on death: not for bots
VALID = (COMPOSITE | BASIC | {"item_aghanims_shard"}) - PSEUDO - NOBUY
def cost(n): return (ITEMS.get(n[5:]) or {}).get("cost") or 0
def comps(n):
    c = (ITEMS.get(n[5:]) or {}).get("components") or []
    return ["item_" + x for x in c]
def allcomps(n, seen=None):
    out = []
    for c in comps(n):
        out.append(c); out += allcomps(c)
    return out
CONSUM = {"item_tango", "item_flask", "item_clarity", "item_faerie_fire", "item_enchanted_mango", "item_blood_grenade", "item_tpscroll", "item_ward_observer",
          "item_ward_sentry", "item_ward_dispenser", "item_dust", "item_smoke_of_deceit", "item_famango", "item_great_famango", "item_greater_famango", "item_tome_of_knowledge"}
GENERIC = {"item_tpscroll", "item_ward_observer", "item_ward_sentry", "item_ward_dispenser", "item_dust", "item_smoke_of_deceit", "item_clarity", "item_flask", "item_gem"}   # the base script buys these by its own rules
STANDALONE = {"item_boots", "item_blink", "item_bottle", "item_ghost", "item_aghanims_shard", "item_quelling_blade", "item_infused_raindrop", "item_blight_stone", "item_wind_lace"}
EARLY_BOOTS = ["item_phase_boots", "item_power_treads", "item_arcane_boots", "item_tranquil_boots"]
DEFENSIVE = {"item_black_king_bar", "item_sphere", "item_aeon_disk", "item_lotus_orb"}
SAVE = {"item_glimmer_cape", "item_force_staff", "item_ghost", "item_pipe", "item_crimson_guard"}
FARM = {"item_bfury", "item_hand_of_midas", "item_maelstrom", "item_radiance"}
SMALL = {"item_magic_wand", "item_bracer", "item_wraith_band", "item_null_talisman", "item_bottle", "item_soul_ring", "item_quelling_blade", "item_infused_raindrop",
         "item_blight_stone", "item_wind_lace", "item_orb_of_corrosion", "item_falcon_blade", "item_ring_of_basilius", "item_headdress", "item_buckler", "item_urn_of_shadows", "item_magic_stick"}
AUTOSELL = {"item_bracer", "item_wraith_band", "item_null_talisman", "item_bottle", "item_soul_ring", "item_infused_raindrop", "item_branches", "item_gauntlets", "item_slippers", "item_circlet", "item_mantle"}  # Item.tEarlyItem
NOSLOT = {"item_aghanims_shard", "item_ultimate_scepter_2", "item_moon_shard"} | CONSUM
# parts of bigger items that nobody stops at: never offered as a situational choice on their own
KEEP_ALONE = {"item_force_staff", "item_cyclone", "item_dragon_lance", "item_lesser_crit", "item_maelstrom", "item_mekansm", "item_vanguard", "item_blink", "item_ghost",
              "item_orchid", "item_diffusal_blade", "item_echo_sabre", "item_basher", "item_witch_blade", "item_ultimate_scepter", "item_travel_boots", "item_dagon",
              "item_helm_of_the_dominator", "item_urn_of_shadows", "item_veil_of_discord", "item_aether_lens", "item_rod_of_atos", "item_mage_slayer", "item_invis_sword",
              "item_ancient_janggo", "item_arcane_boots", "item_tranquil_boots", "item_medallion_of_courage", "item_pavise", "item_phylactery",
              "item_hand_of_midas", "item_armlet", "item_blade_mail", "item_glimmer_cape", "item_solar_crest", "item_falcon_blade", "item_bfury", "item_radiance", "item_desolator"}
PART_OF = collections.defaultdict(set)
for _n in VALID:
    for _c in allcomps(_n): PART_OF[_c].add(_n)
def intermediate(n): return bool(PART_OF.get(n)) and n not in KEEP_ALONE

# ---------------------------------------------------------------- rows -> games per hero and role
rows = []
for f in sorted(glob.glob(RAW + "pm_7.4*_*.json")):
    patch = os.path.basename(f).split("_")[1]
    for r in json.load(open(f)):
        r["patch"] = patch; rows.append(r)
teams = collections.defaultdict(list)
for r in rows: teams[(r["match_id"], r["player_slot"] < 128)].append(r)
for key, team in teams.items():
    if len(team) != 5: continue
    left = list(team)
    for pos, lane in ((2, 2), (1, 1), (3, 3)):
        c = [r for r in left if r["lane_role"] == lane]
        if c:
            best = max(c, key=lambda r: (r["lh10"] or 0))
            best["pos"] = pos; left.remove(best)
    if len(left) != 2:           # a lane with no core found: fall back to net-worth order for the whole team
        for i, r in enumerate(sorted(team, key=lambda r: -(r["net_worth"] or 0))): r["pos"] = i + 1
        for r in team: r["pos_fallback"] = True
        continue
    left.sort(key=lambda r: -(r["net_worth"] or 0))
    left[0]["pos"], left[1]["pos"] = 4, 5
games = collections.defaultdict(list)
for r in rows:
    if r.get("pos") and r["purchase_log"] and r["ability_upgrades_arr"] and r["hero_id"] in HEROES:
        games[(HEROES[r["hero_id"]], r["pos"])].append(r)

unknown_items = collections.Counter()
def milestones(r):
    """(start multiset, [(name, minute)] of finished items after the horn)"""
    start, seq, seen = collections.Counter(), [], collections.Counter()
    # parts of a finished item the script has no name for (a new item) are not items the player stopped at
    hidden = collections.Counter()
    for e in r["purchase_log"]:
        n = "item_" + e["key"]
        if n not in VALID and comps(n) and not n.startswith("item_recipe"):
            for c in allcomps(n): hidden[c] += 1
    for e in sorted(r["purchase_log"], key=lambda e: e["time"]):
        n = "item_" + e["key"]
        if n.startswith("item_recipe") or n in GENERIC: continue
        if n not in VALID:
            if n == "item_ward_dispenser" or n in CONSUM: continue
            if cost(n) >= 1000 or comps(n): unknown_items[n] += 1
            continue
        if e["time"] <= 0:
            start[n] += 1
            continue
        if n in CONSUM: continue
        if comps(n) or n in STANDALONE:
            if hidden[n] > 0 and n != "item_boots":
                hidden[n] -= 1
                continue
            seen[n] += 1
            seq.append((n if seen[n] == 1 else n + "#%d" % seen[n], e["time"] / 60))
    return start, seq

def herodata(hero):
    try:
        return json.load(open(RAW + "herodata/%s.json" % hero))["result"]["data"]["heroes"][0]
    except Exception:
        return None

def consensus_skills(hero, G):
    """The order the fifteen ability points are most often spent in, and the talents. Which ability is the ultimate and
    which can be skilled at all comes from Valve's own hero data (dota2.com datafeed), not from guessing."""
    hd = herodata(hero)
    if hd is None: return None, None, None, "no hero data"
    ults = [a["name"] for a in hd["abilities"] if a["type"] == 1 and a["max_level"] == 3]
    basics = [a["name"] for a in hd["abilities"] if a["type"] == 0 and a["max_level"] == 4 and not a["ability_is_innate"]]
    tal = {t["name"]: t["level"] for t in HAB.get(hero, {}).get("talents", [])}
    seqs, tpicks = [], collections.defaultdict(collections.Counter)
    for r in G:
        s = []
        for a in r["ability_upgrades_arr"]:
            n = ABIL.get(str(a))
            if n is None: continue
            if n in tal: tpicks[tal[n]][n] += 1
            elif n in ults or n in basics: s.append(n)
        seqs.append(s)
    LV = [1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 13, 14, 16, 18]      # the hero level at which the k-th ability point is spent
    counts = collections.Counter(n for s in seqs for n in s[:15])
    uc = [n for n, _ in counts.most_common() if n in ults]
    bc = [n for n, _ in counts.most_common() if n in basics]
    if not uc or len(bc) < 3: return None, None, None, "abilities do not fit (%d ultimate, %d basic)" % (len(uc), len(bc))
    if len(bc) > 3 and counts[bc[3]] > 0.15 * counts[bc[2]]: return None, None, None, "more than three basic abilities skilled"
    ult, top4 = uc[0], bc[:3] + [uc[0]]
    seqs = [[n for n in s if n in top4] for s in seqs]
    order, have = [], collections.Counter()
    for k in range(15):
        lv = LV[k]
        def ok(n):
            j = have[n] + 1
            return (j <= 3 and lv >= 6 * j) if n == ult else (j <= 4 and lv >= 2 * j - 1)
        cand = [s for s in seqs if len(s) > k and s[:k] == order]
        if len(cand) < 5: cand = [s for s in seqs if len(s) > k]
        c = collections.Counter(s[k] for s in cand if ok(s[k]))
        if not c:
            left = [n for n in top4 if ok(n)]
            if not left: return None, None, None, "no valid pick at %d" % k
            pick = max(left, key=lambda n: (n == ult, -have[n]))
        else:
            pick = c.most_common(1)[0][0]
        order.append(pick); have[pick] += 1
    if sorted(have.values()) != [3, 4, 4, 4] or have[ult] != 3: return None, None, None, "not 4/4/4/3"
    talents = []
    for tier in (1, 2, 3, 4):
        c = tpicks.get(tier)
        if not c or sum(c.values()) < 4: talents.append(None)
        else: talents.append(c.most_common(1)[0][0])
    return order, talents, ult, None

def med(v): return st.median(v) if v else None

def build_for(hero, pos, G):
    info = dict(n=len(G), n42=sum(1 for r in G if r["patch"] == "7.42"), n41=sum(1 for r in G if r["patch"] == "7.41"))
    ms = [milestones(r) for r in G]
    dur = [r["duration"] / 60 for r in G]
    # ---- starting items: the most common exact set
    sc = collections.Counter(tuple(sorted(s.items())) for s, _ in ms if s)
    startset = dict(sc.most_common(1)[0][0]) if sc else {}
    start = []
    for n, k in sorted(startset.items(), key=lambda x: (-cost(x[0]) if x[0] not in CONSUM else 1, x[0])):
        if n == "item_branches": start.append("item_double_branches" if k >= 2 else n)
        elif n == "item_tango": start.append("item_double_tango" if k >= 2 else n)
        elif n == "item_circlet" and k >= 2: start.append("item_double_circlet")
        elif n == "item_gauntlets" and k >= 2: start.append("item_double_gauntlets")
        else: start.append(n)
    def shown(n): return {"item_double_branches": 2 * cost("item_branches"), "item_double_tango": 2 * cost("item_tango"), "item_double_circlet": 2 * cost("item_circlet"),
                          "item_double_gauntlets": 2 * cost("item_gauntlets")}.get(n, cost(n))
    if "item_tango" not in startset and sum(shown(n) for n in start) <= 600 - cost("item_tango"):
        start.append("item_tango"); info["start_added_tango"] = True       # real cores get regen from their supports; a bot has to bring its own
    info["start_share"] = round(sc.most_common(1)[0][1] / max(1, sum(sc.values())), 2) if sc else 0
    # ---- finished items: how often, and when
    times = collections.defaultdict(list)
    for (_, seq) in ms:
        for n, t in seq: times[n].append(t)
    stats = {}
    for n, ts in times.items():
        m = med(ts)
        elig = sum(1 for d in dur if d >= m)
        p = min(1.0, len(ts) / max(1, elig)) if elig >= 5 else len(ts) / len(G)
        stats[n] = dict(p=round(p, 2), t=round(m, 1), k=len(ts))
    info["items"] = {n: s for n, s in sorted(stats.items(), key=lambda x: x[1]["t"]) if s["k"] >= max(2, 0.08 * len(G))}
    # early boots: one kind
    boots = sorted([b for b in EARLY_BOOTS if b in stats], key=lambda b: -stats[b]["k"])
    keepboot = boots[0] if boots and stats[boots[0]]["p"] >= 0.25 else None
    core, sit = [], []
    for n, s in stats.items():
        base = n.split("#")[0]
        if base in EARLY_BOOTS and base != keepboot: continue
        if base == "item_boots":
            continue
        if "#" in n and (s["p"] < 0.45 or base not in ("item_bracer", "item_wraith_band", "item_null_talisman")): continue
        share = s["k"] / len(G)
        if s["k"] < 3: continue
        if base == keepboot or (s["p"] >= 0.45 and share >= 0.2): core.append(n)
        elif s["p"] >= 0.18 and share >= 0.1 and cost(base) >= 1400 and not intermediate(base): sit.append(n)
    core.sort(key=lambda n: stats[n]["t"])
    sit.sort(key=lambda n: -stats[n]["p"])
    chosen = core + sit[:3]
    chosen.sort(key=lambda n: stats[n]["t"])
    alts = [n for n in sit[3:8] if "#" not in n]
    # a part bought on the way to a bigger item only counts when the bigger item is in the build as well
    chosen = [n for n in chosen if not intermediate(n.split("#")[0]) or any(n.split("#")[0] in allcomps(m.split("#")[0]) for m in chosen)]
    build = []
    def kind(n):
        b = n.split("#")[0]
        if b in EARLY_BOOTS or b == "item_boots": return "b"
        if b in NOSLOT: return "x"
        if b in FARM: return "f"
        if b in DEFENSIVE: return "d"
        if pos >= 4 and b in SAVE: return "d"
        if b in SMALL or (cost(b) < 1400 and stats.get(n, {"t": 99})["t"] < 14): return "e"
        return "c" if n in core else "s"
    if keepboot or "item_boots" in stats:
        tb = stats.get("item_boots", {}).get("t", 5)
        chosen = [n for n in chosen]
        chosen.append("item_boots"); stats.setdefault("item_boots", dict(p=1, t=tb, k=0))
        chosen.sort(key=lambda n: (stats[n]["t"], n != "item_boots"))
        if keepboot and chosen.index("item_boots") > chosen.index(keepboot):
            chosen.remove("item_boots"); chosen.insert(chosen.index(keepboot), "item_boots")
    for n in chosen:
        if "#" not in n and n in startset and n != "item_boots": continue          # bought before the horn already
        build.append([n.split("#")[0], kind(n), stats[n]["p"], stats[n]["t"]])
    # an upgrade can never come before the thing it is made from when both are in the list (keep time order otherwise)
    names = [b[0] for b in build]
    # ---- slots: at most six kept items; later items push out the cheap ones (sell pairs), or are left out
    upstream = (UP.get(hero, {}).get("pos_%d" % pos) or {})
    def add(entry, tail=False):
        nonlocal held, final, sell
        n = entry[0]
        if n not in VALID: return False
        if n in NOSLOT:
            if tail and n in [f[0] for f in final]: return False
            if n == "item_ultimate_scepter_2":
                if "item_ultimate_scepter" in held: held.remove("item_ultimate_scepter")
                elif "item_ultimate_scepter" not in [f[0] for f in final]: return False
            final.append(entry); return True
        if tail and (n in [f[0] for f in final]): return False
        if tail and any(n in allcomps(h) for h in held): return False          # already built into something
        if n == "item_travel_boots_2" and "item_travel_boots" not in held: return False
        if n in ("item_travel_boots",) and any(h in ("item_guardian_greaves", "item_boots_of_bearing") for h in held): return False
        after = list(held)
        need = collections.Counter(allcomps(n))
        for h in list(after):
            if need[h] > 0: after.remove(h); need[h] -= 1
        if n in ("item_travel_boots", "item_guardian_greaves", "item_boots_of_bearing"):
            for b in EARLY_BOOTS + ["item_boots"]:
                if b in after: after.remove(b)
        perm = [h for h in after if h not in AUTOSELL]
        if len(perm) + 1 > 6:
            victims = sorted([h for h in perm if h in SMALL], key=cost)
            if not victims: return False
            v = victims[0]
            after.remove(v); sell.extend([n, v])
        after.append(n)
        held = after
        final.append(entry); return True
    # the items most of them buy come first: a situational pick is only kept if every core item still fits in six slots
    sits = [n for n in chosen if n in sit]
    while True:
        held, final, sell, dropped = [], [], [], []
        for e in build:
            if not add(e): dropped.append(e[0])
        lost_core = [d for d in dropped if any(b[0] == d and b[1] in ("c", "d", "f") and b[2] is not None and b[2] >= 0.45 for b in build)]
        sit_in = [b for b in build if b[1] == "s" or (b[2] is not None and b[2] < 0.45 and b[1] in ("d", "f", "x"))]
        if not lost_core or not sit_in: break
        worst = min(sit_in, key=lambda b: b[2])
        build.remove(worst); alts.insert(0, worst[0])
    ncore = len(final)
    tail_src = [x for x in (upstream.get("buy") or []) if isinstance(x, str)]
    for n in tail_src:
        if n in PSEUDO or n not in VALID: continue
        if n in CONSUM or (cost(n) < 1500 and n not in NOSLOT): continue
        if n in EARLY_BOOTS or n == "item_boots": continue
        add([n, "x" if n in NOSLOT else "t", None, None], tail=True)
    for n in ("item_aghanims_shard", "item_travel_boots", "item_moon_shard", "item_travel_boots_2"):
        if n not in [f[0] for f in final]: add([n, "x" if n in NOSLOT else "t", None, None], tail=True)
    alts = [a for a in dict.fromkeys(alts) if a not in [f[0] for f in final] and a not in NOSLOT]
    info.update(start=start, build=final, ncore=ncore, alts=alts, sell=sell, dropped=dropped, held_end=list(held))
    order, talents, ult, err = consensus_skills(hero, G)
    info.update(skills=order, talents=talents, ult=ult, skill_note=err)
    return info

MIN_N, MIN_42, RECENT = 12, 25, 60
def pick_games(hero, pos):
    G = sorted(games.get((hero, pos), []), key=lambda r: -r["start_time"])
    g42 = [r for r in G if r["patch"] == "7.42"]
    if len(g42) >= MIN_42: return g42, "7.42"
    use = G[:max(RECENT, len(g42))]            # all of 7.42 and the newest of 7.41 up to sixty games
    return use, ("7.42+7.41" if g42 else "7.41")
out, report = {}, []
for hero in sorted(POOL):
    if hero in BLOCKED: continue
    out[hero] = {}
    for pos in range(1, 6):
        use, patches = pick_games(hero, pos)
        if len(use) < MIN_N: continue
        b = build_for(hero, pos, use)
        b["patches"] = patches
        b["newest"], b["oldest"] = max(r["start_time"] for r in use), min(r["start_time"] for r in use)
        out[hero]["pos_%d" % pos] = b
    # a role nobody at the top plays: the hero's build from the nearest role of the same kind (core / support), marked as borrowed
    for pos in range(1, 6):
        w = POOL[hero]["pos"][pos - 1]
        key = "pos_%d" % pos
        if key in out[hero]:
            b = out[hero][key]
            report.append((hero, pos, w, b["n42"], b["n"], b["patches"])); continue
        order = {1: [2, 3], 2: [1, 3], 3: [2, 1], 4: [5], 5: [4]}[pos]
        src = [q for q in order if "pos_%d" % q in out[hero] and "borrowed" not in out[hero]["pos_%d" % q]]
        if src:
            q = max(src, key=lambda q: out[hero]["pos_%d" % q]["n"]) if pos <= 3 else src[0]
            b = json.loads(json.dumps(out[hero]["pos_%d" % q]))
            b["borrowed"] = q
            if q == 2:        # a bottle is a mid lane item
                b["build"] = [e for e in b["build"] if e[0] != "item_bottle"]
            out[hero][key] = b
            report.append((hero, pos, w, 0, 0, "borrowed from pos %d" % q))
        else:
            report.append((hero, pos, w, 0, len(games.get((hero, pos), [])), "fallback"))
# every finished item the best players buy on a hero, any role (for the off-build measurement by rank)
hero_items = {}
for hero in sorted(POOL):
    G = [r for (h, p), g in games.items() if h == hero for r in g]
    c = collections.Counter()
    for r in G:
        for n in {"item_" + e["key"] for e in r["purchase_log"]}: c[n] += 1
    hero_items[hero] = dict(n=len(G), items={n: round(k / len(G), 3) for n, k in c.items() if k >= 2}) if G else dict(n=0, items={})
meta = dict(source="OpenDota explorer (api.opendota.com/api/explorer), professional matches: player_matches.purchase_log and ability_upgrades_arr",
            fetched="2026-12-12", matches_742=len({r["match_id"] for r in rows if r["patch"] == "7.42"}), matches_741=len({r["match_id"] for r in rows if r["patch"] == "7.41"}),
            min_games=MIN_N, min_games_742_only=MIN_42, unknown_items=dict(unknown_items.most_common(40)))
json.dump(dict(meta=meta, heroes=out, coverage=report, hero_items=hero_items, valid_items=sorted(VALID)), open(DATA + "builds.json", "w"), indent=0)
for lo in (1, 30, 40):
    played = [r for r in report if r[2] >= lo]
    print("pool weight >= %d: %d hero-roles; own data %d, borrowed %d, Open Hyper AI's own %d" % (lo, len(played), sum(1 for r in played if not r[5].startswith(("borrowed", "fallback"))),
          sum(1 for r in played if r[5].startswith("borrowed")), sum(1 for r in played if r[5] == "fallback")))
print("7.42 only:", sum(1 for r in report if r[5] == "7.42"), " 7.42+7.41:", sum(1 for r in report if r[5] == "7.42+7.41"), " 7.41:", sum(1 for r in report if r[5] == "7.41"))
print("heroes with nothing:", [h for h in out if not out[h]])
print("fallback at weight >= 30:", [(r[0][14:], r[1]) for r in report if r[2] >= 30 and r[5] == "fallback"])
print("no skill order:", [(h[14:], p) for h in out for p, b in out[h].items() if not b["skills"]])
print("unknown items (real purchases the script has no name for):", unknown_items.most_common(25))
for h, p in (("npc_dota_hero_queenofpain", 2), ("npc_dota_hero_dragon_knight", 2), ("npc_dota_hero_sand_king", 2), ("npc_dota_hero_crystal_maiden", 5)):
    b = out[h].get("pos_%d" % p)
    if not b: print(h, p, "NONE", [r for r in report if r[0] == h]); continue
    print(h, p, "n", b["n"], b["patches"], "\n start", b["start"], "\n build", [(e[0][5:], e[1], e[2], e[3]) for e in b["build"]], "\n alts", b["alts"], "sell", b["sell"], "dropped", b["dropped"], "\n skills", b["skills"], b["talents"], b["skill_note"])
