"""Nyx Assassin (kl/heroes/nyx_assassin.lua): Mind Flare on the high-mana hero (weak Nyxes flare the strength focus),
Impale through two, Vendetta in / out, Carapace on a stun in flight (not on a heal)."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_nyx_assassin", { team = RAD, loc = V(0, 0), level = 12 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, target = o.target and (o.target._name or o.target.name) }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_flare_the_caster(hx):
    o = think(hx, """
bot:GetAbilityByName("nyx_assassin_impale")._cdLeft = 9
bot:GetAbilityByName("nyx_assassin_vendetta")._cdLeft = 60
local sven = H.hero("npc_dota_hero_sven", { team = DIRE, loc = V(400, 0), maxMana = 300 })
local lina = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 200), maxMana = 1400 })
ctx = H.ctx(bot, { foes = { sven, lina }, s = 1, target = sven })
""")
    assert o and o["ability"] == "nyx_assassin_jolt" and o["target"] == "npc_dota_hero_lina", o


def test_weak_nyx_flares_the_strength_focus(hx):
    scene = """
bot:GetAbilityByName("nyx_assassin_impale")._cdLeft = 9
bot:GetAbilityByName("nyx_assassin_vendetta")._cdLeft = 60
bot:GetAbilityByName("nyx_assassin_spiked_carapace")._cdLeft = 9
local sven = H.hero("npc_dota_hero_sven", { team = DIRE, loc = V(400, 0), maxMana = 300 })
local lina = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 200), maxMana = 1400 })
return { foes = { sven, lina }, target = sven }
"""
    check = 'o.ability == "nyx_assassin_jolt" and o.target._name == "npc_dota_hero_sven"'
    top = rated_count(hx, "npc_dota_hero_nyx_assassin", scene, "fight", 1, check, level=12)
    low = rated_count(hx, "npc_dota_hero_nyx_assassin", scene, "fight", 0.05, check, level=12)
    assert top == 0 and low >= 10, (top, low)


def test_impale_two(hx):
    o = think(hx, """
bot:GetAbilityByName("nyx_assassin_vendetta")._cdLeft = 60
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(300, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(650, 40) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o and o["why"] == "impale two", o


def test_vendetta_in_and_out(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1200, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "vendetta in", o
    o = think(hx, """
bot._hp = 500
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="retreat")
    assert o and o["why"] == "vendetta out", o


def test_carapace_dodges_a_stun_not_a_heal(hx):
    r = table(hx.lua_(SETUP + """
local sven = H.hero("npc_dota_hero_sven", { team = DIRE, loc = V(500, 0), level = 12 })
local wd = H.hero("npc_dota_hero_witch_doctor", { team = DIRE, loc = V(600, 0), level = 12 })
local ctx = H.ctx(bot, { foes = { sven, wd }, s = 1 })
local o = ctx.hero.Dodge(ctx, { kind = "tracking", src = sven, ability = sven:GetAbilityByName("sven_storm_bolt"), loc = V(300, 0), eta = 0.5 })
local o2 = ctx.hero.Dodge(ctx, { kind = "tracking", src = wd, ability = wd:GetAbilityByName("witch_doctor_voodoo_restoration"), loc = V(300, 0), eta = 0.5 })
return { a = o and o.ability or "none", b = o2 and o2.ability or "none" }
"""))
    assert r == {"a": "nyx_assassin_spiked_carapace", "b": "none"}, r
