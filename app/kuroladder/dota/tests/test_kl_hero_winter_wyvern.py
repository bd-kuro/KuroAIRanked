"""Winter Wyvern (kl/heroes/winter_wyvern.lua): Splinter Blast through a unit next to the hero (a weak Wyvern blasts the
lone hero himself, which does nothing), Cold Embrace saves from right-clickers, Curse the enemy among his team,
Curse the diver, Arctic Burn in a fight."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_winter_wyvern", { team = RAD, loc = V(0, 0), level = 10 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
local tn = o.target and (o.target.name or o.target._name)
return { ability = o.ability, why = o.why, target = tn }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_splinter_through_the_creep_next_to_him(hx):
    o = think(hx, """
bot:GetAbilityByName("winter_wyvern_winters_curse")._cdLeft = 60
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(800, 0) })
H.creep(DIRE, V(700, 100))
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["ability"] == "winter_wyvern_splinter_blast" and o["target"] == "npc_dota_creep_badguys_melee", o


def test_weak_wyvern_splinters_the_lone_hero(hx):
    scene = """
bot:GetAbilityByName("winter_wyvern_winters_curse")._cdLeft = 60
bot:GetAbilityByName("winter_wyvern_arctic_burn")._cdLeft = 20
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(800, 0) })
return { foes = { v } }
"""
    top = rated_count(hx, "npc_dota_hero_winter_wyvern", scene, "fight", 1, 'o.ability == "winter_wyvern_splinter_blast"')
    low = rated_count(hx, "npc_dota_hero_winter_wyvern", scene, "fight", 0.05, 'o.ability == "winter_wyvern_splinter_blast"')
    assert top == 0 and low >= 15, (top, low)


def test_embrace_saves_from_a_right_clicker(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_crystal_maiden", { team = RAD, loc = V(400, 0), hp = 150, maxHp = 1000 })
a._hitByHero = H.W.time
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1 })
""")
    assert o and o["why"] == "embrace save", o


def test_curse_the_one_among_his_team(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
local b = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(700, 200) })
local c = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(650, -200) })
ctx = H.ctx(bot, { foes = { a, b, c }, s = 1 })
""")
    assert o and o["ability"] == "winter_wyvern_winters_curse" and o["why"] == "curse 2", o


def test_arctic_burn_in_a_fight(hx):
    o = think(hx, """
bot:GetAbilityByName("winter_wyvern_winters_curse")._cdLeft = 60
bot:GetAbilityByName("winter_wyvern_splinter_blast")._cdLeft = 3
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(650, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["ability"] == "winter_wyvern_arctic_burn", o
