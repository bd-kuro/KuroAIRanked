"""Spirit Breaker and Magnus (kl/heroes/spirit_breaker.lua, magnataur.lua)."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401


def run(hx, hero, body):
    return table(hx.lua_("""
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("%s", { team = RAD, loc = V(0, 0), level = 14 })
""" % hero + body))


def test_sb_charges_the_lone_low_hero_not_the_group(hx):
    r = run(hx, "npc_dota_hero_spirit_breaker", """
local lone = H.hero("npc_dota_hero_crystal_maiden", { team = DIRE, loc = V(3000, 0), hp = 300, maxHp = 1000 })
local g1 = H.hero("npc_dota_hero_sven", { team = DIRE, loc = V(-3000, 500), hp = 900, maxHp = 1000 })
local g2 = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(-3100, 600) })
ctx = H.ctx(bot, { foes = {}, s = 1 })
for _, u in ipairs({ lone, g1, g2 }) do local e = H.E(u) e.at = H.G.GameTime() ctx.view[e.pid] = e end
local o = H.think(ctx, "farm")
return { o and o.ability, o and o.target and o.target._name }
""")
    assert r[1] == "spirit_breaker_charge_of_darkness" and r[2] == "npc_dota_hero_crystal_maiden", r


def test_sb_holds_still_while_charging(hx):
    r = run(hx, "npc_dota_hero_spirit_breaker", """
local v = H.hero("npc_dota_hero_crystal_maiden", { team = DIRE, loc = V(3000, 0) })
ctx = H.ctx(bot, { foes = {}, s = 1 })
ctx.mem.lastCast = { name = "spirit_breaker_charge_of_darkness", at = H.G.GameTime() }
ctx.mem.casting = { target = v }
bot:GetAbilityByName("spirit_breaker_bulldoze")._cdLeft = 10
local o = H.think(ctx, "farm")
local out = {}
ctx.hero.Propose(ctx, out)
return { o and o.ability or "none", out[1] and out[1].why }
""")
    assert r[1] == "none" and r[2] == "sb charging", r


def test_magnus_blink_rp_then_skewer_home(hx):
    r = run(hx, "npc_dota_hero_magnataur", """
bot._items[0] = H.newAb(bot, "item_blink", 1, 0, true)
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1000, 50) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(1100, -100) })
local ally = H.hero("npc_dota_hero_juggernaut", { team = RAD, loc = V(-300, 0) })
ctx = H.ctx(bot, { foes = { a, b }, allies = { ally }, s = 1 })
local o1 = H.think(ctx, "fight")
bot._loc = V(1050, 0) ctx.me.loc = bot._loc
for _, f in ipairs(ctx.foes) do f.loc = f.unit._loc end
H.advance(0.1)
local o2 = H.think(ctx, "fight")
H.advance(0.5)
local o3 = H.think(ctx, "fight")
return { o1.ability, o2 and o2.ability, o3 and o3.ability, o3 and o3.loc and o3.loc.x }
""")
    assert r[1] == "item_blink" and r[2] == "magnataur_reverse_polarity" and r[3] == "magnataur_skewer", r
    assert r[4] < 1050, r


def test_magnus_empowers_the_core(hx):
    r = run(hx, "npc_dota_hero_magnataur", """
local ally = H.hero("npc_dota_hero_juggernaut", { team = RAD, loc = V(300, 0) })
ally._pos = 1
ctx = H.ctx(bot, { foes = {}, allies = { ally }, s = 1 })
local o = H.think(ctx, "farm")
return o and o.why
""")
    assert r == "empower core"
