"""Lone Druid and the Spirit Bear (kl/heroes/lone_druid.lua, lone_druid_bear.lua): the bear kept summoned, Roar only
when divers are on him (the weak Druid roars them away in a fight he wins), Entangle the focus, the bear's orders
through H.Minion (Fetch / hit the focus inside the leash, Return when lost), and the bear as its own bot (Return,
the leash walk)."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

HERO = "npc_dota_hero_lone_druid"
SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("%s", { team = RAD, loc = V(0, 0), level = %%(level)d, pid = 0 })
H.G.GetUnitList = function() return H.owned or {} end
H.owned = {}
local function makeBear(x, y)
  local b = H.hero("npc_dota_hero_lone_druid_bear", { team = RAD, loc = V(x, y), level = 12, pid = 0 })
  b.GetPlayerOwnerID = function() return 0 end
  for i, n in ipairs({ "lone_druid_spirit_bear_return", "lone_druid_savage_roar_bear", "lone_druid_spirit_bear_fetch" }) do
    local a = H.newAb(b, n, 1, i - 1, false) a._hidden = false
    b._abilities.byName[n] = a b._abilities.bySlot[i - 1] = a
  end
  H.owned[#H.owned + 1] = b
  return b
end
""" % HERO
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, on = o.on, why = o.why }
"""


def think(hx, body, sit="fight", level=12):
    return table(hx.lua_(SETUP % {"level": level} + body + RET % sit))


def test_summon_the_bear(hx):
    o = think(hx, "ctx = H.ctx(bot, { foes = {}, s = 1 })\n", sit="lane")
    assert o["ability"] == "lone_druid_spirit_bear" and o["why"] == "summon bear", o


def test_roar_the_divers(hx):
    o = think(hx, """
makeBear(-200, 0)
bot._hp = 700 bot._hitAgo = 0.5
local v = H.hero("npc_dota_hero_slark", { team = DIRE, loc = V(150, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o["ability"] == "lone_druid_savage_roar", o


def test_weak_druid_roars_a_won_fight(hx):
    scene = """
local b = H.hero("npc_dota_hero_lone_druid_bear", { team = RAD, loc = V(-200, 0), level = 12, pid = bot._pid })
b.GetPlayerOwnerID = function() return bot._pid end
H.G.GetUnitList = function() return { b } end
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(150, 0) })
return { foes = { v }, fight = { odds = 0.8 } }
"""
    low = rated_count(hx, HERO, scene, "fight", 0.05, 'o.ability == "lone_druid_savage_roar"', level=12)
    top = rated_count(hx, HERO, scene, "fight", 1, 'o.ability == "lone_druid_savage_roar"', level=12)
    assert low >= 5 and top == 0, (low, top)


def test_entangle_the_focus(hx):
    o = think(hx, """
makeBear(-200, 0)
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o["ability"] == "lone_druid_entangle", o


def test_bear_fetches_and_returns(hx):
    src = SETUP % {"level": 12} + """
local b = makeBear(550, 0)
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
ctx.sit = "fight"
local a = ctx.hero.Minion(ctx, b)
b._loc = V(-3000, 0)
ctx.sit = "farm"
local c = ctx.hero.Minion(ctx, b)
return { a.kind, a.ability, c.kind, c.ability }
"""
    r = table(hx.lua_(src))
    assert r[1] == "cast" and r[2] == "lone_druid_spirit_bear_fetch", r
    assert r[3] == "cast" and r[4] == "lone_druid_spirit_bear_return", r


def test_bear_as_its_own_bot(hx):
    src = SETUP % {"level": 12} + """
local b = makeBear(-2500, 0)
H.G.GetUnitList = function() return { bot } end
ctx = H.ctx(b, { foes = {}, s = 1 })
local o = H.think(ctx, "farm")
b:GetAbilityByName("lone_druid_spirit_bear_return")._cdLeft = 20
local out = {}
ctx.hero.Propose(ctx, out)
return { o and o.ability, out[1] and out[1].why }
"""
    r = table(hx.lua_(src))
    assert r[1] == "lone_druid_spirit_bear_return" and r[2] == "bear leash", r
