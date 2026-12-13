"""Vengeful Spirit (kl/heroes/vengefulspirit.lua): swap save kept, Missile channel / chaser / start of the kill (weak
ones waste it in lane), Swap pulls a lone enemy into her team, Wave of Terror."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_vengefulspirit", { team = RAD, loc = V(0, 0), level = 12 })
"""


def run(hx, body):
    return table(hx.lua_(SETUP + body))


def test_missile_channel_and_chaser(hx):
    r = run(hx, """
local v = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(600, 0), channeling = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o = H.think(ctx, "lane") return o and o.why
""")
    assert r == "missile channel", r
    r2 = run(hx, """
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(300, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
local o = H.think(ctx, "retreat") return o and o.why
""")
    assert r2 == "missile chaser", r2


def test_weak_vs_wastes_missile_in_lane(hx):
    scene = """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
return { foes = { v } }
"""
    check = 'o.ability == "vengefulspirit_magic_missile"'
    top = rated_count(hx, "npc_dota_hero_vengefulspirit", scene, "lane", 1, check, level=8)
    low = rated_count(hx, "npc_dota_hero_vengefulspirit", scene, "lane", 0.05, check, level=8)
    assert top == 0 and low >= 10, (top, low)


def test_swap_pulls_a_lone_enemy(hx):
    r = run(hx, """
bot:GetAbilityByName("vengefulspirit_magic_missile")._cdLeft = 9
local a = H.hero("npc_dota_hero_axe", { team = RAD, loc = V(-100, 100) })
local b = H.hero("npc_dota_hero_sniper", { team = RAD, loc = V(-150, -100) })
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(900, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { a, b }, s = 1 })
local o = H.think(ctx, "fight") return o and o.why
""")
    assert r == "swap pull", r


def test_swap_saves_a_dying_core_and_not_a_support(hx):
    body = """
local a = H.hero("npc_dota_hero_antimage", { team = RAD, loc = V(700, 300), hp = 200, pos = %d })
a.WasRecentlyDamagedByAnyHero = function() return true end
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(900, 300) })
bot:GetAbilityByName("vengefulspirit_magic_missile")._cdLeft = 9
ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1 })
ctx.allies[1].pos = %d
local o = H.think(ctx, "fight") return o and o.why
"""
    assert run(hx, body % (1, 1)) == "swap save"
    assert run(hx, body % (5, 5)) != "swap save"


def test_missile_peels_a_hurt_team_mate(hx):
    r = run(hx, """
local a = H.hero("npc_dota_hero_crystal_maiden", { team = RAD, loc = V(400, 200), hp = 150 })
local v = H.hero("npc_dota_hero_slark", { team = DIRE, loc = V(550, 250) })
local far = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1300, -200) })
ctx = H.ctx(bot, { foes = { far, v }, allies = { a }, s = 1, fight = { shouldFight = false } })
local o = H.think(ctx, "fight") return o and (o.why .. ":" .. tostring(o.target == v))
""")
    assert r == "missile peel:true", r


def test_weak_vs_swaps_into_their_team(hx):
    scene = """
bot:GetAbilityByName("vengefulspirit_magic_missile")._cdLeft = 9
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(900, 0) })
local w = H.hero("npc_dota_hero_axe", { team = DIRE, loc = V(1000, 150) })
return { foes = { v, w } }
"""
    check = 'o.ability == "vengefulspirit_nether_swap"'
    top = rated_count(hx, "npc_dota_hero_vengefulspirit", scene, "fight", 1, check, level=12)
    low = rated_count(hx, "npc_dota_hero_vengefulspirit", scene, "fight", 0.05, check, level=12)
    assert top == 0 and low >= 6, (top, low)
