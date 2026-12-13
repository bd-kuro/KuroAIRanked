"""Ember Spirit (kl/heroes/ember_spirit.lua): Sleight of Fist last hits / harass / clears, Searing Chains inside the
sleight, Flame Guard farming and barrier, Fire Remnant travel, escape, gap close and burst with a charge kept, the
core's hooks (Farm, LastHit, Dodge, Propose), and the low-rating habits."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

HERO = "npc_dota_hero_ember_spirit"
SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_ember_spirit", { team = RAD, loc = V(0, 0), level = 8, damage = 70 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, on = o.on, x = o.loc and o.loc.x, y = o.loc and o.loc.y }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def run(hx, body):
    return table(hx.lua_(SETUP + body))


# ------------------------------------------------------------------------------------------- lane: Sleight of Fist
def test_sleight_takes_two_last_hits_in_lane(hx):
    o = think(hx, """
H.creep(DIRE, V(500, 0), 40) H.creep(DIRE, V(560, 60), 45) H.creep(DIRE, V(520, -60), 400)
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="lane")
    assert o and o["ability"] == "ember_spirit_sleight_of_fist" and "2 last hits" in o["why"], o


def test_sleight_last_hit_plus_harass_on_the_enemy_mid(hx):
    o = think(hx, """
H.creep(DIRE, V(500, 0), 40) H.creep(DIRE, V(560, 60), 450)
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(650, 120) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="lane")
    assert o and o["why"] == "sleight last hit + harass", o


def test_no_sleight_for_one_lone_last_hit(hx):
    o = think(hx, """
H.creep(DIRE, V(500, 0), 40) H.creep(DIRE, V(560, 60), 450)
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="lane")
    assert o is None, o


def test_sleight_harass_needs_mana_and_level(hx):
    o = think(hx, """
bot._mana = 300
H.creep(DIRE, V(500, 0), 40)
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(560, 80) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="lane")
    assert o is None, o


def test_low_rated_ember_sleights_a_hero_with_nothing_to_kill(hx):
    scene = """
H.creep(DIRE, V(500, 0), 450)
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(560, 80) })
return { foes = { v }, fight = { shouldFight = false } }
"""
    top = rated_count(hx, HERO, scene, "lane", 1, 'o.why == "sleight hero (no creep)"', level=8)
    low = rated_count(hx, HERO, scene, "lane", 0.05, 'o.why == "sleight hero (no creep)"', level=8)
    assert top == 0 and low >= 5, (top, low)


def test_low_rated_ember_misses_the_two_last_hit_sleight(hx):
    scene = """
H.creep(DIRE, V(500, 0), 40) H.creep(DIRE, V(560, 60), 45) H.creep(DIRE, V(520, -60), 400)
return { foes = {} }
"""
    top = rated_count(hx, HERO, scene, "lane", 1, 'o.ability == "ember_spirit_sleight_of_fist"', level=8)
    low = rated_count(hx, HERO, scene, "lane", 0.05, 'o.ability == "ember_spirit_sleight_of_fist"', level=8)
    assert top == 40 and low <= 4, (top, low)


def test_sleight_order_becomes_a_ground_cast(hx):
    r = run(hx, """
H.creep(DIRE, V(500, 0), 40) H.creep(DIRE, V(560, 60), 45)
ctx = H.ctx(bot, { foes = {}, s = 1 })
local o = H.think(ctx, "lane")
local res, act = H.issue(ctx, o)
return { res = res, act = act }
""")
    assert r["res"] == "cast" and r["act"] == "Action_UseAbilityOnLocation", r


# ------------------------------------------------------------------------------------------- Searing Chains in the sleight
def test_chains_cast_inside_the_sleight_beside_a_lone_hero(hx):
    o = think(hx, """
bot._mods["modifier_ember_spirit_sleight_of_fist_caster"] = true
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(150, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["ability"] == "ember_spirit_searing_chains" and o["why"].startswith("chains in sleight"), o


def test_chains_wait_for_a_clear_moment_in_a_crowd(hx):
    r = run(hx, """
bot._mods["modifier_ember_spirit_sleight_of_fist_caster"] = true
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(150, 0) })
H.creep(DIRE, V(100, 100), 300) H.creep(DIRE, V(200, -100), 300) H.creep(DIRE, V(-100, 50), 300)
ctx = H.ctx(bot, { foes = { v }, s = 1 })
L = H.G.require("bots/kl/heroes/hlib")
L.Mem(ctx).sofAt = GameTime()
L.Mem(ctx).sofLen = 1.35
local early = H.think(ctx, "fight")
H.advance(1.2)
local late = H.think(ctx, "fight")
return { early = early and early.ability or "none", late = late and late.ability or "none" }
""")
    assert r["early"] == "none" and r["late"] == "ember_spirit_searing_chains", r


def test_low_rated_ember_throws_chains_into_the_wave(hx):
    scene = """
bot._mana = 900
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(300, 0) })
H.creep(DIRE, V(100, 100), 300) H.creep(DIRE, V(200, -100), 300) H.creep(DIRE, V(-100, 50), 300)
bot:GetAbilityByName("ember_spirit_sleight_of_fist")._cdLeft = 5
return { foes = { v }, fight = { shouldFight = false } }
"""
    top = rated_count(hx, HERO, scene, "lane", 1, 'o.why == "chains into wave"', level=8)
    low = rated_count(hx, HERO, scene, "lane", 0.05, 'o.why == "chains into wave"', level=8)
    assert top == 0 and low >= 4, (top, low)


# ------------------------------------------------------------------------------------------- fights
def test_fight_sleights_onto_the_target(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["ability"] == "ember_spirit_sleight_of_fist" and o["why"] == "sleight 1h", o


def test_fight_remnant_gap_close_keeps_a_charge(hx):
    body = """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1300, 0) })
bot:GetAbilityByName("ember_spirit_fire_remnant")._charges = %d
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { odds = 0.6 } })
"""
    o3 = think(hx, body % 3)
    assert o3 and o3["ability"] == "ember_spirit_fire_remnant" and o3["why"] == "remnant gap close", o3
    o1 = think(hx, body % 1)
    assert o1 is None or o1["ability"] != "ember_spirit_fire_remnant", o1


def test_remnant_jump_follows_once_it_is_there(hx):
    r = run(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1300, 0) })
bot:GetAbilityByName("ember_spirit_fire_remnant")._charges = 3
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { odds = 0.6 } })
local o = H.think(ctx, "fight")
local res = H.issue(ctx, o)
local now = H.think(ctx, "fight")
H.advance(2.0)
local later = H.think(ctx, "fight")
return { res = res, now = now and now.ability or "none", later = later and later.ability or "none", why = later and later.why }
""")
    assert r["res"] == "cast" and r["now"] != "ember_spirit_activate_fire_remnant", r
    assert r["later"] == "ember_spirit_activate_fire_remnant" and r["why"] == "remnant in", r


def test_remnant_burst_on_a_rooted_target(hx):
    o = think(hx, """
bot = H.hero("npc_dota_hero_ember_spirit", { team = RAD, loc = V(0, 0), level = 12, damage = 70 })
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(900, 0), hp = 250, rooted = true })
bot:GetAbilityByName("ember_spirit_fire_remnant")._charges = 3
bot:GetAbilityByName("ember_spirit_activate_fire_remnant")._lvl = 2
bot:GetAbilityByName("ember_spirit_sleight_of_fist")._cdLeft = 5
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["ability"] == "ember_spirit_fire_remnant" and o["why"].startswith("remnant burst"), o


def test_flame_guard_before_jumping_into_nukers(hx):
    o = think(hx, """
bot._hp, bot._maxHp = 700, 1000
bot:GetAbilityByName("ember_spirit_sleight_of_fist")._cdLeft = 4
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0), level = 12 })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(600, 100), level = 12 })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o and o["ability"] == "ember_spirit_flame_guard", o


# ------------------------------------------------------------------------------------------- escape
def test_escape_sends_a_remnant_home_and_jumps(hx):
    r = run(hx, """
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(500, 0) })
bot:GetAbilityByName("ember_spirit_fire_remnant")._charges = 2
bot:GetAbilityByName("ember_spirit_searing_chains")._cdLeft = 5
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
local o = H.think(ctx, "retreat")
local res = H.issue(ctx, o)
H.advance(0.9)
local j = H.think(ctx, "retreat")
return { first = o.why, res = res, jump = j and j.why or "none" }
""")
    assert r["first"] == "remnant toward safety" and r["res"] == "cast" and r["jump"] == "remnant out", r


def test_escape_roots_a_lone_chaser(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(250, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o and o["why"] == "chains chaser", o


# ------------------------------------------------------------------------------------------- farming and travel
def test_flame_guard_and_sleight_clear_a_camp(hx):
    r = run(hx, """
local units = { H.neutral(V(200, 0), 900), H.neutral(V(250, 80), 900), H.neutral(V(180, -90), 900), H.neutral(V(300, 30), 600) }
ctx = H.ctx(bot, { foes = {}, s = 1 })
ctx.sit = "farm"
local o = ctx.hero.Farm(ctx, { units = units })
bot:GetAbilityByName("ember_spirit_flame_guard")._cdLeft = 20
local o2 = ctx.hero.Farm(ctx, { units = units })
return { first = o and o.ability, second = o2 and o2.ability, why2 = o2 and o2.why }
""")
    assert r["first"] == "ember_spirit_flame_guard" and r["second"] == "ember_spirit_sleight_of_fist", r


def test_remnant_trip_to_a_far_farm_spot_keeps_a_charge(hx):
    body = """
bot:GetAbilityByName("ember_spirit_fire_remnant")._charges = %d
ctx = H.ctx(bot, { foes = {}, s = 1 })
ctx.intent = { kind = "farm", loc = V(3500, 0), score = 0.5 }
"""
    o = think(hx, body % 3, sit="farm")
    assert o and o["why"] == "remnant trip" and abs(o["x"] - 1350) < 30, o
    assert think(hx, body % 1, sit="farm") is None


def _trips(hx, s):
    return hx.lua_("""
local n = 0
for i = 1, 40 do
  H.reset()
  local b = H.hero("npc_dota_hero_ember_spirit", { team = 2, loc = H.V(0, 0), level = 8 })
  b.klRng = { s = 1000 + i * 7919 }
  b:GetAbilityByName("ember_spirit_fire_remnant")._charges = 3
  local c = H.ctx(b, { foes = {}, s = %s, perfect = %s })
  c.intent = { kind = "farm", loc = H.V(3500, 0), score = 0.5 }
  local o = H.think(c, "farm")
  if o ~= nil and o.why == "remnant trip" then n = n + 1 end
end
return n
""" % (repr(float(s)), "true" if s >= 1 else "false"))


def test_remnant_travel_is_a_rated_habit(hx):
    assert _trips(hx, 1) == 40
    assert _trips(hx, 0.05) == 0


def test_travel_jump_is_dropped_when_their_hero_shows_at_the_remnant(hx):
    r = run(hx, """
bot:GetAbilityByName("ember_spirit_fire_remnant")._charges = 3
ctx = H.ctx(bot, { foes = {}, s = 1 })
ctx.intent = { kind = "farm", loc = V(3500, 0), score = 0.5 }
local o = H.think(ctx, "farm")
H.issue(ctx, o)
H.advance(2.5)
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1500, 200) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
ctx.intent = { kind = "farm", loc = V(3500, 0), score = 0.5 }
local j = H.think(ctx, "farm")
return { j = j and j.ability or "none" }
""")
    assert r["j"] != "ember_spirit_activate_fire_remnant", r


def test_rune_run_gets_a_remnant_in_front(hx):
    r = run(hx, """
bot:GetAbilityByName("ember_spirit_fire_remnant")._charges = 3
ctx = H.ctx(bot, { foes = {}, s = 1 })
local out = { { kind = "lane", score = 0.5 }, { kind = "rune", score = 0.64, loc = V(2600, 0), data = { rune = 0 } } }
ctx.hero.Propose(ctx, out)
local w = out[3]
return { n = #out, kind = w and w.kind, mode = w and w.modeKind, score = w and w.score }
""")
    assert r["n"] == 3 and r["kind"] == "custom" and r["mode"] == "rune" and r["score"] > 0.64, r


# ------------------------------------------------------------------------------------------- core hooks
def test_lasthit_hook_secures_the_ranged_creep(hx):
    r = run(hx, """
local c = H.creep(DIRE, V(600, 0), 40, "npc_dota_creep_badguys_ranged")
c._range = 500
function c:GetAttackRange() return 500 end
ctx = H.ctx(bot, { foes = {}, s = 1 })
local o = ctx.hero.LastHit(ctx, c, 40)
return { ability = o and o.ability, why = o and o.why }
""")
    assert r["ability"] == "ember_spirit_sleight_of_fist" and r["why"] == "sleight secures last hit", r


def test_dodge_hook_sleights_out_of_a_stun(hx):
    body = """
local v = H.hero("npc_dota_hero_sven", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = %s, perfect = %s })
local o = ctx.hero.Dodge(ctx, { kind = "tracking", eta = 0.4, src = v })
return { ability = o and o.ability or "none" }
"""
    top = run(hx, body % ("1", "true"))
    low = run(hx, body % ("0.05", "false"))
    assert top["ability"] == "ember_spirit_sleight_of_fist" and low["ability"] == "none", (top, low)
