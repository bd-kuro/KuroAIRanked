"""Juggernaut (kl/heroes/juggernaut.lua): Omnislash on an isolated target it kills (not into a creep wave), Blade
Fury out / for a kill on a held hero / on a camp, Healing Ward behind him."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_juggernaut", { team = RAD, loc = V(0, 0), level = 12, damage = 110, aps = 1.0 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, x = o.loc and o.loc.x, y = o.loc and o.loc.y }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_omni_an_isolated_kill_not_into_a_wave(hx):
    o = think(hx, """
bot:GetAbilityByName("juggernaut_blade_fury")._cdLeft = 9
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0), hp = 500, maxHp = 1200 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["ability"] == "juggernaut_omni_slash", o
    o2 = think(hx, """
bot:GetAbilityByName("juggernaut_blade_fury")._cdLeft = 9
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0), hp = 500, maxHp = 1200 })
for i = 1, 5 do H.creep(DIRE, V(400 + 40 * i, 60)) end
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o2 is None or o2["ability"] != "juggernaut_omni_slash", o2


def test_weak_juggs_omni_into_the_wave(hx):
    scene = """
bot:GetAbilityByName("juggernaut_blade_fury")._cdLeft = 9
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0), hp = 500, maxHp = 1200 })
for i = 1, 5 do H.creep(DIRE, V(400 + 40 * i, 60)) end
return { foes = { v } }
"""
    top = rated_count(hx, "npc_dota_hero_juggernaut", scene, "fight", 1, 'o.ability == "juggernaut_omni_slash"', level=12)
    low = rated_count(hx, "npc_dota_hero_juggernaut", scene, "fight", 0.05, 'o.ability == "juggernaut_omni_slash"', level=12)
    assert top == 0 and low >= 12, (top, low)


def test_fury_out_when_hit_on_the_way_out(hx):
    o = think(hx, """
bot._hitAgo = 0.5
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(300, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o and o["why"] == "fury out", o


def test_fury_kills_a_held_hero_not_a_healthy_runner(hx):
    o = think(hx, """
bot:GetAbilityByName("juggernaut_omni_slash")._cdLeft = 60
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(150, 0), hp = 300, maxHp = 1200, stunned = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "fury kill", o
    o2 = think(hx, """
bot:GetAbilityByName("juggernaut_omni_slash")._cdLeft = 60
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(150, 0), hp = 900, maxHp = 1200, ms = 340 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o2 is None or o2["ability"] != "juggernaut_blade_fury", o2


def test_ward_goes_behind_him_after_the_fight(hx):
    o = think(hx, """
bot._hp = 500
ctx = H.ctx(bot, { foes = {}, s = 1, safe = V(-1500, 0) })
""", sit="idle")
    assert o and o["ability"] == "juggernaut_healing_ward" and o["x"] < 0, o


def test_fury_farms_a_camp(hx):
    o = think(hx, """
H.neutral(V(100, 0)) H.neutral(V(0, 120)) H.neutral(V(-80, -60))
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="farm")
    assert o and o["ability"] == "juggernaut_blade_fury", o
