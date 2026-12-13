"""Night Stalker (kl/heroes/night_stalker.lua): Dark Ascension by day before a fight, Void on a channel / the opener,
Crippling Fear on a hero inside the aura, no Void harass in lane at the top (weak Stalkers poke and lose it)."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_night_stalker", { team = RAD, loc = V(0, 0), level = 12 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_darkness_by_day(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(800, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "darkness day", o


def test_void_channel_and_fear(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_crystal_maiden", { team = DIRE, loc = V(400, 0), channeling = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "void channel", o
    o = think(hx, """
bot:GetAbilityByName("night_stalker_darkness")._cdLeft = 60
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(200, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "crippling fear 1", o


def test_weak_stalker_voids_in_lane(hx):
    scene = """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(450, 0) })
return { foes = { v }, fight = { killChance = 0.1 } }
"""
    check = 'o.ability == "night_stalker_void"'
    top = rated_count(hx, "npc_dota_hero_night_stalker", scene, "lane", 1, check, level=5, pos=3)
    low = rated_count(hx, "npc_dota_hero_night_stalker", scene, "lane", 0.05, check, level=5, pos=3)
    assert top == 0 and low >= 10, (top, low)
