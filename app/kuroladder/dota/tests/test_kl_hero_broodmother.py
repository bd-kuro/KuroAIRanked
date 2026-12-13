"""Broodmother (kl/heroes/broodmother.lua): webs laid ahead (weak Broods drop them where they stand), not twice on
the same spot, Spiderlings as a creep last hit (not on a full creep) and as the finish, Hunger when on the hero."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_broodmother", { team = RAD, loc = V(0, 0), level = 12, damage = 70 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, x = o.loc and o.loc.x }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


LANE = """
bot:GetAbilityByName("broodmother_spawn_spiderlings")._cdLeft = 5
H.creep(DIRE, V(1100, 0), 500)
"""


def test_web_ahead_then_not_again(hx):
    r = table(hx.lua_(SETUP + LANE + """
ctx = H.ctx(bot, { foes = {}, s = 1 })
local o1 = H.think(ctx, "lane")
ctx.mem.lastCast = { name = "broodmother_spin_web", at = H.G.GameTime() }
H.advance(0.5)
local o2 = H.think(ctx, "lane")
return { o1 and o1.why, o1 and o1.loc.x, o2 and o2.ability or "none" }
"""))
    assert r[1] == "web lane" and r[2] > 300 and r[3] != "broodmother_spin_web", r


def test_weak_broods_web_where_they_stand(hx):
    scene = LANE + "return { foes = {} }"
    check = 'o.ability == "broodmother_spin_web" and o.loc.x < 50'
    top = rated_count(hx, "npc_dota_hero_broodmother", scene, "lane", 1, check, level=12)
    low = rated_count(hx, "npc_dota_hero_broodmother", scene, "lane", 0.05, check, level=12)
    assert top == 0 and low >= 12, (top, low)


def test_spiderlings_last_hit_not_full_creep(hx):
    r = table(hx.lua_(SETUP + """
local low = H.creep(DIRE, V(500, 0), 150)
local full = H.creep(DIRE, V(450, 100), 550)
ctx = H.ctx(bot, { foes = {}, s = 1 })
local o = ctx.hero.LastHit(ctx, low, 150)
local o2 = ctx.hero.LastHit(ctx, full, 550)
return { o and o.ability, o2 and o2.ability or "none" }
"""))
    assert r[1] == "broodmother_spawn_spiderlings" and r[2] == "none", r


def test_spiderlings_finish_and_hunger_in_reach(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0), hp = 180 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "spiderlings kill", o
    o2 = think(hx, """
bot:GetAbilityByName("broodmother_spawn_spiderlings")._cdLeft = 5
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(150, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o2 and o2["why"] == "hunger", o2
