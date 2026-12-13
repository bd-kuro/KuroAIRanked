"""Treant (kl/heroes/treant.lua): Living Armor on the ally being hit, Overgrowth on three (the weak Treant roots one),
the Overgrowth save, Leech Seed as an attack, the vines on the chaser."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

HERO = "npc_dota_hero_treant"
SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("%s", { team = RAD, loc = V(0, 0), level = %%(level)d })
""" % HERO
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, on = o.on, why = o.why, attack = o.attack, tname = o.target and (o.target._name or o.target.name) }
"""


def think(hx, body, sit="fight", level=12):
    return table(hx.lua_(SETUP % {"level": level} + body + RET % sit))


def test_living_armor_on_the_ally_being_hit(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_sniper", { team = RAD, loc = V(900, 0), hp = 600, maxHp = 1400 })
a._hitByHero = H.W.time
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(1100, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1 })
""")
    assert o["ability"] == "treant_living_armor" and o["tname"] == "npc_dota_hero_sniper", o


def test_overgrowth_on_three(hx):
    o = think(hx, """
bot:GetAbilityByName("treant_living_armor")._cdLeft = 10
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(300, 300) })
local c = H.hero("npc_dota_hero_axe", { team = DIRE, loc = V(-300, 200) })
ctx = H.ctx(bot, { foes = { a, b, c }, s = 1 })
""")
    assert o["ability"] == "treant_overgrowth" and o["why"] == "overgrowth 3", o


def test_weak_treant_roots_one(hx):
    scene = """
bot:GetAbilityByName("treant_living_armor")._cdLeft = 10
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0) })
return { foes = { v } }
"""
    low = rated_count(hx, HERO, scene, "fight", 0.05, 'o.ability == "treant_overgrowth"', level=12)
    top = rated_count(hx, HERO, scene, "fight", 1, 'o.ability == "treant_overgrowth"', level=12)
    assert low >= 5 and top == 0, (low, top)


def test_leech_seed_is_an_attack(hx):
    o = think(hx, """
bot:GetAbilityByName("treant_living_armor")._cdLeft = 10
bot:GetAbilityByName("treant_overgrowth")._cdLeft = 60
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(150, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o["ability"] == "treant_leech_seed" and o["attack"] is True, o


def test_vines_on_the_chaser(hx):
    o = think(hx, """
bot:GetAbilityByName("treant_living_armor")._cdLeft = 10
bot:GetAbilityByName("treant_overgrowth")._cdLeft = 60
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o["ability"] == "treant_natures_grasp" and o["why"] == "grasp chaser", o
