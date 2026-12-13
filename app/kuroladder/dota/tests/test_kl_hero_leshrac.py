"""Leshrac (kl/heroes/leshrac.lua): Pulse Nova on with heroes in reach and off after (the weak Lesh leaves it on),
Split Earth on two / on held targets, Storm before Split, Edict on an undefended tower, Storm farming."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

HERO = "npc_dota_hero_leshrac"
SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("%s", { team = RAD, loc = V(0, 0), level = %%(level)d })
""" % HERO
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, on = o.on, why = o.why }
"""


def think(hx, body, sit="fight", level=12):
    return table(hx.lua_(SETUP % {"level": level} + body + RET % sit))


def test_nova_on_in_a_fight(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(300, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o["ability"] == "leshrac_pulse_nova" and o["why"] == "nova on", o


OFF = """
bot:GetAbilityByName("leshrac_pulse_nova")._toggle = true
"""


def test_nova_off_when_nothing_is_near(hx):
    o = think(hx, OFF + "ctx = H.ctx(bot, { foes = {}, s = 1 })\n", sit="travel")
    assert o["ability"] == "leshrac_pulse_nova" and o["why"] == "nova off", o


def test_weak_lesh_leaves_nova_on(hx):
    scene = OFF + "return { foes = {} }\n"
    low = rated_count(hx, HERO, scene, "travel", 0.05, 'o.why == "nova off"', level=12)
    top = rated_count(hx, HERO, scene, "travel", 1, 'o.why == "nova off"', level=12)
    assert top == 40 and low <= 32, (low, top)


def test_split_two(hx):
    o = think(hx, OFF + """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
local w = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(560, 100) })
ctx = H.ctx(bot, { foes = { v, w }, s = 1 })
""")
    assert o["ability"] == "leshrac_split_earth" and o["why"] == "split 2", o


def test_storm_before_split_on_a_free_juker(hx):
    o = think(hx, OFF + """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0), steady = 0.2 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o["ability"] == "leshrac_lightning_storm", o


def test_split_the_held(hx):
    o = think(hx, OFF + """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0), stunned = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o["ability"] == "leshrac_split_earth" and o["why"] == "split held", o


def test_storm_farm(hx):
    o = think(hx, """
H.neutral(V(300, 0), 400) H.neutral(V(350, 80), 400)
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="farm")
    assert o["ability"] == "leshrac_lightning_storm" and o["why"] == "storm farm", o
