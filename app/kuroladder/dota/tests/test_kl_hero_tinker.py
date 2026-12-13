"""Tinker (kl/heroes/tinker.lua): Laser blinds the right-clicker on a team-mate (weak Tinkers laser the nearest),
Laser kills, Rearm only where he can channel, March -> Rearm -> March on a camp, Keen Teleport home."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_tinker", { team = RAD, loc = V(0, 0), level = 12, damage = 60 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, target = o.target and (o.target._name or o.target.name) }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


BLIND = """
local ally = H.hero("npc_dota_hero_sven", { team = RAD, loc = V(500, 300) })
local caster = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(350, 0), damage = 45, aps = 1.7 })
local carry = H.hero("npc_dota_hero_juggernaut", { team = DIRE, loc = V(470, 330), damage = 150, aps = 0.9 })
"""


def test_laser_blinds_the_carry_on_a_team_mate(hx):
    o = think(hx, BLIND + "ctx = H.ctx(bot, { foes = { caster, carry }, allies = { ally }, s = 1 })")
    assert o and o["ability"] == "tinker_laser" and o["target"] == "npc_dota_hero_juggernaut", o


def test_weak_tinkers_laser_the_nearest(hx):
    scene = BLIND + "return { foes = { caster, carry }, allies = { ally } }"
    check = 'o.ability == "tinker_laser" and o.target._name == "npc_dota_hero_lion"'
    top = rated_count(hx, "npc_dota_hero_tinker", scene, "fight", 1, check, level=12)
    low = rated_count(hx, "npc_dota_hero_tinker", scene, "fight", 0.05, check, level=12)
    assert top == 0 and low >= 25, (top, low)


def test_rearm_only_where_he_can_channel(hx):
    safe = think(hx, """
bot:GetAbilityByName("tinker_laser")._cdLeft = 14
bot:GetAbilityByName("tinker_deploy_turrets")._cdLeft = 14
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert safe and safe["why"] == "rearm", safe
    close = think(hx, """
bot:GetAbilityByName("tinker_laser")._cdLeft = 14
bot:GetAbilityByName("tinker_deploy_turrets")._cdLeft = 14
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(250, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert close is None or close["ability"] != "tinker_rearm", close


def test_march_then_rearm_on_a_camp(hx):
    o = think(hx, """
for i = 1, 4 do H.neutral(V(500 + i * 40, i * 30)) end
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="farm")
    assert o and o["ability"] == "tinker_march_of_the_machines", o
    o2 = think(hx, """
bot:GetAbilityByName("tinker_march_of_the_machines")._cdLeft = 25
bot:GetAbilityByName("tinker_deploy_turrets")._cdLeft = 15
for i = 1, 4 do H.neutral(V(500 + i * 40, i * 30)) end
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="farm")
    assert o2 and o2["why"] == "rearm farm", o2


def test_laser_kill_and_keen_home(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0), hp = 150 })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o and o["why"] == "laser kill", o
    o2 = think(hx, """
bot._hp = 300
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="retreat")
    assert o2 and o2["why"] == "keen home", o2
