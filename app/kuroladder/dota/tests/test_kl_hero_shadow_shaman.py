"""Shadow Shaman (kl/heroes/shadow_shaman.lua): Hex then Shackles as the Hex ends (not stacked at the top), wards
on a held target or a tower, Ether Shock harass."""
from kl_heroes_common import hx, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_shadow_shaman", { team = RAD, loc = V(0, 0), level = 12 })
"""


def run(hx, body):
    return table(hx.lua_(SETUP + body))


def test_hex_then_shackles_when_it_runs_out(hx):
    r = run(hx, """
bot:GetAbilityByName("shadow_shaman_mass_serpent_ward")._cdLeft = 60
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o1 = H.think(ctx, "fight")
ctx.mem.lastCast = { name = o1.ability, at = H.G.GameTime() }
ctx.mem.casting = { target = ctx.foes[1] }
bot:GetAbilityByName("shadow_shaman_voodoo")._cdLeft = 12
v._hex = true
H.advance(0.5)
local o2 = H.think(ctx, "fight")
H.advance(2.3)
local o3 = H.think(ctx, "fight")
return { o1.ability, o2 and o2.ability or "none", o3 and o3.ability or "none" }
""")
    assert r[1] == "shadow_shaman_voodoo" and r[2] != "shadow_shaman_shackles" and r[3] == "shadow_shaman_shackles", r


def test_wards_on_a_held_target(hx):
    r = run(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(450, 0), stunned = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o = H.think(ctx, "fight")
return o and o.why
""")
    assert r == "wards on target"


def test_wards_push_a_lone_tower(hx):
    r = run(hx, """
local tw = H.creep(DIRE, V(600, 0), 1800, "npc_dota_badguys_tower1_mid")
tw._kind = "tower"
ctx = H.ctx(bot, { foes = {}, s = 1 })
ctx.towers.enemy = tw
local o = H.think(ctx, "push")
return o and o.why
""")
    assert r == "wards tower"
