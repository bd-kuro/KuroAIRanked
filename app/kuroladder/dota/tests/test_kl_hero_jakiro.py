"""Jakiro (kl/heroes/jakiro.lua): Ice Path through two / on a held hero (not a juking one), Macropyre on two (weak
Jakiros burn one), Liquid Fire on the tower in a push, Dual Breath wave clear."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_jakiro", { team = RAD, loc = V(0, 0), level = 12 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, target = o.target and (o.target._name or o.target.name) }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_ice_path_two_in_a_line(hx):
    o = think(hx, """
bot:GetAbilityByName("jakiro_macropyre")._cdLeft = 60
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(900, 60) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o and o["why"] == "ice path two", o


def test_ice_path_held_not_juking(hx):
    base = """
bot:GetAbilityByName("jakiro_macropyre")._cdLeft = 60
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(800, 0), steady = 0.2, stunned = %s })
ctx = H.ctx(bot, { foes = { a }, s = 1 })
"""
    held = think(hx, base % "true")
    juke = think(hx, base % "false")
    assert held and held["why"] == "ice path", held
    assert juke is None or juke["ability"] != "jakiro_ice_path", juke


def test_weak_jakiro_macropyres_one(hx):
    scene = """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 0), steady = 0.2 })
return { foes = { v } }
"""
    check = 'o.ability == "jakiro_macropyre"'
    top = rated_count(hx, "npc_dota_hero_jakiro", scene, "fight", 1, check, level=12)
    low = rated_count(hx, "npc_dota_hero_jakiro", scene, "fight", 0.05, check, level=12)
    assert top == 0 and low >= 10, (top, low)


def test_liquid_fire_on_the_tower(hx):
    r = table(hx.lua_(SETUP + """
local tw = H.creep(DIRE, V(500, 0), 1800, "npc_dota_badguys_tower1_mid")
local ctx = H.ctx(bot, { foes = {}, s = 1 })
ctx.towers.enemy = tw
local o = H.think(ctx, "push")
return { why = o and o.why }
"""))
    assert r["why"] == "liquid fire tower", r


def test_breath_wave(hx):
    r = table(hx.lua_(SETUP + """
local units = {}
for i = 1, 4 do units[#units + 1] = H.creep(DIRE, V(300 + 100 * i, 10 * i)) end
local ctx = H.ctx(bot, { foes = {}, s = 1 })
ctx.sit = "push"
local o = ctx.hero.Farm(ctx, { units = units, hp = 2000 })
return { why = o and o.why }
"""))
    assert r["why"] == "breath wave 4", r
