"""Fetch pro-match player rows (purchase logs, ability upgrades) from the OpenDota explorer. Raw output kept as-is."""
import os as _os
DATA = _os.environ.get("KL_BUILDS_DATA", "/home/claude/builds_data") + "/"          # raw downloads and what is worked out from them
CRAWL = _os.environ.get("KL_CRAWL", "/home/claude/crawl") + "/"                     # the earlier replay crawl (by medal)
REPO = _os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
DOTA = _os.path.join(REPO, "app", "kuroladder", "dota")
import json, os, sys, time, urllib.parse, urllib.request
OUT = DATA + "raw"
def q(sql, tries=4):
    url = "https://api.opendota.com/api/explorer?sql=" + urllib.parse.quote(sql)
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "builds-fetch"}), timeout=150) as r:
                d = json.loads(r.read())
            if d.get("err"): raise RuntimeError(str(d["err"])[:300])
            return d["rows"]
        except Exception as e:
            print("retry", i, repr(e)[:200], flush=True); time.sleep(8 * (i + 1))
    raise SystemExit("failed: " + sql[:120])
def main(patch, limit):
    ids_path = os.path.join(OUT, "ids_%s.json" % patch)
    if not os.path.exists(ids_path):
        rows = q("select mp.match_id from match_patch mp join matches m using(match_id) where mp.patch='%s' and m.duration > 900 order by mp.match_id desc limit %d" % (patch, limit))
        json.dump([r["match_id"] for r in rows], open(ids_path, "w"))
    ids = json.load(open(ids_path))
    print(patch, len(ids), "matches", flush=True)
    for i in range(0, len(ids), 50):
        path = os.path.join(OUT, "pm_%s_%04d.json" % (patch, i))
        if os.path.exists(path): continue
        chunk = ids[i:i + 50]
        rows = q("select pm.match_id, pm.player_slot, pm.hero_id, pm.lane_role, pm.is_roaming, pm.net_worth, pm.lh_t[11] lh10, pm.obs_placed, pm.sen_placed, "
                 "pm.purchase_log, pm.ability_upgrades_arr, m.duration, m.radiant_win, m.start_time, m.leagueid from player_matches pm join matches m using(match_id) "
                 "where pm.match_id in (%s)" % ",".join(map(str, chunk)))
        json.dump(rows, open(path, "w"))
        print(path, len(rows), flush=True)
        time.sleep(2.5)
main(sys.argv[1], int(sys.argv[2]))
