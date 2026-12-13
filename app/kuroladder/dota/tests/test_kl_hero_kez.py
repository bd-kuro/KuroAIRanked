"""Kez (kl/heroes/kez.lua): weapon read from the bar, Raven's Veil out (switching to Sai for it), Talon Toss on a
channel, Grapple in, Echo Slash only facing the target (a weak Kez slashes with it behind him), Raptor Dance on two,
Echo Slash farm."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_kez", { team = RAD, loc = V(0, 0), level = 10 })
function sai(b)
  for _, n in ipairs({ "kez_echo_slash", "kez_grappling_claw", "kez_kazurai_katana", "kez_raptor_dance" }) do b:GetAbilityByName(n)._hidden = true end
  for _, n in ipairs({ "kez_falcon_rush", "kez_talon_toss", "kez_shodo_sai", "kez_ravens_veil" }) do b:GetAbilityByName(n)._hidden = false end
end
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_switch_to_sai_for_the_veil_then_veil(hx):
    o = think(hx, """
bot._hitAgo = 1
bot:GetAbilityByName("kez_grappling_claw")._cdLeft = 5
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="retreat")
    assert o and o["ability"] == "kez_switch_weapons", o
    o2 = think(hx, """
sai(bot)
bot._hitAgo = 1
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="retreat")
    assert o2 and o2["why"] == "veil out", o2


def test_talon_toss_stops_a_channel(hx):
    o = think(hx, """
sai(bot)
local v = H.hero("npc_dota_hero_crystal_maiden", { team = DIRE, loc = V(600, 0), channeling = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "talon channel", o


def test_grapple_in_on_the_target(hx):
    o = think(hx, """
bot:GetAbilityByName("kez_raptor_dance")._cdLeft = 30
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "claw in", o


def test_weak_kez_echo_slashes_facing_away(hx):
    scene = """
bot._facing = 180
bot:GetAbilityByName("kez_raptor_dance")._cdLeft = 30
bot:GetAbilityByName("kez_grappling_claw")._cdLeft = 5
bot:GetAbilityByName("kez_kazurai_katana")._cdLeft = 5
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(200, 0) })
return { foes = { v } }
"""
    top = rated_count(hx, "npc_dota_hero_kez", scene, "fight", 1, 'o.ability == "kez_echo_slash"')
    low = rated_count(hx, "npc_dota_hero_kez", scene, "fight", 0.05, 'o.ability == "kez_echo_slash"')
    assert top == 0 and low >= 15, (top, low)


def test_raptor_dance_on_two(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(150, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(-100, 120) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o and o["ability"] == "kez_raptor_dance", o


def test_echo_slash_farms_the_line_he_faces(hx):
    o = think(hx, """
H.creep(3, V(200, 0)) H.creep(3, V(350, 20)) H.creep(3, V(500, -20))
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="farm")
    assert o and o["ability"] == "kez_echo_slash", o
