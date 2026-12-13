"""Fetch pro player-match rows (patch 7.41/7.42) from OpenDota's explorer, one league at a time.
usage: python3 -I bench_fetch_pro.py OUTDIR leagueid [leagueid ...]"""
import json, os, subprocess, sys, time, urllib.parse

COLS = ("pm.match_id, m.leagueid, m.duration, m.radiant_win, m.start_time, mp.patch, pm.player_slot, pm.account_id, pm.hero_id, "
        "pm.kills, pm.deaths, pm.assists, pm.last_hits, pm.denies, pm.lh_t, pm.dn_t, pm.gold_t, pm.xp_t, pm.net_worth, "
        "pm.obs_placed, pm.sen_placed, pm.camps_stacked, pm.rune_pickups, pm.tower_damage, pm.teamfight_participation, "
        "pm.lane_role, pm.is_roaming, pm.life_state, pm.purchase_log, pm.killed, pm.gold_per_min, pm.xp_per_min, pm.leaver_status")


def q(sql):
    url = "https://api.opendota.com/api/explorer?sql=" + urllib.parse.quote(sql)
    for i in range(5):
        out = subprocess.run(["curl", "-s", "-m", "300", url], capture_output=True, text=True).stdout
        try:
            d = json.loads(out)
        except Exception:
            print("retry", out[:200], file=sys.stderr)
            time.sleep(10)
            continue
        if d.get("err"):
            raise SystemExit(d["err"])
        if "rows" not in d:
            print("retry", str(d)[:200], file=sys.stderr)
            time.sleep(20)
            continue
        return d["rows"]
    raise SystemExit("explorer failed")


def main():
    outdir = sys.argv[1]
    for lg in sys.argv[2:]:
        path = os.path.join(outdir, "league_%s.json" % lg)
        if os.path.exists(path):
            continue
        ids = [r["match_id"] for r in q("select m.match_id from matches m join match_patch mp using(match_id) where m.leagueid=%d "
                                         "and mp.patch in ('7.41','7.42') and m.version is not null order by 1" % int(lg))]
        rows = []
        for i in range(0, len(ids), 40):
            chunk = ",".join(str(x) for x in ids[i:i + 40])
            rows += q("select %s from player_matches pm join matches m using(match_id) join match_patch mp using(match_id) "
                      "where pm.match_id in (%s)" % (COLS, chunk))
            time.sleep(1.5)
        json.dump(rows, open(path, "w"))
        print(lg, len(ids), "matches", len(rows), "rows", file=sys.stderr)


if __name__ == "__main__":
    main()
