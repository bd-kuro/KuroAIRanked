"""Tidehunter (kl/heroes/tidehunter.lua): Ravage on two or three (weak Tides ravage one), blink -> Ravage onto a group
out of reach, Anchor Smash farm, Gush the chaser, Kraken Shell dispel when rooted."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_tidehunter", { team = RAD, loc = V(0, 0), level = 12, items = { "item_blink" } })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, target = o.target and (o.target._name or o.target.name) }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_ravage_three(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(700, 300) })
local c = H.hero("npc_dota_hero_sven", { team = DIRE, loc = V(300, -400) })
ctx = H.ctx(bot, { foes = { a, b, c }, s = 1 })
""")
    assert o and o["why"] == "ravage 3", o


def test_blink_ravage_onto_a_group(hx):
    r = table(hx.lua_(SETUP + """
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1450, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(1550, 150) })
local c = H.hero("npc_dota_hero_sven", { team = DIRE, loc = V(1500, -150) })
local ctx = H.ctx(bot, { foes = { a, b, c }, s = 1 })
local o1 = H.think(ctx, "fight")
local o2 = H.think(ctx, "fight")
return { a = o1 and o1.why, b = o2 and o2.why }
"""))
    assert r == {"a": "blink for ravage", "b": "ravage after blink"}, r


def test_weak_tide_ravages_one(hx):
    scene = """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
return { foes = { v } }
"""
    check = 'o.ability == "tidehunter_ravage"'
    top = rated_count(hx, "npc_dota_hero_tidehunter", scene, "fight", 1, check, level=12)
    low = rated_count(hx, "npc_dota_hero_tidehunter", scene, "fight", 0.05, check, level=12)
    assert top == 0 and low >= 10, (top, low)


def test_smash_farm(hx):
    r = table(hx.lua_(SETUP + """
local units = {}
for i = 1, 3 do units[#units + 1] = H.neutral(V(100 + 50 * i, 40)) end
local ctx = H.ctx(bot, { foes = {}, s = 1 })
local o = ctx.hero.Farm(ctx, { units = units, hp = 1200 })
return { why = o and o.why }
"""))
    assert r["why"] == "smash farm 3", r


def test_gush_chaser_and_shell_dispel(hx):
    o = think(hx, """
bot:GetAbilityByName("tidehunter_kraken_shell")._cdLeft = 9
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="retreat")
    assert o and o["why"] == "gush chaser", o
    o = think(hx, """
bot._rooted = true
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="fight")
    assert o and o["why"] == "shell dispel", o
