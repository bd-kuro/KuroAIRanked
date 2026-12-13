"""Underlord (kl/heroes/abyssal_underlord.lua): Pit on two then Firestorm on the pit, Pit as the peel, Firestorm on
waves; weak Underlords Firestorm a lone moving hero."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_abyssal_underlord", { team = RAD, loc = V(0, 0), level = 12, damage = 70 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_pit_then_firestorm_on_it(hx):
    r = table(hx.lua_(SETUP + """
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(700, 150) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
local o1 = H.think(ctx, "fight")
bot:GetAbilityByName("abyssal_underlord_pit_of_malice")._cdLeft = 15
H.advance(0.3)
local o2 = H.think(ctx, "fight")
return { o1 and o1.ability, o2 and o2.why }
"""))
    assert r[1] == "abyssal_underlord_pit_of_malice" and r[2] == "firestorm on pit", r


def test_pit_peels_a_diver_off_a_team_mate(hx):
    o = think(hx, """
local ally = H.hero("npc_dota_hero_crystal_maiden", { team = RAD, loc = V(500, 300), hp = 200, maxHp = 1000 })
ally._hitByHero = H.W.time
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(600, 350) })
ctx = H.ctx(bot, { foes = { v }, allies = { ally }, s = 1, fight = { shouldFight = false } })
""")
    assert o and o["ability"] == "abyssal_underlord_pit_of_malice", o


def test_firestorm_on_a_wave(hx):
    o = think(hx, """
for i = 1, 4 do H.creep(DIRE, V(500 + i * 40, i * 30), 500) end
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="push")
    assert o and o["ability"] == "abyssal_underlord_firestorm", o


def test_weak_underlords_firestorm_a_lone_mover(hx):
    scene = """
bot:GetAbilityByName("abyssal_underlord_pit_of_malice")._cdLeft = 15
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
return { foes = { v } }
"""
    check = 'o.ability == "abyssal_underlord_firestorm"'
    top = rated_count(hx, "npc_dota_hero_abyssal_underlord", scene, "fight", 1, check, level=12)
    low = rated_count(hx, "npc_dota_hero_abyssal_underlord", scene, "fight", 0.05, check, level=12)
    assert top == 0 and low >= 12, (top, low)
