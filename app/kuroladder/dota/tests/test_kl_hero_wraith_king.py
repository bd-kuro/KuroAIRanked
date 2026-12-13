"""Wraith King (kl/heroes/skeleton_king.lua): Blast never at the price of Reincarnation's mana, not stacked on a
held hero, channels and chasers; Bone Guard where skeletons hit something; the revive counted in his own fight read."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_skeleton_king", { team = RAD, loc = V(0, 0), level = 12 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_blast_keeps_reincarnation_mana(hx):
    # 12: Reincarnation level 2 = 110 mana; blast 125 at level 3 -> 200 mana is not enough for both
    o = think(hx, """
bot._mana = 200
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o is None or o["ability"] != "skeleton_king_hellfire_blast", o
    o2 = think(hx, """
bot._mana = 400
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o2 and o2["why"] == "blast", o2


def test_weak_kings_stack_the_stun(hx):
    scene = """
bot:GetAbilityByName("skeleton_king_bone_guard")._cdLeft = 9
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0), stunned = true })
return { foes = { v } }
"""
    top = rated_count(hx, "npc_dota_hero_skeleton_king", scene, "fight", 1, 'o.ability == "skeleton_king_hellfire_blast"', level=12)
    low = rated_count(hx, "npc_dota_hero_skeleton_king", scene, "fight", 0.05, 'o.ability == "skeleton_king_hellfire_blast"', level=12)
    assert top == 0 and low >= 10, (top, low)


def test_blast_channel_and_chaser(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(500, 0), channeling = true })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="lane")
    assert o and o["why"] == "blast channel", o
    o2 = think(hx, """
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(300, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o2 and o2["why"] == "blast chaser", o2


def test_skeletons_on_a_camp_not_on_nothing(hx):
    o = think(hx, """
H.neutral(V(200, 0)) H.neutral(V(0, 220)) H.neutral(V(-100, 100))
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="farm")
    assert o and o["ability"] == "skeleton_king_bone_guard", o
    o2 = think(hx, """
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="farm")
    assert o2 is None, o2


def test_own_fight_read_counts_the_revive(hx):
    r = table(hx.lua_(SETUP + """
ctx = H.ctx(bot, { foes = {}, s = 1 })
local Fight = H.G.require("bots/kl/fight")
local a = Fight.Power(ctx, ctx).ehp
bot:GetAbilityByName("skeleton_king_reincarnation")._cdLeft = 60
local b = Fight.Power(ctx, ctx).ehp
return { a, b }
"""))
    assert r[1] > r[2] * 1.5, r
