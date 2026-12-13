"""Tiny (kl/heroes/tiny.lua): Avalanche then Toss onto the held target, the pull into the team, never tossing an ally
hero into them at the top (a weak Tiny does), channel interrupt, Tree Grab, Avalanche farm."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_tiny", { team = RAD, loc = V(0, 0), level = 10 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
local tn = nil
if o.target ~= nil and o.target._name ~= nil then tn = o.target._name end
return { ability = o.ability, why = o.why, x = o.loc and o.loc.x, y = o.loc and o.loc.y, target = tn }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_avalanche_then_toss_lands_on_the_target(hx):
    r = table(hx.lua_(SETUP + """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0), hp = 700 })
H.creep(RAD, V(-120, 0))
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o1 = H.think(ctx, "fight")
H.advance(0.4)
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o2 = H.think(ctx, "fight")
return { a = o1 and o1.ability, b = o2 and o2.ability, bt = o2 and o2.target and o2.target._name }
"""))
    assert r["a"] == "tiny_avalanche" and r["b"] == "tiny_toss" and r["bt"] == "npc_dota_hero_lina", r


def test_enemy_next_to_tiny_is_thrown_into_his_team(hx):
    o = think(hx, """
bot:GetAbilityByName("tiny_avalanche")._cdLeft = 10
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(120, 0), hp = 700 })
local a = H.hero("npc_dota_hero_sven", { team = RAD, loc = V(-750, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1 })
""")
    assert o and o["why"] == "toss into team" and o["target"] == "npc_dota_hero_sven", o


def test_weak_tiny_tosses_his_own_ally_into_them(hx):
    scene = """
bot:GetAbilityByName("tiny_avalanche")._cdLeft = 10
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 0), hp = 700, stunned = true })
local a = H.hero("npc_dota_hero_crystal_maiden", { team = RAD, loc = V(-90, 0) })
return { foes = { v }, allies = { a } }
"""
    top = rated_count(hx, "npc_dota_hero_tiny", scene, "fight", 1, 'o.ability == "tiny_toss"')
    low = rated_count(hx, "npc_dota_hero_tiny", scene, "fight", 0.05, 'o.ability == "tiny_toss"')
    assert top == 0 and low >= 10, (top, low)


def test_avalanche_stops_a_channel(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_crystal_maiden", { team = DIRE, loc = V(550, 0), channeling = true })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="lane")
    assert o and o["why"] == "avalanche channel", o


def test_tree_grab_in_lane_and_no_avalanche_spam_at_the_top(hx):
    o = think(hx, """
H.trees[11] = V(200, 200)
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="lane")
    assert o and o["ability"] == "tiny_tree_grab", o


def test_avalanche_farms_a_camp(hx):
    o = think(hx, """
H.neutral(V(400, 0)) H.neutral(V(450, 80)) H.neutral(V(380, -70))
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="farm")
    assert o and o["ability"] == "tiny_avalanche", o
