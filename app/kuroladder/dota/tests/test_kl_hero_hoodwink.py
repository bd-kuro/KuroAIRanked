"""Hoodwink (kl/heroes/hoodwink.lua): Bushwhack only with a tree in the net (weak ones in open ground), Sharpshooter
on a held target released when charged, Scurry out."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_hoodwink", { team = RAD, loc = V(0, 0), level = 12 })
"""


def test_bushwhack_needs_a_tree(hx):
    r = table(hx.lua_(SETUP + """
H.trees[1] = V(720, 120)
local v = H.hero("npc_dota_hero_lina", { team = 3, loc = V(700, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o = H.think(ctx, "fight")
return o and o.why
"""))
    assert r == "bushwhack 1", r
    scene = """
bot:GetAbilityByName("hoodwink_sharpshooter")._cdLeft = 30
bot:GetAbilityByName("hoodwink_acorn_shot")._cdLeft = 9
local v = H.hero("npc_dota_hero_lina", { team = 3, loc = V(700, 0) })
return { foes = { v } }
"""
    check = 'o.ability == "hoodwink_bushwhack"'
    top = rated_count(hx, "npc_dota_hero_hoodwink", scene, "fight", 1, check, level=12)
    low = rated_count(hx, "npc_dota_hero_hoodwink", scene, "fight", 0.05, check, level=12)
    assert top == 0 and low >= 12, (top, low)


def test_sharpshooter_on_held_target_released_charged(hx):
    r = table(hx.lua_(SETUP + """
bot:GetAbilityByName("hoodwink_bushwhack")._cdLeft = 9
local v = H.hero("npc_dota_hero_lina", { team = 3, loc = V(900, 0), stunned = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o1 = H.think(ctx, "fight")
bot:GetAbilityByName("hoodwink_sharpshooter")._cdLeft = 40
local rel = bot:GetAbilityByName("hoodwink_sharpshooter_release")
rel._hidden = false rel._lvl = 1
H.advance(1.0)
local o2 = H.think(ctx, "fight")
H.advance(1.5)
local o3 = H.think(ctx, "fight")
return { o1 and o1.why, o2 and o2.why or "none", o3 and o3.why }
"""))
    assert r == {1: "sharpshooter", 2: "none", 3: "sharpshooter release"}, r


def test_scurry_out(hx):
    r = table(hx.lua_(SETUP + """
bot._hitAgo = 0.5
local v = H.hero("npc_dota_hero_ursa", { team = 3, loc = V(300, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
local o = H.think(ctx, "retreat")
return o and o.why
"""))
    assert r == "scurry out", r
