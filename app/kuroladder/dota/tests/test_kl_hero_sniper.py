"""Sniper (kl/heroes/sniper.lua): Assassinate to finish only when the aim is safe, the Grenade off a melee hero,
Shrapnel in fights / on chasers / for waves with a charge kept, Take Aim for a hero just out of reach."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_sniper", { team = RAD, loc = V(0, 0), level = %(level)d, damage = 120 })
bot._range = 700
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, on = o.on, why = o.why, x = o.loc and o.loc.x }
"""


def think(hx, body, sit="fight", level=14):
    return table(hx.lua_(SETUP % {"level": level} + body + RET % sit))


def test_assassinate_finishes_when_safe_not_when_someone_is_on_him(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(1800, 0), hp = 300, maxHp = 1000 })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""")
    assert o and o["ability"] == "sniper_assassinate", o
    o2 = think(hx, """
local v = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(1800, 0), hp = 300, maxHp = 1000 })
local w = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(400, 0) })
bot:GetAbilityByName("sniper_concussive_grenade")._lvl = 0
ctx = H.ctx(bot, { foes = { v, w }, s = 1, fight = { shouldFight = false, threatToMe = 200 } })
""")
    assert o2 is None or o2["ability"] != "sniper_assassinate", o2


def test_grenade_between_sniper_and_the_melee_hero(hx):
    o = think(hx, """
local w = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(200, 0) })
ctx = H.ctx(bot, { foes = { w }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o and o["ability"] == "sniper_concussive_grenade" and 50 < o["x"] < 150, o


def test_shrapnel_on_the_fight(hx):
    o = think(hx, """
bot:GetAbilityByName("sniper_assassinate")._cdLeft = 9
local v = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(900, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["ability"] == "sniper_shrapnel" and o["why"] == "shrapnel focus", o


def test_last_charge_is_kept_for_fights_by_good_snipers(hx):
    scene = """
bot:GetAbilityByName("sniper_shrapnel")._charges = 1
for i = 1, 5 do H.creep(DIRE, V(900 + i * 40, i * 30), 400) end
return { foes = {}, pos = 2 }
"""
    top = rated_count(hx, "npc_dota_hero_sniper", scene, "push", 1, 'o.ability == "sniper_shrapnel"', level=14)
    low = rated_count(hx, "npc_dota_hero_sniper", scene, "push", 0.05, 'o.ability == "sniper_shrapnel"', level=14)
    assert top == 0 and low >= 20, (top, low)


def test_take_aim_for_a_hero_just_out_of_reach(hx):
    o = think(hx, """
bot:GetAbilityByName("sniper_assassinate")._cdLeft = 9
bot:GetAbilityByName("sniper_shrapnel")._cdLeft = 9
local v = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(850, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["ability"] == "sniper_take_aim", o
