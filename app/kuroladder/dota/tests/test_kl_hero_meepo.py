"""Meepo (kl/heroes/meepo.lua): one module per clone; nets chained across clones (the weak Meepo stacks them), the
poof onto the clone at the held target, Dig on the dying clone, the poof escape to a far clone, poof farming."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

HERO = "npc_dota_hero_meepo"
SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("%s", { team = RAD, loc = V(0, 0), level = %%(level)d, pid = 0 })
H.G.GetUnitList = function() return H.clones or {} end
H.clones = {}
H.G.require("bots/kl/heroes/meepo").Shared({ pid = 0 }).rootTill = {}
""" % HERO
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, on = o.on, why = o.why, tname = o.target and (o.target._name or o.target.name),
  tx = o.target and o.target._loc and o.target._loc.x }
"""


def think(hx, body, sit="fight", level=12):
    return table(hx.lua_(SETUP % {"level": level} + body + RET % sit))


def test_net_when_nothing_holds_him(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o["ability"] == "meepo_earthbind" and o["why"] == "net", o


CHAIN = """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 0) })
local c = H.hero("npc_dota_hero_meepo", { team = RAD, loc = V(650, 100), pid = 0 })
H.clones = { c, bot }
H.G.require("bots/kl/heroes/meepo").Shared({ pid = 0 }).rootTill[v._pid] = H.G.GameTime() + 1.8
"""


def test_poof_onto_the_clone_at_the_netted_hero(hx):
    o = think(hx, CHAIN + "ctx = H.ctx(bot, { foes = { v }, s = 1 })\n")
    assert o["ability"] == "meepo_poof" and o["why"] == "poof in" and o["tx"] == 650, o


def test_weak_meepo_stacks_nets(hx):
    scene = """
H.G.GetUnitList = function() return H.clones end
local M = H.G.require("bots/kl/heroes/meepo")
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 0) })
local c = H.hero("npc_dota_hero_meepo", { team = RAD, loc = V(650, 100), pid = bot._pid })
H.clones = { c, bot }
M.Shared({ pid = bot._pid }).rootTill = { [v._pid] = H.G.GameTime() + 1.8 }
M.Shared({ pid = bot._pid }).netAt = {}
return { foes = { v } }
"""
    low = rated_count(hx, HERO, scene, "fight", 0.05, 'o.why == "net stack"', level=12)
    top = rated_count(hx, HERO, scene, "fight", 1, 'o.why == "net stack"', level=12)
    assert low >= 5 and top == 0, (low, top)


def test_dig_when_dying(hx):
    o = think(hx, """
bot:GetAbilityByName("meepo_petrify")._hidden = false
bot._hp = 200
bot._hitAgo = 0.3
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(150, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o["ability"] == "meepo_petrify", o


def test_poof_out_to_a_far_clone(hx):
    o = think(hx, """
local c = H.hero("npc_dota_hero_meepo", { team = RAD, loc = V(-3000, -500), pid = 0 })
H.clones = { c }
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(600, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o["ability"] == "meepo_poof" and o["why"] == "poof out", o


def test_poof_farm(hx):
    o = think(hx, """
H.neutral(V(200, 0), 400) H.neutral(V(250, 80), 400) H.neutral(V(220, -80), 400)
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="farm")
    assert o["ability"] == "meepo_poof" and o["why"].startswith("poof farm"), o


PROPOSE = """
local c = H.hero("npc_dota_hero_meepo", { team = RAD, loc = V(-2500, 800), pid = 0, hp = %(chp)d, maxHp = 1000 })
local v = H.hero("npc_dota_hero_juggernaut", { team = DIRE, loc = V(-2300, 800) })
H.clones = { c, bot }
ctx = H.ctx(bot, { foes = {}, s = %(s)s, perfect = %(perfect)s })
-- the enemy on the far clone is in the team's view (shared vision), not on the main's screen
local e = H.E(v)
ctx.view[e.pid] = e
%(extra)s
local out = {}
ctx.hero.Propose(ctx, out)
local r = out[1]
return r and { kind = r.kind, urgent = r.urgent, why = r.why } or { kind = "none" }
"""


def propose(hx, chp, s=1, extra=""):
    return table(hx.lua_(SETUP % {"level": 12} + PROPOSE % {"chp": chp, "s": repr(float(s)), "perfect": "true" if s >= 1 else "false",
                                                           "extra": extra}))


def test_main_leaves_when_a_far_clone_is_low_with_an_enemy_on_it(hx):
    o = propose(hx, 220)
    assert o["kind"] == "retreat" and o["urgent"] is True and "clone at 22%" in o["why"], o


def test_main_stays_while_every_clone_is_healthy_or_alone(hx):
    assert propose(hx, 800)["kind"] == "none"
    # low but nobody on it: it walks home by itself, the main keeps playing
    assert propose(hx, 220, extra="for k in pairs(ctx.view) do ctx.view[k] = nil end")["kind"] == "none"
    # a clone does not propose it (minion/sub.lua decides for clones)
    assert propose(hx, 220, extra="bot.klKind = 'clone'")["kind"] == "none"


def test_weak_meepo_notices_the_low_clone_later(hx):
    # at 22% the top player leaves; most low-rated ones only once it is under ~15%
    n = hx.lua_("""
local n = 0
for i = 1, 40 do
""" + (SETUP % {"level": 12}).replace("H.reset()", "H.reset()") + """
bot.klRng = { s = 1000 + i * 7919 }
""" + PROPOSE.replace("return r and", "if r ~= nil then n = n + 1 end --") % {"chp": 220, "s": "0.05", "perfect": "false", "extra": ""} + """
end
return n
""")
    assert n < 20, n
