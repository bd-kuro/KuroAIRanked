"""Death Prophet (kl/heroes/death_prophet.lua): Silence the casters (a weak DP silences a lone right-clicker), Silence
a channel, Exorcism as the fight starts, Siphon once per target, Crypt Swarm farm."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_death_prophet", { team = RAD, loc = V(0, 0), level = 10 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_silence_the_casters(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(800, 150) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o and o["why"] == "silence 2", o


def test_weak_dp_silences_a_right_clicker(hx):
    scene = """
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(600, 0) })
return { foes = { v } }
"""
    top = rated_count(hx, "npc_dota_hero_death_prophet", scene, "fight", 1, 'o.ability == "death_prophet_silence"')
    low = rated_count(hx, "npc_dota_hero_death_prophet", scene, "fight", 0.05, 'o.ability == "death_prophet_silence"')
    assert top == 0 and low >= 15, (top, low)


def test_silence_a_channel(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_crystal_maiden", { team = DIRE, loc = V(800, 0), channeling = true })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="lane")
    assert o and o["why"] == "silence channel", o


def test_exorcism_as_the_fight_starts(hx):
    o = think(hx, """
bot:GetAbilityByName("death_prophet_silence")._cdLeft = 9
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["ability"] == "death_prophet_exorcism", o


def test_siphon_once_per_target(hx):
    r = table(hx.lua_(SETUP + """
bot:GetAbilityByName("death_prophet_silence")._cdLeft = 9
bot:GetAbilityByName("death_prophet_exorcism")._cdLeft = 90
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o1 = H.think(ctx, "fight")
ctx.mem.casting = { name = "death_prophet_spirit_siphon", at = GameTime(), till = GameTime(), target = ctx.fight.target }
H.advance(1)
local o2 = H.think(ctx, "fight")
return { a = o1 and o1.ability, b = o2 and o2.ability or "none" }
"""))
    assert r["a"] == "death_prophet_spirit_siphon" and r["b"] != "death_prophet_spirit_siphon", r


def test_swarm_farms_a_wave(hx):
    o = think(hx, """
H.creep(DIRE, V(200, 0)) H.creep(DIRE, V(400, 20)) H.creep(DIRE, V(600, -20))
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="farm")
    assert o and o["ability"] == "death_prophet_carrion_swarm", o
