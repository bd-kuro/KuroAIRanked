"""How real players' item purchases differ by medal. Source: the earlier replay crawl ($KL_CRAWL/*/players.jsonl,
first purchase time of each item per player, medal of the game). Read only. Output: $KL_BUILDS_DATA/rank_stats.json"""
import os as _os
DATA = _os.environ.get("KL_BUILDS_DATA", "/home/claude/builds_data") + "/"          # raw downloads and what is worked out from them
CRAWL = _os.environ.get("KL_CRAWL", "/home/claude/crawl") + "/"                     # the earlier replay crawl (by medal)
REPO = _os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
DOTA = _os.path.join(REPO, "app", "kuroladder", "dota")
import json, glob, statistics as st, collections
ITEMS = json.load(open(DATA + "raw/const_items.json"))
rows, seen = [], set()
for f in [CRAWL + "full/players.jsonl", CRAWL + "v2/players.jsonl", CRAWL + "v3/players.jsonl"]:
    for l in open(f):
        r = json.loads(l)
        k = (r["match_id"], r["hero"])
        if k in seen or "first_items" not in r: continue
        seen.add(k); rows.append(r)
MEDALS = ["herald", "guardian", "crusader", "archon", "legend", "ancient", "divine", "immortal"]
def cost(i): return (ITEMS.get(i) or {}).get("cost") or 0
CONS = {"tango", "flask", "clarity", "faerie_fire", "enchanted_mango", "tpscroll", "ward_observer", "ward_sentry", "dust", "smoke_of_deceit", "blood_grenade", "tome_of_knowledge", "branches", "famango", "infused_raindrop", "bottle", "gem", "aghanims_shard"}
STAT = ["bracer", "wraith_band", "null_talisman"]
FARM = ["bfury", "hand_of_midas", "maelstrom", "radiance"]
def med(v): return round(st.median(v), 1) if v else None
def mean(v): return round(sum(v) / len(v), 3) if v else None
out = {"_source": "crawl/full+v2+v3 players.jsonl", "_n_players": len(rows)}
print(len(rows), "players")
for m in MEDALS:
    R = [r for r in rows if r["medal"] == m]
    cores = [r for r in R if r["nw_rank"] <= 3]
    sups = [r for r in R if r["nw_rank"] >= 4]
    long = [r for r in cores if r["duration_min"] >= 32]
    fi = lambda r: r["first_items"]
    def first_big(r, lo=2000):
        t = [v for k, v in fi(r).items() if cost(k) >= lo and (ITEMS.get(k) or {}).get("components")]
        return min(t) / 60 if t else None
    def small_before_big(r):
        fb = first_big(r)
        if fb is None: return None
        # finished cheap items (not consumables, not components of what they built) bought before the first big item
        return sum(1 for k, v in fi(r).items() if v / 60 < fb and 0 < cost(k) < 1200 and k not in CONS and (ITEMS.get(k) or {}).get("components"))
    d = dict(
        n=len(R), n_cores=len(cores), n_sups=len(sups),
        bkb_share_cores_32min=mean([1 if "black_king_bar" in fi(r) else 0 for r in long]),
        bkb_time=med([fi(r)["black_king_bar"] / 60 for r in cores if "black_king_bar" in fi(r)]),
        first_big_time=med([x for x in map(first_big, cores) if x is not None]),
        small_items_before_first_big=mean([x for x in map(small_before_big, cores) if x is not None]),
        stat_kinds_cores=mean([sum(1 for s in STAT if s in fi(r)) for r in cores]),
        wand_share=mean([1 if "magic_wand" in fi(r) else 0 for r in R]),
        boots_time_cores=med([fi(r)["boots"] / 60 for r in cores if "boots" in fi(r)]),
        farm_item_share=mean([1 if any(f in fi(r) for f in FARM) else 0 for r in cores]),
        farm_item_time=med([min(fi(r)[f] for f in FARM if f in fi(r)) / 60 for r in cores if any(f in fi(r) for f in FARM)]),
        midas_share=mean([1 if "hand_of_midas" in fi(r) else 0 for r in cores]),
        tp_per_10min_cores=mean([r["tp_bought"] / r["duration_min"] * 10 for r in cores]),
        tp_per_10min_sups=mean([r["tp_bought"] / r["duration_min"] * 10 for r in sups]),
        first_tp_time=med([fi(r)["tpscroll"] / 60 for r in R if "tpscroll" in fi(r)]),
        no_tp_share=mean([0 if "tpscroll" in fi(r) else 1 for r in R]),
        obs_per_10min_sups=mean([r["obs"] / r["duration_min"] * 10 for r in sups]),
        sen_per_10min_sups=mean([r["sen"] / r["duration_min"] * 10 for r in sups]),
        dust_share_sups=mean([1 if "dust" in fi(r) else 0 for r in sups]),
        gem_share=mean([1 if "gem" in fi(r) else 0 for r in R]),
        sup_save_item_share=mean([1 if ("glimmer_cape" in fi(r) or "force_staff" in fi(r)) else 0 for r in sups if r["duration_min"] >= 30]),
        sup_first_item_time=med([x for x in (first_big(r, 1500) for r in sups) if x is not None]),
        shard_share_30=mean([1 if "aghanims_shard" in fi(r) else 0 for r in R if r["duration_min"] >= 30]),
        shard_time=med([fi(r)["aghanims_shard"] / 60 for r in R if "aghanims_shard" in fi(r)]),
        nw20_cores=med([r["nw20"] for r in cores if r.get("nw20")]),
    )
    out[m] = d
keys = [k for k in out["herald"]]
print("%-30s" % "", " ".join("%8s" % m[:8] for m in MEDALS))
for k in keys: print("%-30s" % k, " ".join("%8s" % out[m][k] for m in MEDALS))
json.dump(out, open(DATA + "rank_stats.json", "w"), indent=1)
