"""Clockwerk (kl/heroes/rattletrap.lua): Cogs only with the target inside the ring, Battery in 275, Hookshot on a
clear line (and the weak Clock who hooks through a creep), the Flare kill, the hook escape onto a far ally."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

HERO = "npc_dota_hero_rattletrap"
SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("%s", { team = RAD, loc = V(0, 0), level = %%(level)d })
""" % HERO
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, on = o.on, why = o.why, tname = o.target and (o.target._name or o.target.name),
  x = o.loc and o.loc.x }
"""


def think(hx, body, sit="fight", level=12):
    return table(hx.lua_(SETUP % {"level": level} + body + RET % sit))


def test_cogs_with_the_target_inside(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(100, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o["ability"] == "rattletrap_power_cogs" and o["why"] == "cogs trap", o


def test_battery_not_cogs_at_the_ring_edge(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(240, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o["ability"] == "rattletrap_battery_assault", o


def test_hookshot_on_a_clear_line(hx):
    o = think(hx, """
bot:GetAbilityByName("rattletrap_rocket_flare")._cdLeft = 10
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1300, 0), steady = 0.2 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o["ability"] == "rattletrap_hookshot" and abs(o["x"] - 1300) < 5, o


BLOCKED = """
bot:GetAbilityByName("rattletrap_rocket_flare")._cdLeft = 10
H.creep(DIRE, V(700, 10), 500)
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1300, 0), steady = 0.2 })
"""


def test_weak_clock_hooks_through_a_creep(hx):
    scene = BLOCKED + "return { foes = { v } }\n"
    low = rated_count(hx, HERO, scene, "fight", 0.05, 'o.ability == "rattletrap_hookshot"', level=12)
    top = rated_count(hx, HERO, scene, "fight", 1, 'o.ability == "rattletrap_hookshot"', level=12)
    assert low >= 5 and top == 0, (low, top)


def test_flare_kill_far_away(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(2500, 0), hp = 90, maxHp = 1200 })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="lane")
    assert o["ability"] == "rattletrap_rocket_flare" and o["why"] == "flare kill", o


def test_hook_out_onto_a_far_ally(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_sniper", { team = RAD, loc = V(-1800, 0) })
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(300, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o["ability"] == "rattletrap_hookshot" and o["why"] == "hook out", o
