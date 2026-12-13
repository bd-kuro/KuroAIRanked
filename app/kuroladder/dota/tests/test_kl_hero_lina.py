"""Lina (kl/heroes/lina.lua): Laguna only when it kills at the top (weak Linas open with it), LSA on held / steady
targets not on a juking one, Dragon Slave through hero + creeps in lane, its last-hit and farm hooks."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_lina", { team = RAD, loc = V(0, 0), level = 12 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, target = o.target and (o.target._name or o.target.name) }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_laguna_kill(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_sniper", { team = DIRE, loc = V(600, 0), hp = 300 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "laguna kill", o


def test_weak_lina_opens_with_laguna(hx):
    scene = """
local v = H.hero("npc_dota_hero_sniper", { team = DIRE, loc = V(600, 0), steady = 0.2 })
return { foes = { v } }
"""
    check = 'o.ability == "lina_laguna_blade"'
    top = rated_count(hx, "npc_dota_hero_lina", scene, "fight", 1, check, level=12)
    low = rated_count(hx, "npc_dota_hero_lina", scene, "fight", 0.05, check, level=12)
    assert top == 0 and low >= 10, (top, low)


def test_lsa_on_held_not_on_juking(hx):
    held = think(hx, """
local v = H.hero("npc_dota_hero_sniper", { team = DIRE, loc = V(600, 0), stunned = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert held and held["why"] == "lsa held", held
    juke = think(hx, """
local v = H.hero("npc_dota_hero_sniper", { team = DIRE, loc = V(600, 0), steady = 0.2 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert juke and juke["ability"] != "lina_light_strike_array", juke


def test_lane_slave_through_hero_and_creeps(hx):
    o = think(hx, """
bot._mana = 500
local v = H.hero("npc_dota_hero_sniper", { team = DIRE, loc = V(800, 0), steady = 0.2 })
H.creep(DIRE, V(500, 30), 100)
H.creep(DIRE, V(600, -30), 120)
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="lane")
    assert o and o["why"] == "slave poke 2", o


def test_lasthit_hook_needs_two(hx):
    r = table(hx.lua_(SETUP + """
local a = H.creep(DIRE, V(500, 0), 100)
local b = H.creep(DIRE, V(600, 40), 100)
local ctx = H.ctx(bot, { foes = {}, s = 1 })
local o = ctx.hero.LastHit(ctx, a, 100)
b._hp = 550
local o2 = ctx.hero.LastHit(ctx, a, 100)
return { one = o and o.why or "none", two = o2 and o2.why or "none" }
"""))
    assert r == {"one": "slave last hits 2", "two": "none"}, r


def test_farm_line(hx):
    r = table(hx.lua_(SETUP + """
local units = {}
for i = 1, 4 do units[#units + 1] = H.creep(DIRE, V(300 + 100 * i, 10 * i)) end
local ctx = H.ctx(bot, { foes = {}, s = 1 })
local o = ctx.hero.Farm(ctx, { units = units, hp = 2000 })
return { why = o and o.why }
"""))
    assert r["why"] == "slave farm 4", r
