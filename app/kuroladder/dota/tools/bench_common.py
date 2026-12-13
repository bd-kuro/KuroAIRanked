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

# Completed items costing 2500+ gold (OpenDota constants/items, 13 Dec 2026; components such as Reaver or Eagle left out).
# core1_min / core2_min = minute of the first / second purchase of one of these.
BIG_ITEMS = frozenset(['abyssal_blade', 'aeon_disk', 'angels_demise', 'arcane_blink', 'armlet', 'assault', 'basher', 'berserkers_sabatons', 'bfury', 'black_king_bar', 'bloodstone', 'bloodthorn', 'boots_of_bearing', 'butterfly', 'caduceus', 'caster_rapier', 'consecrated_wraps', 'crellas_crozier', 'crimson_guard', 'cyclone', 'dagon', 'dagon_2', 'dagon_3', 'dagon_4', 'dagon_5', 'desolator', 'devastator', 'diffusal_blade', 'diffusal_blade_2', 'disperser', 'echo_sabre', 'eternal_shroud', 'ethereal_blade', 'greater_crit', 'guardian_greaves', 'gungir', 'harpoon', 'heart', 'helm_of_the_dominator', 'helm_of_the_overlord', 'hurricane_pike', 'hydras_breath', 'invis_sword', 'kaya_and_sange', 'lotus_orb', 'maelstrom', 'mage_slayer', 'manta', 'meteor_hammer', 'mjollnir', 'monkey_king_bar', 'moon_shard', 'necronomicon', 'necronomicon_2', 'necronomicon_3', 'nullifier', 'octarine_core', 'orchid', 'overwhelming_blink', 'phylactery', 'pipe', 'radiance', 'rapier', 'refresher', 'ristuls_devotion', 'sange_and_yasha', 'satanic', 'sheepstick', 'shivas_guard', 'silver_edge', 'skadi', 'skypiercer', 'solar_crest', 'specialists_array', 'sphere', 'spirit_vessel', 'starforge', 'swift_blink', 'travel_boots', 'travel_boots_2', 'trident', 'ultimate_scepter', 'wind_waker', 'witch_blade', 'wraith_pact', 'yasha_and_kaya'])


def core_times(purchases):
    """(minute of the 1st, of the 2nd) purchase of a BIG_ITEMS item, 'never' if none. purchases: (seconds, key) pairs."""
    ts = sorted(t for t, k in purchases if k in BIG_ITEMS and t is not None)
    one = round(ts[0] / 60.0, 2) if ts else "never"
    two = round(ts[1] / 60.0, 2) if len(ts) > 1 else "never"
    return one, two
