"""Sand King (kl/heroes/sand_king.lua): Stinger last hits and harass, Burrowstrike lane kills / lines / escapes,
Sand Storm farming, Epicenter cast in the fog then blink -> Burrowstrike -> Sand Storm, Epicenter after the burrow
without a blink, the core's hooks, and the low-rating habits (blink first, stinging nothing, burrowing under their
tower, pulsing one hero)."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

HERO = "npc_dota_hero_sand_king"
SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_sand_king", { team = RAD, loc = V(0, 0), level = 7, damage = 60 })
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


def loop(hx, s, body, check, sit, level=7):
    return hx.lua_("""
local n = 0
for i = 1, 40 do
  H.reset()
  local V = H.V
  local RAD, DIRE = 2, 3
  local bot = H.hero("npc_dota_hero_sand_king", { team = RAD, loc = V(0, 0), level = %d })
  bot.klRng = { s = 1000 + i * 7919 }
  local ctx
  %s
  local o = H.think(ctx, "%s")
  if o ~= nil and (%s) then n = n + 1 end
end
return n
""" % (level, body.replace("S_", repr(float(s))).replace("P_", "true" if s >= 1 else "false"), sit, check))


# ------------------------------------------------------------------------------------------- lane
def test_stinger_takes_two_last_hits(hx):
    o = think(hx, """
H.creep(DIRE, V(250, 0), 150) H.creep(DIRE, V(300, 80), 140) H.creep(DIRE, V(320, -60), 500)
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="lane")
    assert o and o["why"] == "stinger 2 last hits", o


def test_stinger_last_hit_and_their_hero(hx):
    o = think(hx, """
H.creep(DIRE, V(250, 0), 150) H.creep(DIRE, V(300, 80), 500)
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(330, -80) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="lane")
    assert o and o["why"] == "stinger last hit + hero", o


def test_low_rated_sk_stings_nothing(hx):
    scene = """
H.creep(DIRE, V(250, 0), 500)
return { foes = {} }
"""
    top = rated_count(hx, HERO, scene, "lane", 1, 'o.why == "stinger (nothing)"', level=7)
    low = rated_count(hx, HERO, scene, "lane", 0.05, 'o.why == "stinger (nothing)"', level=7)
    assert top == 0 and low >= 4, (top, low)


def test_burrow_for_the_lane_kill(hx):
    o = think(hx, """
bot:GetAbilityByName("sandking_scorpion_strike")._cdLeft = 5
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0), hp = 300 })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { killChance = 0.7 } })
""", sit="lane")
    assert o and o["why"] == "burrow lane kill", o


def test_burrow_under_their_tower_is_a_low_rated_dive(hx):
    body = """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0), hp = 300 })
bot:GetAbilityByName("sandking_scorpion_strike")._cdLeft = 5
ctx = H.ctx(bot, { foes = { v }, s = S_, perfect = P_, fight = { killChance = 0.7 } })
ctx.towers.enemy = H.creep(DIRE, V(900, 0), 1800)
"""
    top = loop(hx, 1, body, 'o.ability == "sandking_burrowstrike"', "lane")
    low = loop(hx, 0.05, body, 'o.why == "burrow under their tower"', "lane")
    assert top == 0 and low >= 4, (top, low)


def test_mid_sk_storms_the_wave(hx):
    o = think(hx, """
for i = 1, 4 do H.creep(DIRE, V(150 + 40 * i, 30 * i), 500) end
bot:GetAbilityByName("sandking_scorpion_strike")._cdLeft = 5
ctx = H.ctx(bot, { foes = {}, s = 1, pos = 2 })
""", sit="lane")
    assert o and o["why"] == "storm the wave 4", o


# ------------------------------------------------------------------------------------------- fights
def test_epicenter_in_the_fog_then_blink_burrow_storm(hx):
    r = run(hx, """
bot = H.hero("npc_dota_hero_sand_king", { team = RAD, loc = V(0, 0), level = 12, items = { "item_blink" } })
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1250, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(1300, 150) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
local o = H.think(ctx, "fight")
local res = H.issue(ctx, o)
H.advance(1.0)
local mid = H.think(ctx, "fight")
H.advance(1.2)
local o2 = H.think(ctx, "fight")
H.issue(ctx, o2)
bot._loc = o2.loc
H.advance(0.3)
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
local o3 = H.think(ctx, "fight")
return { first = o.why, res = res, mid = mid and mid.why or "none", second = o2 and o2.why, third = o3 and o3.why }
""")
    assert r["first"].startswith("epicenter in the fog") and r["res"] == "cast", r
    assert r["mid"] == "none" and r["second"].startswith("seq blink in") and r["third"].startswith("seq burrow"), r


def test_low_rated_sk_blinks_first(hx):
    body = """
bot = H.hero("npc_dota_hero_sand_king", { team = RAD, loc = V(0, 0), level = 12, items = { "item_blink" } })
bot.klRng = { s = 1000 + i * 7919 }
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1250, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(1300, 150) })
ctx = H.ctx(bot, { foes = { a, b }, s = S_, perfect = P_ })
"""
    top = loop(hx, 1, body, 'o.why == "blink then epicenter"', "fight", level=12)
    low = loop(hx, 0.05, body, 'o.why == "blink then epicenter"', "fight", level=12)
    assert top == 0 and low >= 5, (top, low)


def test_burrow_through_two_then_epicenter_without_blink(hx):
    r = run(hx, """
bot = H.hero("npc_dota_hero_sand_king", { team = RAD, loc = V(0, 0), level = 12 })
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(600, 40) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
local o = H.think(ctx, "fight")
H.issue(ctx, o)
bot._loc = o.loc
H.advance(0.4)
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
local o2 = H.think(ctx, "fight")
return { first = o.why, second = o2 and o2.why }
""")
    assert r["first"] == "burrow 2" and r["second"] == "seq epicenter", r


def test_epicenter_on_two_held_heroes(hx):
    o = think(hx, """
bot = H.hero("npc_dota_hero_sand_king", { team = RAD, loc = V(0, 0), level = 12 })
bot:GetAbilityByName("sandking_burrowstrike")._cdLeft = 5
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(200, 0), stunned = true })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(250, 100) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o and o["why"] == "epicenter 2", o


def test_low_rated_sk_pulses_one_hero(hx):
    body = """
bot = H.hero("npc_dota_hero_sand_king", { team = RAD, loc = V(0, 0), level = 12 })
bot.klRng = { s = 1000 + i * 7919 }
bot:GetAbilityByName("sandking_burrowstrike")._cdLeft = 5
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(200, 0) })
ctx = H.ctx(bot, { foes = { a }, s = S_, perfect = P_ })
"""
    top = loop(hx, 1, body, 'o.ability == "sandking_epicenter"', "fight", level=12)
    low = loop(hx, 0.05, body, 'o.why == "epicenter one"', "fight", level=12)
    assert top == 0 and low >= 5, (top, low)


def test_burrow_out_through_the_chaser(hx):
    o = think(hx, """
bot._hitAgo = 0.5
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(-300, -300) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o and o["why"].startswith("burrow out") and o["x"] < 0 and o["y"] < 0, o


# ------------------------------------------------------------------------------------------- farming and hooks
def test_storm_and_stinger_farm_a_camp(hx):
    r = run(hx, """
local units = { H.neutral(V(200, 0), 800), H.neutral(V(250, 80), 800), H.neutral(V(180, -90), 800) }
ctx = H.ctx(bot, { foes = {}, s = 1 })
local o = ctx.hero.Farm(ctx, { units = units })
bot:GetAbilityByName("sandking_sand_storm")._cdLeft = 20
local o2 = ctx.hero.Farm(ctx, { units = units })
return { first = o and o.why, second = o2 and o2.why }
""")
    assert r["first"] == "storm farm 3" and r["second"] == "stinger clear 3", r


def test_stinger_lasthit_hook(hx):
    r = run(hx, """
local a = H.creep(DIRE, V(300, 0), 150) H.creep(DIRE, V(330, 60), 140)
ctx = H.ctx(bot, { foes = {}, s = 1 })
local o = ctx.hero.LastHit(ctx, a, 150)
return { why = o and o.why }
""")
    assert r["why"] == "stinger secures last hit", r


def test_burrow_dodge_is_rated(hx):
    body = """
local v = H.hero("npc_dota_hero_sven", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { v }, s = %s, perfect = %s })
local o = ctx.hero.Dodge(ctx, { kind = "tracking", eta = 0.4 })
return { why = o and o.why or "none" }
"""
    top = run(hx, body % ("1", "true"))
    low = run(hx, body % ("0.05", "false"))
    assert top["why"] == "burrow dodge" and low["why"] == "none", (top, low)
