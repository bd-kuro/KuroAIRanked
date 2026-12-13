"""Skywrath Mage (kl/heroes/skywrath_mage.lua): Seal first, Flare only on a hero who stays in it and alone, Concussive
Shot only when the nearest hero is the target, Arcane Bolt finishes."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_skywrath_mage", { team = RAD, loc = V(0, 0), level = 12, str = 40 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_seal_then_flare_on_a_stunned_lone_hero(hx):
    r = table(hx.lua_(SETUP + """
bot:GetAbilityByName("skywrath_mage_concussive_shot")._cdLeft = 9
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 0), hp = 700, maxHp = 1200, stunned = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o1 = H.think(ctx, "fight")
bot:GetAbilityByName("skywrath_mage_ancient_seal")._cdLeft = 9
local o2 = H.think(ctx, "fight")
return { o1 and o1.why, o2 and o2.why }
"""))
    assert r == {1: "seal", 2: "mystic flare"}, r


def test_no_flare_on_a_free_walker_at_the_top(hx):
    scene = """
bot:GetAbilityByName("skywrath_mage_concussive_shot")._cdLeft = 9
bot:GetAbilityByName("skywrath_mage_ancient_seal")._cdLeft = 9
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 0), hp = 700, maxHp = 1200, vel = V(300, 0) })
return { foes = { v } }
"""
    top = rated_count(hx, "npc_dota_hero_skywrath_mage", scene, "fight", 1, 'o.ability == "skywrath_mage_mystic_flare"', level=12)
    low = rated_count(hx, "npc_dota_hero_skywrath_mage", scene, "fight", 0.05, 'o.ability == "skywrath_mage_mystic_flare"', level=12)
    assert top == 0 and low >= 12, (top, low)


def test_concussive_only_when_the_target_is_nearest(hx):
    o = think(hx, """
bot:GetAbilityByName("skywrath_mage_ancient_seal")._cdLeft = 9
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(900, 0), hp = 1200, maxHp = 1200 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["ability"] == "skywrath_mage_concussive_shot", o
    scene = """
bot:GetAbilityByName("skywrath_mage_ancient_seal")._cdLeft = 9
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(900, 0), hp = 1200, maxHp = 1200 })
local w = H.hero("npc_dota_hero_axe", { team = DIRE, loc = V(400, 300), hp = 2000, maxHp = 2000 })
return { foes = { v, w }, target = v }
"""
    top = rated_count(hx, "npc_dota_hero_skywrath_mage", scene, "fight", 1, 'o.ability == "skywrath_mage_concussive_shot"', level=12)
    low = rated_count(hx, "npc_dota_hero_skywrath_mage", scene, "fight", 0.05, 'o.ability == "skywrath_mage_concussive_shot"', level=12)
    assert top == 0 and low >= 12, (top, low)


def test_bolt_finishes(hx):
    o = think(hx, """
bot:GetAbilityByName("skywrath_mage_ancient_seal")._cdLeft = 9
bot:GetAbilityByName("skywrath_mage_concussive_shot")._cdLeft = 9
bot:GetAbilityByName("skywrath_mage_mystic_flare")._cdLeft = 9
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0), hp = 120, maxHp = 1200 })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="lane")
    assert o and o["why"] == "bolt kill", o
