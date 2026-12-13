"""Riki (kl/heroes/riki.lua): Blink Strike onto the target but not into their team (at the top), Smoke the clump /
the target, Tricks on two, Smoke and Blink Strike away when running."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_riki", { team = RAD, loc = V(0, 0), level = 12, damage = 80 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_strike_in_then_smoke_the_target(hx):
    r = table(hx.lua_(SETUP + """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o1 = H.think(ctx, "fight")
bot:GetAbilityByName("riki_blink_strike")._cdLeft = 5
bot._loc = V(520, 0) ctx.me.loc = bot._loc
local o2 = H.think(ctx, "fight")
return { o1 and o1.why, o2 and o2.why }
"""))
    assert r == {1: "blink strike", 2: "smoke target"}, r


def test_no_strike_into_their_team_at_the_top(hx):
    scene = """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 0) })
local a = H.hero("npc_dota_hero_axe", { team = DIRE, loc = V(900, 100) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(1000, -100) })
local c = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(1100, 0) })
return { foes = { v, a, b, c }, fight = { odds = 0.5 } }
"""
    top = rated_count(hx, "npc_dota_hero_riki", scene, "fight", 1, 'o.ability == "riki_blink_strike"', level=12)
    low = rated_count(hx, "npc_dota_hero_riki", scene, "fight", 0.05, 'o.ability == "riki_blink_strike"', level=12)
    assert top == 0 and low >= 12, (top, low)


def test_tricks_on_two(hx):
    o = think(hx, """
bot:GetAbilityByName("riki_blink_strike")._cdLeft = 5
bot:GetAbilityByName("riki_smoke_screen")._cdLeft = 5
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(150, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(0, 200) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o and o["why"] == "tricks 2", o


def test_smoke_out_then_strike_away(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(300, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o and o["why"] == "smoke out", o
    o2 = think(hx, """
bot:GetAbilityByName("riki_smoke_screen")._cdLeft = 5
H.creep(RAD, V(-600, 0))
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(300, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o2 and o2["why"] == "strike away", o2
