"""Lifestealer (kl/heroes/life_stealer.lua): Rage when rooted / bursted (weak ones press it early), Open Wounds on
the fight target, Infest out into a creep away from them, Consume when it kills."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_life_stealer", { team = RAD, loc = V(0, 0), level = 12, damage = 100 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_rage_when_rooted_not_early_at_the_top(hx):
    o = think(hx, """
bot._rooted = true
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "rage", o
    scene = """
bot:GetAbilityByName("life_stealer_open_wounds")._cdLeft = 9
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0) })
return { foes = { v } }
"""
    top = rated_count(hx, "npc_dota_hero_life_stealer", scene, "fight", 1, 'o.ability == "life_stealer_rage"', level=12)
    low = rated_count(hx, "npc_dota_hero_life_stealer", scene, "fight", 0.05, 'o.ability == "life_stealer_rage"', level=12)
    assert top == 0 and low >= 12, (top, low)


def test_open_wounds_on_the_target(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "open wounds", o


def test_infest_out_into_a_creep_away(hx):
    o = think(hx, """
bot._hp = 300 bot._hitAgo = 0.5
bot:GetAbilityByName("life_stealer_rage")._cdLeft = 9
H.creep(RAD, V(-300, 0))
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(250, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o and o["why"] == "infest out", o


def test_consume_when_it_kills(hx):
    o = think(hx, """
local c = bot:GetAbilityByName("life_stealer_consume")
c._hidden = false c._lvl = 1
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(300, 0), hp = 200, maxHp = 1200 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "consume kill", o
