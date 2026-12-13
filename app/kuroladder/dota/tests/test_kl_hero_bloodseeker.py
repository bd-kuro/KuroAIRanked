"""Bloodseeker (kl/heroes/bloodseeker.lua): Blood Rite only where it lands on the hero (a weak Bloodseeker drops it at
a walking hero's feet), Rupture on the runner not a held hero, Bloodrage on himself, Rite on a camp."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_bloodseeker", { team = RAD, loc = V(0, 0), level = 10 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_rite_on_a_held_hero(hx):
    o = think(hx, """
bot:GetAbilityByName("bloodseeker_rupture")._cdLeft = 50
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(900, 0), stunned = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["ability"] == "bloodseeker_blood_bath", o


def test_weak_bloodseeker_rites_a_walking_hero(hx):
    scene = """
bot:GetAbilityByName("bloodseeker_rupture")._cdLeft = 50
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(900, 0), vel = H.V(300, 0), steady = 0.5 })
v._vel = H.V(300, 0)
return { foes = { v } }
"""
    top = rated_count(hx, "npc_dota_hero_bloodseeker", scene, "fight", 1, 'o.ability == "bloodseeker_blood_bath"')
    low = rated_count(hx, "npc_dota_hero_bloodseeker", scene, "fight", 0.05, 'o.ability == "bloodseeker_blood_bath"')
    assert top == 0 and low >= 15, (top, low)


def test_rupture_the_runner_not_the_held(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["ability"] == "bloodseeker_rupture", o
    o2 = think(hx, """
bot:GetAbilityByName("bloodseeker_blood_bath")._cdLeft = 9
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0), stunned = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o2 is None or o2["ability"] != "bloodseeker_rupture", o2


def test_bloodrage_before_the_camp(hx):
    o = think(hx, """
bot:GetAbilityByName("bloodseeker_blood_bath")._cdLeft = 9
H.neutral(V(150, 0))
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="farm")
    assert o and o["ability"] == "bloodseeker_bloodrage", o


def test_rite_farms_a_camp(hx):
    o = think(hx, """
H.neutral(V(800, 0)) H.neutral(V(850, 80)) H.neutral(V(780, -70))
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="farm")
    assert o and o["ability"] == "bloodseeker_blood_bath", o
