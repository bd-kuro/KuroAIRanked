"""Oracle (kl/heroes/oracle.lua): False Promise on the dying team-mate then Flames on him, Edict disarms the
right-clicker killing a team-mate (weak Oracles edict the team-mate), Fortune's End held full when safe and released
early with a hero on him."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_oracle", { team = RAD, loc = V(0, 0), level = 12, damage = 50 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, hold = o.hold, target = o.target and (o.target._name or o.target.name) }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_promise_then_flames_on_the_promised(hx):
    r = table(hx.lua_(SETUP + """
local ally = H.hero("npc_dota_hero_sven", { team = RAD, loc = V(400, 0), hp = 150, maxHp = 1500 })
ally._hitByHero = H.W.time
local v = H.hero("npc_dota_hero_juggernaut", { team = DIRE, loc = V(520, 0), damage = 150, aps = 0.9 })
ctx = H.ctx(bot, { foes = { v }, allies = { ally }, s = 1 })
local o1 = H.think(ctx, "fight")
ctx.mem.lastCast = { name = o1.ability, at = H.G.GameTime() }
bot:GetAbilityByName("oracle_false_promise")._cdLeft = 80
H.advance(0.4)
local o2 = H.think(ctx, "fight")
return { o1.ability, o2 and o2.why, o2 and o2.target and o2.target._name }
"""))
    assert r[1] == "oracle_false_promise" and r[2] == "flames heal" and r[3] == "npc_dota_hero_sven", r


EDICT = """
bot:GetAbilityByName("oracle_false_promise")._cdLeft = 80
local ally = H.hero("npc_dota_hero_sven", { team = RAD, loc = V(400, 0), hp = 300, maxHp = 1500 })
ally._hitByHero = H.W.time
local v = H.hero("npc_dota_hero_juggernaut", { team = DIRE, loc = V(520, 0), damage = 150, aps = 0.9 })
"""


def test_edict_disarms_the_right_clicker(hx):
    o = think(hx, EDICT + "ctx = H.ctx(bot, { foes = { v }, allies = { ally }, s = 1 })")
    assert o and o["why"] == "edict disarm" and o["target"] == "npc_dota_hero_juggernaut", o


def test_weak_oracles_edict_the_team_mate_in_a_physical_fight(hx):
    scene = EDICT + "return { foes = { v }, allies = { ally } }"
    check = 'o.why == "edict ally"'
    top = rated_count(hx, "npc_dota_hero_oracle", scene, "fight", 1, check, level=12)
    low = rated_count(hx, "npc_dota_hero_oracle", scene, "fight", 0.05, check, level=12)
    assert top == 0 and low >= 25, (top, low)


def test_fortune_held_full_when_safe_short_with_a_diver(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["ability"] == "oracle_fortunes_end" and o["hold"] == 2.5, o
    o2 = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 0) })
local d = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(200, 0) })
ctx = H.ctx(bot, { foes = { v, d }, s = 1, target = v })
""")
    assert o2 and o2["ability"] == "oracle_fortunes_end" and o2["hold"] < 1, o2
