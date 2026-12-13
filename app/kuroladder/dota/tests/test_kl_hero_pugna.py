"""Pugna (kl/heroes/pugna.lua): Decrepify saves a team-mate from right-clickers, Decrepify -> Blast for a kill, Life
Drain only when nobody can cut it (a weak Pugna channels in front of them), Blast on a tower, Blast farm."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_pugna", { team = RAD, loc = V(0, 0), level = 10 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, target = o.target and (o.target.name or o.target._name) }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_decrepify_saves_from_a_right_clicker(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_crystal_maiden", { team = RAD, loc = V(400, 0), hp = 150, maxHp = 1000 })
a._hitByHero = H.W.time
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1 })
""")
    assert o and o["why"] == "decrepify save" and o["target"] == "npc_dota_hero_crystal_maiden", o


def test_decrepify_then_blast_for_the_kill(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0), hp = 300 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "decrepify for blast", o


def test_weak_pugna_drains_in_front_of_them(hx):
    scene = """
bot:GetAbilityByName("pugna_nether_blast")._cdLeft = 3
bot:GetAbilityByName("pugna_decrepify")._cdLeft = 3
bot:GetAbilityByName("pugna_nether_ward")._cdLeft = 30
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0), stunned = true })
local w = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(250, 0) })
return { foes = { v, w }, target = v }
"""
    top = rated_count(hx, "npc_dota_hero_pugna", scene, "fight", 1, 'o.ability == "pugna_life_drain"', level=12)
    low = rated_count(hx, "npc_dota_hero_pugna", scene, "fight", 0.05, 'o.ability == "pugna_life_drain"', level=12)
    assert top == 0 and low >= 15, (top, low)


def test_blast_the_tower(hx):
    o = think(hx, """
local tw = H.creep(DIRE, V(500, 0))
ctx = H.ctx(bot, { foes = {}, s = 1 })
for k in pairs(ctx.creeps.enemy) do ctx.creeps.enemy[k] = nil end
ctx.towers = { enemy = tw }
""", sit="push")
    assert o and o["why"] == "blast tower", o


def test_blast_farms_a_wave(hx):
    o = think(hx, """
H.creep(DIRE, V(500, 0)) H.creep(DIRE, V(550, 80)) H.creep(DIRE, V(480, -70))
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="farm")
    assert o and o["ability"] == "pugna_nether_blast", o
