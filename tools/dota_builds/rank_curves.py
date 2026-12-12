"""The by-rank numbers the bots' builds degrade by. Everything here is measured:
 - item habits (Black King Bar, shard, wand, wards, dust, Town Portal Scrolls): rank_stats.json (the earlier replay crawl)
 - items that do not belong on the hero: the same crawl's purchases against what professionals buy on that hero (builds.json hero_items)
 - skill order and talents: a sample of public ranked matches per medal (raw/pub_*.json) against the professional consensus
Writes builds_data/curves.json. Values are shares 0..1 at the eight medals, made monotonic (pool adjacent violators)."""
import os as _os
DATA = _os.environ.get("KL_BUILDS_DATA", "/home/claude/builds_data") + "/"          # raw downloads and what is worked out from them
CRAWL = _os.environ.get("KL_CRAWL", "/home/claude/crawl") + "/"                     # the earlier replay crawl (by medal)
REPO = _os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
DOTA = _os.path.join(REPO, "app", "kuroladder", "dota")
import json, glob, collections, os
D = DATA
MEDALS = ["herald", "guardian", "crusader", "archon", "legend", "ancient", "divine", "immortal"]
RS = json.load(open(D + "rank_stats.json"))
B = json.load(open(D + "builds.json"))
ITEMS = json.load(open(D + "raw/const_items.json"))
ABIL = json.load(open(D + "raw/const_ability_ids.json"))
HAB = json.load(open(D + "raw/const_hero_abilities.json"))
HEROES = {v["id"]: v["name"] for v in json.load(open(D + "raw/const_heroes.json")).values()}
VALID = set(B["valid_items"])
def pava(v, increasing=True):
    v = list(v) if increasing else [-x for x in v]
    blocks = [[x, 1] for x in v]
    i = 0
    while i < len(blocks) - 1:
        if blocks[i][0] > blocks[i + 1][0] + 1e-12:
            a, b = blocks[i], blocks[i + 1]
            blocks[i] = [(a[0] * a[1] + b[0] * b[1]) / (a[1] + b[1]), a[1] + b[1]]
            del blocks[i + 1]
            i = max(0, i - 1)
        else:
            i += 1
    out = []
    for x, n in blocks: out += [x] * n
    return out if increasing else [-x for x in out]
raw, curves = {}, {}
def ratio_to_top(key, name):
    v = [RS[m][key] for m in MEDALS]
    raw[name] = v
    sm = pava(v, True)
    curves[name] = [round(min(1.0, x / sm[-1]), 3) for x in sm]
ratio_to_top("bkb_share_cores_32min", "bkb_keep")
ratio_to_top("shard_share_30", "shard_keep")
ratio_to_top("wand_share", "wand")
ratio_to_top("tp_per_10min_cores", "tp_core")
ratio_to_top("tp_per_10min_sups", "tp_support")
ratio_to_top("obs_per_10min_sups", "obs")
ratio_to_top("sen_per_10min_sups", "sentry")
ratio_to_top("dust_share_sups", "dust")
ratio_to_top("sup_save_item_share", "save_keep")
# late: minutes later than at the top, less the minutes that are only slower farm (the first big item is late too, in proportion),
# as the chance of being one item late (one item is about six minutes of farm)
fb = [RS[m]["first_big_time"] for m in MEDALS]
for key, name in (("bkb_time", "bkb_late"), ("shard_time", "shard_late")):
    v = [RS[m][key] for m in MEDALS]
    raw[name] = v
    net = [(v[i] - v[-1]) - (fb[i] - fb[-1]) * v[-1] / fb[-1] for i in range(len(v))]
    raw[name + "_net_minutes"] = [round(x, 1) for x in net]
    sm = pava(net, False)
    curves[name] = [round(max(0.0, min(1.0, (x - sm[-1]) / 6.0)), 3) for x in sm]

# ---------------------------------------------------------------- items that do not belong
rows, seen = [], set()
for f in [CRAWL + "full/players.jsonl", CRAWL + "v2/players.jsonl", CRAWL + "v3/players.jsonl"]:
    for l in open(f):
        r = json.loads(l)
        k = (r["match_id"], r["hero"])
        if k in seen or "first_items" not in r: continue
        seen.add(k); rows.append(r)
def big(k):
    it = ITEMS.get(k) or {}
    return (it.get("cost") or 0) >= 1900 and it.get("components") and k not in ("travel_boots", "travel_boots_2", "ultimate_scepter_2", "aghanims_shard")
off = {c: {m: [0, 0] for m in MEDALS} for c in ("core", "support")}
offitems = {c: collections.Counter() for c in ("core", "support")}
for r in rows:
    hi = B["hero_items"].get(r["hero"])
    if not hi or hi["n"] < 30: continue
    c = "core" if r["nw_rank"] <= 3 else "support"
    for k in r["first_items"]:
        if not big(k): continue
        o = hi["items"].get("item_" + k, 0) < 0.03
        off[c][r["medal"]][1] += 1
        if o:
            off[c][r["medal"]][0] += 1
            if r["medal"] in MEDALS[:5] and "item_" + k in VALID: offitems[c]["item_" + k] += 1
for c in ("core", "support"):
    v = [off[c][m][0] / max(1, off[c][m][1]) for m in MEDALS]
    raw["off_" + c] = [round(x, 3) for x in v]
    raw["off_" + c + "_n"] = [off[c][m][1] for m in MEDALS]
    sm = pava(v, False)
    curves["off_" + c] = [round(max(0.0, x - sm[-1]), 3) for x in sm]       # over what Immortal players do themselves
NOT_PUB = {"item_sange", "item_kaya", "item_yasha", "item_hand_of_midas", "item_guardian_greaves", "item_boots_of_bearing", "item_arcane_boots", "item_tranquil_boots",
           "item_phase_boots", "item_power_treads", "item_ultimate_scepter", "item_soul_booster", "item_pers", "item_oblivion_staff"}
pub = {c: [[n, k] for n, k in offitems[c].most_common(30) if k >= 3 and n not in NOT_PUB][:12] for c in offitems}

# ---------------------------------------------------------------- skill order and talents
cons = collections.defaultdict(list)          # hero -> [(order, ult, talents)] one per role with its own data
for h, roles in B["heroes"].items():
    for p, b in roles.items():
        if b.get("skills") and "borrowed" not in b: cons[h].append((b["skills"], b["ult"], b.get("talents") or []))
def measures(hero, arr):
    """(wrong first max, late ultimate, points out of order among the first nine, talents other than the consensus) or None"""
    C = cons.get(hero)
    if not C: return None
    tal = {t["name"]: t["level"] for t in HAB.get(hero, {}).get("talents", [])}
    names = [ABIL.get(str(a)) for a in arr or []]
    picks = [n for n in names if n and n not in tal and not n.startswith("special_bonus")]
    tpick = {tal[n]: n for n in names if n in tal}
    if len(picks) < 9: return None
    best = max(C, key=lambda c: sum(1 for i in range(9) if picks[i] == c[0][i]))
    order, ult, talents = best
    def lead(seq):
        c = collections.Counter(n for n in seq[:9] if n != ult)
        return c.most_common(1)[0][0] if c else None
    wrong = lead(picks) not in {lead(c[0]) for c in C}
    late = None
    if any(ult in c[0][:6] for c in C): late = ult not in picks[:6]
    swaps = sum(1 for i in range(9) if picks[i] != order[i]) if not wrong and not late else None
    tother = [(tpick[t] != talents[t - 1]) for t in (1, 2) if t in tpick and len(talents) >= t and talents[t - 1]]
    return wrong, late, swaps, tother
agg = {m: dict(wrong=[], late=[], swap=[], tal=[]) for m in MEDALS + ["pro"]}
def feed(m, hero, arr):
    r = measures(hero, arr)
    if r is None: return
    agg[m]["wrong"].append(1 if r[0] else 0)
    if r[1] is not None: agg[m]["late"].append(1 if r[1] else 0)
    if r[2] is not None: agg[m]["swap"].append(1 if r[2] >= 2 else 0)
    agg[m]["tal"] += [1 if x else 0 for x in r[3]]
for m in MEDALS:
    f = D + "raw/pub_%s.json" % m
    if not os.path.exists(f): continue
    for g in json.load(open(f)):
        for p in g["players"]: feed(m, HEROES.get(p["hero_id"]), p["ability_upgrades_arr"])
for f in sorted(glob.glob(D + "raw/pm_7.42_*.json")):
    for r in json.load(open(f)): feed("pro", HEROES.get(r["hero_id"]), r["ability_upgrades_arr"])
def share(v): return sum(v) / len(v) if v else None
for key, name in (("wrong", "skill_wrong_max"), ("late", "skill_late_ult"), ("swap", "skill_swap"), ("tal", "talent_other")):
    v = [share(agg[m][key]) for m in MEDALS]
    base = share(agg["pro"][key])
    raw[name] = [None if x is None else round(x, 3) for x in v]
    raw[name + "_pro"] = round(base, 3)
    raw[name + "_n"] = [len(agg[m][key]) for m in MEDALS]
    if any(x is None for x in v): curves[name] = None; continue
    sm = pava(v, False)
    curves[name] = [round(max(0.0, x - min(base, sm[-1])), 3) for x in sm]  # over what the best do themselves
print("%-18s" % "", " ".join("%8s" % m[:8] for m in MEDALS))
for k, v in raw.items(): print("raw %-18s" % k, v if not isinstance(v, list) else " ".join("%8s" % x for x in v))
print()
for k, v in curves.items(): print("use %-18s" % k, v if not isinstance(v, list) else " ".join("%8s" % x for x in v))
print("pub core", pub["core"]); print("pub support", pub["support"])
json.dump(dict(medals=MEDALS, x=[0.064, 0.19, 0.32, 0.45, 0.58, 0.71, 0.77, 0.88], curves=curves, raw=raw, pub=pub), open(D + "curves.json", "w"), indent=1)
