"""Windranger (kl/heroes/windrunner.lua): Shackleshot only with something behind the target (hero > creep > tree),
the walk to an angle, the weak WR's open-ground shackle, the full Powershot on a held hero, Windrun out, Focus Fire
on a held target."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_windrunner", { team = RAD, loc = V(0, 0), level = %(level)d })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, on = o.on, why = o.why, hold = o.hold }
"""


def think(hx, body, sit="fight", level=12):
    return table(hx.lua_(SETUP % {"level": level} + body + RET % sit))


def test_shackle_two_heroes(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(950, 60) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o and o["why"] == "shackle hero", o


def test_shackle_to_a_tree(hx):
    o = think(hx, """
H.trees[1] = V(1000, -50)
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
ctx = H.ctx(bot, { foes = { a }, s = 1 })
""")
    assert o and o["why"] == "shackle tree", o


def test_no_shackle_into_open_ground_at_the_top_weak_ones_do(hx):
    scene = """
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
bot:GetAbilityByName("windrunner_focusfire")._cdLeft = 30
bot:GetAbilityByName("windrunner_powershot")._cdLeft = 30
bot:GetAbilityByName("windrunner_windrun")._cdLeft = 30
return { foes = { a } }
"""
    top = rated_count(hx, "npc_dota_hero_windrunner", scene, "fight", 1, 'o.ability == "windrunner_shackleshot"', level=12)
    low = rated_count(hx, "npc_dota_hero_windrunner", scene, "fight", 0.05, 'o.ability == "windrunner_shackleshot"', level=12)
    assert top == 0 and 8 <= low <= 36, (top, low)


def test_walk_to_the_angle(hx):
    src = SETUP % {"level": 12} + """
H.trees[1] = V(1000, 300)
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
ctx = H.ctx(bot, { foes = { a }, s = 1 })
local out = {}
ctx.hero.Propose(ctx, out)
local it = out[1]
return { it and it.kind, it and it.why, it and it.loc.x, it and it.loc.y }
"""
    r = table(hx.lua_(src))
    assert r[1] == "custom" and r[2] == "wr angle tree", r
    assert r[4] < -100 and r[3] < 400, r


def test_full_powershot_on_a_held_hero(hx):
    o = think(hx, """
bot:GetAbilityByName("windrunner_shackleshot")._cdLeft = 9
bot:GetAbilityByName("windrunner_focusfire")._cdLeft = 30
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(900, 0), stunned = true })
ctx = H.ctx(bot, { foes = { a }, s = 1 })
""")
    assert o and o["why"] == "powershot held" and o["hold"] == 1.0, o


def test_windrun_out(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { a }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o and o["ability"] == "windrunner_windrun", o


def test_focus_fire_on_a_held_target(hx):
    o = think(hx, """
bot:GetAbilityByName("windrunner_shackleshot")._cdLeft = 9
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0), stunned = true })
ctx = H.ctx(bot, { foes = { a }, s = 1 })
""")
    assert o and o["ability"] == "windrunner_focusfire", o
