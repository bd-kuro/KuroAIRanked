"""Ringmaster (kl/heroes/ringmaster.lua): Wheel on two (weak Ringmasters wheel one), Escape Act on the dying ally,
dagger only on a clear line, whip on a held hero, souvenir out of a retreat."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_ringmaster", { team = RAD, loc = V(0, 0), level = 12 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, target = o.target and (o.target._name or o.target.name) }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_wheel_on_two(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(900, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(1000, 200) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o and o["why"] == "wheel 2", o


def test_weak_ringmaster_wheels_one(hx):
    scene = """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(900, 0), steady = 0.2 })
return { foes = { v } }
"""
    check = 'o.ability == "ringmaster_wheel"'
    top = rated_count(hx, "npc_dota_hero_ringmaster", scene, "fight", 1, check, level=12, pos=5)
    low = rated_count(hx, "npc_dota_hero_ringmaster", scene, "fight", 0.05, check, level=12, pos=5)
    assert top == 0 and low >= 10, (top, low)


def test_escape_act_save(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_sniper", { team = RAD, loc = V(400, 0), hp = 300 })
a._hitByHero = H.W.time
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(550, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1 })
""")
    assert o and o["why"] == "escape act" and o["target"] == "npc_dota_hero_sniper", o


def test_dagger_needs_a_clear_line(hx):
    base = """
bot:GetAbilityByName("ringmaster_wheel")._cdLeft = 60
bot:GetAbilityByName("ringmaster_tame_the_beasts")._cdLeft = 9
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1200, 0), steady = 0.2 })
%s
ctx = H.ctx(bot, { foes = { v }, s = 1 })
"""
    clear = think(hx, base % "")
    blocked = think(hx, base % "H.creep(DIRE, V(600, 10))")
    assert clear and clear["why"] == "dagger", clear
    assert blocked is None or blocked["ability"] != "ringmaster_impalement", blocked


def test_whip_on_a_held_hero(hx):
    o = think(hx, """
bot:GetAbilityByName("ringmaster_wheel")._cdLeft = 60
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0), stunned = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "whip", o
