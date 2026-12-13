"""Chen (kl/heroes/chen.lua): Hand of God on two low allies, Divine Favor on the ally being hit, Penitence on the
focus, persuading the creep with a stun over the nearest kobold (the weak Chen takes the nearest), and the persuaded
creeps' spells (H.Minion through hlib_heroes_d.CreepSpell)."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

HERO = "npc_dota_hero_chen"
SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("%s", { team = RAD, loc = V(0, 0), level = %%(level)d, pid = 0 })
H.G.GetUnitList = function() return H.owned or {} end
H.owned = {}
""" % HERO
CREEPS = """
local function creep(name, loc, abil, hp)
  local c = H.neutral(loc, hp or 600)
  c._name = name
  c._maxHp = hp or 600
  c._abilities = { byName = {}, bySlot = {} }
  if abil then local a = H.newAb(c, abil, 1, 0, false) c._abilities.byName[abil] = a c._abilities.bySlot[0] = a end
  c.GetLevel = function() return 3 end
  return c
end
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, on = o.on, why = o.why, tname = o.target and (o.target._name or o.target.name) }
"""


def think(hx, body, sit="fight", level=12):
    return table(hx.lua_(SETUP % {"level": level} + CREEPS + body + RET % sit))


def test_hand_of_god_on_two_low(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_sniper", { team = RAD, loc = V(300, 0), hp = 300, maxHp = 1400 })
local b = H.hero("npc_dota_hero_sven", { team = RAD, loc = V(-300, 0), hp = 400, maxHp = 2000 })
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { a, b }, s = 1 })
""")
    assert o["ability"] == "chen_hand_of_god", o


def test_divine_favor_on_the_ally_being_hit(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_sniper", { team = RAD, loc = V(600, 0), hp = 500, maxHp = 1400 })
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(750, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1 })
""")
    assert o["ability"] == "chen_divine_favor" and o["tname"] == "npc_dota_hero_sniper", o


def test_penitence_on_the_focus(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_sven", { team = RAD, loc = V(500, 100) })
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1 })
""")
    assert o["ability"] == "chen_penitence", o


PICK = CREEPS + """
creep("npc_dota_neutral_kobold", V(200, 0), nil, 240)
creep("npc_dota_neutral_centaur_khan", V(500, 0), "centaur_khan_war_stomp", 1100)
"""


def test_persuade_the_stunner(hx):
    o = think(hx, PICK + "ctx = H.ctx(bot, { foes = {}, s = 1 })\n", sit="farm")
    assert o["ability"] == "chen_holy_persuasion" and o["tname"] == "npc_dota_neutral_centaur_khan", o


def test_weak_chen_takes_the_nearest(hx):
    scene = """
H.G.GetUnitList = function() return {} end
""" + PICK + "return { foes = {} }\n"
    check = 'o.ability == "chen_holy_persuasion" and o.target._name == "npc_dota_neutral_kobold"'
    low = rated_count(hx, HERO, scene, "farm", 0.05, check, level=12)
    top = rated_count(hx, HERO, scene, "farm", 1, check, level=12)
    assert low >= 20 and top == 0, (low, top)


def test_persuaded_centaur_stomps(hx):
    src = SETUP % {"level": 12} + CREEPS + """
local c = creep("npc_dota_neutral_centaur_khan", V(200, 0), "centaur_khan_war_stomp", 1100)
c._kind = "creep" c._team = RAD
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(300, 50) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
ctx.sit = "fight"
local o = ctx.hero.Minion(ctx, c)
return { o.kind, o.ability, o.on }
"""
    r = table(hx.lua_(src))
    assert r[1] == "cast" and r[2] == "centaur_khan_war_stomp", r
