"""Pangolier (kl/heroes/pangolier.lua): Rolling Thunder from outside their reach onto two (the weak Pango rolls in
one's face), Shield Crash on two and inside the ball, the steering intent, Swashbuckle out, farming."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

HERO = "npc_dota_hero_pangolier"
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


def test_rolling_thunder_onto_two(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(800, 0) })
local w = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(900, 200) })
ctx = H.ctx(bot, { foes = { v, w }, s = 1 })
""")
    assert o["ability"] == "pangolier_gyroshell" and o["why"] == "rolling thunder 2", o


FACE = """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(200, 0) })
"""


def test_weak_pango_rolls_in_ones_face(hx):
    scene = FACE + "return { foes = { v } }\n"
    low = rated_count(hx, HERO, scene, "fight", 0.05, 'o.ability == "pangolier_gyroshell"', level=12)
    top = rated_count(hx, HERO, scene, "fight", 1, 'o.ability == "pangolier_gyroshell"', level=12)
    assert low >= 5 and top == 0, (low, top)


def test_shield_crash_on_two(hx):
    o = think(hx, """
bot:GetAbilityByName("pangolier_gyroshell")._cdLeft = 60
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(250, 0) })
local w = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(300, 150) })
ctx = H.ctx(bot, { foes = { v, w }, s = 1 })
""")
    assert o["ability"] == "pangolier_shield_crash" and o["why"] == "shield crash 2", o


def test_crash_and_steer_in_the_ball(hx):
    src = SETUP % {"level": 12} + """
bot._mods["modifier_pangolier_gyroshell"] = true
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(300, 0) })
local w = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(1000, 300) })
ctx = H.ctx(bot, { foes = { v, w }, s = 1 })
local o = H.think(ctx, "fight")
local out = {}
ctx.hero.Propose(ctx, out)
return { o and o.why, out[1] and out[1].kind, out[1] and out[1].why }
"""
    r = table(hx.lua_(src))
    assert r[1] == "crash in ball" and r[2] == "custom" and r[3].startswith("roll"), r


def test_swashbuckle_out(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(300, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o["ability"] == "pangolier_swashbuckle" and o["why"] == "swash out", o


def test_crash_farms_a_camp(hx):
    o = think(hx, """
H.neutral(V(200, 0), 400) H.neutral(V(250, 80), 400) H.neutral(V(220, -80), 400)
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="farm")
    assert o["ability"] == "pangolier_shield_crash" and o["why"] == "crash farm", o
