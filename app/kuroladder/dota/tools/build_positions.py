"""Build the bots' position tables from parsed real replays (kuro/positions_data.lua).

Where each position (1-5) stands, as a share of its living time over coarse map zones, by
  time band x net-worth lead band x outer-tower state x rank band.
Read from the dota-laning lane's parsed games (positions about once a second for every player, the medal, gold
advantage per minute, building deaths) and its players.jsonl (which hero played which position).

usage: python3 -I build_positions.py DATA_DIR OUT.lua [--json STATS.json]
  DATA_DIR = /home/claude/team/data/dota-laning (games/*.json.gz and players.jsonl)

Coordinates: the parser's are cells, world = cell - 16384. Dire is mirrored through the map centre (x, y) -> (-x, -y)
so every zone reads from the team's own side: "safe" is the team's safe lane, "own" its half of the map.
"""
import collections
import glob
import gzip
import json
import math
import os
import sys

OFF = 16384.0
FOUNT = (-7456.0, -6938.0)            # Radiant fountain, world (Dire's is its mirror)
BASE_R = 4500.0
RANKS = {"herald": "low", "guardian": "low", "crusader": "low", "archon": "mid", "legend": "mid", "ancient": "mid",
         "divine": "high", "immortal": "high"}
TIME_BANDS = [(0, 10), (10, 15), (15, 20), (20, 25), (25, 30), (30, 40), (40, 999)]
LEAD_BANDS = [(-1e9, -8000), (-8000, -3000), (-3000, 3000), (3000, 8000), (8000, 1e9)]
ZONES = ["base_own", "base_their", "safe_own", "safe_their", "mid_own", "mid_their", "off_own", "off_their",
         "jsafe_own", "joff_own", "river", "jsafe_their", "joff_their"]
STEP = 5                               # seconds between samples
MIN_N = 60                             # samples (x 5 s = 5 minutes of a hero's time) a cell needs
TOP = 5


def zone(x, y):
    """Zone of a world point seen from Radiant (Dire points are mirrored before)."""
    if math.hypot(x - FOUNT[0], y - FOUNT[1]) < BASE_R:
        return "base_own"
    if math.hypot(x + FOUNT[0], y + FOUNT[1]) < BASE_R:
        return "base_their"
    half = "own" if x + y < 0 else "their"
    # lanes (bands from the laning lane's analysis, analyze_lane.py zone())
    if (-7184 <= x <= -5484 and -4384 <= y <= 6516) or (5116 <= y <= 6516 and -7184 <= x <= 5116):
        return "off_" + half                                        # Radiant's top lane is its off lane
    if (-7084 <= y <= -5434 and -4884 <= x <= 6616) or (4616 <= x <= 6616 and -7084 <= y <= 4616):
        return "safe_" + half
    if abs(y - x) < 1700:
        return "mid_" + half
    if abs(x + y) < 1500:
        return "river"
    side = "jsafe" if y < x else "joff"                              # the jungle on the safe lane's side of mid, or the other
    return side + "_" + half


def band(v, bands):
    for i, (a, b) in enumerate(bands):
        if a <= v < b:
            return i
    return len(bands) - 1


def outer_lost(buildings, team, t):
    """Outer towers (tier 1 and 2) this team has lost by time t: 0-1 / 2-3 / 4+ -> 0 / 1 / 2."""
    side = "goodguys" if team == 2 else "badguys"
    n = 0
    for b in buildings:
        if b[0] <= t and ("%s_tower1" % side in b[1] or "%s_tower2" % side in b[1]):
            n += 1
    return 0 if n <= 1 else 1 if n <= 3 else 2


def build(data):
    pos = {}
    for line in open(os.path.join(data, "players.jsonl"), encoding="utf-8"):
        r = json.loads(line)
        if r.get("pos") and r.get("medal") in RANKS:
            pos[(r["match"], r["hero"])] = r["pos"]
    counts = collections.defaultdict(collections.Counter)            # key -> zone counter
    where = collections.defaultdict(lambda: [0.0, 0.0, 0])           # zone -> sum x, sum y, n (Radiant view)
    games = 0
    for f in sorted(glob.glob(os.path.join(data, "games", "*.json.gz"))):
        g = json.load(gzip.open(f))
        rank = RANKS.get((g.get("meta") or {}).get("medal"))
        if rank is None:
            continue
        mid = (g.get("meta") or {}).get("match_id")
        adv = g.get("gold_adv") or []
        blds = g.get("buildings") or []
        used = False
        for p in g["players"]:
            ps = pos.get((mid, p["hero"]))
            if ps is None:
                continue
            used = True
            sign = 1 if p["team"] == 2 else -1
            pt, px, py, alive = p["pt"], p["px"], p["py"], p["alive"]
            nxt = 0.0
            for i, t in enumerate(pt):
                if t < nxt or t < 0:
                    continue
                nxt = t + STEP
                if not alive[i]:
                    continue
                x, y = px[i] - OFF, py[i] - OFF
                if sign < 0:
                    x, y = -x, -y
                z = zone(x, y)
                m = int(t // 60)
                lead = sign * (adv[min(m, len(adv) - 1)] if adv else 0)
                key = (band(t / 60.0, TIME_BANDS), band(lead, LEAD_BANDS),
                       outer_lost(blds, p["team"], t), outer_lost(blds, 5 - p["team"], t), rank, ps)
                counts[key][z] += 1
                w = where[z]
                w[0] += x
                w[1] += y
                w[2] += 1
        games += used
    return counts, where, games


def merge(counts, keyf):
    out = collections.defaultdict(collections.Counter)
    for k, c in counts.items():
        out[keyf(k)].update(c)
    return out


def table(counts):
    """Full cells where there is enough; otherwise the cell without the tower state, then without the lead."""
    no_tower = merge(counts, lambda k: (k[0], k[1], k[4], k[5]))
    no_lead = merge(counts, lambda k: (k[0], k[4], k[5]))
    out = {}
    for tb in range(len(TIME_BANDS)):
        for lb in range(len(LEAD_BANDS)):
            for own in range(3):
                for their in range(3):
                    for rank in ("low", "mid", "high"):
                        for ps in range(1, 6):
                            c = counts.get((tb, lb, own, their, rank, ps))
                            src = "full"
                            if c is None or sum(c.values()) < MIN_N:
                                c, src = no_tower.get((tb, lb, rank, ps)), "lead"
                            if c is None or sum(c.values()) < MIN_N:
                                c, src = no_lead.get((tb, rank, ps)), "time"
                            if c is None or sum(c.values()) == 0:
                                continue
                            n = sum(c.values())
                            top = c.most_common(TOP)
                            out[(tb, lb, own, their, rank, ps)] = ([(z, round(v / float(n), 2)) for z, v in top if v / float(n) >= 0.02], n, src)
    return out


def to_lua(tab, where, games):
    """P.Z[i] = { name, x, y } (zone centres, world, seen from Radiant); P.T[time][lead][own][their][rank][pos] =
    { zone index, share, zone index, share, ... } (all indices 1-based; rank 1 low, 2 mid, 3 high)."""
    lines = ["-- Generated by tools/build_positions.py from %d real ranked 7.42 games (dota-laning lane). Do not edit." % games,
             "local P = {}",
             "P.TIME = { " + ", ".join(str(a) for a, _ in TIME_BANDS) + " }",
             "P.LEAD = { " + ", ".join(str(int(b)) for _, b in LEAD_BANDS[:-1]) + " }",
             "P.Z = {"]
    zi = {}
    for z in ZONES:
        w = where.get(z)
        if w and w[2]:
            zi[z] = len(zi) + 1
            lines.append('\t{ "%s", %d, %d },' % (z, round(w[0] / w[2]), round(w[1] / w[2])))
    lines.append("}")
    rk = {"low": 1, "mid": 2, "high": 3}
    nest = {}
    for (tb, lb, own, their, rank, ps), (zs, n, src) in tab.items():
        nest.setdefault(tb + 1, {}).setdefault(lb + 1, {}).setdefault(own + 1, {}).setdefault(their + 1, {}).setdefault(rk[rank], {})[ps] = \
            [x for z, v in zs if z in zi for x in (zi[z], v)]

    def emit(d, depth):
        if isinstance(d, list):
            return "{" + ",".join(("%d" % x) if isinstance(x, int) else ("%.2f" % x).rstrip("0").rstrip(".") for x in d) + "}"
        parts = ["[%d]=%s" % (k, emit(d[k], depth + 1)) for k in sorted(d)]
        sep = ",\n" if depth < 2 else ","
        return "{" + sep.join(parts) + "}"
    lines.append("P.T = " + emit(nest, 0))
    lines.append("return P")
    return "\n".join(lines) + "\n"


def main(argv):
    if len(argv) < 3:
        print(__doc__)
        return 2
    counts, where, games = build(argv[1])
    tab = table(counts)
    with open(argv[2], "w", encoding="utf-8", newline="\n") as f:
        f.write(to_lua(tab, where, games))
    if "--json" in argv:
        srcs = collections.Counter(v[2] for v in tab.values())
        stats = dict(games=games, cells=len(tab), sources=srcs, samples=sum(sum(c.values()) for c in counts.values()))
        json.dump(stats, open(argv[argv.index("--json") + 1], "w"), indent=1)
    print("games %d, cells %d" % (games, len(tab)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
