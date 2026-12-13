"""Enchantress (kl/heroes/enchantress.lua): Impetus on heroes, Enchant the biggest neutral once (not again while she
has it), Enchant the chaser, Nature's Attendants when hurt (weak ones at full hp)."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_enchantress", { team = RAD, loc = V(0, 0), level = 12, damage = 60 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, attack = o.attack, thp = o.target and o.target._maxHp }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_impetus_on_the_hero(hx):
    o = think(hx, """
bot:GetAbilityByName("enchantress_enchant")._cdLeft = 10
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["ability"] == "enchantress_impetus" and o["attack"], o


def test_enchant_the_big_neutral_once(hx):
    r = table(hx.lua_(SETUP + """
local s1 = H.neutral(V(300, 0), 300) s1._maxHp = 300
local big = H.neutral(V(350, 80), 900) big._maxHp = 900
ctx = H.ctx(bot, { foes = {}, s = 1 })
local o1 = H.think(ctx, "farm")
ctx.mem.lastCast = { name = "enchantress_enchant", at = H.G.GameTime() }
H.advance(0.5)
local o2 = H.think(ctx, "farm")
return { o1 and o1.ability, o1 and o1.target._maxHp, o2 and o2.ability or "none" }
"""))
    assert r[1] == "enchantress_enchant" and r[2] == 900 and r[3] != "enchantress_enchant", r


def test_enchant_the_chaser(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(450, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o and o["why"] == "enchant chaser", o


def test_weak_enchantresses_heal_at_full_hp(hx):
    scene = """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
return { foes = { v } }
"""
    check = 'o.ability == "enchantress_natures_attendants"'
    top = rated_count(hx, "npc_dota_hero_enchantress", scene, "fight", 1, check, level=12)
    low = rated_count(hx, "npc_dota_hero_enchantress", scene, "fight", 0.05, check, level=12)
    assert top == 0 and low >= 12, (top, low)
