"""Dark Seer (kl/heroes/dark_seer.lua): Vacuum on two, blink-Vacuum, the Wall right after the Vacuum, the Surge save,
Ion Shell for farming and on their lane creep, and the weak Seer who vacuums a lone hero."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

HERO = "npc_dota_hero_dark_seer"
SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("%s", { team = RAD, loc = V(0, 0), level = %%(level)d })
""" % HERO
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, on = o.on, why = o.why, tname = o.target and (o.target._name or o.target.name) }
"""


def think(hx, body, sit="fight", level=12):
    return table(hx.lua_(SETUP % {"level": level} + body + RET % sit))


def test_vacuum_two(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
local w = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(600, 200) })
ctx = H.ctx(bot, { foes = { v, w }, s = 1 })
""")
    assert o["ability"] == "dark_seer_vacuum" and o["why"] == "vacuum 2", o


def test_blink_for_vacuum(hx):
    o = think(hx, """
bot._items[0] = H.newAb(bot, "item_blink", 1, 0, true)
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1300, 0) })
local w = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(1400, 200) })
ctx = H.ctx(bot, { foes = { v, w }, s = 1 })
""")
    assert o["ability"] == "item_blink" and o["why"] == "blink for vacuum 2", o


def test_wall_right_after_vacuum(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
bot:GetAbilityByName("dark_seer_vacuum")._cdLeft = 30
ctx.mem.lastCast = { name = "dark_seer_vacuum", at = H.G.GameTime() - 0.3 }
""")
    assert o["ability"] == "dark_seer_wall_of_replica" and o["why"].startswith("wall after vacuum"), o


def test_surge_saves_the_chased_ally(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_sniper", { team = RAD, loc = V(300, 0), hp = 200, maxHp = 1400 })
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o["ability"] == "dark_seer_surge" and o["tname"] == "npc_dota_hero_sniper", o


def test_shell_himself_to_farm(hx):
    o = think(hx, """
H.neutral(V(300, 0), 400)
H.neutral(V(350, 80), 400)
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="farm")
    assert o["ability"] == "dark_seer_ion_shell" and o["tname"] == HERO, o


def test_shell_their_creep_next_to_their_heroes(hx):
    o = think(hx, """
H.creep(DIRE, V(600, 0), 500)
local v = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(750, 50) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="lane")
    assert o["ability"] == "dark_seer_ion_shell" and o["why"] == "shell their creep", o


def test_weak_seer_vacuums_one_hero(hx):
    scene = """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
return { foes = { v } }
"""
    low = rated_count(hx, HERO, scene, "fight", 0.05, 'o.ability == "dark_seer_vacuum"', level=12)
    top = rated_count(hx, HERO, scene, "fight", 1, 'o.ability == "dark_seer_vacuum"', level=12)
    assert low >= 8 and top == 0, (low, top)
