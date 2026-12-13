"""Witch Doctor (kl/heroes/witch_doctor.lua): Voodoo Restoration on and off, Cask bounce reading (heroes together,
the lane hero with one creep, not into a wave at the top), Maledict on a clump, Death Ward from safety."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_witch_doctor", { team = RAD, loc = V(0, 0), level = %(level)d })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, on = o.on, why = o.why, tname = o.target and (o.target._name or o.target.name) }
"""


def think(hx, body, sit="fight", level=12):
    return table(hx.lua_(SETUP % {"level": level} + body + RET % sit))


def test_voodoo_on_for_a_hurt_team_mate_and_off_after(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_juggernaut", { team = RAD, loc = V(300, 0), hp = 500, maxHp = 1500 })
local e = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(900, 0) })
ctx = H.ctx(bot, { foes = { e }, allies = { a }, s = 1 })
""")
    assert o and o["ability"] == "witch_doctor_voodoo_restoration" and o["why"].startswith("voodoo on"), o
    o2 = think(hx, """
bot:GetAbilityByName("witch_doctor_voodoo_restoration")._toggle = true
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="farm")
    assert o2 and o2["why"] == "voodoo off", o2


def test_cask_picks_the_hero_with_a_friend_next_to_him(hx):
    o = think(hx, """
bot:GetAbilityByName("witch_doctor_voodoo_restoration")._lvl = 0
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, -300) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(300, 500) })
local c = H.hero("npc_dota_hero_sniper", { team = DIRE, loc = V(600, 650) })
ctx = H.ctx(bot, { foes = { a, b, c }, s = 1, target = a })
""")
    assert o and o["ability"] == "witch_doctor_paralyzing_cask" and o["tname"] in ("npc_dota_hero_lion", "npc_dota_hero_sniper"), o


def test_lane_cask_with_one_creep_by_the_hero(hx):
    o = think(hx, """
bot:GetAbilityByName("witch_doctor_voodoo_restoration")._lvl = 0
H.creep(DIRE, V(650, 100), 400)
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(550, 0) })
ctx = H.ctx(bot, { foes = { a }, s = 1 })
""", sit="lane")
    assert o and o["ability"] == "witch_doctor_paralyzing_cask", o


def test_no_cask_into_a_wave_at_the_top(hx):
    scene = """
bot:GetAbilityByName("witch_doctor_voodoo_restoration")._lvl = 0
for i = 1, 5 do H.creep(DIRE, V(500 + i * 40, 80 - i * 30), 400) end
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(550, 0) })
return { foes = { a } }
"""
    top = rated_count(hx, "npc_dota_hero_witch_doctor", scene, "lane", 1, 'o.ability == "witch_doctor_paralyzing_cask"', level=12)
    low = rated_count(hx, "npc_dota_hero_witch_doctor", scene, "lane", 0.05, 'o.ability == "witch_doctor_paralyzing_cask"', level=12)
    assert top == 0 and low >= 5, (top, low)


def test_maledict_on_two(hx):
    o = think(hx, """
bot:GetAbilityByName("witch_doctor_voodoo_restoration")._lvl = 0
bot:GetAbilityByName("witch_doctor_paralyzing_cask")._cdLeft = 9
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(600, 100) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o and o["ability"] == "witch_doctor_maledict" and o["why"] == "maledict 2", o


def test_death_ward_from_the_back_not_with_them_on_him(hx):
    o = think(hx, """
bot:GetAbilityByName("witch_doctor_voodoo_restoration")._lvl = 0
bot:GetAbilityByName("witch_doctor_paralyzing_cask")._cdLeft = 9
bot:GetAbilityByName("witch_doctor_maledict")._cdLeft = 9
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(800, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(900, 200) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o and o["ability"] == "witch_doctor_death_ward", o
    o2 = think(hx, """
bot:GetAbilityByName("witch_doctor_voodoo_restoration")._lvl = 0
bot:GetAbilityByName("witch_doctor_paralyzing_cask")._cdLeft = 9
bot:GetAbilityByName("witch_doctor_maledict")._cdLeft = 9
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(300, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(400, 200) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1, fight = { them = { n = 2, lock = 3, hp = 2000, dps = 100, burst = 300 } } })
""")
    assert o2 is None or o2["ability"] != "witch_doctor_death_ward", o2
