"""Rubick (kl/heroes/rubick.lua): what is worth stealing and when to keep a spell, re-stealing over a spell on
cooldown, Telekinesis (channel, focus) and the throw onto other enemies, Fade Bolt through a creep in lane."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_rubick", { team = RAD, loc = V(0, 0), level = %(level)d %(extra)s })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, on = o.on, why = o.why, x = o.loc and o.loc.x, y = o.loc and o.loc.y,
  tname = o.target and (o.target._name or o.target.name) }
"""


def think(hx, body, sit="fight", level=12, extra=""):
    return table(hx.lua_(SETUP % {"level": level, "extra": extra} + body + RET % sit))


def test_steals_black_hole(hx):
    o = think(hx, """
local e = H.hero("npc_dota_hero_enigma", { team = DIRE, loc = V(800, 0) })
ctx = H.ctx(bot, { foes = { e }, s = 1, fight = { shouldFight = false } })
ctx.foes[1].castSeen = { enigma_black_hole = H.G.GameTime() - 2 }
""")
    assert o and o["ability"] == "rubick_spell_steal" and "black_hole" in o["why"], o


def test_keeps_a_good_spell_but_weak_rubicks_swap(hx):
    o = think(hx, """
local e = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(800, 0) })
ctx = H.ctx(bot, { foes = { e }, s = 1, fight = { shouldFight = false } })
ctx.foes[1].castSeen = { lina_dragon_slave = H.G.GameTime() - 1 }
""", extra=', slots = { [3] = "lion_finger_of_death" }')
    assert o is None or o["ability"] != "rubick_spell_steal", o


def test_resteals_when_the_held_spell_is_on_cooldown(hx):
    o = think(hx, """
bot:GetAbilityByName("lion_finger_of_death")._cdLeft = 60
local e = H.hero("npc_dota_hero_earthshaker", { team = DIRE, loc = V(800, 0) })
ctx = H.ctx(bot, { foes = { e }, s = 1, fight = { shouldFight = false } })
ctx.foes[1].castSeen = { earthshaker_fissure = H.G.GameTime() - 1 }
""", extra=', slots = { [3] = "lion_finger_of_death" }')
    assert o and o["ability"] == "rubick_spell_steal", o


def test_lift_a_channel_and_the_focus(hx):
    o = think(hx, """
local e = H.hero("npc_dota_hero_witch_doctor", { team = DIRE, loc = V(500, 0), channeling = true })
ctx = H.ctx(bot, { foes = { e }, s = 1 })
""")
    assert o and o["why"] == "lift channel", o
    o2 = think(hx, """
bot:GetAbilityByName("rubick_spell_steal")._cdLeft = 9
local e = H.hero("npc_dota_hero_sniper", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { e }, s = 1 })
""")
    assert o2 and o2["why"] == "lift focus", o2


def test_throw_the_lifted_hero_onto_his_friend(hx):
    src = SETUP % {"level": 12, "extra": ""} + """
local e = H.hero("npc_dota_hero_sniper", { team = DIRE, loc = V(500, 0) })
local f = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 600) })
bot:GetAbilityByName("rubick_telekinesis_land")._hidden = false
ctx = H.ctx(bot, { foes = { e, f }, s = 1 })
local L = H.G.require("bots/kl/heroes/hlib")
local hm = L.Mem(ctx)
ctx.mem.lastCast = { name = "rubick_telekinesis", at = H.G.GameTime() - 0.3 }
ctx.mem.casting = { target = ctx.foes[1] }
local o = H.think(ctx, "fight")
return { o.ability, o.loc.x, o.loc.y }
"""
    r = table(hx.lua_(src))
    assert r[1] == "rubick_telekinesis_land" and r[3] > 200, r


def test_bolt_bounces_off_a_creep_onto_the_hero(hx):
    o = think(hx, """
bot:GetAbilityByName("rubick_telekinesis")._cdLeft = 9
local c = H.creep(DIRE, V(700, 0), 300)
local e = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1050, 0) })
ctx = H.ctx(bot, { foes = { e }, s = 1 })
""", sit="lane")
    assert o and o["why"] == "bolt bounce harass", o


def test_weak_rubicks_swap_a_good_spell_for_a_worse_one(hx):
    scene = """
local f = H.newAb(bot, "lion_finger_of_death", 2, 3, false)
bot._abilities.bySlot[3] = f
bot._abilities.byName["lion_finger_of_death"] = f
local e = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(800, 0) })
local o = { foes = { e }, fight = { shouldFight = false } }
H.castSeen = { lina_dragon_slave = H.G.GameTime() - 1 }
return o
"""
    # the helper builds ctx itself: the seen cast goes in through the E constructor
    hx.lua_("""
local E0 = H.E
H.E = function(u) local e = E0(u) if H.castSeen then e.castSeen = H.castSeen end return e end
""")
    low = rated_count(hx, "npc_dota_hero_rubick", scene, "fight", 0.05, 'o.ability == "rubick_spell_steal"', level=12)
    top = rated_count(hx, "npc_dota_hero_rubick", scene, "fight", 1, 'o.ability == "rubick_spell_steal"', level=12)
    assert low >= 8 and top == 0, (low, top)
