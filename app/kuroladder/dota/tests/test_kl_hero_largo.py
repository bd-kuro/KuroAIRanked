"""Largo (kl/heroes/largo.lua): Rhapsody on for the fight and off after, the song on the beat (Fight Song, Double
Time to run; the weak Largo heals at full hp), the Lick save, Lick pulling a runner, Frogstomp on a channel."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

HERO = "npc_dota_hero_largo"
SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("%s", { team = RAD, loc = V(0, 0), level = %%(level)d })
for _, n in ipairs({ "largo_song_fight_song", "largo_song_double_time", "largo_song_good_vibrations" }) do
  local a = bot:GetAbilityByName(n) if a then a._hidden = false a._lvl = 1 end
end
""" % HERO
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, on = o.on, why = o.why, tname = o.target and (o.target._name or o.target.name) }
"""
SING = """
bot:GetAbilityByName("largo_amphibian_rhapsody")._toggle = true
local L = H.G.require("bots/kl/heroes/hlib")
"""


def think(hx, body, sit="fight", level=12):
    return table(hx.lua_(SETUP % {"level": level} + body + RET % sit))


def test_rhapsody_on_for_the_fight(hx):
    o = think(hx, """
bot:GetAbilityByName("largo_catchy_lick")._cdLeft = 5
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o["ability"] == "largo_amphibian_rhapsody" and o["why"] == "rhapsody on", o


def test_fight_song_on_the_beat(hx):
    o = think(hx, SING + """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
L.Mem(ctx).songAt = H.G.GameTime() - 1.0
""")
    assert o["ability"] == "largo_song_fight_song", o


def test_no_song_off_the_beat(hx):
    o = think(hx, SING + """
bot:GetAbilityByName("largo_catchy_lick")._cdLeft = 5
bot:GetAbilityByName("largo_frogstomp")._cdLeft = 5
bot:GetAbilityByName("largo_croak_of_genius")._cdLeft = 5
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
L.Mem(ctx).songAt = H.G.GameTime() - 0.5
""")
    assert o is None or not o["ability"].startswith("largo_song"), o


def test_double_time_to_run(hx):
    o = think(hx, SING + """
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
L.Mem(ctx).songAt = H.G.GameTime() - 1.0
""", sit="retreat")
    assert o["ability"] == "largo_song_double_time", o


def test_weak_largo_heals_at_full_hp(hx):
    scene = SING + """
for _, n in ipairs({ "largo_song_fight_song", "largo_song_double_time", "largo_song_good_vibrations" }) do
  local a = bot:GetAbilityByName(n) if a then a._hidden = false a._lvl = 1 end
end
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
L.Mem({ mem = H.G.require("bots/kl/util").mem(bot) }).songAt = H.G.GameTime() - 2.0
return { foes = { v } }
"""
    low = rated_count(hx, HERO, scene, "fight", 0.05, 'o.ability == "largo_song_good_vibrations"', level=12)
    top = rated_count(hx, HERO, scene, "fight", 1, 'o.ability == "largo_song_good_vibrations"', level=12)
    assert low >= 5 and top == 0, (low, top)


def test_lick_saves_an_ally(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_sniper", { team = RAD, loc = V(500, 0), hp = 120, maxHp = 1400 })
a._hitByHero = H.W.time
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(650, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1 })
""")
    assert o["ability"] == "largo_catchy_lick" and o["tname"] == "npc_dota_hero_sniper", o


def test_stomp_a_channel(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_crystal_maiden", { team = DIRE, loc = V(600, 0), channeling = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o["ability"] == "largo_frogstomp" and o["why"] == "stomp channel", o
