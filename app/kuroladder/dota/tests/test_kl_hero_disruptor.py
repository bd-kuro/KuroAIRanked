"""Disruptor (kl/heroes/disruptor.lua): Glimpse on the hero who moved far (and the Field queued on the return spot),
Static Storm on two, Thunder Strike harass on the hero among his creeps, Field only on a held target at the top
(weak Disruptors field a free hero who walks out)."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_disruptor", { team = RAD, loc = V(0, 0), level = 12 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, target = o.target and o.target._name, x = o.loc and o.loc.x }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_glimpse_the_runner_then_field_on_the_spot(hx):
    r = table(hx.lua_(SETUP + """
local v = H.hero("npc_dota_hero_sniper", { team = DIRE, loc = V(300, 0), hp = 600 })
local ctx = H.ctx(bot, { foes = { v }, s = 1 })
H.think(ctx, "fight")
H.advance(4)
v._loc = V(1200, 0)
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o1 = H.think(ctx, "fight")
bot:GetAbilityByName("disruptor_glimpse")._cdLeft = 20
bot:GetAbilityByName("disruptor_thunder_strike")._cdLeft = 20
H.advance(0.6)
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o2 = H.think(ctx, "fight")
return { a = o1 and o1.why, b = o2 and o2.why, bx = o2 and o2.loc and o2.loc.x }
"""))
    assert r["a"].startswith("glimpse back"), r
    assert r["b"] == "field on glimpse spot" and abs(r["bx"] - 300) < 1, r


def test_no_glimpse_on_a_hero_standing_still(hx):
    r = table(hx.lua_(SETUP + """
local v = H.hero("npc_dota_hero_sniper", { team = DIRE, loc = V(700, 0), hp = 600 })
local ctx = H.ctx(bot, { foes = { v }, s = 1 })
H.think(ctx, "fight")
H.advance(4)
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o = H.think(ctx, "fight")
return { a = o and o.ability }
"""))
    assert r.get("a") != "disruptor_glimpse", r


def test_storm_on_two(hx):
    o = think(hx, """
bot:GetAbilityByName("disruptor_glimpse")._cdLeft = 9
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(700, 250) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o and o["ability"] == "disruptor_static_storm", o


def test_lane_strike_on_the_hero_among_his_creeps(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(500, -400) })
for i = 1, 3 do H.creep(DIRE, V(600 + 40 * i, 60)) end
ctx = H.ctx(bot, { foes = { b, a }, s = 1 })
""", sit="lane")
    assert o and o["ability"] == "disruptor_thunder_strike" and o["target"] == "npc_dota_hero_lina", o


def test_weak_disruptor_fields_a_free_hero(hx):
    scene = """
bot:GetAbilityByName("disruptor_glimpse")._cdLeft = 9
bot:GetAbilityByName("disruptor_static_storm")._cdLeft = 9
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
return { foes = { v } }
"""
    check = 'o.ability == "disruptor_kinetic_field"'
    top = rated_count(hx, "npc_dota_hero_disruptor", scene, "fight", 1, check, level=12)
    low = rated_count(hx, "npc_dota_hero_disruptor", scene, "fight", 0.05, check, level=12)
    assert top == 0 and low >= 12, (top, low)


def test_field_a_stunned_target_and_queue_storm(hx):
    o = think(hx, """
bot:GetAbilityByName("disruptor_glimpse")._cdLeft = 9
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0), stunned = true })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { killChance = 0.1 } })
""")
    assert o and o["why"] == "field held", o
