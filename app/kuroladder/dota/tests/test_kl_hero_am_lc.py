"""Anti-Mage and Legion Commander (kl/heroes/antimage.lua, legion_commander.lua)."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401


def run(hx, hero, body):
    return table(hx.lua_("""
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("%s", { team = RAD, loc = V(0, 0), level = 14, damage = 120 })
bot._range = 150
""" % hero + body))


def test_am_void_kills_on_missing_mana(hx):
    r = run(hx, "npc_dota_hero_antimage", """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0), hp = 400, maxHp = 1200, mana = 100, maxMana = 1200 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o = H.think(ctx, "fight")
return o and o.ability
""")
    assert r == "antimage_mana_void"
    r2 = run(hx, "npc_dota_hero_antimage", """
bot:GetAbilityByName("antimage_blink")._cdLeft = 5
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0), hp = 1100, maxHp = 1200, mana = 1100, maxMana = 1200 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o = H.think(ctx, "fight")
return o and o.ability or "none"
""")
    assert r2 != "antimage_mana_void"


def test_am_blinks_along_the_farm_route_and_out(hx):
    r = run(hx, "npc_dota_hero_antimage", """
ctx = H.ctx(bot, { foes = {}, s = 1, danger = 0.1 })
ctx.intent = { kind = "farm", loc = V(3000, 0) }
local o = H.think(ctx, "farm")
return o and o.why
""")
    assert r == "blink route"
    r2 = run(hx, "npc_dota_hero_antimage", """
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(300, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
local o = H.think(ctx, "retreat")
return o and o.why
""")
    assert r2 == "blink out"


def test_lc_duels_what_she_wins_only(hx):
    r = run(hx, "npc_dota_hero_legion_commander", """
bot:GetAbilityByName("legion_commander_press_the_attack")._cdLeft = 9
local v = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(150, 0), hp = 250, maxHp = 1000, damage = 50 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o = H.think(ctx, "fight")
return o and o.why
""")
    assert r == "duel"
    r2 = run(hx, "npc_dota_hero_legion_commander", """
bot:GetAbilityByName("legion_commander_press_the_attack")._cdLeft = 9
bot:GetAbilityByName("legion_commander_overwhelming_odds")._cdLeft = 9
local v = H.hero("npc_dota_hero_axe", { team = DIRE, loc = V(150, 0), hp = 3000, maxHp = 3000, damage = 200 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o = H.think(ctx, "fight")
return o and o.ability or "none"
""")
    assert r2 != "legion_commander_duel"


def test_lc_press_before_duel_then_blink_duel(hx):
    r = run(hx, "npc_dota_hero_legion_commander", """
bot._items[0] = H.newAb(bot, "item_blink", 1, 0, true)
local v = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(900, 0), hp = 250, maxHp = 1000, damage = 50 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o1 = H.think(ctx, "fight")
bot:GetAbilityByName("legion_commander_press_the_attack")._cdLeft = 9
local o2 = H.think(ctx, "fight")
bot._loc = V(820, 0) ctx.me.loc = bot._loc
local o3 = H.think(ctx, "fight")
return { o1.why, o2.why, o3 and o3.why }
""")
    assert r == {1: "press before duel", 2: "blink duel", 3: "duel after blink"}, r


def test_lc_press_saves_a_stunned_ally(hx):
    r = run(hx, "npc_dota_hero_legion_commander", """
local a = H.hero("npc_dota_hero_juggernaut", { team = RAD, loc = V(300, 0), stunned = true })
local v = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(900, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1 })
local o = H.think(ctx, "fight")
return o and o.why
""")
    assert r == "press save"
