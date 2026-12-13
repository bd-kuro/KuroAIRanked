"""Queen of Pain (kl/heroes/queenofpain.lua): Shadow Strike pokes and Scream harass that also takes last hits, Blink
out early / in for Scream / to the Sonic Wave line / for travel, rune and gank runs, Scream farming, the core's
hooks, and the low-rating habits (blinking out late, waving one full hero, screaming at nothing)."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

HERO = "npc_dota_hero_queenofpain"
SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_queenofpain", { team = RAD, loc = V(0, 0), level = 7, damage = 60 })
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
  local bot = H.hero("npc_dota_hero_queenofpain", { team = RAD, loc = V(0, 0), level = 7 })
  bot.klRng = { s = 1000 + i * 7919 }
  local ctx
  %s
  local o = H.think(ctx, "%s")
  if o ~= nil and (%s) then n = n + 1 end
end
return n
""" % (body.replace("S_", repr(float(s))).replace("P_", "true" if s >= 1 else "false"), sit, check))


# ------------------------------------------------------------------------------------------- lane
def test_scream_takes_a_last_hit_and_hits_their_mid(hx):
    o = think(hx, """
H.creep(DIRE, V(300, 0), 100) H.creep(DIRE, V(350, 80), 500)
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(450, 50) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="lane")
    assert o and o["why"] == "scream last hit + hero", o


def test_shadow_strike_poke_not_refreshed_while_poisoned(hx):
    body = """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
%s
bot:GetAbilityByName("queenofpain_scream_of_pain")._cdLeft = 5
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
"""
    o = think(hx, body % "", sit="lane")
    assert o and o["why"] == "shadow strike poke", o
    o2 = think(hx, body % 'v._mods["modifier_queenofpain_shadow_strike"] = true', sit="lane")
    assert o2 is None, o2


def test_shadow_strike_finishes_a_low_hero(hx):
    o = think(hx, """
bot._mana = 200
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0), hp = 150 })
v._mods["modifier_queenofpain_shadow_strike"] = true
bot:GetAbilityByName("queenofpain_scream_of_pain")._cdLeft = 5
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="lane")
    assert o and o["why"] == "shadow strike kill", o


def test_low_rated_qop_screams_at_nothing(hx):
    scene = """
H.creep(DIRE, V(300, 0), 500)
return { foes = {} }
"""
    top = rated_count(hx, HERO, scene, "lane", 1, 'o.why == "scream (nothing)"', level=7)
    low = rated_count(hx, HERO, scene, "lane", 0.05, 'o.why == "scream (nothing)"', level=7)
    assert top == 0 and low >= 4, (top, low)


def test_low_rated_qop_wastes_shadow_strike_on_a_creep(hx):
    scene = """
H.creep(DIRE, V(300, 0), 500)
bot:GetAbilityByName("queenofpain_scream_of_pain")._cdLeft = 5
return { foes = {} }
"""
    top = rated_count(hx, HERO, scene, "lane", 1, 'o.why == "shadow strike creep"', level=7)
    low = rated_count(hx, HERO, scene, "lane", 0.05, 'o.why == "shadow strike creep"', level=7)
    assert top == 0 and low >= 4, (top, low)


# ------------------------------------------------------------------------------------------- blink
def test_blink_out_early_at_the_top_late_at_the_bottom(hx):
    body = """
bot._hitAgo = 0.5
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(800, 0) })
ctx = H.ctx(bot, { foes = { v }, s = S_, perfect = P_, fight = { shouldFight = false } })
"""
    top = loop(hx, 1, body, 'o.why == "blink out"', "retreat")
    low = loop(hx, 0.05, body, 'o.why == "blink out"', "retreat")
    assert top == 40 and low <= 8, (top, low)


def test_blink_in_then_scream(hx):
    r = run(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1100, 0) })
bot:GetAbilityByName("queenofpain_sonic_wave")._cdLeft = 50
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { odds = 0.65 } })
local o = H.think(ctx, "fight")
local res = H.issue(ctx, o)
bot._loc = o.loc
H.advance(0.5)
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { odds = 0.65 } })
local o2 = H.think(ctx, "fight")
return { first = o.why, res = res, second = o2 and o2.why or "none" }
""")
    assert r["first"] == "blink in" and r["res"] == "cast" and r["second"] == "seq scream", r


def test_blink_to_the_sonic_wave_line(hx):
    r = run(hx, """
bot = H.hero("npc_dota_hero_queenofpain", { team = RAD, loc = V(0, 0), level = 12 })
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1400, -200) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(1400, 200) })
local c = H.hero("npc_dota_hero_sven", { team = DIRE, loc = V(1400, 0) })
ctx = H.ctx(bot, { foes = { a, b, c }, s = 1 })
local Q = ctx.hero
local _, here = Q.WaveAim(ctx, nil, ctx.foes)
local o = H.think(ctx, "fight")
return { here = here, why = o and o.why }
""")
    assert r["here"] == 0 and r["why"] == "blink to the wave line 3", r


def test_sonic_wave_needs_two_or_a_kill(hx):
    o = think(hx, """
bot = H.hero("npc_dota_hero_queenofpain", { team = RAD, loc = V(0, 0), level = 12 })
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0) })
bot:GetAbilityByName("queenofpain_blink")._cdLeft = 5
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o is None or o["ability"] != "queenofpain_sonic_wave", o
    o2 = think(hx, """
bot = H.hero("npc_dota_hero_queenofpain", { team = RAD, loc = V(0, 0), level = 12 })
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0), hp = 300 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o2 and o2["why"] == "sonic wave 1 kill", o2


def test_low_rated_qop_waves_one_full_hero(hx):
    body = """
bot = H.hero("npc_dota_hero_queenofpain", { team = RAD, loc = V(0, 0), level = 12 })
bot.klRng = { s = 1000 + i * 7919 }
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0) })
bot:GetAbilityByName("queenofpain_blink")._cdLeft = 5
ctx = H.ctx(bot, { foes = { v }, s = S_, perfect = P_ })
"""
    top = loop(hx, 1, body, 'o.ability == "queenofpain_sonic_wave"', "fight")
    low = loop(hx, 0.05, body, 'o.ability == "queenofpain_sonic_wave"', "fight")
    assert top == 0 and low >= 5, (top, low)


def test_blink_travel_to_a_far_farm_spot_with_mana(hx):
    o = think(hx, """
ctx = H.ctx(bot, { foes = {}, s = 1 })
ctx.intent = { kind = "farm", loc = V(3000, 0), score = 0.5 }
""", sit="farm")
    assert o and o["why"] == "blink travel" and o["x"] > 900, o
    o2 = think(hx, """
bot._mana = 250
ctx = H.ctx(bot, { foes = {}, s = 1 })
ctx.intent = { kind = "farm", loc = V(3000, 0), score = 0.5 }
""", sit="farm")
    assert o2 is None, o2


def test_gank_walk_gets_a_blink_in_front(hx):
    r = run(hx, """
ctx = H.ctx(bot, { foes = {}, s = 1 })
local E = { enemy = true, pid = 7, alive = true, live = false, loc = V(4000, 0), name = "npc_dota_hero_lina" }
local out = { { kind = "lane", score = 0.5 }, { kind = "gank", score = 0.7, target = E, loc = E.loc } }
ctx.hero.Propose(ctx, out)
local w = out[3]
local o = w and w.act and nil
return { kind = w and w.kind, mode = w and w.modeKind }
""")
    assert r["kind"] == "custom" and r["mode"] == "roam", r


# ------------------------------------------------------------------------------------------- farming and hooks
def test_scream_farms_a_camp(hx):
    r = run(hx, """
local units = { H.neutral(V(200, 0), 500), H.neutral(V(250, 80), 500), H.neutral(V(180, -90), 500) }
ctx = H.ctx(bot, { foes = {}, s = 1 })
local o = ctx.hero.Farm(ctx, { units = units })
return { why = o and o.why }
""")
    assert r["why"] == "scream clear 3", r


def test_scream_lasthit_hook(hx):
    r = run(hx, """
local a = H.creep(DIRE, V(500, 0), 100) H.creep(DIRE, V(400, 60), 120)
ctx = H.ctx(bot, { foes = {}, s = 1 })
local o = ctx.hero.LastHit(ctx, a, 100)
return { why = o and o.why }
""")
    assert r["why"] == "scream secures last hit", r


def test_blink_dodges_a_stun(hx):
    r = run(hx, """
local v = H.hero("npc_dota_hero_sven", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o = ctx.hero.Dodge(ctx, { kind = "tracking", eta = 0.5 })
return { why = o and o.why }
""")
    assert r["why"] == "blink dodge", r
