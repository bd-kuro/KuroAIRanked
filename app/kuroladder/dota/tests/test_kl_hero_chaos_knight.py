"""Chaos Knight (kl/heroes/chaos_knight.lua): Rift then Bolt (weak CKs bolt from range first), Bolt on channels and
kills, no Rift into their team, Phantasm as the fight starts and as a disjoint, armlet."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_chaos_knight", { team = RAD, loc = V(0, 0), level = 12, damage = 90 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_rift_then_bolt(hx):
    r = table(hx.lua_(SETUP + """
bot:GetAbilityByName("chaos_knight_phantasm")._cdLeft = 30
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(550, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o1 = H.think(ctx, "fight")
bot:GetAbilityByName("chaos_knight_reality_rift")._cdLeft = 8
bot._loc = V(400, 0) ctx.me.loc = bot._loc
H.advance(0.3)
local o2 = H.think(ctx, "fight")
return { o1 and o1.ability, o2 and o2.why }
"""))
    assert r[1] == "chaos_knight_reality_rift" and r[2] == "bolt after rift", r


def test_bolt_on_a_channel(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_crystal_maiden", { team = DIRE, loc = V(500, 0), channeling = true })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""")
    assert o and o["why"] == "bolt channel", o


def test_no_rift_into_their_team(hx):
    o = think(hx, """
bot:GetAbilityByName("chaos_knight_phantasm")._cdLeft = 30
bot:GetAbilityByName("chaos_knight_chaos_bolt")._cdLeft = 5
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(650, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(800, 200) })
local c = H.hero("npc_dota_hero_sven", { team = DIRE, loc = V(800, -200) })
local d = H.hero("npc_dota_hero_axe", { team = DIRE, loc = V(950, 0) })
ctx = H.ctx(bot, { foes = { a, b, c, d }, s = 1 })
""")
    assert o is None or o["ability"] != "chaos_knight_reality_rift", o


def test_phantasm_as_the_fight_starts(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(650, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(800, 200) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o and o["ability"] == "chaos_knight_phantasm", o


def test_phantasm_dodges_a_big_projectile(hx):
    r = hx.lua_(SETUP + """
local v = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local ab = v:GetAbilityByName("lion_impale") or v:GetAbilityByName("lion_finger_of_death")
local o = ctx.hero.Dodge(ctx, { kind = "tracking", ability = v:GetAbilityByName("lion_voodoo"), eta = 0.3 })
return o and o.why
""")
    assert r == "phantasm dodge", r


def test_weak_cks_bolt_from_range_before_the_rift(hx):
    scene = """
bot:GetAbilityByName("chaos_knight_phantasm")._cdLeft = 30
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(550, 0) })
return { foes = { v } }
"""
    top = rated_count(hx, "npc_dota_hero_chaos_knight", scene, "fight", 1, 'o.ability == "chaos_knight_chaos_bolt"', level=12)
    low = rated_count(hx, "npc_dota_hero_chaos_knight", scene, "fight", 0.05, 'o.ability == "chaos_knight_chaos_bolt"', level=12)
    assert top == 0 and low >= 25, (top, low)
