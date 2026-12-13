"""Spectre (kl/heroes/spectre.lua): Haunt into a team-mate's far fight then Reality onto that hero (re-read live), the
dagger out and on runners, Shadow Step onto the target."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_spectre", { team = RAD, loc = V(0, 0), level = 12, damage = 90 })
"""


def test_haunt_then_reality_into_a_far_fight(hx):
    r = table(hx.lua_(SETUP + """
local w = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(5000, 0) })
local a = H.hero("npc_dota_hero_sniper", { team = RAD, loc = V(5300, 0) })
ctx = H.ctx(bot, { foes = { w }, s = 1 })
ctx.foes = {}
ctx.W.allies = { [a._pid] = H.A(a) }
local o1 = H.think(ctx, "farm")
bot:GetAbilityByName("spectre_haunt")._cdLeft = 100
H.advance(0.4)
local o2 = H.think(ctx, "farm")
return { o1 and o1.why, o2 and o2.why, o2 and o2.loc and o2.loc.x }
"""))
    assert r[1] == "haunt" and r[2] == "reality" and r[3] == 5000, r


def test_reality_is_not_cast_on_a_lost_target(hx):
    r = table(hx.lua_(SETUP + """
local w = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(5000, 0) })
local a = H.hero("npc_dota_hero_sniper", { team = RAD, loc = V(5300, 0) })
ctx = H.ctx(bot, { foes = { w }, s = 1 })
ctx.foes = {}
ctx.W.allies = { [a._pid] = H.A(a) }
local o1 = H.think(ctx, "farm")
bot:GetAbilityByName("spectre_haunt")._cdLeft = 100
ctx.view[w._pid].live = false
ctx.view[w._pid].loc = nil
local o2 = H.think(ctx, "farm")
return { o1 and o1.why, o2 and o2.why or "none" }
"""))
    assert r == {1: "haunt", 2: "none"}, r


def test_dagger_out_and_chase(hx):
    r = table(hx.lua_(SETUP + """
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
local o = H.think(ctx, "retreat")
return o and o.why
"""))
    assert r == "dagger out", r
    r2 = table(hx.lua_(SETUP + """
bot:GetAbilityByName("spectre_shadow_step")._cdLeft = 9
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(900, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o = H.think(ctx, "fight")
return o and o.why
"""))
    assert r2 == "dagger chase", r2


def test_shadow_step_onto_the_target(hx):
    r = table(hx.lua_(SETUP + """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(900, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o = H.think(ctx, "fight")
return o and o.why
"""))
    assert r == "shadow step", r
