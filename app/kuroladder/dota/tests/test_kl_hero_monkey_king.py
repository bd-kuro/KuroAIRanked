"""Monkey King (kl/heroes/monkey_king.lua): Strike lines and holding the stun in melee range, strike kills in lane,
Tree Dance away from chasers, Primal Spring from a tree, Wukong's Command only on clumps or held heroes."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_monkey_king", { team = RAD, loc = V(0, 0), level = %(level)d, damage = 110 })
bot._range = 300
bot:GetAbilityByName("monkey_king_primal_spring")._hidden = true     -- shown only while perched
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, on = o.on, why = o.why, tree = o.tree }
"""


def think(hx, body, sit="fight", level=14):
    return table(hx.lua_(SETUP % {"level": level} + body + RET % sit))


def test_strike_through_two(hx):
    o = think(hx, """
bot:GetAbilityByName("monkey_king_wukongs_command")._cdLeft = 50
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(900, 40) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o and o["why"] == "strike line 2", o


def test_good_mk_holds_the_stun_in_hitting_range(hx):
    scene = """
bot:GetAbilityByName("monkey_king_wukongs_command")._cdLeft = 50
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(200, 0), hp = 1500, maxHp = 1500 })
return { foes = { a } }
"""
    top = rated_count(hx, "npc_dota_hero_monkey_king", scene, "fight", 1, 'o.ability == "monkey_king_boundless_strike"', level=14)
    low = rated_count(hx, "npc_dota_hero_monkey_king", scene, "fight", 0.05, 'o.ability == "monkey_king_boundless_strike"', level=14)
    assert top == 0 and low >= 30, (top, low)


def test_strike_kill_in_lane(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(800, 0), hp = 120, maxHp = 900 })
ctx = H.ctx(bot, { foes = { a }, s = 1 })
""", sit="lane")
    assert o and o["ability"] == "monkey_king_boundless_strike" and o["why"] == "strike kill", o


def test_tree_away_from_the_chaser(hx):
    o = think(hx, """
H.trees[1] = V(800, 0)
H.trees[2] = V(-800, 0)
local a = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { a }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o and o["ability"] == "monkey_king_tree_dance" and o["tree"] == 2, o


def test_spring_from_the_tree(hx):
    o = think(hx, """
bot:GetAbilityByName("monkey_king_primal_spring")._lvl = 4
bot:GetAbilityByName("monkey_king_primal_spring")._hidden = false
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
ctx = H.ctx(bot, { foes = { a }, s = 1 })
""")
    assert o and o["ability"] == "monkey_king_primal_spring", o


def test_wukong_on_two_not_on_one_walking_hero(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(300, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(450, 150) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o and o["ability"] == "monkey_king_wukongs_command", o
    o2 = think(hx, """
bot:GetAbilityByName("monkey_king_boundless_strike")._cdLeft = 5
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(300, 0) })
ctx = H.ctx(bot, { foes = { a }, s = 1, fight = { odds = 0.5 } })
""")
    assert o2 is None or o2["ability"] != "monkey_king_wukongs_command", o2
