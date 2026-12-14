"""Doom (kl/heroes/doom_bringer.lua): Doom on the hero who decides the fight (weak Dooms take the nearest), Devour on
the biggest creep, Infernal Blade on channels and heroes, Scorched Earth in fights / out / on camps."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_doom_bringer", { team = RAD, loc = V(0, 0), level = 12, damage = 90 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, target = o.target and o.target._name, thp = o.target and o.target._maxHp }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


CORE_SCENE = """
local sup = H.hero("npc_dota_hero_crystal_maiden", { team = DIRE, loc = V(300, 0), damage = 45, aps = 1.7 })
local core = H.hero("npc_dota_hero_juggernaut", { team = DIRE, loc = V(650, 150), damage = 150, aps = 0.9 })
"""


def test_doom_on_the_core_not_the_support(hx):
    o = think(hx, CORE_SCENE + """
ctx = H.ctx(bot, { foes = { sup, core }, s = 1 })
""")
    assert o and o["ability"] == "doom_bringer_doom" and o["target"] == "npc_dota_hero_juggernaut", o


def test_weak_dooms_doom_the_nearest(hx):
    scene = CORE_SCENE + "return { foes = { sup, core } }"
    check = 'o.ability == "doom_bringer_doom" and o.target._name == "npc_dota_hero_crystal_maiden"'
    top = rated_count(hx, "npc_dota_hero_doom_bringer", scene, "fight", 1, check, level=12)
    low = rated_count(hx, "npc_dota_hero_doom_bringer", scene, "fight", 0.05, check, level=12)
    assert top == 0 and low >= 30, (top, low)


def test_devour_the_biggest_creep(hx):
    o = think(hx, """
local small = H.neutral(V(150, 0), 300) small._maxHp = 300
local big = H.neutral(V(200, 100), 900) big._maxHp = 900
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="farm")
    assert o and o["ability"] == "doom_bringer_devour" and o["thp"] == 900, o


def test_blade_on_a_channel(hx):
    o = think(hx, """
bot:GetAbilityByName("doom_bringer_doom")._cdLeft = 60
local v = H.hero("npc_dota_hero_witch_doctor", { team = DIRE, loc = V(150, 0), channeling = true })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""")
    assert o and o["why"] == "blade channel", o


def test_scorch_out_and_in(hx):
    o = think(hx, """
bot._hp = 600
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o and o["why"] == "scorch out", o
    o2 = think(hx, """
bot:GetAbilityByName("doom_bringer_doom")._cdLeft = 60
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(600, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o2 and o2["why"] == "scorch fight", o2
