"""Shared pieces of the benchmark builder and the replay grader (app/kuroladder/dota/bench).

Positions are assigned the same way for real games (ranked replays, OpenDota pro rows) and for bot replays without a
lineup, so a bot is compared with players who were sorted by the same rule:
  per team, the lane_role 2 player with most last hits at 10:00 is pos 2, the lane_role 1 one pos 1, the lane_role 3
  one pos 3; of the other two, a safe-lane / off-lane pair are 5 / 4, otherwise the richer at 10:00 is 4.
  If a team has no core in one of the three lanes, all five are ranked by final net worth (1 = richest).
(Same rule as /home/claude/team/data/dota-laning/analyze_lane.py, which built the ranked rows.)
"""

BANDS = ["herald", "guardian", "crusader", "archon", "legend", "ancient", "divine", "immortal", "pro_t2", "pro_t1"]
BAND_NAME = {"herald": "Herald", "guardian": "Guardian", "crusader": "Crusader", "archon": "Archon", "legend": "Legend",
             "ancient": "Ancient", "divine": "Divine", "immortal": "Immortal", "pro_t2": "tier-2 pro", "pro_t1": "tier-1 pro"}
# Ladder MMR floors. Herald..Immortal are app/kuroladder/dota/ladder.py MEDALS. The two pro floors are this job's
# proposal (the ladder has no pro MMR yet): keep them in step with the core's rating model.
BAND_FLOOR = {"herald": 0, "guardian": 770, "crusader": 1540, "archon": 2310, "legend": 3080, "ancient": 3850,
              "divine": 4620, "immortal": 5620, "pro_t2": 7000, "pro_t1": 8000}


def band_of(mmr):
    best = "herald"
    for b in BANDS:
        if mmr >= BAND_FLOOR[b]:
            best = b
    return best


def assign_positions(players):
    """players: dicts with keys id, team, lane_role, lh10, rich10, nw. Returns {id: pos 1..5}."""
    out = {}
    for team in sorted({p["team"] for p in players}):
        ps = [p for p in players if p["team"] == team]
        picked = {}
        for pos, lr in ((2, 2), (1, 1), (3, 3)):
            c = [p for p in ps if p.get("lane_role") == lr and p["id"] not in picked.values()]
            if c:
                picked[pos] = max(c, key=lambda p: p.get("lh10") or 0)["id"]
        if len(picked) < 3 or len(ps) != 5:
            for i, p in enumerate(sorted(ps, key=lambda p: -(p.get("nw") or 0))):
                out[p["id"]] = min(i + 1, 5)
            continue
        for pos, pid in picked.items():
            out[pid] = pos
        rest = [p for p in ps if p["id"] not in picked.values()]
        if sorted(p.get("lane_role") for p in rest) == [1, 3]:
            for p in rest:
                out[p["id"]] = 5 if p["lane_role"] == 1 else 4
        else:
            rest.sort(key=lambda p: -(p.get("rich10") or 0))
            out[rest[0]["id"]] = 4
            out[rest[1]["id"]] = 5
    return out


def at(lst, i):
    return lst[i] if lst and len(lst) > i else None
