"""Tusk (kl/heroes/tusk.lua): Snowball onto a target his team can follow (a weak Tusk rolls alone into three), launch
at once, Ice Shards behind him on the way out, Tag Team and Walrus Punch on top of the target."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_tusk", { team = RAD, loc = V(0, 0), level = 10 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_snowball_a_target_his_team_follows(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_sven", { team = RAD, loc = V(-100, 0) })
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(900, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1 })
""")
    assert o and o["ability"] == "tusk_snowball", o


def test_weak_tusk_rolls_alone_into_three(hx):
    scene = """
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(900, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(1000, 200) })
local c = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(1000, -200) })
return { foes = { a, b, c }, fight = { shouldFight = false, odds = 0.4 } }
"""
    top = rated_count(hx, "npc_dota_hero_tusk", scene, "fight", 1, 'o.ability == "tusk_snowball"')
    low = rated_count(hx, "npc_dota_hero_tusk", scene, "fight", 0.05, 'o.ability == "tusk_snowball"')
    assert top == 0 and low >= 15, (top, low)


def test_launch_the_snowball_at_once(hx):
    o = think(hx, """
bot._abilities.byName["tusk_launch_snowball"]._hidden = false
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(900, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "launch snowball", o


def test_shards_block_the_chaser(hx):
    o = think(hx, """
bot._hitAgo = 1
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o and o["why"] == "shards block", o


def test_tag_team_then_punch_on_top(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(150, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["ability"] == "tusk_tag_team", o
    o2 = think(hx, """
bot:GetAbilityByName("tusk_tag_team")._cdLeft = 9
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(150, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o2 and o2["ability"] == "tusk_walrus_punch", o2
