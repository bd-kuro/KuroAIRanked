"""Beastmaster (kl/heroes/beastmaster.lua): Roar on channels and on the hero who decides the fight (weak ones roar
the nearest), blink -> Roar, hawks before the fight, Wild Axes through two / on a hero apart from his wave, boar."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_beastmaster", { team = RAD, loc = V(0, 0), level = 12, damage = 70 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, target = o.target and (o.target._name or o.target.name) }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


SCENE = """
local tank = H.hero("npc_dota_hero_axe", { team = DIRE, loc = V(350, 0), damage = 60, aps = 1.6 })
local core = H.hero("npc_dota_hero_juggernaut", { team = DIRE, loc = V(550, 150), damage = 150, aps = 0.9 })
"""


def test_roar_the_core(hx):
    o = think(hx, SCENE + "ctx = H.ctx(bot, { foes = { tank, core }, s = 1 })")
    assert o and o["ability"] == "beastmaster_primal_roar" and o["target"] == "npc_dota_hero_juggernaut", o


def test_weak_beastmasters_roar_the_nearest(hx):
    scene = SCENE + "return { foes = { tank, core } }"
    check = 'o.ability == "beastmaster_primal_roar" and o.target._name == "npc_dota_hero_axe"'
    top = rated_count(hx, "npc_dota_hero_beastmaster", scene, "fight", 1, check, level=12)
    low = rated_count(hx, "npc_dota_hero_beastmaster", scene, "fight", 0.05, check, level=12)
    assert top == 0 and low >= 30, (top, low)


def test_roar_a_channel(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_crystal_maiden", { team = DIRE, loc = V(500, 0), channeling = true })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""")
    assert o and o["why"] == "roar channel", o


def test_blink_roar_then_roar(hx):
    r = table(hx.lua_(SETUP + """
bot._items[0] = H.newAb(bot, "item_blink", 1, 0, true)
local v = H.hero("npc_dota_hero_juggernaut", { team = DIRE, loc = V(1300, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o1 = H.think(ctx, "fight")
bot._items[0]._cdLeft = 10
bot._loc = V(850, 0) ctx.me.loc = bot._loc
H.advance(0.1)
local o2 = H.think(ctx, "fight")
return { o1 and o1.ability, o2 and o2.ability }
"""))
    assert r[1] == "item_blink" and r[2] == "beastmaster_primal_roar", r


def test_hawks_then_axes(hx):
    o = think(hx, """
bot:GetAbilityByName("beastmaster_primal_roar")._cdLeft = 50
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "hawks", o
    o2 = think(hx, """
bot:GetAbilityByName("beastmaster_primal_roar")._cdLeft = 50
bot:GetAbilityByName("beastmaster_summon_raptor")._cdLeft = 20
bot:GetAbilityByName("beastmaster_summon_razorback")._cdLeft = 20
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(1000, 30) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o2 and o2["why"] == "axes 2", o2
