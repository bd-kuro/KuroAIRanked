"""Bristleback (kl/heroes/bristleback.lua): quills every cooldown in a fight, goo in lane only when trading (weak
Bristlebacks goo for nothing), quill farm and last hit."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_bristleback", { team = RAD, loc = V(0, 0), level = 12 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_quills_in_a_fight_then_goo(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "quills 1", o
    o = think(hx, """
bot:GetAbilityByName("bristleback_quill_spray")._cdLeft = 2
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "goo", o


def test_weak_bristle_goos_in_lane_for_nothing(hx):
    scene = """
bot:GetAbilityByName("bristleback_quill_spray")._cdLeft = 2
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
return { foes = { v }, fight = { killChance = 0 } }
"""
    check = 'o.ability == "bristleback_viscous_nasal_goo"'
    top = rated_count(hx, "npc_dota_hero_bristleback", scene, "lane", 1, check, level=6, pos=3)
    low = rated_count(hx, "npc_dota_hero_bristleback", scene, "lane", 0.05, check, level=6, pos=3)
    assert top == 0 and low >= 10, (top, low)


def test_quill_farm_and_last_hit(hx):
    r = table(hx.lua_(SETUP + """
local units = { H.creep(DIRE, V(300, 0)), H.creep(DIRE, V(350, 60)) }
local ctx = H.ctx(bot, { foes = {}, s = 1 })
local o = ctx.hero.Farm(ctx, { units = units, hp = 1100 })
local o2 = ctx.hero.LastHit(ctx, units[1], 40)
local o3 = ctx.hero.LastHit(ctx, units[1], 300)
return { a = o and o.why, b = o2 and o2.why or "none", c = o3 and o3.why or "none" }
"""))
    assert r == {"a": "quills farm 2", "b": "quills last hit", "c": "none"}, r
