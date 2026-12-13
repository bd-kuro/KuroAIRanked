"""Axe (kl/heroes/axe.lua): Culling Blade at the line, blink -> Call (-> Blade Mail) onto two, Call when on them,
Battle Hunger in lane on a hero who cannot farm it off."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_axe", { team = RAD, loc = V(0, 0), level = 12 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_cull_at_the_line_not_above(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(200, 0), hp = 300, maxHp = 1200 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["ability"] == "axe_culling_blade", o
    o2 = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(200, 0), hp = 480, maxHp = 1200 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o2 is None or o2["ability"] != "axe_culling_blade", o2


def test_blink_call_then_blade_mail(hx):
    r = table(hx.lua_(SETUP + """
bot._items[0] = H.newAb(bot, "item_blink", 1, 0, true)
bot._items[1] = H.newAb(bot, "item_blade_mail", 1, 1, true)
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1000, 50) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(1100, -100) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
local o1 = H.think(ctx, "fight")
bot._loc = V(1050, 0) ctx.me.loc = bot._loc
for _, f in ipairs(ctx.foes) do f.loc = f.unit._loc end
H.advance(0.1)
local o2 = H.think(ctx, "fight")
H.advance(0.1)
local o3 = H.think(ctx, "fight")
return { o1.ability, o2 and o2.ability, o3 and o3.ability }
"""))
    assert r[1] == "item_blink" and r[2] == "axe_berserkers_call" and r[3] == "item_blade_mail", r


def test_good_axes_wait_for_two_to_blink(hx):
    scene = """
bot._items[0] = H.newAb(bot, "item_blink", 1, 0, true)
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1000, 50), hp = 1200, maxHp = 1200 })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(900, 900), hp = 1200, maxHp = 1200 })
return { foes = { a, b } }
"""
    top = rated_count(hx, "npc_dota_hero_axe", scene, "fight", 1, 'o.ability == "item_blink"', level=12)
    low = rated_count(hx, "npc_dota_hero_axe", scene, "fight", 0.05, 'o.ability == "item_blink"', level=12)
    assert top == 0 and low >= 30, (top, low)


def test_hunger_on_a_lone_lane_hero(hx):
    o = think(hx, """
bot:GetAbilityByName("axe_berserkers_call")._cdLeft = 5
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="lane")
    assert o and o["why"] == "hunger lane", o
