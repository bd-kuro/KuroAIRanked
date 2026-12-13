"""Dark Willow (kl/heroes/dark_willow.lua): Terrorize on two / the save, Bramble on a held hero (weak Willows bramble a
free one), Crown on the hero among his team, Shadow Realm dodges a stun."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_dark_willow", { team = RAD, loc = V(0, 0), level = 12 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, target = o.target and (o.target._name or o.target.name) }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_terrorize_two(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(800, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(900, 200) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o and o["why"] == "terrorize 2", o


def test_terrorize_the_divers_off_an_ally(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_sniper", { team = RAD, loc = V(600, 0), hp = 300 })
a._hitByHero = H.W.time
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(700, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1 })
""")
    assert o and o["why"] == "terrorize save", o


def test_crown_the_hero_in_his_team(hx):
    o = think(hx, """
bot:GetAbilityByName("dark_willow_terrorize")._cdLeft = 60
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 500) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(600, 0) })
local c = H.hero("npc_dota_hero_sven", { team = DIRE, loc = V(700, 150) })
ctx = H.ctx(bot, { foes = { a, b, c }, s = 1, target = a })
""")
    assert o and o["ability"] == "dark_willow_cursed_crown" and o["target"] in ("npc_dota_hero_lion", "npc_dota_hero_sven"), o


def test_weak_willow_brambles_a_free_hero(hx):
    scene = """
bot:GetAbilityByName("dark_willow_terrorize")._cdLeft = 60
bot:GetAbilityByName("dark_willow_cursed_crown")._cdLeft = 9
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 0) })
return { foes = { v } }
"""
    check = 'o.ability == "dark_willow_bramble_maze"'
    top = rated_count(hx, "npc_dota_hero_dark_willow", scene, "fight", 1, check, level=12, pos=4)
    low = rated_count(hx, "npc_dota_hero_dark_willow", scene, "fight", 0.05, check, level=12, pos=4)
    assert top == 0 and low >= 10, (top, low)


def test_realm_dodges_a_stun(hx):
    r = table(hx.lua_(SETUP + """
local sven = H.hero("npc_dota_hero_sven", { team = DIRE, loc = V(500, 0), level = 12 })
local ctx = H.ctx(bot, { foes = { sven }, s = 1 })
local o = ctx.hero.Dodge(ctx, { kind = "tracking", src = sven, ability = sven:GetAbilityByName("sven_storm_bolt"), loc = V(300, 0), eta = 0.5 })
return { a = o and o.ability or "none" }
"""))
    assert r["a"] == "dark_willow_shadow_realm", r
