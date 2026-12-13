"""Alchemist (kl/heroes/alchemist.lua): brew walking in, throw at about 4.5 s (weak Alchemists throw at once), throw
before it blows up, Rage out when low, Acid Spray on camps."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_alchemist", { team = RAD, loc = V(0, 0), level = 12, damage = 80 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_brew_then_throw_late(hx):
    r = table(hx.lua_(SETUP + """
bot:GetAbilityByName("alchemist_chemical_rage")._cdLeft = 50
bot:GetAbilityByName("alchemist_acid_spray")._cdLeft = 15
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o1 = H.think(ctx, "fight")
ctx.mem.lastCast = { name = o1.ability, at = H.G.GameTime() }
bot:GetAbilityByName("alchemist_unstable_concoction")._cdLeft = 15
bot:GetAbilityByName("alchemist_unstable_concoction_throw")._hidden = false
H.advance(1.0)
local o2 = H.think(ctx, "fight")
H.advance(3.5)
local o3 = H.think(ctx, "fight")
return { o1.why, o2 and o2.ability or "none", o3 and o3.ability }
"""))
    assert r[1] == "brew" and r[2] != "alchemist_unstable_concoction_throw" and r[3] == "alchemist_unstable_concoction_throw", r


def test_weak_alchemists_throw_at_once(hx):
    scene = """
bot:GetAbilityByName("alchemist_chemical_rage")._cdLeft = 50
bot:GetAbilityByName("alchemist_acid_spray")._cdLeft = 15
bot:GetAbilityByName("alchemist_unstable_concoction")._cdLeft = 15
bot:GetAbilityByName("alchemist_unstable_concoction_throw")._hidden = false
H.U.mem(bot).lastCast = { name = "alchemist_unstable_concoction", at = H.G.GameTime() - 1.0 }
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
return { foes = { v } }
"""
    check = 'o.ability == "alchemist_unstable_concoction_throw"'
    top = rated_count(hx, "npc_dota_hero_alchemist", scene, "fight", 1, check, level=12)
    low = rated_count(hx, "npc_dota_hero_alchemist", scene, "fight", 0.05, check, level=12)
    assert top == 0 and low >= 15, (top, low)


def test_throw_before_it_blows_up_even_outside_the_fight(hx):
    o = think(hx, """
bot:GetAbilityByName("alchemist_unstable_concoction_throw")._hidden = false
H.U.mem(bot).lastCast = { name = "alchemist_unstable_concoction", at = H.G.GameTime() - 4.9 }
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o and o["ability"] == "alchemist_unstable_concoction_throw", o


def test_rage_out_when_low_and_acid_on_camps(hx):
    o = think(hx, """
bot._hp = 400
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(300, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o and o["why"] == "rage out", o
    o2 = think(hx, """
bot:GetAbilityByName("alchemist_chemical_rage")._cdLeft = 50
for i = 1, 4 do H.neutral(V(400 + i * 40, i * 30)) end
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="farm")
    assert o2 and o2["ability"] == "alchemist_acid_spray", o2
