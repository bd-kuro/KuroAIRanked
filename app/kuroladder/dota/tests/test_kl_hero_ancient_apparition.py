"""Ancient Apparition (kl/heroes/ancient_apparition.lua): Cold Feet only on a hero who cannot walk out (weak AAs on a
free one), Ice Blast led onto a fight and released as the tracer arrives, Vortex clumps, Chilling Touch on heroes."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_ancient_apparition", { team = RAD, loc = V(0, 0), level = 12 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_cold_feet_on_a_held_hero_not_a_free_one(hx):
    o = think(hx, """
bot:GetAbilityByName("ancient_apparition_ice_blast")._cdLeft = 30
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0), stunned = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "cold feet", o
    scene = """
bot:GetAbilityByName("ancient_apparition_ice_blast")._cdLeft = 30
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
return { foes = { v } }
"""
    top = rated_count(hx, "npc_dota_hero_ancient_apparition", scene, "fight", 1, 'o.ability == "ancient_apparition_cold_feet"', level=12)
    low = rated_count(hx, "npc_dota_hero_ancient_apparition", scene, "fight", 0.05, 'o.ability == "ancient_apparition_cold_feet"', level=12)
    assert top == 0 and low >= 12, (top, low)


def test_blast_on_a_fight_and_release_on_arrival(hx):
    r = table(hx.lua_(SETUP + """
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1500, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(1600, 200) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
local o1 = H.think(ctx, "fight")
bot:GetAbilityByName("ancient_apparition_ice_blast")._cdLeft = 30
local rel = bot:GetAbilityByName("ancient_apparition_ice_blast_release")
rel._hidden = false rel._lvl = 1
H.advance(0.4)
local o2 = H.think(ctx, "fight")
H.advance(1.0)
local o3 = H.think(ctx, "fight")
return { o1 and o1.why, o2 and o2.ability or "none", o3 and o3.why }
"""))
    assert r[1] == "ice blast 2" and r[2] != "ancient_apparition_ice_blast_release" and r[3] == "release blast", r


def test_vortex_clump_and_touch_in_lane(hx):
    o = think(hx, """
bot:GetAbilityByName("ancient_apparition_ice_blast")._cdLeft = 30
bot:GetAbilityByName("ancient_apparition_cold_feet")._cdLeft = 9
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(750, 150) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o and o["why"] == "vortex 2", o
    o2 = think(hx, """
bot:GetAbilityByName("ancient_apparition_cold_feet")._cdLeft = 9
bot:GetAbilityByName("ancient_apparition_ice_vortex")._cdLeft = 9
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 0) })
ctx = H.ctx(bot, { foes = { a }, s = 1 })
""", sit="lane")
    assert o2 and o2["why"] == "chilling touch", o2
