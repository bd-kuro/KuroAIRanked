"""The bots learn from the games you play with them.

After each finished game the replay says what every bot actually did. Each core is compared with real players of
the medal its skill belongs to (reference.json: medians from ranked games), and the correction for that skill band is
nudged a little: the chance to land a last hit, and how much of the mid game is spent farming. The corrections ride
along in the next game's lineup file ("lh_shift@3", "farm_mult@3") and the bot script applies them (kuro/skill.lua,
M.Learned). Small steps and hard limits, so one odd game cannot swing anything. Nothing here reads the map or the
enemy: it only changes how well a bot does the things a player of that medal does."""

import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
BANDS = 7
# the medal whose real players each band is held against (band = int(skill / 6000 * 7), about 860 MMR each)
BAND_MEDALS = (("herald",), ("guardian",), ("crusader",), ("archon",), ("legend", "ancient"), ("divine",), ("immortal",))
LH_STEP, LH_MIN, LH_MAX = 0.05, -0.25, 0.15
FARM_STEP, FARM_MIN, FARM_MAX = 0.08, 0.6, 1.6
_ref = None


def band(skill):
    return max(0, min(BANDS - 1, int(float(skill) / 6000.0 * BANDS)))


def _target(b, role, key):
    global _ref
    if _ref is None:
        _ref = json.load(open(os.path.join(HERE, "reference.json"), encoding="utf-8"))["medals"]
    vals = [(_ref.get(m, {}).get("pos", {}).get(str(role)) or {}).get(key) for m in BAND_MEDALS[b]]
    vals = [v for v in vals if v]
    return sum(vals) / len(vals) if vals else None


def _clamp(x, lo, hi):
    return max(lo, min(hi, x))


def learn(state, bots, players, duration_s):
    """state: {band: {lh_shift, farm_mult, n, lh_ratio, farm_ratio}} (keys are strings). bots: the game's bot seats
    (hero, role, skill). players: per-hero numbers from the replay. Returns what changed, for the match record."""
    state = state if isinstance(state, dict) else {}
    by_hero = {x.get("hero"): x for x in players or []}
    minutes = (duration_s or 0) / 60.0
    notes = []
    for b in bots:
        role, x = int(b.get("role") or 0), by_hero.get(b.get("hero"))
        if role not in (1, 2, 3) or not x or minutes < 12:
            continue
        k = band(b.get("skill", b.get("mmr", 2500)))
        s = state.setdefault(str(k), dict(lh_shift=0.0, farm_mult=1.0, n=0, lh_ratio=1.0, farm_ratio=1.0))
        t10, lh10 = _target(k, role, "lh10"), x.get("lh10")
        if t10 and lh10 is not None:
            r = lh10 / t10
            s["lh_shift"] = round(_clamp(s["lh_shift"] + LH_STEP * _clamp(1.0 - r, -0.6, 0.6), LH_MIN, LH_MAX), 4)
            s["lh_ratio"] = round(0.7 * s["lh_ratio"] + 0.3 * r, 3)
        lane, neut = _target(k, role, "lane_per_min"), _target(k, role, "neutral_per_min")
        if minutes >= 22 and lane and x.get("lh") is not None:
            r = x["lh"] / ((lane + (neut or 0)) * minutes)
            s["farm_mult"] = round(_clamp(s["farm_mult"] * (1.0 + FARM_STEP * _clamp(1.0 - r, -0.6, 0.6)), FARM_MIN, FARM_MAX), 4)
            s["farm_ratio"] = round(0.7 * s["farm_ratio"] + 0.3 * r, 3)
        s["n"] = int(s.get("n", 0)) + 1
        notes.append(dict(hero=b.get("hero"), band=k, lh_shift=s["lh_shift"], farm_mult=s["farm_mult"]))
    return state, notes


def knobs(state):
    out = {}
    for k, s in (state or {}).items():
        if s.get("n"):
            if abs(s.get("lh_shift", 0.0)) > 1e-4:
                out["lh_shift@%s" % k] = s["lh_shift"]
            if abs(s.get("farm_mult", 1.0) - 1.0) > 1e-4:
                out["farm_mult@%s" % k] = s["farm_mult"]
    return out


def view(state):
    names = ("Herald", "Guardian", "Crusader", "Archon", "Legend / Ancient", "Ancient / Divine", "Immortal")
    rows = []
    for k in range(BANDS):
        s = (state or {}).get(str(k)) or {}
        rows.append(dict(band=k, name=names[k], samples=int(s.get("n", 0)), lh_shift=s.get("lh_shift", 0.0), farm_mult=s.get("farm_mult", 1.0),
                         lh_ratio=s.get("lh_ratio"), farm_ratio=s.get("farm_ratio")))
    return rows
