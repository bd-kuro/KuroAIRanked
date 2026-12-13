"""Shadow Demon (kl/heroes/shadow_demon.lua): Disruption saves a dying team-mate and interrupts channels, poison
stacks counted from real casts and released at four (weak SDs release at one), Purge on the fight target."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_shadow_demon", { team = RAD, loc = V(0, 0), level = 12, damage = 50 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, target = o.target and (o.target._name or o.target.name) }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_disrupt_saves_a_dying_ally(hx):
    o = think(hx, """
local ally = H.hero("npc_dota_hero_sven", { team = RAD, loc = V(300, 0), hp = 200, maxHp = 1500 })
ally._hitByHero = H.W.time
local v = H.hero("npc_dota_hero_juggernaut", { team = DIRE, loc = V(450, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { ally }, s = 1 })
""")
    assert o and o["why"] == "disrupt save" and o["target"] == "npc_dota_hero_sven", o


def test_disrupt_a_channel(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_enigma", { team = DIRE, loc = V(500, 0), channeling = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "disrupt channel", o


def test_poison_stacks_then_release_at_four(hx):
    r = table(hx.lua_(SETUP + """
bot:GetAbilityByName("shadow_demon_disruption")._cdLeft = 20
bot:GetAbilityByName("shadow_demon_demonic_purge")._cdLeft = 50
bot:GetAbilityByName("shadow_demon_disseminate")._cdLeft = 20
local v = H.hero("npc_dota_hero_sven", { team = DIRE, loc = V(900, 0), hp = 3000, maxHp = 3000 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local seq = {}
for i = 1, 5 do
  local o = H.think(ctx, "fight")
  seq[#seq + 1] = o and o.why or "none"
  if o and o.ability == "shadow_demon_shadow_poison" then ctx.mem.lastCast = { name = o.ability, at = H.G.GameTime() } end
  H.advance(1.0)
end
return seq
"""))
    seq = [r[i] for i in sorted(r)]
    assert seq[:4] == ["poison 1"] * 4 and seq[4] == "release 4", seq


def test_weak_sds_release_at_one_stack(hx):
    scene = """
bot:GetAbilityByName("shadow_demon_disruption")._cdLeft = 20
local v = H.hero("npc_dota_hero_sven", { team = DIRE, loc = V(900, 0), hp = 3000, maxHp = 3000 })
H.U.mem(bot).hero = { poison = { [v._pid] = { n = 1, at = H.G.GameTime() - 1 } } }
return { foes = { v } }
"""
    check = 'o.ability == "shadow_demon_shadow_poison_release"'
    top = rated_count(hx, "npc_dota_hero_shadow_demon", scene, "fight", 1, check, level=12)
    low = rated_count(hx, "npc_dota_hero_shadow_demon", scene, "fight", 0.05, check, level=12)
    assert top == 0 and low >= 12, (top, low)


def test_purge_the_fight_target(hx):
    o = think(hx, """
bot:GetAbilityByName("shadow_demon_disruption")._cdLeft = 20
local v = H.hero("npc_dota_hero_sven", { team = DIRE, loc = V(600, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["ability"] == "shadow_demon_demonic_purge", o
