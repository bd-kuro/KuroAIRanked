"""Bane (kl/heroes/bane.lua): Nightmare on channels and as a save, Brain Sap kills, Grip on the core when nobody can
interrupt (and the weak Bane who grips into a free stunner), Nightmare the second hero, Enfeeble the hitter."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

HERO = "npc_dota_hero_bane"
SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("%s", { team = RAD, loc = V(0, 0), level = %%(level)d })
""" % HERO
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, on = o.on, why = o.why, tname = o.target and (o.target._name or o.target.name) }
"""


def think(hx, body, sit="fight", level=12):
    return table(hx.lua_(SETUP % {"level": level} + body + RET % sit))


def test_nightmare_a_channel(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_crystal_maiden", { team = DIRE, loc = V(500, 0), channeling = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o["ability"] == "bane_nightmare" and o["why"] == "nightmare channel", o


def test_brain_sap_kill(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_sniper", { team = DIRE, loc = V(500, 0), hp = 150, maxHp = 1400 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o["ability"] == "bane_brain_sap" and o["why"] == "sap kill", o


def test_grip_the_core_when_safe(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_juggernaut", { team = DIRE, loc = V(500, 0), damage = 160 })
v._pos = 1
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o["ability"] == "bane_fiends_grip" and o["tname"] == "npc_dota_hero_juggernaut", o


GRIP_UNSAFE = """
local v = H.hero("npc_dota_hero_juggernaut", { team = DIRE, loc = V(500, 0), damage = 160 })
v._pos = 1
local w = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(600, 200) })
"""


def test_weak_bane_grips_next_to_a_free_stunner(hx):
    scene = GRIP_UNSAFE + "return { foes = { v, w } }\n"
    low = rated_count(hx, HERO, scene, "fight", 0.05, 'o.ability == "bane_fiends_grip"', level=12)
    top = rated_count(hx, HERO, scene, "fight", 1, 'o.ability == "bane_fiends_grip"', level=12)
    assert low >= 5 and top == 0, (low, top)


def test_nightmare_the_second_hero_not_the_focus(hx):
    o = think(hx, GRIP_UNSAFE + """
ctx = H.ctx(bot, { foes = { v, w }, s = 1, target = v })
""")
    assert o["ability"] == "bane_nightmare" and o["tname"] == "npc_dota_hero_lion", o


def test_nightmare_saves_an_ally(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_sniper", { team = RAD, loc = V(300, 0), hp = 120, maxHp = 1400 })
a._hitByHero = H.W.time
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(450, 0), damage = 150 })
ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o["ability"] == "bane_nightmare" and o["tname"] == "npc_dota_hero_sniper", o
