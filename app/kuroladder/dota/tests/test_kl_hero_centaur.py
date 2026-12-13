"""Centaur (kl/heroes/centaur.lua): Stomp only on heroes who stay in through the wind-up (weak Centaurs stomp the edge),
blink -> Stomp, Stampede to catch / to run with the team, Double Edge only with the hp for it."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_centaur", { team = RAD, loc = V(0, 0), level = 12, damage = 70 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_stomp_close_heroes(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(150, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "stomp 1", o


def test_weak_centaurs_stomp_the_edge(hx):
    scene = """
bot:GetAbilityByName("centaur_stampede")._cdLeft = 60
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(300, 0) })
return { foes = { v } }
"""
    check = 'o.ability == "centaur_hoof_stomp"'
    top = rated_count(hx, "npc_dota_hero_centaur", scene, "fight", 1, check, level=12)
    low = rated_count(hx, "npc_dota_hero_centaur", scene, "fight", 0.05, check, level=12)
    assert top == 0 and low >= 20, (top, low)


def test_blink_stomp(hx):
    r = table(hx.lua_(SETUP + """
bot._items[0] = H.newAb(bot, "item_blink", 1, 0, true)
bot:GetAbilityByName("centaur_stampede")._cdLeft = 60
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1000, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(1100, 100) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
local o1 = H.think(ctx, "fight")
bot._items[0]._cdLeft = 10
bot._loc = o1.loc ctx.me.loc = bot._loc
H.advance(0.1)
local o2 = H.think(ctx, "fight")
return { o1.ability, o2 and o2.why }
"""))
    assert r[1] == "item_blink" and r[2] == "stomp after blink", r


def test_stampede_catch_and_out(hx):
    o = think(hx, """
bot:GetAbilityByName("centaur_hoof_stomp")._cdLeft = 10
local ally = H.hero("npc_dota_hero_sven", { team = RAD, loc = V(-200, 0) })
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1200, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { ally }, s = 1 })
""")
    assert o and o["why"] == "stampede in", o
    o2 = think(hx, """
bot:GetAbilityByName("centaur_hoof_stomp")._cdLeft = 10
local ally = H.hero("npc_dota_hero_sven", { team = RAD, loc = V(-200, 0) })
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { ally }, s = 1, fight = { shouldFight = false, shouldLeave = true } })
""", sit="retreat")
    assert o2 and o2["why"] == "stampede out", o2


def test_no_double_edge_at_low_hp(hx):
    o = think(hx, """
bot._hp = 250
bot:GetAbilityByName("centaur_hoof_stomp")._cdLeft = 10
bot:GetAbilityByName("centaur_stampede")._cdLeft = 60
local v = H.hero("npc_dota_hero_sven", { team = DIRE, loc = V(150, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o is None or o["ability"] != "centaur_double_edge", o
