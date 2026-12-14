"""Lion (kl/heroes/lion.lua): channel interrupts, the peel, Finger only for kills (and the weak Lion's waste),
Spike before Finger, Hex on the dangerous one, disable chains instead of stacks, the Spike line, chasers, Mana Drain
sustain and the blink combo."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_lion", { team = RAD, loc = V(0, 0), level = %(level)d })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, on = o.on, why = o.why, prio = o.prio,
  tname = o.target and (o.target._name or o.target.name) }
"""


def think(hx, body, sit="fight", level=12):
    return table(hx.lua_(SETUP % {"level": level} + body + RET % sit))


def test_hex_a_channel(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_crystal_maiden", { team = DIRE, loc = V(500, 0), channeling = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o["ability"] == "lion_voodoo" and o["why"] == "hex channel", o


def test_finger_for_the_kill_only(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_sniper", { team = DIRE, loc = V(700, 0), hp = 400, maxHp = 1400 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o["ability"] == "lion_finger_of_death" and o["why"] == "finger kill", o
    full = think(hx, """
bot:GetAbilityByName("lion_impale")._cdLeft = 5
bot:GetAbilityByName("lion_voodoo")._cdLeft = 5
local v = H.hero("npc_dota_hero_sniper", { team = DIRE, loc = V(700, 0), hp = 1400, maxHp = 1400 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert full is None, full


def test_weak_lions_waste_finger_sometimes(hx):
    scene = """
bot:GetAbilityByName("lion_impale")._cdLeft = 5
bot:GetAbilityByName("lion_voodoo")._cdLeft = 5
local v = H.hero("npc_dota_hero_sniper", { team = DIRE, loc = V(700, 0), hp = 1400, maxHp = 1400 })
return { foes = { v } }
"""
    low = rated_count(hx, "npc_dota_hero_lion", scene, "fight", 0.05, 'o.ability == "lion_finger_of_death"', level=12)
    top = rated_count(hx, "npc_dota_hero_lion", scene, "fight", 1, 'o.ability == "lion_finger_of_death"', level=12)
    assert 5 <= low <= 32 and top == 0, (low, top)


def test_spike_first_when_spike_plus_finger_kills(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_sniper", { team = DIRE, loc = V(500, 0), hp = 690, maxHp = 1400 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o["ability"] == "lion_impale" and "finger" in o["why"], o


def test_hex_the_core_first(hx):
    o = think(hx, """
bot:GetAbilityByName("lion_finger_of_death")._cdLeft = 30
local v = H.hero("npc_dota_hero_juggernaut", { team = DIRE, loc = V(450, 0), damage = 160 })
v._pos = 1
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o["ability"] == "lion_voodoo" and o["why"] == "hex focus", o


def test_no_second_disable_on_top_of_our_spike_hex_another(hx):
    src = SETUP % {"level": 12} + """
bot:GetAbilityByName("lion_finger_of_death")._cdLeft = 30
bot:GetAbilityByName("lion_impale")._cdLeft = 10
local v = H.hero("npc_dota_hero_juggernaut", { team = DIRE, loc = V(450, 0), damage = 160, stunned = true })
local w = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 200), damage = 90 })
ctx = H.ctx(bot, { foes = { v, w }, s = 1, target = v })
local L = H.G.require("bots/kl/heroes/hlib")
L.Mem(ctx).lock = { [v._pid] = H.G.GameTime() + 1.5 }
local o = H.think(ctx, "fight")
return { o and o.ability, o and o.target and o.target._name }
"""
    r = table(hx.lua_(src))
    assert r[1] == "lion_voodoo" and r[2] == "npc_dota_hero_lina", r


def test_spike_lines_up_two(hx):
    o = think(hx, """
bot:GetAbilityByName("lion_finger_of_death")._cdLeft = 30
bot:GetAbilityByName("lion_voodoo")._cdLeft = 10
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0) })
local w = H.hero("npc_dota_hero_crystal_maiden", { team = DIRE, loc = V(750, 30) })
ctx = H.ctx(bot, { foes = { v, w }, s = 1 })
""")
    assert o["ability"] == "lion_impale" and o["on"] == "point" and o["why"] == "spike line 2", o


def test_hex_the_chaser_when_running(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(300, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o["ability"] == "lion_voodoo" and o["why"] == "hex chaser", o


def test_mana_drain_in_a_quiet_lane(hx):
    o = think(hx, """
bot._mana = 150
bot:GetAbilityByName("lion_impale")._cdLeft = 5
local v = H.hero("npc_dota_hero_crystal_maiden", { team = DIRE, loc = V(700, 0), mana = 400 })
ctx = H.ctx(bot, { foes = { v }, s = 1, danger = 0.2 })
""", sit="lane")
    assert o and o["ability"] == "lion_mana_drain", o


def test_blink_combo(hx):
    src = SETUP % {"level": 12} + """
bot._items[0] = H.newAb(bot, "item_blink", 1, 0, true)
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1300, 0), hp = 1200, maxHp = 1200 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
H.think(ctx, "fight")
return ctx.mem.combo and ctx.mem.combo.combo.name or "none"
"""
    assert hx.lua_(src) == "blink_spike_hex"
