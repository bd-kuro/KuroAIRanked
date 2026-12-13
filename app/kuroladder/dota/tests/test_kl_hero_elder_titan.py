"""Elder Titan (kl/heroes/elder_titan.lua): the Spirit sent in before the stomp, Echo Stomp counting both areas (held
for its 1.7 s cast), Earth Splitter only on sleepers / held heroes (the weak Titan splits free movers)."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

HERO = "npc_dota_hero_elder_titan"
SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("%s", { team = RAD, loc = V(0, 0), level = %%(level)d })
""" % HERO
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, on = o.on, why = o.why, hold = o.hold }
"""


def think(hx, body, sit="fight", level=12):
    return table(hx.lua_(SETUP % {"level": level} + body + RET % sit))


def test_spirit_first(hx):
    o = think(hx, """
bot:GetAbilityByName("elder_titan_earth_splitter")._cdLeft = 60
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(800, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o["ability"] == "elder_titan_ancestral_spirit" and o["why"] == "spirit in 1", o


def test_stomp_counts_the_spirits_area(hx):
    o = think(hx, """
bot:GetAbilityByName("elder_titan_earth_splitter")._cdLeft = 60
bot:GetAbilityByName("elder_titan_ancestral_spirit")._cdLeft = 10
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(200, 0) })
local w = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(1000, 0) })
ctx = H.ctx(bot, { foes = { v, w }, s = 1 })
local L = H.G.require("bots/kl/heroes/hlib")
L.Mem(ctx).spirit = { from = V(0, 0), to = V(1000, 0), at = H.G.GameTime() - 2 }
""")
    assert o["ability"] == "elder_titan_echo_stomp" and o["why"] == "echo stomp 2" and o["hold"] > 1.5, o


def test_splitter_on_sleepers(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
local w = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(900, 30) })
ctx = H.ctx(bot, { foes = { v, w }, s = 1 })
local L = H.G.require("bots/kl/heroes/hlib")
L.Mem(ctx).sleepTill = H.G.GameTime() + 3.5
""")
    assert o["ability"] == "elder_titan_earth_splitter" and o["why"] == "earth splitter 2", o


def test_weak_titan_splits_free_movers(hx):
    scene = """
bot:GetAbilityByName("elder_titan_echo_stomp")._cdLeft = 10
bot:GetAbilityByName("elder_titan_ancestral_spirit")._cdLeft = 10
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
local w = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(900, 30) })
return { foes = { v, w } }
"""
    low = rated_count(hx, HERO, scene, "fight", 0.05, 'o.ability == "elder_titan_earth_splitter"', level=12)
    top = rated_count(hx, HERO, scene, "fight", 1, 'o.ability == "elder_titan_earth_splitter"', level=12)
    assert low >= 5 and top == 0, (low, top)


def test_stomp_a_channel(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_crystal_maiden", { team = DIRE, loc = V(300, 0), channeling = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o["ability"] == "elder_titan_echo_stomp" and o["why"] == "stomp channel", o
