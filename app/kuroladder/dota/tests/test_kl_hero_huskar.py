"""Huskar (kl/heroes/huskar.lua): Life Break onto the full-hp hero (not the low one), Inner Fire as he lands, Inner
Fire to disarm the heroes hitting him / finish / push chasers, Burning Spear on heroes only, armlet on and off."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_huskar", { team = RAD, loc = V(0, 0), level = 12, damage = 90 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, target = o.target and o.target._name, attack = o.attack }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_life_break_on_the_full_hp_hero(hx):
    o = think(hx, """
bot:GetAbilityByName("huskar_inner_fire")._cdLeft = 5
local low = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(450, 0), hp = 150, maxHp = 1400 })
local full = H.hero("npc_dota_hero_sven", { team = DIRE, loc = V(500, 100), hp = 2000, maxHp = 2000 })
ctx = H.ctx(bot, { foes = { low, full }, s = 1, target = low })
""")
    assert o and o["ability"] == "huskar_life_break" and o["target"] == "npc_dota_hero_sven", o


def test_inner_fire_after_the_break(hx):
    r = table(hx.lua_(SETUP + """
local v = H.hero("npc_dota_hero_sven", { team = DIRE, loc = V(500, 0), hp = 2000, maxHp = 2000 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o1 = H.think(ctx, "fight")
bot:GetAbilityByName("huskar_life_break")._cdLeft = 10
bot._loc = V(420, 0) ctx.me.loc = bot._loc
H.advance(0.4)
local o2 = H.think(ctx, "fight")
return { o1 and o1.ability, o2 and o2.why }
"""))
    assert r[1] == "huskar_life_break" and r[2] and r[2].startswith("fire after break"), r


def test_inner_fire_disarms_the_hitters_and_finishes(hx):
    o = think(hx, """
bot._hitAgo = 0.3
bot:GetAbilityByName("huskar_life_break")._cdLeft = 10
local a = H.hero("npc_dota_hero_juggernaut", { team = DIRE, loc = V(140, 0) })
local b = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(0, 140) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o and o["ability"] == "huskar_inner_fire" and o["why"].startswith("fire disarm"), o
    o2 = think(hx, """
bot:GetAbilityByName("huskar_life_break")._cdLeft = 10
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(300, 0), hp = 120 })
ctx = H.ctx(bot, { foes = { a }, s = 1 })
""")
    assert o2 and o2["why"] == "fire kill", o2


def test_fire_pushes_a_chaser_on_the_way_out(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(200, 0) })
ctx = H.ctx(bot, { foes = { a }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o and o["why"] == "fire chaser", o


def test_spear_on_heroes_not_in_farm(hx):
    o = think(hx, """
bot:GetAbilityByName("huskar_life_break")._cdLeft = 10
bot:GetAbilityByName("huskar_inner_fire")._cdLeft = 10
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(350, 0) })
ctx = H.ctx(bot, { foes = { a }, s = 1 })
""")
    assert o and o["ability"] == "huskar_burning_spear" and o["attack"], o
    o2 = think(hx, """
H.neutral(V(100, 0)) H.neutral(V(0, 120)) H.neutral(V(-80, -60))
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="farm")
    assert o2 is None, o2


def test_armlet_on_in_a_fight_off_when_alone(hx):
    o = think(hx, """
bot._items[0] = H.newAb(bot, "item_armlet", 1, 0, true)
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
ctx = H.ctx(bot, { foes = { a }, s = 1 })
""")
    assert o and o["why"] == "armlet on", o
    o2 = think(hx, """
bot._items[0] = H.newAb(bot, "item_armlet", 1, 0, true)
bot._items[0]._toggle = true
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="farm")
    assert o2 and o2["why"] == "armlet off", o2


def test_weak_huskars_life_break_into_three_alone(hx):
    scene = """
bot:GetAbilityByName("huskar_inner_fire")._cdLeft = 10
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0), hp = 1500, maxHp = 1500 })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(600, 150), hp = 1500, maxHp = 1500 })
local c = H.hero("npc_dota_hero_sven", { team = DIRE, loc = V(650, -150), hp = 1500, maxHp = 1500 })
return { foes = { a, b, c } }
"""
    top = rated_count(hx, "npc_dota_hero_huskar", scene, "fight", 1, 'o.ability == "huskar_life_break"', level=12)
    low = rated_count(hx, "npc_dota_hero_huskar", scene, "fight", 0.05, 'o.ability == "huskar_life_break"', level=12)
    assert top == 0 and low >= 12, (top, low)
