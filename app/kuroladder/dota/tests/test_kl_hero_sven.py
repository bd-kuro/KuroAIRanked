"""Sven (kl/heroes/sven.lua): Storm Bolt onto the hero whose splash stuns two, channels, chasers, lane only for a
kill (a weak Sven harasses with it); Warcry saves; the God's Strength -> Warcry -> Bolt combo still starts."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_sven", { team = RAD, loc = V(0, 0), level = 12, damage = 100 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, target = o.target and o.target._name }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_bolt_the_hero_whose_splash_stuns_two(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(650, 300) })
local c = H.hero("npc_dota_hero_axe", { team = DIRE, loc = V(700, 150) })
ctx = H.ctx(bot, { foes = { a, b, c }, s = 1 })
""")
    assert o and o["why"] == "bolt splash 2", o


def test_bolt_channel_chaser(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(500, 0), channeling = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="lane")
    assert o and o["why"] == "bolt channel", o
    o2 = think(hx, """
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(300, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o2 and o2["why"] == "bolt chaser", o2


def test_weak_svens_waste_the_bolt_in_lane(hx):
    scene = """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
return { foes = { v } }
"""
    top = rated_count(hx, "npc_dota_hero_sven", scene, "lane", 1, 'o.ability == "sven_storm_bolt"', level=8)
    low = rated_count(hx, "npc_dota_hero_sven", scene, "lane", 0.05, 'o.ability == "sven_storm_bolt"', level=8)
    assert top == 0 and low >= 10, (top, low)


def test_combo_still_starts_on_a_lone_target(hx):
    r = table(hx.lua_(SETUP + """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(450, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o = H.think(ctx, "fight")
return { o and o.ability or "none", ctx.mem.combo and ctx.mem.combo.combo.name or "none" }
"""))
    assert r[2] == "strength_bolt", r
