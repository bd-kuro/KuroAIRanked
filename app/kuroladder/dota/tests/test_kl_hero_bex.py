"""Bex (kl/heroes/bex.lua; new hero, read from the 7.42a files and tooltips): Grasp anchors (tower dive, ally in a
fight), The Howling Mass to initiate and to escape, Engorge inside it and the carry back, Cosmic Horrors, Shriek on
held enemies and Stop Shriek."""
from kl_heroes_common import hx, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_bex", { team = RAD, loc = V(0, 0), level = %(level)d })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, on = o.on, why = o.why, prio = o.prio,
  tname = o.target and (o.target._name or o.target.name), tkind = o.target and o.target._kind }
"""


def think(hx, body, sit="fight", level=12):
    return table(hx.lua_(SETUP % {"level": level} + body + RET % sit))


def test_grasp_on_our_tower_when_they_dive(hx):
    o = think(hx, """
bot:GetAbilityByName("bex_howling_mass")._cdLeft = 50
local tw = H.creep(RAD, V(300, 0), 1800, "npc_dota_goodguys_tower1_mid")
tw._kind = "tower"
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(450, 150) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false, odds = 0.4 } })
ctx.towers.ally = tw
""", sit="defend")
    assert o and o["ability"] == "bex_eldritch_grasp" and o["tkind"] == "tower", o


def test_grasp_on_the_ally_who_is_on_two_enemies(hx):
    o = think(hx, """
bot:GetAbilityByName("bex_howling_mass")._cdLeft = 50
local a = H.hero("npc_dota_hero_juggernaut", { team = RAD, loc = V(600, 0) })
local v1 = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(850, 100) })
local v2 = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(800, -150) })
ctx = H.ctx(bot, { foes = { v1, v2 }, allies = { a }, s = 1 })
""")
    assert o and o["ability"] == "bex_eldritch_grasp" and o["tname"] == "npc_dota_hero_juggernaut", o


def test_mass_initiates_on_two(hx):
    o = think(hx, """
local v1 = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(400, 100) })
local v2 = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(450, -150) })
ctx = H.ctx(bot, { foes = { v1, v2 }, s = 1 })
""")
    assert o and o["ability"] == "bex_howling_mass", o


def test_mass_as_escape_when_low_and_hit(hx):
    o = think(hx, """
bot._hp, bot._hitAgo = 400, 0.4
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(250, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false, odds = 0.2 } })
""", sit="retreat")
    assert o and o["ability"] == "bex_howling_mass" and "escape" in o["why"], o


def test_engorge_inside_the_mass_and_carry_back(hx):
    src = SETUP % {"level": 12} + """
local eng = bot:GetAbilityByName("bex_engorge")
eng._hidden = false
bot:GetAbilityByName("bex_howling_mass")._cdLeft = 80
local v = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(200, 0) })
local a = H.hero("npc_dota_hero_juggernaut", { team = RAD, loc = V(-900, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1 })
local o = H.think(ctx, "fight")
ctx.mem.lastCast = { name = "bex_engorge", at = H.G.GameTime() }
H.think(ctx, "fight")
local out = {}
ctx.hero.Propose(ctx, out)
return { o.ability, out[1] and out[1].kind, out[1] and out[1].loc and out[1].loc.x }
"""
    r = table(hx.lua_(src))
    assert r[1] == "bex_engorge", r
    assert r[2] == "custom" and r[3] < 0, r


def test_horrors_on_the_fight_target_and_aoe_on_a_clump(hx):
    o = think(hx, """
bot:GetAbilityByName("bex_howling_mass")._cdLeft = 50
bot:GetAbilityByName("bex_eldritch_grasp")._cdLeft = 9
local v = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(800, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["ability"] == "bex_cosmic_horrors", o
    o2 = think(hx, """
bot:GetAbilityByName("bex_howling_mass")._cdLeft = 50
bot:GetAbilityByName("bex_eldritch_grasp")._cdLeft = 9
local v = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(800, 0) })
local w = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(850, 150) })
ctx = H.ctx(bot, { foes = { v, w }, s = 1 })
""")
    assert o2 and o2["ability"] == "bex_cosmic_horrors" and o2["why"] == "horrors 2", o2


def test_shriek_on_a_rooted_enemy_and_stop_when_the_cone_is_empty(hx):
    src = SETUP % {"level": 12} + """
for _, n in ipairs({ "bex_howling_mass", "bex_eldritch_grasp", "bex_cosmic_horrors" }) do bot:GetAbilityByName(n)._cdLeft = 9 end
local v = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(700, 0), rooted = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o = H.think(ctx, "fight")
ctx.mem.lastCast = { name = "bex_shriek", at = H.G.GameTime() }
bot:GetAbilityByName("bex_shriek_stop")._hidden = false      -- shown while the Shriek runs
H.think(ctx, "fight")
local out = {}
ctx.hero.Propose(ctx, out)
local held = out[1] and out[1].why
v._loc = V(-700, 600)
ctx.foes[1].loc = v._loc
local o2 = H.think(ctx, "fight")
return { o.ability, held, o2 and o2.ability }
"""
    r = table(hx.lua_(src))
    assert r[1] == "bex_shriek", r
    assert r[2] is not None and r[2].startswith("bex shriek 1"), r
    assert r[3] == "bex_shriek_stop", r


def test_low_rated_bex_wastes_the_mass_on_one_hero_top_never(hx):
    from kl_heroes_common import rated_count
    scene = """
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(300, 0) })
return { foes = { v }, fight = { shouldFight = false, odds = 0.45 } }
"""
    low = rated_count(hx, "npc_dota_hero_bex", scene, "fight", 0.05, 'o.ability == "bex_howling_mass"', level=12)
    top = rated_count(hx, "npc_dota_hero_bex", scene, "fight", 1, 'o.ability == "bex_howling_mass"', level=12)
    assert 5 <= low <= 30 and top == 0, (low, top)
