"""Visage (kl/heroes/visage.lua): familiars summoned when missing, Soul Assumption at full charges (the weak Visage
fires it early) and for kills, Grave Chill on the hitter, the escape, and the familiars' stone chain (H.Minion)."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

HERO = "npc_dota_hero_visage"
SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("%s", { team = RAD, loc = V(0, 0), level = %%(level)d, pid = 0 })
H.G.GetUnitList = function() return H.owned or {} end
H.owned = {}
function bot:GetModifierByName(n) return self._charges ~= nil and 1 or -1 end
function bot:GetModifierStackCount(i) return self._charges or 0 end
""" % HERO
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, on = o.on, why = o.why, tname = o.target and (o.target._name or o.target.name) }
"""
FAM = """
local function fam(x, y)
  local f = H.hero("npc_dota_visage_familiar1", { team = RAD, loc = V(x, y), level = 12 })
  f.GetPlayerOwnerID = function() return 0 end
  f._abilities.byName["visage_summon_familiars_stone_form"] = H.newAb(f, "visage_summon_familiars_stone_form", 1, 0, false)
  H.owned[#H.owned + 1] = f
  return f
end
"""


def think(hx, body, sit="fight", level=12):
    return table(hx.lua_(SETUP % {"level": level} + FAM + body + RET % sit))


def test_summon_familiars_when_none(hx):
    o = think(hx, "ctx = H.ctx(bot, { foes = {}, s = 1 })\n", sit="lane")
    assert o["ability"] == "visage_summon_familiars", o


def test_soul_at_full_charges(hx):
    o = think(hx, """
fam(-300, 0)
bot._charges = 6
local v = H.hero("npc_dota_hero_axe", { team = DIRE, loc = V(700, 0), hp = 2500, maxHp = 2500 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o["ability"] == "visage_soul_assumption" and o["why"] == "soul 6", o


def test_weak_visage_fires_soul_early(hx):
    scene = FAM + """
H.G.GetUnitList = function() return H.owned end
H.owned = {}
fam(-300, 0)
bot._charges = 1
function bot:GetModifierByName(n) return 1 end
function bot:GetModifierStackCount(i) return 1 end
bot:GetAbilityByName("visage_grave_chill")._cdLeft = 5
local v = H.hero("npc_dota_hero_axe", { team = DIRE, loc = V(700, 0), hp = 2500, maxHp = 2500 })
return { foes = { v } }
"""
    low = rated_count(hx, HERO, scene, "fight", 0.05, 'o.ability == "visage_soul_assumption"', level=12)
    top = rated_count(hx, HERO, scene, "fight", 1, 'o.ability == "visage_soul_assumption"', level=12)
    assert low >= 5 and top == 0, (low, top)


def test_chill_the_hitter(hx):
    o = think(hx, """
fam(-300, 0)
bot._charges = 0
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0), damage = 60 })
local w = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(300, 100), damage = 180 })
ctx = H.ctx(bot, { foes = { v, w }, s = 1, target = v })
""")
    assert o["ability"] == "visage_grave_chill" and o["tname"] == "npc_dota_hero_ursa", o


def test_familiars_chain_their_stones(hx):
    src = SETUP % {"level": 12} + FAM + """
local f1 = fam(380, 0)
local f2 = fam(420, 50)
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
ctx.sit = "fight"
local a = ctx.hero.Minion(ctx, f1)
local b = ctx.hero.Minion(ctx, f2)
return { a.kind, a.ability, b.kind }
"""
    r = table(hx.lua_(src))
    assert r[1] == "cast" and r[2] == "visage_summon_familiars_stone_form" and r[3] == "attack", r


def test_grave_out(hx):
    o = think(hx, """
fam(-300, 0)
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o["ability"] == "visage_silent_as_the_grave", o
