"""Muerta (kl/heroes/muerta.lua): Calling on channels and clumps, Dead Shot kills, the ricochet fear through a creep
in front of a hero (and the weak Muerta who shoots straight at the hero instead), the chaser, Calling on herself."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

HERO = "npc_dota_hero_muerta"
SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("%s", { team = RAD, loc = V(0, 0), level = %%(level)d })
bot:GetAbilityByName("muerta_gunslinger")._toggle = true
""" % HERO
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, on = o.on, why = o.why, tname = o.target and (o.target._name or o.target.name) }
"""


def think(hx, body, sit="fight", level=12):
    return table(hx.lua_(SETUP % {"level": level} + body + RET % sit))


def test_calling_on_a_channel(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_crystal_maiden", { team = DIRE, loc = V(500, 0), channeling = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o["ability"] == "muerta_the_calling" and o["why"] == "calling channel", o


def test_dead_shot_finishes(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_sniper", { team = DIRE, loc = V(800, 0), hp = 150, maxHp = 1400 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o["ability"] == "muerta_dead_shot" and o["why"] == "shot kill", o


RICOCHET = """
bot:GetAbilityByName("muerta_the_calling")._cdLeft = 10
bot:GetAbilityByName("muerta_pierce_the_veil")._cdLeft = 30
H.creep(DIRE, V(450, 0), 400)
local v = H.hero("npc_dota_hero_sniper", { team = DIRE, loc = V(850, 20), hp = 1400, maxHp = 1400 })
"""


def test_ricochet_through_the_creep_in_front(hx):
    o = think(hx, RICOCHET + "ctx = H.ctx(bot, { foes = { v }, s = 1 })\n")
    assert o["ability"] == "muerta_dead_shot" and o["why"] == "shot fear 1", o
    assert o["tname"] == "npc_dota_creep_badguys_melee", o


def test_weak_muerta_shoots_the_hero_straight(hx):
    scene = RICOCHET.replace("H.creep(", "local c = H.creep(") + "bot:GetAbilityByName('muerta_gunslinger')._toggle = true\nreturn { foes = { v } }\n"
    low = rated_count(hx, HERO, scene, "fight", 0.05, 'o.why == "shot focus"', level=12)
    top = rated_count(hx, HERO, scene, "fight", 1, 'o.why == "shot focus"', level=12)
    assert low >= 20 and top == 0, (low, top)


def test_calling_waits_for_two(hx):
    o = think(hx, """
bot:GetAbilityByName("muerta_dead_shot")._cdLeft = 10
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
local w = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(600, 150) })
ctx = H.ctx(bot, { foes = { v, w }, s = 1 })
""")
    assert o["ability"] == "muerta_the_calling" and o["why"] == "calling 2", o


def test_calling_on_herself_when_dived(hx):
    o = think(hx, """
bot._hitAgo = 0.5
local v = H.hero("npc_dota_hero_slark", { team = DIRE, loc = V(150, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o["ability"] == "muerta_the_calling" and o["why"] == "calling on me", o


def test_shot_the_chaser(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o["ability"] == "muerta_dead_shot" and o["why"] == "shot chaser", o
