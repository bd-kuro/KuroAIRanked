"""Dragon Knight (kl/heroes/dragon_knight.lua): lane trades with Dragon Tail + Breathe Fire, Breathe Fire last hits and
harass, the form before fights / for pushing / for farming by level, blink-Tail, channels, Fireball (shard), the
core's hooks, and the low-rating habits (Tail under their tower, Breathe Fire with Tail's mana gone)."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

HERO = "npc_dota_hero_dragon_knight"
SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_dragon_knight", { team = RAD, loc = V(0, 0), level = 7, damage = 65 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
local tn = o.target and (o.target._name or o.target.name)
return { ability = o.ability, why = o.why, target = tn }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def run(hx, body):
    return table(hx.lua_(SETUP + body))


# ------------------------------------------------------------------------------------------- lane
def test_lane_trade_is_tail_then_breathe(hx):
    r = run(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(160, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { odds = 0.62 } })
local o = H.think(ctx, "lane")
local res, act = H.issue(ctx, o)
H.advance(0.3)
local o2 = H.think(ctx, "lane")
return { first = o.why, act = act, second = o2 and o2.why or "none" }
""")
    assert r["first"] == "tail trade" and r["act"] == "Action_UseAbilityOnEntity" and r["second"] == "seq breathe", r


def test_no_tail_trade_under_their_tower_at_the_top(hx):
    top = _tail_dive(hx, 1)
    low = _tail_dive(hx, 0.05)
    assert top == 0 and low >= 4, (top, low)


def _tail_dive(hx, s):
    return hx.lua_("""
local n = 0
for i = 1, 40 do
  H.reset()
  local V = H.V
  local b = H.hero("npc_dota_hero_dragon_knight", { team = 2, loc = V(0, 0), level = 7 })
  b.klRng = { s = 1000 + i * 7919 }
  local v = H.hero("npc_dota_hero_lina", { team = 3, loc = V(160, 0) })
  local tw = H.creep(3, V(600, 0), 1800)
  local c = H.ctx(b, { foes = { v }, s = %s, perfect = %s, fight = { odds = 0.62, killChance = 0.5 } })
  c.towers.enemy = tw
  local o = H.think(c, "lane")
  if o ~= nil and o.why == "tail trade" then n = n + 1 end
end
return n
""" % (repr(float(s)), "true" if s >= 1 else "false"))


def test_breathe_takes_a_last_hit_and_their_hero(hx):
    o = think(hx, """
H.creep(DIRE, V(400, 0), 100) H.creep(DIRE, V(450, 120), 500)
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 40) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { odds = 0.5 } })
""", sit="lane")
    assert o and o["why"] == "breathe last hit + hero", o


def test_breathe_keeps_tails_mana_at_the_top_and_wastes_it_low(hx):
    scene = """
bot._mana = 150
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
return { foes = { v }, fight = { odds = 0.5 } }
"""
    top = rated_count(hx, HERO, scene, "lane", 1, 'o.ability == "dragon_knight_breathe_fire"', level=7)
    low = rated_count(hx, HERO, scene, "lane", 0.05, 'o.why == "breathe (no mana left)"', level=7)
    assert top == 0 and low >= 4, (top, low)


def test_safe_lane_dk_clears_three_last_hits_with_breathe(hx):
    o = think(hx, """
H.creep(DIRE, V(400, 0), 100) H.creep(DIRE, V(500, 30), 120) H.creep(DIRE, V(600, -40), 90)
ctx = H.ctx(bot, { foes = {}, s = 1, pos = 1 })
""", sit="lane")
    assert o and o["why"] == "breathe 3 last hits", o


def test_lane_plan_trades_harder_with_health(hx):
    r = run(hx, """
ctx = H.ctx(bot, { foes = {}, s = 1 })
local p = ctx.hero.Lane(ctx, { harass = 0.4, standOff = 0 })
bot._hp = 500
ctx = H.ctx(bot, { foes = {}, s = 1 })
local p2 = ctx.hero.Lane(ctx, { harass = 0.4, standOff = 0 })
return { h = p.harass, so = p.standOff, h2 = p2.harass }
""")
    assert r["h"] > 0.4 and r["so"] == 0 and abs(r["h2"] - 0.4) < 1e-9, r


# ------------------------------------------------------------------------------------------- fights
def test_form_comes_before_the_fight(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["ability"] == "dragon_knight_elder_dragon_form", o


def test_in_form_tail_reaches_from_range(hx):
    o = think(hx, """
bot._range = 500
bot:GetAbilityByName("dragon_knight_dragon_tail")._range = 500
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(450, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "tail", o


def test_no_tail_on_a_stunned_target(hx):
    o = think(hx, """
bot._range = 500
bot:GetAbilityByName("dragon_knight_dragon_tail")._range = 500
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(300, 0), stunned = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["ability"] == "dragon_knight_breathe_fire", o


def test_tail_stops_a_channel(hx):
    o = think(hx, """
bot._range = 500
bot:GetAbilityByName("dragon_knight_dragon_tail")._range = 500
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(300, 0) })
local b = H.hero("npc_dota_hero_crystal_maiden", { team = DIRE, loc = V(400, 100), channeling = true })
ctx = H.ctx(bot, { foes = { a, b }, s = 1, fight = { shouldFight = false } })
""")
    assert o and o["why"] == "tail the channel" and o["target"] == "npc_dota_hero_crystal_maiden", o


def test_blink_tail_breathe(hx):
    r = run(hx, """
bot = H.hero("npc_dota_hero_dragon_knight", { team = RAD, loc = V(0, 0), level = 12, items = { "item_blink" } })
bot._range = 500
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1000, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o = H.think(ctx, "fight")
return { a = o.ability, why = o.why }
""")
    assert r["a"] == "item_blink" and r["why"] == "blink tail", r


def test_breathe_through_two_heroes(hx):
    o = think(hx, """
bot._range = 500
bot:GetAbilityByName("dragon_knight_dragon_tail")._cdLeft = 5
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(650, 60) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o and o["why"] == "breathe 2h", o


def test_retreat_tails_the_chaser(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(150, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o and o["why"] == "tail the chaser", o


# ------------------------------------------------------------------------------------------- form farming / pushing
def test_form_farm_needs_level_two(hx):
    body = """
bot = H.hero("npc_dota_hero_dragon_knight", { team = RAD, loc = V(0, 0), level = %d })
local units = {}
for i = 1, 5 do units[i] = H.neutral(V(200 + 40 * i, 0), 700) end
ctx = H.ctx(bot, { foes = {}, s = 1 })
local o = ctx.hero.Farm(ctx, { units = units, hp = 3500 })
return { a = o and o.ability or "none", why = o and o.why }
"""
    lvl6 = run(hx, body % 6)
    lvl12 = run(hx, body % 12)
    assert lvl6["a"] != "dragon_knight_elder_dragon_form" and lvl12["why"] == "dragon form farm", (lvl6, lvl12)


def test_form_farm_is_a_rated_habit(hx):
    src = """
local n = 0
for i = 1, 40 do
  H.reset()
  local V = H.V
  local b = H.hero("npc_dota_hero_dragon_knight", { team = 2, loc = V(0, 0), level = 12 })
  b.klRng = { s = 1000 + i * 7919 }
  local units = {}
  for k = 1, 5 do units[k] = H.neutral(V(200 + 40 * k, 0), 700) end
  local c = H.ctx(b, { foes = {}, s = %s, perfect = %s })
  local o = c.hero.Farm(c, { units = units, hp = 3500 })
  if o ~= nil and o.why == "dragon form farm" then n = n + 1 end
end
return n
"""
    top = hx.lua_(src % ("1.0", "true"))
    low = hx.lua_(src % ("0.1", "false"))
    assert top == 40 and low == 0, (top, low)


def test_form_for_a_tower_push(hx):
    o = think(hx, """
local tw = H.creep(DIRE, V(700, 0), 1800)
H.creep(RAD, V(500, 0), 500) H.creep(RAD, V(520, 50), 500)
ctx = H.ctx(bot, { foes = {}, s = 1 })
ctx.towers.enemy = tw
""", sit="push")
    assert o and o["why"] == "dragon form push", o


def test_breathe_clears_a_line_of_creeps(hx):
    r = run(hx, """
bot:GetAbilityByName("dragon_knight_elder_dragon_form")._cdLeft = 50
local units = { H.creep(DIRE, V(300, 0), 500), H.creep(DIRE, V(450, 30), 500), H.creep(DIRE, V(600, -30), 500) }
ctx = H.ctx(bot, { foes = {}, s = 1 })
local o = ctx.hero.Farm(ctx, { units = units, hp = 1500 })
return { why = o and o.why }
""")
    assert r["why"] == "breathe clear 3", r


def test_fireball_with_the_shard_on_held_target(hx):
    o = think(hx, """
bot = H.hero("npc_dota_hero_dragon_knight", { team = RAD, loc = V(0, 0), level = 12, hidden = { dragon_knight_fireball = false } })
bot._range = 500
bot:GetAbilityByName("dragon_knight_dragon_tail")._cdLeft = 5
bot:GetAbilityByName("dragon_knight_breathe_fire")._cdLeft = 5
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0), stunned = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["ability"] == "dragon_knight_fireball", o


def test_lasthit_hook_breathes_two_creeps(hx):
    r = run(hx, """
local a = H.creep(DIRE, V(500, 0), 80) H.creep(DIRE, V(600, 20), 90)
ctx = H.ctx(bot, { foes = {}, s = 1 })
local o = ctx.hero.LastHit(ctx, a, 80)
return { why = o and o.why }
""")
    assert r["why"] == "breathe secures last hit", r
