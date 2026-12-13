"""Shadow Fiend (kl/heroes/nevermore.lua): the raze whose circle holds the target (weak SFs raze off-target), raze
farm, Requiem on two held heroes but not next to ready stunners (at the top), blink -> Requiem."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_nevermore", { team = RAD, loc = V(0, 0), level = 12, damage = 100 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_the_raze_that_holds_the_target(hx):
    o = think(hx, """
bot:GetAbilityByName("nevermore_requiem")._cdLeft = 60
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(450, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["ability"] == "nevermore_shadowraze2" and o["why"] == "raze", o
    o2 = think(hx, """
bot:GetAbilityByName("nevermore_requiem")._cdLeft = 60
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o2 and o2["ability"] == "nevermore_shadowraze3", o2


def test_weak_fiends_raze_off_target(hx):
    scene = """
bot._facing = 30
bot:GetAbilityByName("nevermore_requiem")._cdLeft = 60
bot:GetAbilityByName("nevermore_frenzy")._cdLeft = 9
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(450, 0) })
return { foes = { v } }
"""
    check = 'o.ability:find("shadowraze") ~= nil'
    top = rated_count(hx, "npc_dota_hero_nevermore", scene, "fight", 1, check, level=12)
    low = rated_count(hx, "npc_dota_hero_nevermore", scene, "fight", 0.05, check, level=12)
    assert top == 0 and low >= 12, (top, low)


def test_requiem_on_two_held_not_next_to_stunners(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(250, 0), stunned = true })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(0, 300), stunned = true })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o and o["why"] == "requiem 2", o
    o2 = think(hx, """
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(250, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(0, 300) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o2 is None or o2["ability"] != "nevermore_requiem", o2


def test_blink_requiem_onto_two_held(hx):
    r = table(hx.lua_(SETUP + """
bot._items[0] = H.newAb(bot, "item_blink", 1, 0, true)
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1000, 0), stunned = true })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(1100, 150), stunned = true })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
local o1 = H.think(ctx, "fight")
H.advance(0.1)
local o2 = H.think(ctx, "fight")
return { o1 and o1.why, o2 and o2.why }
"""))
    assert r == {1: "blink requiem 2", 2: "requiem after blink"}, r


def test_raze_farm(hx):
    o = think(hx, """
H.creep(DIRE, V(450, 0)) H.creep(DIRE, V(500, 60)) H.creep(DIRE, V(420, -60))
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="push")
    assert o and o["ability"] == "nevermore_shadowraze2", o
