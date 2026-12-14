"""Earthshaker (kl/heroes/earthshaker.lua): blink -> Echo Slam -> Totem -> Fissure onto the clump, waiting for two
(weak ones blink onto one), Echo where he stands, Totem for Aftershock, Fissure lines and chasers."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_earthshaker", { team = RAD, loc = V(0, 0), level = %(level)d })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, on = o.on, why = o.why, x = o.loc and o.loc.x }
"""


def think(hx, body, sit="fight", level=14):
    return table(hx.lua_(SETUP % {"level": level} + body + RET % sit))


def test_blink_echo_on_the_clump_then_echo_totem(hx):
    src = SETUP % {"level": 14} + """
bot._items[0] = H.newAb(bot, "item_blink", 1, 0, true)
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1000, 50) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(1100, -100) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
local o1 = H.think(ctx, "fight")
bot._loc = V(1050, 0)
ctx.me.loc = bot._loc
for _, f in ipairs(ctx.foes) do f.loc = f.unit._loc end
H.advance(0.2)
local o2 = H.think(ctx, "fight")
H.advance(0.2)
local o3 = H.think(ctx, "fight")
return { o1.ability, o1.loc.x, o2 and o2.ability, o3 and o3.ability }
"""
    r = table(hx.lua_(src))
    assert r[1] == "item_blink" and 900 < r[2] < 1150, r
    assert r[3] == "earthshaker_echo_slam" and r[4] == "earthshaker_enchant_totem", r


def test_good_shakers_do_not_blink_onto_one_hero(hx):
    scene = """
bot._items[0] = H.newAb(bot, "item_blink", 1, 0, true)
bot:GetAbilityByName("earthshaker_fissure")._cdLeft = 9
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1000, 50) })
return { foes = { a } }
"""
    top = rated_count(hx, "npc_dota_hero_earthshaker", scene, "fight", 1, 'o.ability == "item_blink"', level=14)
    low = rated_count(hx, "npc_dota_hero_earthshaker", scene, "fight", 0.05, 'o.ability == "item_blink"', level=14)
    assert top == 0 and 5 <= low <= 32, (top, low)


def test_echo_where_he_stands_on_two(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(200, 50) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(400, -100) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o and o["ability"] == "earthshaker_echo_slam", o


def test_totem_for_aftershock_next_to_a_hero(hx):
    o = think(hx, """
bot:GetAbilityByName("earthshaker_echo_slam")._cdLeft = 60
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(150, 50) })
ctx = H.ctx(bot, { foes = { a }, s = 1 })
""")
    assert o and o["ability"] == "earthshaker_enchant_totem", o


def test_fissure_line_on_two_and_on_a_chaser(hx):
    o = think(hx, """
bot:GetAbilityByName("earthshaker_echo_slam")._cdLeft = 60
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(1100, 40) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o and o["ability"] == "earthshaker_fissure" and o["why"] == "fissure line 2", o
    o2 = think(hx, """
bot:GetAbilityByName("earthshaker_enchant_totem")._cdLeft = 3
local a = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { a }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o2 and o2["ability"] == "earthshaker_fissure" and o2["why"] == "fissure chaser", o2
