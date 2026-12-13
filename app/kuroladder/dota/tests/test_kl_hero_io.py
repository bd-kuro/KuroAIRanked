"""Io (kl/heroes/wisp.lua): Tether the core (weak Ios tether the nearest support), not twice, Relocate home with the
tethered core out of a lost fight, Overcharge and Spirits in the fight, the ring pushed out to the enemy."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_wisp", { team = RAD, loc = V(0, 0), level = 12, damage = 50 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, target = o.target and o.target._name }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


TEAM = """
local sup = H.hero("npc_dota_hero_lion", { team = RAD, loc = V(200, 0) }) sup._pos = 5
local core = H.hero("npc_dota_hero_sven", { team = RAD, loc = V(800, 300) }) core._pos = 1
"""


def test_tether_the_core_then_not_again(hx):
    r = table(hx.lua_(SETUP + TEAM + """
ctx = H.ctx(bot, { foes = {}, allies = { sup, core }, s = 1 })
local o1 = H.think(ctx, "lane")
ctx.mem.lastCast = { name = "wisp_tether", at = H.G.GameTime() }
H.advance(0.5)
local o2 = H.think(ctx, "lane")
return { o1 and o1.target._name, o2 and o2.ability or "none" }
"""))
    assert r[1] == "npc_dota_hero_sven" and r[2] != "wisp_tether", r


def test_weak_ios_tether_the_nearest_support(hx):
    scene = TEAM + "return { foes = {}, allies = { sup, core } }"
    check = 'o.ability == "wisp_tether" and o.target._name == "npc_dota_hero_lion"'
    top = rated_count(hx, "npc_dota_hero_wisp", scene, "lane", 1, check, level=12)
    low = rated_count(hx, "npc_dota_hero_wisp", scene, "lane", 0.05, check, level=12)
    assert top == 0 and low >= 15, (top, low)


def test_relocate_home_with_the_tethered_core(hx):
    o = think(hx, TEAM + """
core._hp = 300
H.U.mem(bot).hero = { tether = core, tetherSeen = H.G.GameTime() }
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(600, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { sup, core }, s = 1, fight = { shouldFight = false, shouldLeave = true } })
""", sit="retreat")
    assert o and o["why"] == "relocate home", o


def test_overcharge_spirits_and_ring_out(hx):
    r = table(hx.lua_(SETUP + TEAM + """
H.U.mem(bot).hero = { tether = core, tetherSeen = H.G.GameTime() }
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { sup, core }, s = 1 })
local o1 = H.think(ctx, "fight")
bot:GetAbilityByName("wisp_overcharge")._cdLeft = 10
local o2 = H.think(ctx, "fight")
ctx.mem.lastCast = { name = "wisp_spirits", at = H.G.GameTime() }
bot:GetAbilityByName("wisp_spirits")._cdLeft = 10
bot:GetAbilityByName("wisp_spirits_out")._hidden = false
bot:GetAbilityByName("wisp_spirits_out")._lvl = 1
local o3 = H.think(ctx, "fight")
return { o1 and o1.why, o2 and o2.why, o3 and o3.why }
"""))
    assert r[1] == "overcharge" and r[2] == "spirits" and r[3] == "spirits out", r
