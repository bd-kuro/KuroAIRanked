"""Viper (kl/heroes/viper.lua): Viper Strike on the focus / a chaser, Nethertoxin on two or a hero in his wave,
Poison Attack harass and in fights, Nose Dive chase; weak ones strike a full-hp support."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_viper", { team = RAD, loc = V(0, 0), level = 12 })
local function cd(n, s) local a = bot:GetAbilityByName(n) if a then a._cdLeft = s end end
"""


def run(hx, body):
    return table(hx.lua_(SETUP + body))


def test_strike_on_a_chaser_and_on_the_focus(hx):
    r = run(hx, """
bot._hp = 500
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(300, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o = H.think(ctx, "retreat")
local w = H.hero("npc_dota_hero_juggernaut", { team = DIRE, loc = V(600, 0), pos = 1 })
bot._hp = 1500
local ctx2 = H.ctx(bot, { foes = { w }, s = 1 })
ctx2.foes[1].pos = 1
local o2 = H.think(ctx2, "fight")
return { a = o and o.why, b = o2 and o2.why }
""")
    assert r == {"a": "strike chaser", "b": "viper strike"}, r


def test_toxin_on_two_heroes_then_poison(hx):
    r = run(hx, """
cd("viper_viper_strike", 30)
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(700, 150) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
local o = H.think(ctx, "fight")
cd("viper_nethertoxin", 10)
local ctx2 = H.ctx(bot, { foes = { a, b }, s = 1 })
local o2 = H.think(ctx2, "fight")
return { a = o and o.why, b = o2 and o2.why, att = o2 and o2.attack }
""")
    assert r["a"] == "toxin 2" and r["b"] == "poison" and r["att"] is True, r


def test_lane_poison_harass_and_toxin_in_the_wave(hx):
    r = run(hx, """
cd("viper_viper_strike", 30)
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
for i = 1, 3 do H.creep(DIRE, V(520 + 30 * i, 40 * i), 400) end
ctx = H.ctx(bot, { foes = { v }, s = 1 })
ctx.fight.shouldFight = false
local o = H.think(ctx, "lane")
cd("viper_nethertoxin", 10)
local ctx2 = H.ctx(bot, { foes = { v }, s = 1 })
ctx2.fight.shouldFight = false
local o2 = H.think(ctx2, "lane")
return { a = o and o.why, b = o2 and o2.why }
""")
    assert r == {"a": "toxin harass", "b": "poison harass"}, r


def test_weak_viper_strikes_a_full_hp_support(hx):
    scene = """
bot:GetAbilityByName("viper_nethertoxin")._cdLeft = 10
local v = H.hero("npc_dota_hero_crystal_maiden", { team = DIRE, loc = V(500, 0) })
v._pos = 5
local o = { foes = { v } }
return o
"""
    check = 'o.ability == "viper_viper_strike"'
    top = rated_count(hx, "npc_dota_hero_viper", scene, "fight", 1, check, level=12)
    low = rated_count(hx, "npc_dota_hero_viper", scene, "fight", 0.05, check, level=12)
    assert top == 0 and low >= 8, (top, low)
