"""Pudge (kl/heroes/pudge.lua): hook lines, hook value, the hook -> Rot -> Dismember chain, Rot on/off, Meat Shield,
the ally hook and the blink combo; the rating decides how clean the hooks are."""
from kl_heroes_common import hx, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_pudge", { team = RAD, loc = V(0, 0), level = %(level)d, facing = 0 })
"""


def think(hx, body, sit="fight", s=None, level=10):
    src = SETUP % {"level": level} + body + """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = type(o.ability) == "string" and o.ability or o.ability:GetName(), on = o.on, why = o.why,
  prio = o.prio, x = o.loc and o.loc.x, tpid = o.target and (o.target.pid or (o.target.GetPlayerID and o.target:GetPlayerID())) }
""" % sit
    return table(hx.lua_(src))


def test_hook_clear_line_on_low_hp_target(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(900, 0), hp = 350, maxHp = 900, steady = 0.9 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="lane")
    assert o is not None and o["ability"] == "pudge_meat_hook", o
    assert "kill" in o["why"]


def test_no_hook_through_a_creep(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(900, 0), hp = 350, maxHp = 900, steady = 0.9 })
H.creep(DIRE, V(450, 10), 400)
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="lane")
    assert o is None or o["ability"] != "pudge_meat_hook", o


def test_no_hook_at_a_juking_target_far_away_but_close_is_fine(hx):
    far = think(hx, """
local v = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(1100, 0), hp = 350, maxHp = 900, steady = 0.2 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="lane")
    assert far is None or far["ability"] != "pudge_meat_hook", far
    close = think(hx, """
local v = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(450, 0), hp = 350, maxHp = 900, steady = 0.2 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="lane")
    assert close is not None and close["ability"] == "pudge_meat_hook", close


def test_channeling_target_is_hooked_first(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_sven", { team = DIRE, loc = V(700, 300), hp = 400, maxHp = 2000, steady = 0.9 })
local b = H.hero("npc_dota_hero_crystal_maiden", { team = DIRE, loc = V(1000, -200), hp = 1200, maxHp = 1200, channeling = true })
ctx = H.ctx(bot, { foes = { a, b }, s = 1, fight = { odds = 0.6 } })
""")
    assert o["ability"] == "pudge_meat_hook" and "channel" in o["why"], o
    assert o["prio"] >= 0.9


def test_hooked_target_gets_rot_then_dismember(hx):
    src = SETUP % {"level": 10} + """
local v = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(150, 0), hp = 800, maxHp = 900 })
local w = H.hero("npc_dota_hero_axe", { team = DIRE, loc = V(-150, 30), hp = 300, maxHp = 2000 })
ctx = H.ctx(bot, { foes = { w, v }, s = 1 })
local L = H.G.require("bots/kl/heroes/hlib")
local hm = L.Mem(ctx)
hm.hookPid, hm.hookAt = v._pid, H.G.GameTime() - 0.8
local o1 = H.think(ctx, "fight")
bot:GetAbilityByName("pudge_rot")._toggle = true
local o2 = H.think(ctx, "fight")
return { o1.ability, o1.on, o2.ability, o2.target and o2.target:GetPlayerID(), v._pid }
"""
    r = table(hx.lua_(src))
    assert r[1] == "pudge_rot" and r[2] == "toggle", r
    assert r[3] == "pudge_dismember" and r[4] == r[5], r


def test_rot_turns_off_when_nobody_is_in_it(hx):
    o = think(hx, """
bot:GetAbilityByName("pudge_rot")._toggle = true
local v = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(1500, 0), hp = 900, maxHp = 900 })
bot:GetAbilityByName("pudge_meat_hook")._cdLeft = 5
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="lane")
    assert o is not None and o["ability"] == "pudge_rot" and o["why"] == "rot off", o


def test_offlane_pudge_rot_farms_a_camp(hx):
    o = think(hx, """
H.neutral(V(100, 50), 400) H.neutral(V(-60, 80), 400) H.neutral(V(40, -90), 400)
ctx = H.ctx(bot, { foes = {}, s = 1, pos = 3 })
""", sit="farm")
    assert o is not None and o["ability"] == "pudge_rot" and o["on"] == "toggle", o
    sup = think(hx, """
H.neutral(V(100, 50), 400) H.neutral(V(-60, 80), 400) H.neutral(V(40, -90), 400)
ctx = H.ctx(bot, { foes = {}, s = 1, pos = 5 })
""", sit="farm")
    assert sup is None, sup


def test_meat_shield_when_hit_in_a_fight(hx):
    o = think(hx, """
bot._hitAgo = 0.3
local v = H.hero("npc_dota_hero_sven", { team = DIRE, loc = V(150, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { threatToMe = 300 } })
""")
    assert o["ability"] == "pudge_flesh_heap", o


def test_hook_saves_a_fleeing_ally(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_crystal_maiden", { team = RAD, loc = V(900, 0), hp = 150, maxHp = 1000 })
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(1150, 0) })
bot:GetAbilityByName("pudge_dismember")._cdLeft = 10
ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1, fight = { shouldFight = false, odds = 0.3 } })
""", sit="retreat")
    assert o is not None and o["ability"] == "pudge_meat_hook" and "ally" in o["why"], o


def test_blink_combo_starts_with_a_blink(hx):
    src = SETUP % {"level": 14} + """
bot._items[0] = H.newAb(bot, "item_blink", 1, 0, true)
bot:GetAbilityByName("pudge_meat_hook")._cdLeft = 8
local v = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(1000, 0), hp = 700, maxHp = 1000 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o = H.think(ctx, "fight")
return ctx.mem.combo and ctx.mem.combo.combo.name or "none"
"""
    assert hx.lua_(src) == "blink_rot_dismember"


def test_hook_order_runs_through_the_core_and_leads(hx):
    src = SETUP % {"level": 10} + """
local v = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(800, 0), hp = 300, maxHp = 900, vel = V(0, 300), steady = 1 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o = H.think(ctx, "lane")
local res, act, ab, loc = H.issue(ctx, o)
return { res, act, loc and loc.y or 0 }
"""
    r = table(hx.lua_(src))
    assert r[1] == "cast" and r[2] == "Action_UseAbilityOnLocation", r
    assert r[3] > 100, "the hook is thrown ahead of a target walking up"


def test_low_rated_pudges_hook_through_creeps_sometimes_top_never(hx):
    src = """
local function count(s)
  local n = 0
  for i = 1, 40 do
    H.reset()
    local V = H.V
    local bot = H.hero("npc_dota_hero_pudge", { team = 2, loc = V(0, 0), level = 10, pid = 4 })
    bot._name = "npc_dota_hero_pudge"
    bot.klRng = { s = 1000 + i * 7919 }
    local v = H.hero("npc_dota_hero_lion", { team = 3, loc = V(900, 0), hp = 350, maxHp = 900, steady = 0.9 })
    H.creep(3, V(450, 10), 400)
    local ctx = H.ctx(bot, { foes = { v }, s = s, perfect = (s >= 1) })
    local o = H.think(ctx, "lane")
    if o ~= nil and o.ability == "pudge_meat_hook" then n = n + 1 end
  end
  return n
end
return { count(0.05), count(1) }
"""
    r = table(hx.lua_(src))
    assert 6 <= r[1] <= 34, r
    assert r[2] == 0, r
