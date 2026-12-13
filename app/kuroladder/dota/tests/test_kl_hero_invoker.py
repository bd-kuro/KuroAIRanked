"""Invoker (kl/heroes/invoker.lua): the build from orb levels, orbs -> Invoke -> cast sequences, Tornado follow-ups
timed to the landing (and the weak Invoker's early Meteor), Sun Strike only on what stays put, Ghost Walk out,
pre-invoking out of fights, orbs held for the moment."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_invoker", { team = RAD, loc = V(0, 0), level = %(level)d,
  abLevels = { invoker_quas = %(q)d, invoker_wex = %(w)d, invoker_exort = %(e)d } })
for _, n in ipairs({ "invoker_cold_snap", "invoker_ghost_walk", "invoker_tornado", "invoker_emp", "invoker_alacrity",
  "invoker_chaos_meteor", "invoker_sun_strike", "invoker_forge_spirit", "invoker_ice_wall", "invoker_deafening_blast" }) do
  local a = bot:GetAbilityByName(n)
  a._hidden = true
  a._lvl = 4
end
-- put `name` on the bar (slot D), as Invoke does
function invoke(name)
  local a = bot:GetAbilityByName(name)
  local d = bot._abilities.bySlot[3]
  if d and d._name:sub(1, 8) == "invoker_" and d._name ~= "invoker_empty1" then bot._abilities.bySlot[4] = d end
  bot._abilities.bySlot[3] = a
  a._hidden = false
  for _, n in ipairs({ "invoker_cold_snap", "invoker_ghost_walk", "invoker_tornado", "invoker_emp", "invoker_alacrity",
    "invoker_chaos_meteor", "invoker_sun_strike", "invoker_forge_spirit", "invoker_ice_wall", "invoker_deafening_blast" }) do
    local x = bot:GetAbilityByName(n)
    x._hidden = not (bot._abilities.bySlot[3] == x or bot._abilities.bySlot[4] == x)
  end
end
"""


def run(hx, body, q=4, w=4, e=4, level=14):
    return table(hx.lua_(SETUP % {"level": level, "q": q, "w": w, "e": e} + body))


def test_build_from_orb_levels(hx):
    r = run(hx, """ctx = H.ctx(bot, { s = 1 }) return ctx.hero.Build(ctx)""", q=4, w=1, e=7)
    assert r == "QE"
    r = run(hx, """ctx = H.ctx(bot, { s = 1 }) return ctx.hero.Build(ctx)""", q=5, w=6, e=1)
    assert r == "QW"


def test_tornado_opens_with_orbs_invoke_then_cast(hx):
    r = run(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(900, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local seq = {}
for i = 1, 6 do
  local o = H.think(ctx, "fight")
  if o ~= nil then
    seq[#seq + 1] = o.ability
    if o.ability == "invoker_invoke" then invoke("invoker_tornado") end
  end
  H.advance(0.1)
end
return table.concat(seq, ",")
""", q=5, w=6, e=1)
    assert r.startswith("invoker_quas,invoker_wex,invoker_wex,invoker_invoke,invoker_tornado"), r


def test_emp_waits_for_the_landing(hx):
    r = run(hx, """
invoke("invoker_emp")
invoke("invoker_tornado")
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1600, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local L = H.G.require("bots/kl/heroes/hlib")
local hm = L.Mem(ctx)
local o = H.think(ctx, "fight")             -- tornado
local plan = hm.tornado
bot:GetAbilityByName("invoker_tornado")._cdLeft = 20
local early = H.think(ctx, "fight")
H.advance(plan[ "invoker_emp" ] - H.G.GameTime() + 0.01)
local late = H.think(ctx, "fight")
return { o.ability, early and early.ability or "none", late and late.ability or "none" }
""", q=5, w=6, e=1)
    assert r[1] == "invoker_tornado" and r[2] != "invoker_emp" and r[3] == "invoker_emp", r


def test_sun_strike_a_stunned_kill_not_a_walking_hero(hx):
    r = run(hx, """
invoke("invoker_sun_strike")
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(5000, 3000), hp = 200, maxHp = 1200, stunned = true })
ctx = H.ctx(bot, { s = 1 })
local e = H.E(v) e.at = H.G.GameTime()
ctx.view[e.pid] = e
local o = H.think(ctx, "farm")
return o and o.ability or "none"
""", q=1, w=1, e=7)
    assert r == "invoker_sun_strike"
    r2 = run(hx, """
invoke("invoker_sun_strike")
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(5000, 3000), hp = 200, maxHp = 1200, steady = 0.4 })
ctx = H.ctx(bot, { s = 1 })
local e = H.E(v) e.at = H.G.GameTime()
ctx.view[e.pid] = e
local o = H.think(ctx, "farm")
return o and o.ability or "none"
""", q=1, w=1, e=7)
    assert r2 != "invoker_sun_strike", r2


def test_ghost_walk_out(hx):
    r = run(hx, """
invoke("invoker_ghost_walk")
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
local o = H.think(ctx, "retreat")
return o and o.ability or "none"
""")
    assert r == "invoker_ghost_walk"


def test_pre_invokes_out_of_fights(hx):
    r = run(hx, """
ctx = H.ctx(bot, { s = 1 })
local o = H.think(ctx, "farm")
local seq = { o and o.ability or "none" }
for i = 1, 3 do H.advance(0.1) local x = H.think(ctx, "farm") seq[#seq + 1] = x and x.ability or "none" end
return table.concat(seq, ",")
""", q=4, w=1, e=7, level=10)
    # QE wants Sun Strike + Cold Snap: Cold Snap (QQQ) is invoked first so Sun Strike ends in D
    assert r == "invoker_quas,invoker_quas,invoker_quas,invoker_invoke", r


def test_holds_exort_in_a_fight(hx):
    r = run(hx, """
for _, n in ipairs({ "invoker_invoke" }) do bot:GetAbilityByName(n)._cdLeft = 5 end
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o = H.think(ctx, "fight")
return o and o.ability or "none"
""", q=4, w=1, e=7)
    assert r == "invoker_exort", r


def test_weak_invokers_drop_the_meteor_under_the_tornado(hx):
    def count(s):
        return run(hx, """
local n = 0
for i = 1, 40 do
  bot.klRng = { s = 3000 + i * 7919 }
  bot.klMem = nil
  for _, nm in ipairs({ "invoker_cold_snap", "invoker_ghost_walk", "invoker_tornado", "invoker_emp", "invoker_alacrity",
    "invoker_chaos_meteor", "invoker_sun_strike", "invoker_forge_spirit", "invoker_ice_wall", "invoker_deafening_blast" }) do
    bot:GetAbilityByName(nm)._hidden = true
  end
  bot._abilities.bySlot[3], bot._abilities.bySlot[4] = nil, nil
  invoke("invoker_chaos_meteor")
  invoke("invoker_tornado")
  for _, nm in ipairs({ "invoker_emp", "invoker_deafening_blast", "invoker_cold_snap", "invoker_sun_strike" }) do bot:GetAbilityByName(nm)._cdLeft = 20 end
  local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1500, 0) })
  local ctx = H.ctx(bot, { foes = { v }, s = %s, perfect = %s })
  local o = H.think(ctx, "fight")
  bot:GetAbilityByName("invoker_tornado")._cdLeft = 20
  local o2 = H.think(ctx, "fight")
  bot:GetAbilityByName("invoker_tornado")._cdLeft = 0
  if o2 ~= nil and o2.ability == "invoker_chaos_meteor" then n = n + 1 end
end
return n
""" % (repr(float(s)), "true" if s >= 1 else "false"), q=4, w=6, e=6, level=20)
    low, top = count(0.05), count(1)
    assert top == 0 and low >= 20, (low, top)
