"""Terrorblade (kl/heroes/terrorblade.lua): Sunder when low onto the healthiest enemy (and the weak TB who swaps at
60%), Metamorphosis for a fight, Reflection on two, images while farming, the images' orders (H.Minion)."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

HERO = "npc_dota_hero_terrorblade"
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


def test_sunder_low_onto_the_healthiest_enemy(hx):
    o = think(hx, """
bot._hp = 300
bot._hitAgo = 0.5
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(300, 0), hp = 500, maxHp = 1200 })
local w = H.hero("npc_dota_hero_axe", { team = DIRE, loc = V(350, 100), hp = 2000, maxHp = 2000 })
ctx = H.ctx(bot, { foes = { v, w }, s = 1 })
""")
    assert o["ability"] == "terrorblade_sunder" and o["tname"] == "npc_dota_hero_axe", o


def test_no_sunder_at_sixty_percent_but_weak_tb_does(hx):
    scene = """
bot._hp = 900
bot._hitAgo = 0.5
local w = H.hero("npc_dota_hero_axe", { team = DIRE, loc = V(350, 100), hp = 2000, maxHp = 2000 })
return { foes = { w } }
"""
    low = rated_count(hx, HERO, scene, "fight", 0.05, 'o.ability == "terrorblade_sunder"', level=12)
    top = rated_count(hx, HERO, scene, "fight", 1, 'o.ability == "terrorblade_sunder"', level=12)
    assert low >= 5 and top == 0, (low, top)


def test_metamorphosis_for_the_fight(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o["ability"] == "terrorblade_metamorphosis", o


def test_reflection_on_two(hx):
    o = think(hx, """
bot:GetAbilityByName("terrorblade_metamorphosis")._cdLeft = 60
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
local w = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(650, 150) })
ctx = H.ctx(bot, { foes = { v, w }, s = 1 })
""")
    assert o["ability"] == "terrorblade_reflection" and o["why"] == "reflection 2", o


def test_image_while_farming(hx):
    o = think(hx, """
H.neutral(V(300, 0), 400)
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="farm")
    assert o["ability"] == "terrorblade_conjure_image", o


def test_images_hit_the_focus_and_run_with_him(hx):
    src = SETUP % {"level": 12} + """
local img = H.creep(RAD, V(200, 50), 500, "npc_dota_hero_terrorblade")
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
ctx.sit = "fight"
local a = ctx.hero.Minion(ctx, img)
ctx.sit = "retreat"
local b = ctx.hero.Minion(ctx, img)
return { a.kind, a.target and a.target._name, b.kind }
"""
    r = table(hx.lua_(src))
    assert r[1] == "attack" and r[2] == "npc_dota_hero_lina" and r[3] == "move", r
