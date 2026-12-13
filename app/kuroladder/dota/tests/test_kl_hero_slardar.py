"""Slardar (kl/heroes/slardar.lua): Crush only when the hero stays inside after the cast point (a weak Slardar
crushes at the edge), Haze on the focus once, Sprint out / in, blink-Crush onto two, Crush farm."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_slardar", { team = RAD, loc = V(0, 0), level = 10 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, x = o.loc and o.loc.x, y = o.loc and o.loc.y }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_crush_a_hero_in_reach(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(150, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["ability"] == "slardar_slithereen_crush", o


def test_weak_slardar_crushes_at_the_edge(hx):
    scene = """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(300, 0), ms = 310 })
return { foes = { v } }
"""
    top = rated_count(hx, "npc_dota_hero_slardar", scene, "fight", 1, 'o.ability == "slardar_slithereen_crush"')
    low = rated_count(hx, "npc_dota_hero_slardar", scene, "fight", 0.05, 'o.ability == "slardar_slithereen_crush"')
    assert top == 0 and low >= 15, (top, low)


def test_haze_the_focus_once(hx):
    r = table(hx.lua_(SETUP + """
bot:GetAbilityByName("slardar_slithereen_crush")._cdLeft = 5
local a = H.hero("npc_dota_hero_crystal_maiden", { team = DIRE, loc = V(200, 0) })
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
ctx = H.ctx(bot, { foes = { a, v }, s = 1, target = v })
local o1 = H.think(ctx, "fight")
ctx.mem.casting = { name = "slardar_amplify_damage", at = GameTime(), till = GameTime() - 0.01, target = ctx.fight.target }
H.advance(0.5)
local o2 = H.think(ctx, "fight")
return { a = o1 and o1.ability, t = o1 and o1.target and o1.target.name, b = o2 and o2.ability or "none" }
"""))
    assert r["a"] == "slardar_amplify_damage" and r["t"] == "npc_dota_hero_lina" and r["b"] != "slardar_amplify_damage", r


def test_sprint_out_when_chased(hx):
    o = think(hx, """
bot._hitAgo = 1
bot:GetAbilityByName("slardar_slithereen_crush")._cdLeft = 5
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o and o["why"] == "sprint out", o


def test_blink_crush_onto_two(hx):
    o = think(hx, """
bot._items[0] = H.newAb(bot, "item_blink", 1, 0, true)
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1000, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(1100, 100) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o and o["ability"] == "item_blink" and o["why"] == "blink crush 2", o


def test_crush_farms_a_camp(hx):
    o = think(hx, """
H.neutral(V(100, 0)) H.neutral(V(0, 120)) H.neutral(V(-80, -60))
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="farm")
    assert o and o["ability"] == "slardar_slithereen_crush", o
