"""Phoenix (kl/heroes/phoenix.lua): Supernova when low and the egg lives (weak ones egg next to three hitters), Dive
out toward safety, Fire Spirits then every spirit launched, Sun Ray stopped when it has nothing."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_phoenix", { team = RAD, loc = V(0, 0), level = 12, damage = 50 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_supernova_low_against_one(hx):
    o = think(hx, """
bot._hp = 400
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["ability"] == "phoenix_supernova", o


def test_weak_phoenixes_egg_next_to_three_hitters(hx):
    scene = """
bot._hp = 400
local a = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(300, 0) })
local b = H.hero("npc_dota_hero_juggernaut", { team = DIRE, loc = V(0, 300) })
local c = H.hero("npc_dota_hero_sven", { team = DIRE, loc = V(-300, 0) })
return { foes = { a, b, c } }
"""
    check = 'o.ability == "phoenix_supernova"'
    top = rated_count(hx, "npc_dota_hero_phoenix", scene, "fight", 1, check, level=12)
    low = rated_count(hx, "npc_dota_hero_phoenix", scene, "fight", 0.05, check, level=12)
    assert top == 0 and low >= 20, (top, low)


def test_dive_out(hx):
    o = think(hx, """
bot:GetAbilityByName("phoenix_supernova")._cdLeft = 60
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o and o["why"] == "dive out", o


def test_spirits_then_launch(hx):
    r = table(hx.lua_(SETUP + """
bot:GetAbilityByName("phoenix_supernova")._cdLeft = 60
bot:GetAbilityByName("phoenix_icarus_dive")._cdLeft = 20
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(800, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o1 = H.think(ctx, "fight")
bot:GetAbilityByName("phoenix_fire_spirits")._cdLeft = 20
bot:GetAbilityByName("phoenix_launch_fire_spirit")._hidden = false
H.advance(0.2)
local o2 = H.think(ctx, "fight")
return { o1 and o1.ability, o2 and o2.ability }
"""))
    assert r[1] == "phoenix_fire_spirits" and r[2] == "phoenix_launch_fire_spirit", r


def test_sun_ray_stopped_on_nothing(hx):
    o = think(hx, """
bot:GetAbilityByName("phoenix_sun_ray_stop")._hidden = false
H.U.mem(bot).lastCast = { name = "phoenix_sun_ray", at = H.G.GameTime() - 2 }
ctx = H.ctx(bot, { foes = {}, s = 1 })
""")
    assert o and o["why"] == "sun ray stop", o
