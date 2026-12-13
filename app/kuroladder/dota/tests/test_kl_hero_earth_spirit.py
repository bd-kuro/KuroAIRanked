"""Earth Spirit (kl/heroes/earth_spirit.lua): the kick toward the team (and the weak ES who kicks him back to his
own), stone then Rolling Boulder as one motion, Magnetize on two, the Petrify save, the escape roll."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

HERO = "npc_dota_hero_earth_spirit"
SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("%s", { team = RAD, loc = V(0, 0), level = %%(level)d })
""" % HERO
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, on = o.on, why = o.why, tname = o.target and (o.target._name or o.target.name) }
"""


def think(hx, body, sit="fight", level=12):
    return table(hx.lua_(SETUP % {"level": level} + body + RET % sit))


def test_kick_him_toward_the_team(hx):
    o = think(hx, """
bot:GetAbilityByName("earth_spirit_magnetize")._cdLeft = 60
local a = H.hero("npc_dota_hero_sven", { team = RAD, loc = V(900, 0) })
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(120, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1 })
""")
    assert o["ability"] == "earth_spirit_boulder_smash" and o["why"] == "kick to team", o


WRONG = """
bot:GetAbilityByName("earth_spirit_magnetize")._cdLeft = 60
bot:GetAbilityByName("earth_spirit_petrify")._cdLeft = 30
local a = H.hero("npc_dota_hero_sven", { team = RAD, loc = V(-900, 0) })
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(120, 0) })
"""


def test_weak_es_kicks_him_away_from_the_team(hx):
    scene = WRONG + "return { foes = { v }, allies = { a } }\n"
    low = rated_count(hx, HERO, scene, "fight", 0.05, 'o.ability == "earth_spirit_boulder_smash"', level=12)
    top = rated_count(hx, HERO, scene, "fight", 1, 'o.ability == "earth_spirit_boulder_smash"', level=12)
    assert low >= 5 and top == 0, (low, top)


def test_stone_then_roll(hx):
    src = SETUP % {"level": 12} + """
bot:GetAbilityByName("earth_spirit_magnetize")._cdLeft = 60
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1200, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local a = H.think(ctx, "fight")
ctx.mem.lastCast = { name = "earth_spirit_stone_caller", at = H.G.GameTime() }
local b = H.think(ctx, "fight")
return { a and a.ability, a and a.why, b and b.ability }
"""
    r = table(hx.lua_(src))
    assert r[1] == "earth_spirit_stone_caller" and r[2] == "stone for roll in" and r[3] == "earth_spirit_rolling_boulder", r


def test_magnetize_two(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(150, 0) })
local w = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(100, 200) })
ctx = H.ctx(bot, { foes = { v, w }, s = 1 })
""")
    assert o["ability"] == "earth_spirit_magnetize" and o["why"] == "magnetize 2", o


def test_petrify_saves_an_ally(hx):
    o = think(hx, """
bot:GetAbilityByName("earth_spirit_petrify")._hidden = false
local a = H.hero("npc_dota_hero_sniper", { team = RAD, loc = V(300, 0), hp = 120, maxHp = 1400 })
a._hitByHero = H.W.time
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(450, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1 })
""")
    assert o["ability"] == "earth_spirit_petrify" and o["tname"] == "npc_dota_hero_sniper", o


def test_roll_out(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o["ability"] == "earth_spirit_stone_caller" and o["why"] == "stone for roll out", o


def test_grip_save_without_scepter(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_sniper", { team = RAD, loc = V(500, 0), hp = 120, maxHp = 1400 })
a._hitByHero = H.W.time
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(650, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1 })
""")
    assert o["ability"] == "earth_spirit_geomagnetic_grip" and o["tname"] == "npc_dota_hero_sniper", o
