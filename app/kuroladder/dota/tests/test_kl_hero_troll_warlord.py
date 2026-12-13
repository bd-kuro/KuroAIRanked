"""Troll Warlord (kl/heroes/troll_warlord.lua): Battle Trance once he is hitting the kill (a weak Troll pops it with
nobody in reach), ranged Axes on the runner, melee Axes on top of him, stance swaps, Axes farm."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_troll_warlord", { team = RAD, loc = V(0, 0), level = 10 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_trance_on_the_kill_in_reach(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(300, 0), hp = 600 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["ability"] == "troll_warlord_battle_trance", o


def test_weak_troll_trances_with_nobody_in_reach(hx):
    scene = """
bot:GetAbilityByName("troll_warlord_whirling_axes_ranged")._cdLeft = 5
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1300, 0) })
return { foes = { v } }
"""
    top = rated_count(hx, "npc_dota_hero_troll_warlord", scene, "fight", 1, 'o.ability == "troll_warlord_battle_trance"')
    low = rated_count(hx, "npc_dota_hero_troll_warlord", scene, "fight", 0.05, 'o.ability == "troll_warlord_battle_trance"')
    assert top == 0 and low >= 15, (top, low)


def test_ranged_axes_on_the_runner(hx):
    o = think(hx, """
bot:GetAbilityByName("troll_warlord_battle_trance")._cdLeft = 50
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "axes slow", o


def test_melee_stance_on_top_of_the_target(hx):
    o = think(hx, """
bot:GetAbilityByName("troll_warlord_battle_trance")._cdLeft = 50
bot:GetAbilityByName("troll_warlord_whirling_axes_ranged")._cdLeft = 5
bot:GetAbilityByName("troll_warlord_whirling_axes_melee")._cdLeft = 5
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(200, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["ability"] == "troll_warlord_switch_stance" and o["why"].startswith("melee"), o


def test_melee_axes_farm(hx):
    o = think(hx, """
bot:GetAbilityByName("troll_warlord_switch_stance")._toggle = true
H.neutral(V(150, 0)) H.neutral(V(100, 120)) H.neutral(V(-80, 100))
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="farm")
    assert o and o["ability"] == "troll_warlord_whirling_axes_melee", o
