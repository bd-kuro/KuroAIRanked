"""Mars (kl/heroes/mars.lua): Spear only when it pins (trees / tower / his Arena; a weak Mars throws it into the open),
not through a hero in front, Arena on two, Rebuke in the cone, Rebuke farm."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_mars", { team = RAD, loc = V(0, 0), level = 10 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_spear_pins_on_trees(hx):
    o = think(hx, """
bot:GetAbilityByName("mars_arena_of_blood")._cdLeft = 60
H.trees[5] = V(900, 30)
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "spear tree", o


def test_weak_mars_spears_into_the_open(hx):
    scene = """
bot:GetAbilityByName("mars_arena_of_blood")._cdLeft = 60
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(650, 0) })
return { foes = { v } }
"""
    top = rated_count(hx, "npc_dota_hero_mars", scene, "fight", 1, 'o.ability == "mars_spear"')
    low = rated_count(hx, "npc_dota_hero_mars", scene, "fight", 0.05, 'o.ability == "mars_spear"')
    assert top == 0 and low >= 15, (top, low)


def test_spear_not_through_another_hero(hx):
    o = think(hx, """
bot:GetAbilityByName("mars_arena_of_blood")._cdLeft = 60
H.trees[5] = V(900, 30)
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
local w = H.hero("npc_dota_hero_axe", { team = DIRE, loc = V(300, 10) })
ctx = H.ctx(bot, { foes = { v, w }, s = 1, target = v })
""")
    assert o is None or o["ability"] != "mars_spear", o


def test_arena_on_two(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(500, 150) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o and o["ability"] == "mars_arena_of_blood", o


def test_spear_pins_inside_his_arena(hx):
    r = table(hx.lua_(SETUP + """
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(500, 150) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
local o1 = H.think(ctx, "fight")
ctx.mem.lastCast = { name = "mars_arena_of_blood", at = GameTime() }
bot:GetAbilityByName("mars_arena_of_blood")._cdLeft = 60
H.advance(0.5)
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
local o2 = H.think(ctx, "fight")
return { a = o1 and o1.ability, b = o2 and o2.why }
"""))
    assert r["a"] == "mars_arena_of_blood" and r["b"] == "spear arena", r


def test_rebuke_farms_a_camp(hx):
    o = think(hx, """
H.neutral(V(200, 0)) H.neutral(V(250, 80)) H.neutral(V(180, -70))
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="farm")
    assert o and o["ability"] == "mars_gods_rebuke", o
