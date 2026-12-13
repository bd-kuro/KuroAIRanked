"""Primal Beast (kl/heroes/primal_beast.lua): Onslaught charged for the distance and released on time (the hold intent
meanwhile), Pulverize on the focus but not inside three heroes at the top (weak Beasts do), Onslaught out."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_primal_beast", { team = RAD, loc = V(0, 0), level = 12 })
"""


def test_onslaught_charge_and_release(hx):
    r = table(hx.lua_(SETUP + """
local v = H.hero("npc_dota_hero_sniper", { team = DIRE, loc = V(1000, 0) })
local ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o1 = H.think(ctx, "fight")
ctx.mem.lastCast = { name = "primal_beast_onslaught", at = GameTime() }
bot:GetAbilityByName("primal_beast_onslaught")._cdLeft = 20
bot:GetAbilityByName("primal_beast_onslaught_release")._hidden = false
H.advance(0.3)
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o2 = H.think(ctx, "fight")
local out = {}
ctx.hero.Propose(ctx, out)
H.advance(0.7)
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o3 = H.think(ctx, "fight")
return { a = o1 and o1.why, b = o2 and o2.why or "none", hold = out[1] and out[1].why or "none", c = o3 and o3.why or "none" }
"""))
    assert r == {"a": "onslaught in", "b": "none", "hold": "onslaught charging", "c": "onslaught release"}, r


def test_onslaught_out(hx):
    r = table(hx.lua_(SETUP + """
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(600, 0) })
local ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o = H.think(ctx, "retreat")
return { why = o and o.why, x = o and o.loc and o.loc.x }
"""))
    assert r["why"] == "onslaught out" and r["x"] < 0, r


def test_weak_beast_pulverizes_in_a_crowd(hx):
    scene = """
bot:GetAbilityByName("primal_beast_onslaught")._cdLeft = 20
local v = H.hero("npc_dota_hero_sniper", { team = DIRE, loc = V(150, 0) })
local b = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(300, 150) })
local c = H.hero("npc_dota_hero_sven", { team = DIRE, loc = V(250, -200) })
return { foes = { v, b, c }, target = v }
"""
    check = 'o.ability == "primal_beast_pulverize"'
    top = rated_count(hx, "npc_dota_hero_primal_beast", scene, "fight", 1, check, level=12, pos=3)
    low = rated_count(hx, "npc_dota_hero_primal_beast", scene, "fight", 0.05, check, level=12, pos=3)
    assert top == 0 and low >= 10, (top, low)


def test_pulverize_the_lone_focus(hx):
    r = table(hx.lua_(SETUP + """
bot:GetAbilityByName("primal_beast_onslaught")._cdLeft = 20
local v = H.hero("npc_dota_hero_sniper", { team = DIRE, loc = V(150, 0) })
local ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o = H.think(ctx, "fight")
return { a = o and o.ability }
"""))
    assert r["a"] == "primal_beast_pulverize", r
