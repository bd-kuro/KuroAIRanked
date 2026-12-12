"""A small sample of public ranked matches per medal from OpenDota (publicMatches + matches/{id}), for skill-order and talent
agreement by rank. Raw trimmed rows: builds_data/raw/pub_{medal}.json"""
import os as _os
DATA = _os.environ.get("KL_BUILDS_DATA", "/home/claude/builds_data") + "/"          # raw downloads and what is worked out from them
CRAWL = _os.environ.get("KL_CRAWL", "/home/claude/crawl") + "/"                     # the earlier replay crawl (by medal)
REPO = _os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
DOTA = _os.path.join(REPO, "app", "kuroladder", "dota")
import json, os, sys, time, urllib.request
OUT = DATA + "raw"
BANDS = [("herald", 11, 15), ("guardian", 21, 25), ("crusader", 31, 35), ("archon", 41, 45), ("legend", 51, 55), ("ancient", 61, 65), ("divine", 71, 75), ("immortal", 80, 85)]
PER = int(sys.argv[1]) if len(sys.argv) > 1 else 40
def get(url, tries=4):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "builds-fetch"}), timeout=60) as r:
                return json.loads(r.read())
        except Exception as e:
            print("retry", repr(e)[:120], flush=True); time.sleep(10 * (i + 1))
    return None
for name, lo, hi in BANDS:
    path = os.path.join(OUT, "pub_%s.json" % name)
    if os.path.exists(path): continue
    cands, before = [], None
    for page in range(40):
        url = "https://api.opendota.com/api/publicMatches?min_rank=%d&max_rank=%d" % (lo, hi) + ("&less_than_match_id=%d" % before if before else "")
        d = get(url) or []
        time.sleep(1.5)
        if not d: break
        before = min(m["match_id"] for m in d)
        if page >= 2:
            cands += [m for m in d if m.get("lobby_type") == 7 and m.get("game_mode") == 22 and 1500 <= m.get("duration", 0) <= 3600]
        if len(cands) >= PER: break
    rows = []
    for m in cands[:PER]:
        d = get("https://api.opendota.com/api/matches/%d" % m["match_id"])
        time.sleep(2)
        if not d or not d.get("players"): continue
        rows.append(dict(match_id=d["match_id"], duration=d.get("duration"), patch=d.get("patch"), avg_rank_tier=m.get("avg_rank_tier"), start_time=d.get("start_time"),
                         players=[dict(hero_id=p.get("hero_id"), rank_tier=p.get("rank_tier"), ability_upgrades_arr=p.get("ability_upgrades_arr"), level=p.get("level"),
                                       net_worth=p.get("net_worth"), lane_role=p.get("lane_role"), items=[p.get("item_%d" % i) for i in range(6)],
                                       purchase_log=p.get("purchase_log"), win=p.get("win")) for p in d["players"]]))
    json.dump(rows, open(path, "w"))
    print(name, len(cands), "candidates,", len(rows), "matches", flush=True)
