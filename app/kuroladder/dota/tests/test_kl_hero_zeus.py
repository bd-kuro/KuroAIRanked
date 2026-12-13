"""Zeus (kl/heroes/zuus.lua): Wrath only when it kills (not on full heroes at the top), Bolt channel / kill, Arc farm
and long last hit, Arc harass keeps the Wrath's mana, Jump out facing safety."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_zuus", { team = RAD, loc = V(0, 0), level = 12 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_wrath_kills_a_low_hero_anywhere(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(5000, 0), hp = 250, maxHp = 1200 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="lane")
    assert o and o["ability"] == "zuus_thundergods_wrath", o


def test_no_wrath_on_full_heroes_at_the_top(hx):
    scene = """
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 0) })
local b = H.hero("npc_dota_hero_axe", { team = DIRE, loc = V(800, 100) })
return { foes = { a, b } }
"""
    top = rated_count(hx, "npc_dota_hero_zuus", scene, "fight", 1, 'o.ability == "zuus_thundergods_wrath"', level=12)
    low = rated_count(hx, "npc_dota_hero_zuus", scene, "fight", 0.05, 'o.ability == "zuus_thundergods_wrath"', level=12)
    assert top == 0 and low >= 10, (top, low)


def test_bolt_channel_and_jump_out(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(600, 0), channeling = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="lane")
    assert o and o["why"] == "bolt channel", o
    o2 = think(hx, """
bot._facing = 225
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o2 and o2["why"] == "jump out", o2


def test_arc_harass_keeps_wrath_mana(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="lane")
    assert o and o["why"] == "arc harass", o
    o2 = think(hx, """
bot._mana = 420
local lh = bot:GetAbilityByName("zuus_lightning_hands") if lh then lh._toggle = true end   -- (generic keeps the shard toggle on)
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="lane")
    assert o2 is None, o2


def test_arc_farms_and_takes_the_long_last_hit(hx):
    o = think(hx, """
H.creep(DIRE, V(600, 0)) H.creep(DIRE, V(650, 50)) H.creep(DIRE, V(700, -50))
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="push")
    assert o and o["why"] == "arc farm", o
    r = table(hx.lua_(SETUP + """
local c = H.creep(DIRE, V(700, 0), 90)
ctx = H.ctx(bot, { foes = {}, s = 1 })
local o = ctx.hero.LastHit(ctx, c, 90)
return o and o.why
"""))
    assert r == "arc last hit", r
