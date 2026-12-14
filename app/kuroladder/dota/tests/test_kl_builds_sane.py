"""Every hero's skill build in kuro/builds_data.lua is one a good player would take (buildaudit, 13 Dec 2026).

For every hero and every position in the data, under LuaJIT and Lua 5.1 (the game runs LuaJIT):
  - builds.lua turns the row into a fifteen-point order (M.Order: the game allows it);
  - every name is a spell the hero has in the game (engine/herodata.json, patch 7.42a): three basic spells that are
    learnable (not innate, hidden or a facet's other half) and the ultimate;
  - the ultimate is taken at levels 6, 12 and 18 (points 6, 11 and 15; builds.lua's level table);
  - every basic spell is skilled by level 4, unless professional players of that role skip it in lane (LATE_OK, with
    the share of games that do take it by level 4: under 40%, the generator's line for a key lane spell);
  - every talent is one of the hero's talents at that tier (10, 15, 20, 25).
And the engine writes `KLK build <hero> no skill order` once when a bot's build has no order.

  python3 -m pytest -q app/kuroladder/dota/tests/test_kl_builds_sane.py
The rows come from tools/dota_builds (skill_order.py makes the skill orders)."""
import importlib
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
DOTA = os.path.dirname(HERE)
OVERLAY_BOTS = os.path.join(DOTA, "overlay", "bots")
RUNTIMES = ("luajit21", "lua51")
LV = [1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 13, 14, 16, 18]       # the hero level of each of the fifteen points (builds.lua)
NO_ORDER = {"npc_dota_hero_invoker"}                            # three seven-level orbs, no ultimate: the hero layer's order
# (hero, basic spell): the positions in which it may come after level 4. Pros by L4 = the professional games of that
# role (OpenDota, 7.42 / 7.41) that skill it in the first four points; a row borrowed from another role has none.
LATE_OK = {
    ("abaddon", "death_coil"): "123",  # pros by L4: pos 1 4/60, pos 3 6/37
    ("alchemist", "corrosive_weaponry"): "345",  # pros by L4: pos 3 14/47, pos 5 7/23
    ("bane", "enfeeble"): "45",  # pros by L4: pos 4 4/60, pos 5 2/60
    ("beastmaster", "summon_raptor"): "123",  # pros by L4: pos 1 6/60, pos 2 1/29, pos 3 6/35
    ("bex", "shriek"): "5",  # dota2protracker 7.42a high-rank pos 5: Shriek at point 10
    ("bristleback", "viscous_nasal_goo"): "2",  # pros by L4: pos 2 7/25
    ("clinkz", "strafe"): "123",  # pros by L4: pos 1 1/60, pos 2 1/37
    ("death_prophet", "silence"): "1234",  # pros by L4: pos 2 1/60, pos 3 1/60, pos 4 11/28
    ("drow_ranger", "wave_of_silence"): "123",  # pros by L4: pos 1 20/60
    ("earth_spirit", "rolling_boulder"): "12",  # pros by L4: pos 2 17/60
    ("enchantress", "impetus"): "45",  # pros by L4: pos 4 7/30, pos 5 11/60
    ("enigma", "midnight_pulse"): "123",  # pros by L4: pos 2 0/17, pos 3 0/60
    ("hoodwink", "scurry"): "45",  # pros by L4: pos 4 8/60, pos 5 2/60
    ("huskar", "inner_fire"): "123",  # pros by L4: pos 1 4/27, pos 2 6/60, pos 3 4/34
    ("keeper_of_the_light", "blinding_light"): "123",  # pros by L4: pos 2 1/60
    ("largo", "croak_of_genius"): "12345",  # pros by L4: pos 2 1/55, pos 3 1/72, pos 4 15/60, pos 5 19/60
    ("lina", "light_strike_array"): "23",  # pros by L4: pos 2 20/60
    ("lone_druid", "savage_roar"): "12345",  # pros by L4: pos 1 12/30
    ("magnataur", "empower"): "45",  # pros by L4: pos 4 3/20, pos 5 4/23
    ("mars", "bulwark"): "123",  # pros by L4: pos 2 1/22, pos 3 1/31
    ("monkey_king", "tree_dance"): "2",  # pros by L4: pos 2 13/60
    ("monkey_king", "jingu_mastery"): "45",  # pros by L4: pos 4 7/26, pos 5 3/12
    ("muerta", "gunslinger"): "345",  # pros by L4: pos 4 9/60, pos 5 1/23
    ("nevermore", "frenzy"): "123",  # pros by L4: pos 1 1/60, pos 2 3/60
    ("omniknight", "martyr"): "123",  # pros by L4: pos 3 11/60
    ("pangolier", "lucky_shot"): "123",  # pros by L4: pos 2 0/34, pos 3 0/60
    ("phantom_assassin", "immaterial"): "123",  # pros by L4: pos 1 22/60
    ("phoenix", "sun_ray"): "12345",  # pros by L4: pos 1 1/22, pos 2 2/37, pos 3 5/60, pos 4 3/25, pos 5 23/60
    ("primal_beast", "uproar"): "123",  # pros by L4: pos 2 2/27, pos 3 3/25
    ("queenofpain", "scream_of_pain"): "45",  # pros by L4: pos 4 5/13
    ("razor", "storm_surge"): "123",  # pros by L4: pos 1 18/60, pos 2 14/60, pos 3 17/60
    ("riki", "smoke_screen"): "23",  # pros by L4: pos 2 22/60
    ("shredder", "timber_chain"): "3",  # pros by L4: pos 3 10/39
    ("snapfire", "lil_shredder"): "123",  # pros by L4: pos 2 1/60, pos 3 13/60
    ("spirit_breaker", "bulldoze"): "25",  # pros by L4: pos 2 7/21, pos 5 19/60
    ("terrorblade", "reflection"): "123",  # pros by L4: pos 1 1/60, pos 3 5/14
    ("tiny", "toss"): "1",  # pros by L4: pos 1 3/37
    ("tiny", "tree_grab"): "45",  # pros by L4: pos 4 23/60, pos 5 6/22
    ("tusk", "tag_team"): "123",  # pros by L4: pos 2 4/17
    ("undying", "soul_rip"): "14",  # pros by L4: pos 1 1/21, pos 4 22/60
    ("undying", "tombstone"): "2",  # pros by L4: pos 2 4/13
    ("vengefulspirit", "command_aura"): "45",  # pros by L4: pos 4 17/60, pos 5 15/60
    ("warlock", "upheaval"): "45",  # pros by L4: pos 4 4/51, pos 5 1/37
}

HD = json.load(open(os.path.join(DOTA, "engine", "herodata.json"), encoding="utf-8"))


def spells(hero):
    """The hero's learnable basic spells, its ultimates and talent -> tier, from the game's files."""
    A, e = HD["abilities"], HD["heroes"][hero]["engine"]
    basics, ults = set(), set()
    for n in e["abilities"]:
        a = A.get(n)
        if a is None or a.get("innate") or a["flags"].get("hidden") or a["flags"].get("notLearnable"):
            continue
        if a.get("ult") and a.get("maxLevel") == 3:
            ults.add(n)
        elif not a.get("ult") and a.get("maxLevel") == 4:
            basics.add(n)
    tiers = {n: {10: 1, 15: 2, 20: 3, 25: 4}[int(lvl)] for lvl, ns in e["talents"].items() for n in ns}
    return basics, ults, tiers


def runtime(kind):
    lua = importlib.import_module("lupa." + kind).LuaRuntime(unpack_returned_tuples=True)
    lua.execute("""
    local dir = ...
    package.path = '?.lua'
    package.preload["game/Customize/general"] = function() return {} end
    function GetScriptDirectory() return dir end
    """, OVERLAY_BOTS)
    data = lua.eval("require(GetScriptDirectory() .. '/kuro/builds_data')")
    builds = lua.eval("require(GetScriptDirectory() .. '/kuro/builds')")
    return lua, data, builds


def problems(kind):
    _, D, B = runtime(kind)
    return problems_of(D, B)


def problems_of(D, B):
    """Every row's problems, as 'hero pos: problem' lines, and the number of rows."""
    out, rows = [], 0
    for hero, roles in D["heroes"].items():
        short = hero[len("npc_dota_hero_"):]
        if hero not in HD["heroes"]:
            out.append("%s: not a hero in the game data" % short)
            continue
        basics, ults, tiers = spells(hero)
        for pos, E in roles.items():
            rows += 1
            where = "%s %s" % (short, pos)
            if hero in NO_ORDER:
                if E["ab"] is not None:
                    out.append("%s: has an order (expected none)" % where)
                continue
            order = B.Order(E)
            if order is None:
                out.append("%s: no order the game allows (ab=%s order=%s)" % (where, E["ab"] and list(E["ab"].values()), E["order"]))
                continue
            order = [order[k] for k in range(1, 16)]
            ult = E["ult"]
            ab = [E["ab"][i] for i in range(1, 5)]
            for n in ab[:3]:
                if n not in basics:
                    out.append("%s: %s is not a learnable basic spell of the hero" % (where, n))
            if ult not in ults:
                out.append("%s: %s is not the hero's ultimate" % (where, ult))
            at = [LV[k] for k, n in enumerate(order) if n == ult]
            if at != [6, 12, 18]:
                out.append("%s: ultimate at levels %s" % (where, at))
            for n in ab[:3]:
                first = next(LV[k] for k, x in enumerate(order) if x == n)
                spell = n[len(short) + 1:] if n.startswith(short + "_") else n
                if first > 4 and str(pos) not in LATE_OK.get((short, spell), ""):
                    out.append("%s: %s first at level %d" % (where, n, first))
            T = E["talents"]
            if T is not None:
                for tier, n in T.items():
                    if tier not in (1, 2, 3, 4) or tiers.get(n) != tier:
                        out.append("%s: talent %s at tier %s (the game has it at %s)" % (where, n, tier, tiers.get(n)))
    return out, rows


@pytest.mark.parametrize("kind", RUNTIMES)
def test_every_build_is_sane(kind):
    out, rows = problems(kind)
    assert rows >= 450, rows                       # 453 hero-roles (a role nobody plays at the top has no row)
    assert not out, "\n".join(out)


def test_every_hero_in_the_pool_has_builds():
    sys.path.insert(0, os.path.dirname(os.path.dirname(DOTA)))
    from kuroladder.dota import setup
    pool = json.load(open(os.path.join(DOTA, "heroes.json"), encoding="utf-8"))
    _, D, _ = runtime("luajit21")
    missing = [h for h in pool if h not in setup.BLOCKED_HEROES and D["heroes"][h] is None]
    assert not missing, missing


def test_late_ok_names_are_real():
    """An exemption names a basic spell of that hero (a stale one would hide nothing, but should go)."""
    for (short, spell) in LATE_OK:
        basics, _, _ = spells("npc_dota_hero_" + short)
        assert "%s_%s" % (short, spell) in basics, (short, spell)


def test_the_check_catches_the_old_templar_assassin_row():
    """Templar Assassin pos 2 as the old generator wrote it (review 9): Refraction first at level 8 though 26 of 60
    professional mids skill it by level 4, and the ultimate at 6/13/18. The check names both."""
    lua, D, B = runtime("luajit21")
    E = D["heroes"]["npc_dota_hero_templar_assassin"][2]
    keep = (E["ab"], E["order"])
    E["ab"] = lua.table("templar_assassin_psi_blades", "templar_assassin_meld", "templar_assassin_refraction", "templar_assassin_psionic_trap")
    E["order"] = "122124231134334"
    try:
        out, _ = problems_of(D, B)
    finally:
        E["ab"], E["order"] = keep
    assert "templar_assassin 2: templar_assassin_refraction first at level 8" in out, out
    assert "templar_assassin 2: ultimate at levels [6, 13, 18]" in out, out
    assert not [l for l in out if not l.startswith("templar_assassin 2:")], out


SKILL_SCENE = r"""
local fake = ...
if fake then package.loaded["bots/kuro/builds"] = { Pick = function() return { buy = {}, sell = {}, notes = {} } end } end
Skills = require("bots/kl/own/skills")
hero = S.hero({ name = "npc_dota_hero_sven", team = TEAM_RADIANT, pid = 0, loc = { -350, -350 }, hp = 700, mana = 300, dmg = 55,
	range = 150, ap = 0.4, spa = 1.6, projSpeed = 0, pos = 1, level = 3, facing = 45, abilities = {
		{ name = "sven_storm_bolt", behavior = "target", range = 600, level = 0 },
		{ name = "sven_great_cleave", behavior = "passive", level = 0 },
		{ name = "sven_warcry", behavior = "none", level = 0 } } })
hero._abilityPoints = 3
for i = 1, 6 do
	S.W.time = S.W.time + 0.6
	S.as(hero, function() Skills.Think(Brain.Context(hero)) end)
end
local notes = 0
for _, c in ipairs(S.W.chat) do if string.find(tostring(c[2]), "^KLK build ") then notes = notes + 1 end end
return notes, hero._abilityPoints
"""


@pytest.mark.parametrize("kind", RUNTIMES)
def test_build_without_skill_order_is_written_down_once(kind):
    sys.path.insert(0, os.path.join(HERE, "lua"))
    import kl_harness as kh
    a = kh.Arena(kind, knobs={"trace": 1}, perfect=True)
    assert a.run(SKILL_SCENE, True) == (1, 0)          # the hero layer's order still spends the points
    a = kh.Arena(kind, knobs={"trace": 1}, perfect=True)
    assert a.run(SKILL_SCENE, False) == (0, 0)         # Sven's real build has an order: nothing written
