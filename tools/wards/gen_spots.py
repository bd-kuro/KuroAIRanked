"""Ward spots from real pro games, for the support brains (bots/kl/data/wardspots.lua).

Source: OpenDota's public explorer (SQL over parsed pro matches). Every observer and sentry ward placed in the pro
matches of patches 7.41 and 7.42, with the time it went down and the time it left the map (expired or killed).

    python3 tools/wards/gen_spots.py --fetch /tmp/wards_raw.json     # download (one query, about 40 MB)
    python3 tools/wards/gen_spots.py --raw /tmp/wards_raw.json        # build points + Lua from a download
    python3 tools/wards/gen_spots.py                                   # rebuild the Lua from the committed points

Coordinates: OpenDota logs a ward at x, y in map cells (128 units each, cell 128 = the map centre), so
world = (cell - 128) * 128. Checked against the Roshan pits and towers (see the test).

For each team, kind (obs / sen) and phase (start < 1:00, lane 1:00-10:00, mid 10:00-25:00, late 25:00+) the points
are clustered greedily (densest real point first, every point within RADIUS joins it). A spot is the densest REAL
placement in its cluster (a place a pro actually stood a ward on), never an average that could fall on a cliff edge.
Per spot: f = share of team-games that put this kind of ward there in that phase, life = mean seconds it lived,
dw = share killed before it expired, at = median minute placed.
"""
import argparse
import gzip
import json
import math
import os
import statistics
import sys
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
POINTS = os.path.join(HERE, "wards_7.41_7.42.json.gz")
OUT = os.path.join(ROOT, "app", "kuroladder", "dota", "engine", "bots", "kl", "data", "wardspots.lua")
PATCHES = ("7.41", "7.42")
LIFE = {"obs": 360, "sen": 420}
RADIUS = {"obs": 420, "sen": 330}
PHASES = (("start", -999, 60), ("lane", 60, 600), ("mid", 600, 1500), ("late", 1500, 99999))
KEEP = {"obs": 28, "sen": 22}
MIN_F = 0.02


def fetch(path):
    sql = ("select pm.match_id, pm.player_slot, pm.obs_log, pm.sen_log, pm.obs_left_log, pm.sen_left_log "
           "from player_matches pm join match_patch mp on mp.match_id = pm.match_id "
           "where mp.patch in (%s) and pm.obs_log is not null and (cardinality(pm.obs_log) > 0 or cardinality(pm.sen_log) > 0) "
           "order by pm.match_id desc limit 9000" % ",".join("'%s'" % p for p in PATCHES))
    url = "https://api.opendota.com/api/explorer?" + urllib.parse.urlencode({"sql": sql})
    with urllib.request.urlopen(url, timeout=300) as r:
        data = r.read()
    with open(path, "wb") as f:
        f.write(data)


def points_from_raw(path):
    rows = json.load(open(path))["rows"]
    pts = []
    matches = {}
    for r in rows:
        team = 2 if r["player_slot"] < 128 else 3
        mi = matches.setdefault(r["match_id"], len(matches))
        for kind in ("obs", "sen"):
            left = {}
            for w in r.get(kind + "_left_log") or []:
                left[w.get("ehandle")] = w.get("time")
            for w in r.get(kind + "_log") or []:
                x, y, t = w.get("x"), w.get("y"), w.get("time")
                if x is None or y is None or t is None:
                    continue
                gone = left.get(w.get("ehandle"))
                life = None if gone is None else max(0, min(LIFE[kind], gone - t))
                pts.append([mi, team, kind, int(t), round((x - 128) * 128), round((y - 128) * 128), life])
    return dict(patches=list(PATCHES), matches=len(matches), source="OpenDota explorer, parsed pro matches", points=pts)


def cluster(pts, radius):
    """pts: [(x, y, rec)]; returns [(spot x, y, members)] densest first. Points are binned on a 32-unit grid first
    (OpenDota's own resolution is 12.8 units), so the work is over distinct places, not placements."""
    import numpy as np
    cells = {}
    for i, p in enumerate(pts):
        cells.setdefault((int(round(p[0] / 32.0)), int(round(p[1] / 32.0))), []).append(i)
    keys = list(cells)
    xy = np.array([(sum(pts[i][0] for i in cells[k]) / len(cells[k]), sum(pts[i][1] for i in cells[k]) / len(cells[k])) for k in keys], dtype=float)
    w = np.array([len(cells[k]) for k in keys], dtype=float)
    d2 = ((xy[:, None, :] - xy[None, :, :]) ** 2).sum(-1)
    dens = ((d2 <= 90.0 * 90.0) * w[None, :]).sum(1)      # placements within 90 units: a real, often-used place
    inr = d2 <= float(radius) ** 2
    del d2
    alive = np.ones(len(keys), dtype=bool)
    out = []
    while alive.any() and len(out) < 80:
        cnt = ((inr & alive[None, :]) * w[None, :]).sum(1) * alive
        best = int((cnt * 1000 + dens * alive).argmax())
        members = np.where(inr[best] & alive)[0]
        spot = int(members[dens[members].argmax()])
        recs = [pts[i][2] for m in members for i in cells[keys[m]]]
        out.append((int(round(xy[spot][0])), int(round(xy[spot][1])), recs))
        alive[members] = False
    return out


def build(data):
    n_games = data["matches"]
    by = {}
    for mid, team, kind, t, x, y, life in data["points"]:
        for name, a, b in PHASES:
            if a <= t < b:
                by.setdefault((team, kind, name), []).append((x, y, (mid, t, life)))
    spots = {}
    for (team, kind, phase), pts in sorted(by.items()):
        scale = 1.0
        cl = cluster(pts, RADIUS[kind])
        rows = []
        for x, y, mem in cl:
            games = len(set(m[0] for m in mem))
            f = min(1.0, games * scale / n_games)
            if f < MIN_F:
                continue
            lives = [m[2] for m in mem if m[2] is not None]
            life = statistics.mean(lives) if lives else None
            dw = (sum(1 for v in lives if v < LIFE[kind] - 5) / len(lives)) if lives else None
            at = statistics.median(m[1] for m in mem) / 60.0
            rows.append(dict(x=x, y=y, f=round(f, 3), life=None if life is None else round(life), dw=None if dw is None else round(dw, 2), at=round(at, 1)))
        rows.sort(key=lambda r: -r["f"])
        spots[(team, kind, phase)] = rows[:KEEP[kind]]
    return spots


def lua(spots, data):
    L = ["-- KuroLadder engine: ward spots from real pro games (generated by tools/wards/gen_spots.py; do not edit).",
         "-- Source: %s, patches %s, %d matches. World units. Per spot: f = share of team-games that warded there in that"
         % (data["source"], "/".join(data["patches"]), data["matches"]),
         "-- phase, life = mean seconds alive, dw = share killed before expiry, at = median minute placed.",
         "return {", '\tversion = "%s", matches = %d,' % ("/".join(data["patches"]), data["matches"])]
    for kind in ("obs", "sen"):
        L.append("\t%s = {" % kind)
        for team in (2, 3):
            L.append("\t\t[%d] = {" % team)
            for name, _, _ in PHASES:
                L.append("\t\t\t%s = {" % name)
                for r in spots.get((team, kind, name), []):
                    extra = ""
                    if r["life"] is not None:
                        extra += ", life = %d" % r["life"]
                    if r["dw"] is not None:
                        extra += ", dw = %.2f" % r["dw"]
                    L.append("\t\t\t\t{ x = %d, y = %d, f = %.3f, at = %.1f%s }," % (r["x"], r["y"], r["f"], r["at"], extra))
                L.append("\t\t\t},")
            L.append("\t\t},")
        L.append("\t},")
    L.append("}")
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch")
    ap.add_argument("--raw")
    a = ap.parse_args()
    if a.fetch:
        fetch(a.fetch)
        a.raw = a.fetch
    if a.raw:
        data = points_from_raw(a.raw)
        with gzip.open(POINTS, "wt", encoding="utf-8") as f:
            json.dump(data, f, separators=(",", ":"))
    data = json.load(gzip.open(POINTS, "rt", encoding="utf-8"))
    spots = build(data)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(lua(spots, data))
    print("matches %d, points %d -> %s" % (data["matches"], len(data["points"]), OUT))


if __name__ == "__main__":
    main()
