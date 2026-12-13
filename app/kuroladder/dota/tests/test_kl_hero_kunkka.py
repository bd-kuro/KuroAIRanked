"""Kunkka (kl/heroes/kunkka.lua): X -> Torrent on the spot -> Return timed to the eruption, X save on the dying ally,
Ghost Ship on two (weak Kunkkas sail it at one), Tidebringer cleave through a creep onto their hero."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_kunkka", { team = RAD, loc = V(0, 0), level = 12 })
"""


def test_x_torrent_return(hx):
    r = table(hx.lua_(SETUP + """
bot:GetAbilityByName("kunkka_ghostship")._cdLeft = 60
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
local ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o1 = H.think(ctx, "fight")
ctx.mem.lastCast = { name = "kunkka_x_marks_the_spot", at = GameTime() }
bot:GetAbilityByName("kunkka_x_marks_the_spot")._cdLeft = 20
bot:GetAbilityByName("kunkka_return")._hidden = false
H.advance(0.5)
v._loc = V(900, 0)
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o2 = H.think(ctx, "fight")
ctx.mem.lastCast = { name = "kunkka_torrent", at = GameTime() }
bot:GetAbilityByName("kunkka_torrent")._cdLeft = 10
H.advance(1.0)
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o3 = H.think(ctx, "fight")
H.advance(0.75)
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o4 = H.think(ctx, "fight")
return { a = o1 and o1.why, b = o2 and o2.why, bx = o2 and o2.loc and o2.loc.x, c = o3 and o3.why or "none", d = o4 and o4.why or "none" }
"""))
    assert r == {"a": "x mark", "b": "torrent on x", "bx": 600, "c": "none", "d": "return into torrent"}, r


def test_x_save(hx):
    r = table(hx.lua_(SETUP + """
local a = H.hero("npc_dota_hero_sniper", { team = RAD, loc = V(400, 0), hp = 300 })
a._hitByHero = H.W.time
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(550, 0) })
local ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1 })
local o = H.think(ctx, "fight")
return { why = o and o.why, t = o and o.target and o.target._name }
"""))
    assert r == {"why": "x save", "t": "npc_dota_hero_sniper"}, r


def test_weak_kunkka_ships_one(hx):
    scene = """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 0) })
return { foes = { v } }
"""
    check = 'o.ability == "kunkka_ghostship"'
    top = rated_count(hx, "npc_dota_hero_kunkka", scene, "fight", 1, check, level=12, pos=3)
    low = rated_count(hx, "npc_dota_hero_kunkka", scene, "fight", 0.05, check, level=12, pos=3)
    assert top == 0 and low >= 10, (top, low)


def test_tidebringer_cleave_in_lane(hx):
    r = table(hx.lua_(SETUP + """
bot:GetAbilityByName("kunkka_torrent")._cdLeft = 10
bot:GetAbilityByName("kunkka_x_marks_the_spot")._cdLeft = 10
local c = H.creep(DIRE, V(140, 0))
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 60) })
local ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o = H.think(ctx, "lane")
return { why = o and o.why }
"""))
    assert r["why"] == "tidebringer cleave", r
