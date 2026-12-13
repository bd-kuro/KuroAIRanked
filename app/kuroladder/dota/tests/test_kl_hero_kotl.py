"""Keeper of the Light (kl/heroes/keeper_of_the_light.lua): Illuminate charged as long as nobody reaches him (weak
Keepers channel with a hero on them), Blinding Light peels a diver off a team-mate, Chakra Magic on the dry core."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_keeper_of_the_light", { team = RAD, loc = V(0, 0), level = 12, damage = 50 })
bot:GetAbilityByName("keeper_of_the_light_spirit_form")._cdLeft = 60
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, hold = o.hold, target = o.target and (o.target._name or o.target.name) }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_illuminate_full_charge_from_safety(hx):
    o = think(hx, """
bot:GetAbilityByName("keeper_of_the_light_chakra_magic")._cdLeft = 10
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["ability"] == "keeper_of_the_light_illuminate" and o["hold"] >= 2, o


def test_weak_keepers_channel_with_a_hero_on_them(hx):
    scene = """
bot:GetAbilityByName("keeper_of_the_light_chakra_magic")._cdLeft = 10
bot:GetAbilityByName("keeper_of_the_light_blinding_light")._cdLeft = 10
bot:GetAbilityByName("keeper_of_the_light_spirit_form")._cdLeft = 60
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(250, 0) })
return { foes = { v } }
"""
    check = 'o.ability == "keeper_of_the_light_illuminate"'
    top = rated_count(hx, "npc_dota_hero_keeper_of_the_light", scene, "fight", 1, check, level=12)
    low = rated_count(hx, "npc_dota_hero_keeper_of_the_light", scene, "fight", 0.05, check, level=12)
    assert top == 0 and low >= 10, (top, low)


def test_blind_peels_a_diver(hx):
    o = think(hx, """
local ally = H.hero("npc_dota_hero_crystal_maiden", { team = RAD, loc = V(400, 200), hp = 200, maxHp = 1000 })
ally._hitByHero = H.W.time
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(500, 250) })
ctx = H.ctx(bot, { foes = { v }, allies = { ally }, s = 1 })
""")
    assert o and o["why"] == "blind peel", o


def test_chakra_on_the_dry_core(hx):
    o = think(hx, """
local core = H.hero("npc_dota_hero_sven", { team = RAD, loc = V(400, 0), mana = 100, maxMana = 800 })
core._pos = 1
ctx = H.ctx(bot, { foes = {}, allies = { core }, s = 1 })
""", sit="lane")
    assert o and o["ability"] == "keeper_of_the_light_chakra_magic" and o["target"] == "npc_dota_hero_sven", o
