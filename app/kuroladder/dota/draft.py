"""The draft: which hero each bot of a lobby plays, from that bot's own pool (ladder.py, bots.pool: two to four
heroes, the first its signature).

Real players pick from a small pool at every rank, and better players also pick for their team: a lineup that has
its disables, its initiation, a front line, wave clear and a save, and that answers what the other team has shown
(a team of escape heroes wants lockdown; illusions and summons want area damage; a line-up of right-clickers wants
saves and disables). The rating decides how much of that a bot weighs against its comfort pick, and better teams
pick their cores last (to answer), the way ranked all pick plays out.

Everything here is read from the game's own data (engine/herodata.json: roles and role levels from npc_heroes.txt,
ability tags from the hand-tagged ability table): no win rates, no matchup tables (none are in the repository, and
none are invented here). It is a judgment of composition, and the weights are knobs.

    draft(seats_ours, seats_theirs, rng, taken=(), blocked=()) -> {("ours"|"theirs", role): hero}

A seat is {"role": 1..5, "mmr": number, "pool": [hero, ...]} (any other keys are ignored). A seat with "hero" set
already has its hero (the person's own pick when known, or a fixed lineup) and is not drafted again.
"""
import json
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))
POOL_WEIGHTS = (0.5, 0.27, 0.15, 0.08)        # the share of games on a bot's first, second, third, fourth hero (ladder.py)
KNOBS = {
    "comfort": 1.0,          # weight of the pool rank (its signature first)
    "fit_lo": 0.15,          # weight of composition and answers at 0 MMR ...
    "fit_hi": 1.1,           # ... and at 6000+
    "noise_lo": 0.55,        # sd of the pick's randomness at 0 MMR ...
    "noise_hi": 0.12,        # ... and at 6000+
    "role_floor": 30,        # a hero off the pool is drawn only from heroes played this role this often (heroes.json %)
}

_heroes = None
_features = None


def _load():
    global _heroes, _features
    if _features is not None:
        return _heroes, _features
    with open(os.path.join(HERE, "heroes.json"), encoding="utf-8") as f:
        _heroes = json.load(f)
    data = {}
    path = os.path.join(HERE, "engine", "herodata.json")
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    hd, ab = data.get("heroes", {}), data.get("abilities", {})
    feats = {}
    for name in _heroes:
        h = (hd.get(name) or {}).get("engine") or {}
        roles = h.get("roles") or {}
        tags, dmg = set(), {"magical": 0, "physical": 0, "pure": 0}
        locks = 0
        for a in h.get("abilities") or []:
            row = ab.get(a) or {}
            t = set(row.get("tags") or [])
            tags |= t
            if row.get("ult") and "aoe" in t:
                tags.add("aoe_ult")
            if row.get("dmgType") in dmg:
                dmg[row["dmgType"]] += 1
            # a real disable: a stun, hex or root of a second or more at its top level
            eff = row.get("effect") or {}
            for k in ("stun", "hex", "root", "sleep", "taunt", "fear"):
                v = eff.get(k)
                top = (v[-1] if isinstance(v, list) and v else v) if v is not None else None
                if isinstance(top, (int, float)) and top >= 1.0:
                    locks += 1
                    break
        melee = bool(h.get("melee", True))
        feats[name] = {
            "lock": min(2, locks) / 2.0 if locks else (0.25 if "silence" in tags else 0.0),
            "init": 1.0 if roles.get("initiator", 0) >= 2 else 0.0,
            "front": 1.0 if (roles.get("durable", 0) >= 2 and melee) else (0.5 if melee else 0.0),
            "wave": 1.0 if tags & {"wave", "farm"} or roles.get("pusher", 0) >= 2 else 0.0,
            "save": 1.0 if "save" in tags else (0.5 if "heal" in tags else 0.0),
            "aoe": 1.0 if "aoe_ult" in tags else (0.5 if roles.get("nuker", 0) >= 2 else 0.0),
            "escape": 1.0 if roles.get("escape", 0) >= 2 else 0.0,
            "summon": 1.0 if tags & {"summon", "illusion"} else 0.0,
            "carry": float(roles.get("carry", 0)) / 3.0,
            "magic": 1.0 if dmg["magical"] > dmg["physical"] else 0.0,
            "ranged": 0.0 if melee else 1.0,
        }
    _features = feats
    return _heroes, _features


def features(hero):
    return _load()[1].get(hero)


def needs(team):
    """What a line-up still lacks (0 = covered): disables, initiation, a front line, wave clear, a save, damage mix."""
    f = [features(h) for h in team if features(h)]
    s = lambda k: sum(x[k] for x in f)
    magic = s("magic")
    return {
        "lock": max(0.0, 2.0 - s("lock")) / 2.0,          # two heroes' worth of lockdown
        "init": max(0.0, 1.0 - s("init")),
        "front": max(0.0, 1.0 - s("front")),
        "wave": max(0.0, 2.0 - s("wave")) / 2.0,
        "save": max(0.0, 1.0 - s("save")),
        "magic": 1.0 if f and magic == 0 else 0.0,
        "physical": 1.0 if f and magic == len(f) else 0.0,
    }


def answers(hero, enemies):
    """How well a hero answers the enemy picks seen so far (composition only, from the game data's tags)."""
    me = features(hero)
    if not me:
        return 0.0
    ef = [features(h) for h in enemies if features(h)]
    if not ef:
        return 0.0
    n = float(len(ef))
    esc = sum(x["escape"] for x in ef) / n
    summ = sum(x["summon"] for x in ef) / n
    carry = sum(x["carry"] for x in ef) / n
    melee = sum(1 - x["ranged"] for x in ef) / n
    v = 0.0
    v += esc * me["lock"] * 0.8               # slippery heroes are caught by lockdown
    v += summ * me["aoe"] * 0.8               # illusions and summons die to area damage
    v += carry * (me["save"] * 0.5 + me["lock"] * 0.3)
    v += melee * me["ranged"] * 0.2           # melee line-ups are kited
    return v


def fit(hero, role, team, enemies):
    """Composition value of a hero for this seat: what the team lacks that it brings, the role it is played in, and
    how it answers what the enemy has shown."""
    heroes, _ = _load()
    f = features(hero)
    if not f:
        return 0.0
    need = needs(team)
    v = 0.0
    for k in ("lock", "init", "front", "wave", "save"):
        v += need[k] * f[k] * 0.6
    v += need["magic"] * f["magic"] * 0.4 + need["physical"] * (1 - f["magic"]) * 0.4
    v += (heroes.get(hero, {}).get("pos", [0] * 5)[role - 1] / 100.0) * 0.8     # how often it is played in this role
    v += answers(hero, enemies)
    return v


def _lerp(a, b, s):
    return a + (b - a) * max(0.0, min(1.0, s))


def pick(seat, team, enemies, taken, rng, blocked=()):
    """One bot's pick for its seat: its pool first (comfort), weighed against composition by its rating."""
    heroes, _ = _load()
    role = int(seat["role"])
    s = max(0.0, min(1.0, float(seat.get("mmr") or 0) / 6000.0))
    pool = [h for h in seat.get("pool") or [] if h not in taken and h not in blocked and h in heroes]
    if not pool:
        pool = [h for h, d in heroes.items() if d["pos"][role - 1] >= KNOBS["role_floor"] and not d.get("weak") and h not in taken and h not in blocked]
    own = list(seat.get("pool") or [])
    w_fit = _lerp(KNOBS["fit_lo"], KNOBS["fit_hi"], s)
    sd = _lerp(KNOBS["noise_lo"], KNOBS["noise_hi"], s)
    best, best_v = None, None
    for h in pool:
        rank = own.index(h) if h in own else len(POOL_WEIGHTS)
        comfort = math.log(POOL_WEIGHTS[min(rank, len(POOL_WEIGHTS) - 1)] / POOL_WEIGHTS[0]) if rank < len(POOL_WEIGHTS) else -2.5
        v = KNOBS["comfort"] * comfort + w_fit * fit(h, role, team, enemies) + rng.gauss(0, sd)
        if best_v is None or v > best_v:
            best, best_v = h, v
    return best


def order(seats_ours, seats_theirs):
    """The pick order: supports first and cores last, as ranked all pick plays out (the mid and the carry answer).
    The sides alternate. Returns [(side, seat)]."""
    rank = {5: 0, 4: 1, 3: 2, 1: 3, 2: 4}
    ours = sorted(seats_ours, key=lambda x: rank.get(int(x["role"]), 9))
    theirs = sorted(seats_theirs, key=lambda x: rank.get(int(x["role"]), 9))
    out = []
    for i in range(max(len(ours), len(theirs))):
        if i < len(ours):
            out.append(("ours", ours[i]))
        if i < len(theirs):
            out.append(("theirs", theirs[i]))
    return out


def draft(seats_ours, seats_theirs, rng, taken=(), blocked=()):
    taken = set(taken)
    picked = {"ours": [s["hero"] for s in seats_ours if s.get("hero")], "theirs": [s["hero"] for s in seats_theirs if s.get("hero")]}
    taken |= set(picked["ours"]) | set(picked["theirs"])
    out = {}
    for side, seat in order([s for s in seats_ours if not s.get("hero")], [s for s in seats_theirs if not s.get("hero")]):
        other = "theirs" if side == "ours" else "ours"
        h = pick(seat, picked[side], picked[other], taken, rng, blocked)
        if h is None:
            continue
        taken.add(h)
        picked[side].append(h)
        out[(side, int(seat["role"]))] = h
    return out
