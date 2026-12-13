"""Brewmaster (kl/heroes/brewmaster.lua): Primal Split to dodge death and to open on two (the weak Brew splits on one),
Cinder Brew then Clap, Clap farming, and the brewlings' orders (H.Minion): Storm cyclones their core, Earth boulders
a channel, Void pulses."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

HERO = "npc_dota_hero_brewmaster"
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


def test_split_dodges_death(hx):
    o = think(hx, """
bot._hp = 200 bot._hitAgo = 0.4
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(150, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o["ability"] == "brewmaster_primal_split" and o["why"] == "split dodge", o


def test_split_opens_on_two(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0) })
local w = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(500, 200) })
ctx = H.ctx(bot, { foes = { v, w }, s = 1 })
""")
    assert o["ability"] == "brewmaster_primal_split" and o["why"] == "primal split", o


def test_weak_brew_splits_on_one(hx):
    scene = """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(250, 0) })
return { foes = { v } }
"""
    low = rated_count(hx, HERO, scene, "fight", 0.05, 'o.ability == "brewmaster_primal_split"', level=12)
    top = rated_count(hx, HERO, scene, "fight", 1, 'o.ability == "brewmaster_primal_split"', level=12)
    assert low >= 5 and top == 0, (low, top)


def test_brew_then_clap(hx):
    src = SETUP % {"level": 12} + """
bot:GetAbilityByName("brewmaster_primal_split")._cdLeft = 60
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(250, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local a = H.think(ctx, "fight")
bot:GetAbilityByName("brewmaster_cinder_brew")._cdLeft = 10
ctx.mem.lastCast = { name = "brewmaster_cinder_brew", at = H.G.GameTime() }
local b = H.think(ctx, "fight")
return { a and a.ability, b and b.ability }
"""
    r = table(hx.lua_(src))
    assert r[1] == "brewmaster_cinder_brew" and r[2] == "brewmaster_thunder_clap", r


def test_clap_farm(hx):
    o = think(hx, """
H.neutral(V(200, 0), 400) H.neutral(V(250, 80), 400) H.neutral(V(220, -80), 400)
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="farm")
    assert o["ability"] == "brewmaster_thunder_clap", o


def test_brewlings(hx):
    src = SETUP % {"level": 12} + """
local function brewling(name, abil)
  local u = H.hero(name, { team = RAD, loc = V(100, 0), level = 12 })
  u._abilities.byName[abil] = H.newAb(u, abil, 1, 0, false)
  return u
end
local storm = brewling("npc_dota_brewmaster_storm_1", "brewmaster_storm_cyclone")
local earth = brewling("npc_dota_brewmaster_earth_1", "brewmaster_earth_hurl_boulder")
local void = brewling("npc_dota_brewmaster_void_1", "brewmaster_void_astral_pulse")
local v = H.hero("npc_dota_hero_juggernaut", { team = DIRE, loc = V(400, 0), damage = 160 })
v._pos = 1
local w = H.hero("npc_dota_hero_crystal_maiden", { team = DIRE, loc = V(500, 200), channeling = true })
ctx = H.ctx(bot, { foes = { v, w }, s = 1 })
local a = ctx.hero.Minion(ctx, storm)
local b = ctx.hero.Minion(ctx, earth)
local c = ctx.hero.Minion(ctx, void)
return { a.ability, a.target._name, b.ability, b.target._name, c.ability }
"""
    r = table(hx.lua_(src))
    assert r[1] == "brewmaster_storm_cyclone" and r[2] == "npc_dota_hero_juggernaut", r
    assert r[3] == "brewmaster_earth_hurl_boulder" and r[4] == "npc_dota_hero_crystal_maiden", r
    assert r[5] == "brewmaster_void_astral_pulse", r
