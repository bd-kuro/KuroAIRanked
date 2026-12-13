"""H.Dodge (the core asks it when a projectile is coming, INTERFACES rev 3): heroes2 modules answer a disable in
flight with their own disjoint / immunity, and ignore a harmless one."""
import pytest

from kl_heroes_common import hx, table  # noqa: F401

CASES = [
    ("npc_dota_hero_phantom_lancer", "phantom_lancer_doppelwalk"),
    ("npc_dota_hero_juggernaut", "juggernaut_blade_fury"),
    ("npc_dota_hero_life_stealer", "life_stealer_rage"),
    ("npc_dota_hero_faceless_void", "faceless_void_time_walk"),
    ("npc_dota_hero_riki", "riki_tricks_of_the_trade"),
]


@pytest.mark.parametrize("hero,spell", CASES)
def test_dodge_a_stun_in_flight_not_a_harmless_one(hx, hero, spell):
    r = table(hx.lua_("""
H.reset()
local V = H.V
local bot = H.hero("%s", { team = 2, loc = V(0, 0), level = 12 })
local sven = H.hero("npc_dota_hero_sven", { team = 3, loc = V(500, 0), level = 12 })
local wd = H.hero("npc_dota_hero_witch_doctor", { team = 3, loc = V(600, 0), level = 12 })
local ctx = H.ctx(bot, { foes = { sven, wd }, s = 1 })
local o = ctx.hero.Dodge(ctx, { kind = "tracking", src = sven, ability = sven:GetAbilityByName("sven_storm_bolt"), loc = V(300, 0), eta = 0.6 })
local o2 = ctx.hero.Dodge(ctx, { kind = "tracking", src = wd, ability = wd:GetAbilityByName("witch_doctor_voodoo_restoration"), loc = V(300, 0), eta = 0.6 })
return { o and o.ability or "none", o2 and o2.ability or "none" }
""" % hero))
    assert r == {1: spell, 2: "none"}, r
