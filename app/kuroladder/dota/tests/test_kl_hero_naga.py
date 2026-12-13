"""Naga Siren (kl/heroes/naga_siren.lua): Song as the save in a lost fight, Ensnare the focus (the weak Naga nets a
stunned hero), Reel In after the net, Mirror Image to dodge a stun in flight and to farm, the images' orders."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

HERO = "npc_dota_hero_naga_siren"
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


def test_song_saves_a_lost_fight(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0) })
local w = H.hero("npc_dota_hero_axe", { team = DIRE, loc = V(300, 200) })
ctx = H.ctx(bot, { foes = { v, w }, s = 1, fight = { odds = 0.15, shouldFight = false } })
""")
    assert o["ability"] == "naga_siren_song_of_the_siren", o


def test_ensnare_the_focus(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(450, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o["ability"] == "naga_siren_ensnare" and o["why"] == "ensnare", o


def test_weak_naga_nets_the_stunned(hx):
    scene = """
bot:GetAbilityByName("naga_siren_mirror_image")._cdLeft = 10
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(450, 0), stunned = true })
return { foes = { v } }
"""
    low = rated_count(hx, HERO, scene, "fight", 0.05, 'o.ability == "naga_siren_ensnare"', level=12)
    top = rated_count(hx, HERO, scene, "fight", 1, 'o.ability == "naga_siren_ensnare"', level=12)
    assert low >= 5 and top == 0, (low, top)


def test_reel_in_after_the_net(hx):
    o = think(hx, """
bot:GetAbilityByName("naga_siren_ensnare")._cdLeft = 10
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 0), rooted = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local L = H.G.require("bots/kl/heroes/hlib")
local hm = L.Mem(ctx)
hm.netPid, hm.netAt, hm.netSeen = v._pid, H.G.GameTime() - 1, -1
""")
    assert o["ability"] == "naga_siren_reel_in", o


def test_images_dodge_a_stun(hx):
    src = SETUP % {"level": 12} + """
local v = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(600, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o = ctx.hero.Dodge(ctx, { kind = "tracking", eta = 0.6, ability = v:GetAbilityByName("lion_impale") })
return o and o.why
"""
    assert hx.lua_(src) == "images dodge"


def test_images_farm(hx):
    o = think(hx, "ctx = H.ctx(bot, { foes = {}, s = 1 })\n", sit="farm")
    assert o["ability"] == "naga_siren_mirror_image", o
