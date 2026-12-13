"""Storm Spirit (kl/heroes/storm_spirit.lua): Overload weaving (no second spell while a charged hit is in reach),
Static Remnant harass / clears / on held targets, Vortex picks and channel stops, Ball Lightning costed in mana
(ball in only with the way out paid for, ball out, the zip, travel, dodge), rune and gank runs, the core's hooks,
and the low-rating habits (balling in with nothing left, remnants on nothing, blowing the charge)."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

HERO = "npc_dota_hero_storm_spirit"
SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_storm_spirit", { team = RAD, loc = V(0, 0), level = 9, damage = 60 })
function bot:GetLastAttackTime() return self._lastAttack or -1 end
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, x = o.loc and o.loc.x, y = o.loc and o.loc.y }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def run(hx, body):
    return table(hx.lua_(SETUP + body))


def loop(hx, s, body, check, sit):
    return hx.lua_("""
local n = 0
for i = 1, 40 do
  H.reset()
  local V = H.V
  local RAD, DIRE = 2, 3
  local bot = H.hero("npc_dota_hero_storm_spirit", { team = RAD, loc = V(0, 0), level = 9 })
  function bot:GetLastAttackTime() return -1 end
  bot.klRng = { s = 1000 + i * 7919 }
  local ctx
  %s
  local o = H.think(ctx, "%s")
  if o ~= nil and (%s) then n = n + 1 end
end
return n
""" % (body.replace("S_", repr(float(s))).replace("P_", "true" if s >= 1 else "false"), sit, check))


def test_ball_cost_follows_the_742_formula(hx):
    r = run(hx, """
ctx = H.ctx(bot, { foes = {}, s = 1 })
return { c0 = ctx.hero.BallCost(ctx, 0), c1000 = ctx.hero.BallCost(ctx, 1000), reach = ctx.hero.BallReach(ctx, 0) }
""")
    # 1000 max mana: 25 + 7.5% = 100 to start, 10 + 0.65% = 16.5 per 100 units
    assert abs(r["c0"] - 100) < 1e-6 and abs(r["c1000"] - 265) < 1e-6 and abs(r["reach"] - 900 / 16.5 * 100) < 1, r


# ------------------------------------------------------------------------------------------- lane
def test_remnant_harass_when_their_mid_steps_in(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(200, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="lane")
    assert o and o["why"] == "remnant harass", o


def test_a_charged_hit_goes_before_the_next_remnant(hx):
    r = run(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(200, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
ctx.mem.lastCast = { name = "storm_spirit_static_remnant", at = GameTime() - 0.5 }
local o = H.think(ctx, "lane")
local p = ctx.hero.Lane(ctx, { harass = 0.3, standOff = 0 })
bot._lastAttack = GameTime()
local o2 = H.think(ctx, "lane")
return { o = o and o.why or "none", harass = p.harass, so = p.standOff, o2 = o2 and o2.why or "none" }
""")
    assert r["o"] == "none" and r["harass"] >= 0.65 and r["so"] == 0 and r["o2"] == "remnant harass", r


def test_low_rated_storm_drops_remnants_on_nothing(hx):
    scene = """
function bot:GetLastAttackTime() return -1 end
return { foes = {} }
"""
    top = rated_count(hx, HERO, scene, "lane", 1, 'o.why == "remnant (nothing)"', level=9)
    low = rated_count(hx, HERO, scene, "lane", 0.05, 'o.why == "remnant (nothing)"', level=9)
    assert top == 0 and low >= 4, (top, low)


# ------------------------------------------------------------------------------------------- fights
def test_ball_in_only_with_the_way_out_paid(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1200, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "ball in", o
    o2 = think(hx, """
bot._mana = 420
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1200, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o2 is None or o2["why"] != "ball in", o2


def test_low_rated_storm_balls_in_with_nothing_left(hx):
    body = """
bot._mana = 420
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1200, 0) })
ctx = H.ctx(bot, { foes = { v }, s = S_, perfect = P_ })
"""
    top = loop(hx, 1, body, 'o.why == "ball in"', "fight")
    low = loop(hx, 0.05, body, 'o.why == "ball in"', "fight")
    assert top == 0 and low >= 20, (top, low)


def test_weave_vortex_hit_remnant_hit(hx):
    r = run(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(200, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o1 = H.think(ctx, "fight")
H.issue(ctx, o1)
H.advance(0.4)
local o2 = H.think(ctx, "fight")
bot._lastAttack = GameTime()
v._stun = true
ctx = H.ctx(bot, { foes = { v }, s = 1 })
ctx.mem.lastCast = { name = "storm_spirit_electric_vortex", at = GameTime() - 0.5 }
local o3 = H.think(ctx, "fight")
return { o1 = o1 and o1.why, o2 = o2 and o2.why or "none", o3 = o3 and o3.why or "none" }
""")
    assert r["o1"] == "vortex" and r["o2"] == "none" and r["o3"] == "remnant on target", r


def test_low_rated_storm_casts_through_the_charge(hx):
    body = """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(200, 0) })
ctx = H.ctx(bot, { foes = { v }, s = S_, perfect = P_ })
ctx.mem.lastCast = { name = "storm_spirit_static_remnant", at = GameTime() - 0.3 }
"""
    top = loop(hx, 1, body, 'true', "fight")
    low = loop(hx, 0.05, body, 'true', "fight")
    assert top == 0 and low >= 30, (top, low)


def test_zip_for_overload_with_rich_mana(hx):
    o = think(hx, """
bot._mana, bot._maxMana = 1500, 1500
bot:GetAbilityByName("storm_spirit_electric_vortex")._cdLeft = 10
bot:GetAbilityByName("storm_spirit_static_remnant")._cdLeft = 2
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(300, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "zip for overload", o


def test_vortex_stops_a_channel(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_crystal_maiden", { team = DIRE, loc = V(250, 0), channeling = true })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""")
    assert o and o["why"] == "vortex the channel", o


def test_ball_out_early_at_the_top_late_at_the_bottom(hx):
    body = """
bot._hitAgo = 0.5
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(800, 0) })
ctx = H.ctx(bot, { foes = { v }, s = S_, perfect = P_, fight = { shouldFight = false } })
"""
    top = loop(hx, 1, body, 'o.why == "ball out"', "retreat")
    low = loop(hx, 0.05, body, 'o.why == "ball out"', "retreat")
    assert top == 40 and low <= 8, (top, low)


# ------------------------------------------------------------------------------------------- travel, farm, hooks
def test_ball_travel_keeps_the_fight_and_the_way_out(hx):
    o = think(hx, """
bot._mana, bot._maxMana = 1400, 1400
ctx = H.ctx(bot, { foes = {}, s = 1 })
ctx.intent = { kind = "farm", loc = V(5000, 0), score = 0.5 }
""", sit="farm")
    assert o and o["why"] == "ball travel" and o["x"] >= 1200, o
    o2 = think(hx, """
bot._mana, bot._maxMana = 500, 1400
ctx = H.ctx(bot, { foes = {}, s = 1 })
ctx.intent = { kind = "farm", loc = V(5000, 0), score = 0.5 }
""", sit="farm")
    assert o2 is None, o2


def test_rune_run_gets_a_ball_in_front(hx):
    r = run(hx, """
bot._mana, bot._maxMana = 1400, 1400
ctx = H.ctx(bot, { foes = {}, s = 1 })
local out = { { kind = "lane", score = 0.5 }, { kind = "rune", score = 0.64, loc = V(4000, 0), data = { rune = 0 } } }
ctx.hero.Propose(ctx, out)
local w = out[3]
return { kind = w and w.kind, mode = w and w.modeKind }
""")
    assert r["kind"] == "custom" and r["mode"] == "rune", r


def test_remnant_clears_a_camp(hx):
    r = run(hx, """
local units = { H.neutral(V(300, 0), 500), H.neutral(V(350, 80), 500), H.neutral(V(280, -90), 500) }
ctx = H.ctx(bot, { foes = {}, s = 1 })
local o = ctx.hero.Farm(ctx, { units = units })
return { why = o and o.why }
""")
    assert r["why"] == "remnant clear 3", r


def test_ball_dodges_a_stun(hx):
    r = run(hx, """
local v = H.hero("npc_dota_hero_sven", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o = ctx.hero.Dodge(ctx, { kind = "tracking", eta = 0.4 })
local res, act = H.issue(ctx, o)
return { why = o and o.why, act = act }
""")
    assert r["why"] == "ball dodge" and r["act"] == "Action_UseAbilityOnLocation", r
