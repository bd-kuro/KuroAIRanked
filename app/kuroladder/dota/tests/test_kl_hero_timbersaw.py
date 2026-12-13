"""Timbersaw (kl/heroes/shredder.lua): chain out to a tree away from the enemy (weak ones take the nearest tree),
chain through the target, Whirling Death in reach, Chakram on clumps and returned when empty."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_shredder", { team = RAD, loc = V(0, 0), level = 12, damage = 70 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, x = o.loc and o.loc.x, y = o.loc and o.loc.y }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


ESCAPE = """
bot._hp = 500 bot._hitAgo = 0.5
bot:GetAbilityByName("shredder_whirling_death")._cdLeft = 5
H.trees[1] = V(420, 60)
H.trees[2] = V(-650, -450)
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(300, 0) })
"""


def test_chain_out_away_from_the_enemy(hx):
    o = think(hx, ESCAPE + "ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })", sit="retreat")
    assert o and o["why"] == "chain out" and o["x"] < 0, o


def test_weak_timbers_chain_to_the_nearest_tree(hx):
    scene = ESCAPE + "return { foes = { v }, fight = { shouldFight = false } }"
    check = 'o.ability == "shredder_timber_chain" and o.loc.x > 0'
    top = rated_count(hx, "npc_dota_hero_shredder", scene, "retreat", 1, check, level=12)
    low = rated_count(hx, "npc_dota_hero_shredder", scene, "retreat", 0.05, check, level=12)
    assert top == 0 and low >= 25, (top, low)


def test_chain_through_the_target(hx):
    o = think(hx, """
bot:GetAbilityByName("shredder_chakram")._cdLeft = 5
H.trees[1] = V(900, 20)
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "chain through", o


def test_whirling_in_reach(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(200, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["ability"] == "shredder_whirling_death", o


def test_chakram_on_a_clump_then_returned_when_empty(hx):
    r = table(hx.lua_(SETUP + """
bot:GetAbilityByName("shredder_whirling_death")._cdLeft = 5
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(800, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(850, 120) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
local o1 = H.think(ctx, "fight")
bot:GetAbilityByName("shredder_chakram")._cdLeft = 6
bot:GetAbilityByName("shredder_return_chakram")._hidden = false
bot:GetAbilityByName("shredder_return_chakram")._lvl = 1
H.advance(0.5)
local o2 = H.think(ctx, "fight")
a._loc = V(1500, 600) b._loc = V(1500, 800)
for _, f in ipairs(ctx.foes) do f.loc = f.unit._loc end
H.advance(1.5)
local o3 = H.think(ctx, "fight")
return { o1 and o1.ability, o2 and o2.ability or "none", o3 and o3.why }
"""))
    assert r[1] == "shredder_chakram" and r[2] != "shredder_return_chakram" and r[3] == "return chakram", r
