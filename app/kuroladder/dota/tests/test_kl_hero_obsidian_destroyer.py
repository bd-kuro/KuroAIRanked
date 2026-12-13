"""Outworld Destroyer (kl/heroes/obsidian_destroyer.lua): Imprison the channel / the dying team-mate / the enemy who
would turn the fight (a weak OD imprisons the one his team is killing), Eclipse for kills on low-mana heroes,
Objurgation when hit, orbs."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_obsidian_destroyer", { team = RAD, loc = V(0, 0), level = 12, maxMana = 2000, mana = 2000 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
local tn = o.target and (o.target.name or o.target._name)
return { ability = o.ability, why = o.why, target = tn }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_prison_saves_a_dying_team_mate(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_sven", { team = RAD, loc = V(400, 0), hp = 200, maxHp = 2000 })
a._hitByHero = H.W.time
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1 })
""")
    assert o and o["why"] == "prison save" and o["target"] == "npc_dota_hero_sven", o


def test_weak_od_imprisons_the_target_his_team_kills(hx):
    scene = """
local dying = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0), hp = 200 })
local carry = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(500, 200), damage = 130, aps = 1.0 })
return { foes = { dying, carry }, target = dying }
"""
    check = 'o.ability == "obsidian_destroyer_astral_imprisonment" and o.target == ctx.fight.target'
    top = rated_count(hx, "npc_dota_hero_obsidian_destroyer", scene, "fight", 1, check, level=12)
    low = rated_count(hx, "npc_dota_hero_obsidian_destroyer", scene, "fight", 0.05, check, level=12)
    assert top == 0 and low >= 15, (top, low)


def test_prison_isolates_their_carry(hx):
    o = think(hx, """
local dying = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0), hp = 300 })
local carry = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(500, 200), damage = 130, aps = 1.0 })
ctx = H.ctx(bot, { foes = { dying, carry }, s = 1, target = dying })
""")
    assert o and o["why"] == "prison isolate" and o["target"] == "npc_dota_hero_ursa", o


def test_eclipse_kills_a_low_mana_hero(hx):
    o = think(hx, """
bot:GetAbilityByName("obsidian_destroyer_astral_imprisonment")._cdLeft = 9
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(600, 0), hp = 500, mana = 50 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["ability"] == "obsidian_destroyer_sanity_eclipse", o


def test_objurgation_when_hit(hx):
    o = think(hx, """
bot._hitAgo = 0.3
bot._hp = 900
bot:GetAbilityByName("obsidian_destroyer_astral_imprisonment")._cdLeft = 9
bot:GetAbilityByName("obsidian_destroyer_sanity_eclipse")._cdLeft = 90
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(150, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["ability"] == "obsidian_destroyer_objurgation", o
