"""Batrider (kl/heroes/batrider.lua): Lasso their core (a weak Batrider lassos the nearest), blink-Lasso, Firefly and
the drag intent toward his team after a Lasso, Flamebreak on a channel / chaser, Napalm farm."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_batrider", { team = RAD, loc = V(0, 0), level = 10 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
local tn = o.target and (o.target.name or o.target._name)
return { ability = o.ability, why = o.why, target = tn }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_lasso_their_core(hx):
    o = think(hx, """
local cm = H.hero("npc_dota_hero_crystal_maiden", { team = DIRE, loc = V(150, 0), damage = 45, aps = 1.7 })
local pa = H.hero("npc_dota_hero_phantom_assassin", { team = DIRE, loc = V(180, 100), damage = 130, aps = 1.0 })
ctx = H.ctx(bot, { foes = { cm, pa }, s = 1 })
""")
    assert o and o["ability"] == "batrider_flaming_lasso" and o["target"] == "npc_dota_hero_phantom_assassin", o


def test_weak_batrider_lassos_the_nearest(hx):
    scene = """
local cm = H.hero("npc_dota_hero_crystal_maiden", { team = DIRE, loc = V(150, 0), damage = 45, aps = 1.7 })
local pa = H.hero("npc_dota_hero_phantom_assassin", { team = DIRE, loc = V(180, 100), damage = 130, aps = 1.0 })
return { foes = { cm, pa } }
"""
    check = 'o.ability == "batrider_flaming_lasso" and o.target.name == "npc_dota_hero_crystal_maiden"'
    top = rated_count(hx, "npc_dota_hero_batrider", scene, "fight", 1, check)
    low = rated_count(hx, "npc_dota_hero_batrider", scene, "fight", 0.05, check)
    assert top == 0 and low >= 15, (top, low)


def test_blink_lasso(hx):
    o = think(hx, """
bot._items[0] = H.newAb(bot, "item_blink", 1, 0, true)
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1000, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "blink lasso", o


def test_after_lasso_firefly_and_drag_to_the_team(hx):
    r = table(hx.lua_(SETUP + """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(150, 0) })
local a = H.hero("npc_dota_hero_sven", { team = RAD, loc = V(-1500, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1 })
bot:GetAbilityByName("batrider_flaming_lasso")._cdLeft = 60
ctx.mem.lastCast = { name = "batrider_flaming_lasso", at = GameTime() }
local o = H.think(ctx, "fight")
local out = {}
ctx.hero.Propose(ctx, out)
return { a = o and o.why, n = #out, why = out[1] and out[1].why }
"""))
    assert r["a"] == "firefly drag" and r["n"] == 1 and r["why"] == "lasso drag", r


def test_flamebreak_stops_a_channel(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_crystal_maiden", { team = DIRE, loc = V(900, 0), channeling = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="lane")
    assert o and o["why"] == "flamebreak channel", o


def test_napalm_farms_a_camp(hx):
    o = think(hx, """
H.neutral(V(400, 0)) H.neutral(V(450, 80)) H.neutral(V(380, -70))
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="farm")
    assert o and o["ability"] == "batrider_sticky_napalm", o
