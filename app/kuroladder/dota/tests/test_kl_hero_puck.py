"""Puck (kl/heroes/puck.lua): Coil on two (and the weak Puck who coils a lone full-hp hero), Rift on a channel,
the Orb-then-Jaunt escape, Phase Shift on a stun in flight, lane orb harass."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

HERO = "npc_dota_hero_puck"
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


def test_coil_two(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
local w = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(700, 200) })
ctx = H.ctx(bot, { foes = { v, w }, s = 1 })
""")
    assert o["ability"] == "puck_dream_coil" and o["why"] == "coil 2", o


def test_rift_silences_a_channel(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_crystal_maiden", { team = DIRE, loc = V(500, 0), channeling = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o["ability"] == "puck_waning_rift" and o["why"] == "rift channel", o


def test_orb_out_then_jaunt(hx):
    src = SETUP % {"level": 12} + """
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
local a = H.think(ctx, "retreat")
local L = H.G.require("bots/kl/heroes/hlib")
L.Mem(ctx).orb = { from = V(0, 0), to = V(-1500, -1500), at = H.G.GameTime() - 1.5 }
bot:GetAbilityByName("puck_illusory_orb")._cdLeft = 10
local b = H.think(ctx, "retreat")
return { a and a.why, b and b.why }
"""
    r = table(hx.lua_(src))
    assert r[1] == "orb out" and r[2] == "jaunt out", r


def test_phase_shift_dodges_a_stun(hx):
    src = SETUP % {"level": 12} + """
local v = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(600, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o = ctx.hero.Dodge(ctx, { kind = "tracking", eta = 0.3, ability = v:GetAbilityByName("lion_impale") })
return o and o.ability
"""
    assert hx.lua_(src) == "puck_phase_shift"


def test_lane_orb_harass(hx):
    o = think(hx, """
bot:GetAbilityByName("puck_waning_rift")._cdLeft = 10
H.creep(DIRE, V(500, 0), 500)
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(800, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="lane")
    assert o["ability"] == "puck_illusory_orb" and o["why"].startswith("orb harass"), o


def test_weak_puck_coils_one_full_hero(hx):
    scene = """
bot:GetAbilityByName("puck_waning_rift")._cdLeft = 10
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
return { foes = { v } }
"""
    low = rated_count(hx, HERO, scene, "fight", 0.05, 'o.ability == "puck_dream_coil"', level=12)
    top = rated_count(hx, HERO, scene, "fight", 1, 'o.ability == "puck_dream_coil"', level=12)
    assert low >= 5 and top == 0, (low, top)
