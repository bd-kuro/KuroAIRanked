"""Templar Assassin (kl/heroes/templar_assassin.lua): Refraction when hit, Meld only with the target in reach (a weak TA
melds out of reach and walks), Psionic Trap on the runner then sprung, Meld dodge."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_templar_assassin", { team = RAD, loc = V(0, 0), level = 10 })
bot._range = 350
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_refraction_when_hit(hx):
    o = think(hx, """
bot._hitAgo = 0.5
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="lane")
    assert o and o["ability"] == "templar_assassin_refraction", o


def test_meld_with_the_target_in_reach(hx):
    o = think(hx, """
bot:GetAbilityByName("templar_assassin_refraction")._cdLeft = 9
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(300, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["ability"] == "templar_assassin_meld", o


def test_weak_ta_melds_out_of_reach(hx):
    scene = """
bot._range = 350
bot:GetAbilityByName("templar_assassin_refraction")._cdLeft = 9
bot:GetAbilityByName("templar_assassin_psionic_trap")._cdLeft = 9
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 0) })
return { foes = { v } }
"""
    top = rated_count(hx, "npc_dota_hero_templar_assassin", scene, "fight", 1, 'o.ability == "templar_assassin_meld"')
    low = rated_count(hx, "npc_dota_hero_templar_assassin", scene, "fight", 0.05, 'o.ability == "templar_assassin_meld"')
    assert top == 0 and low >= 15, (top, low)


def test_trap_the_runner_then_spring(hx):
    r = table(hx.lua_(SETUP + """
bot:GetAbilityByName("templar_assassin_refraction")._cdLeft = 9
bot:GetAbilityByName("templar_assassin_meld")._cdLeft = 9
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(900, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o1 = H.think(ctx, "fight")
bot:GetAbilityByName("templar_assassin_psionic_trap")._cdLeft = 5
H.advance(1)
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o2 = H.think(ctx, "fight")
return { a = o1 and o1.ability, b = o2 and o2.ability }
"""))
    assert r["a"] == "templar_assassin_psionic_trap" and r["b"] == "templar_assassin_trap", r
