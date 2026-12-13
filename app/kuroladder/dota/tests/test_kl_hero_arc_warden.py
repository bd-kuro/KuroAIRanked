"""Arc Warden (kl/heroes/arc_warden.lua): Flux only on a lone hero (a weak Arc fluxes one in his wave), Magnetic Field
over the team against right-clickers, Spark Wraith on a held hero, Wraith farm."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_arc_warden", { team = RAD, loc = V(0, 0), level = 10 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_flux_a_lone_hero(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["ability"] == "arc_warden_flux", o


def test_weak_arc_fluxes_a_hero_in_his_wave(hx):
    scene = """
bot:GetAbilityByName("arc_warden_magnetic_field")._cdLeft = 9
bot:GetAbilityByName("arc_warden_spark_wraith")._cdLeft = 3
bot:GetAbilityByName("arc_warden_tempest_double")._cdLeft = 30
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
H.creep(DIRE, V(650, 60)) H.creep(DIRE, V(560, -60))
return { foes = { v } }
"""
    top = rated_count(hx, "npc_dota_hero_arc_warden", scene, "fight", 1, 'o.ability == "arc_warden_flux"')
    low = rated_count(hx, "npc_dota_hero_arc_warden", scene, "fight", 0.05, 'o.ability == "arc_warden_flux"')
    assert top == 0 and low >= 15, (top, low)


def test_field_against_right_clickers(hx):
    o = think(hx, """
bot._hitAgo = 0.5
bot:GetAbilityByName("arc_warden_flux")._cdLeft = 9
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(150, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["ability"] == "arc_warden_magnetic_field", o


def test_wraith_on_a_held_hero_in_lane(hx):
    o = think(hx, """
bot:GetAbilityByName("arc_warden_flux")._cdLeft = 9
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(900, 0), stunned = true })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="lane")
    assert o and o["ability"] == "arc_warden_spark_wraith", o


def test_wraith_farms_a_camp(hx):
    o = think(hx, """
H.neutral(V(800, 0)) H.neutral(V(850, 80)) H.neutral(V(780, -70))
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="farm")
    assert o and o["ability"] == "arc_warden_spark_wraith", o
