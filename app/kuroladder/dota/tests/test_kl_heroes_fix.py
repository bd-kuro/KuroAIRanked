"""heroes_fix: the generic hero (heroes/generic.lua) plays any hero without a module (toggles held, summons, ally
heals, skill order and item build for every hero), and records kept across frames are re-checked (INTERFACES rev 3
point 9) through hlib's L.Fresh."""
from kl_heroes_common import hx, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
local function generic(ctx) ctx.hero = { name = ctx.name } return ctx end
"""


def run(hx, body):
    return table(hx.lua_(SETUP + body))


def test_every_hero_plays_from_data_without_errors(hx):
    r = run(hx, """
local errs, n = {}, 0
for name, hd in pairs(H.HeroData) do
  if type(hd) == "table" and hd.abilities then
    for _, sit in ipairs({ "lane", "fight", "retreat", "farm" }) do
      H.reset()
      local bot = H.hero(name, { team = RAD, loc = V(0, 0), level = 16 })
      local a = H.hero("npc_dota_hero_axe", { team = DIRE, loc = V(350, 0) })
      local b = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 200) })
      local c = H.hero("npc_dota_hero_sven", { team = RAD, loc = V(100, 100), hp = 300 })
      for i = 1, 3 do H.creep(DIRE, V(300 + 40 * i, 50 * i), 400) end
      local ok, err = pcall(function()
        local ctx = generic(H.ctx(bot, { foes = (sit == "farm") and {} or { a, b }, allies = { c }, s = 1 }))
        for k = 1, 3 do
          local o = H.think(ctx, sit)
          if o ~= nil then H.issue(ctx, o) end
          H.advance(0.4)
        end
      end)
      n = n + 1
      if not ok then errs[#errs + 1] = name .. " " .. sit .. ": " .. tostring(err) end
    end
  end
end
return { n = n, errs = errs }
""")
    assert r["n"] >= 500 and not r["errs"], r["errs"]


def test_damage_toggle_only_with_an_enemy_in_it_and_never_flickers(hx):
    r = run(hx, """
local bot = H.hero("npc_dota_hero_leshrac", { team = RAD, loc = V(0, 0), level = 12 })
local nova = bot:GetAbilityByName("leshrac_pulse_nova")
for _, n in ipairs({ "leshrac_split_earth", "leshrac_diabolic_edict", "leshrac_lightning_storm", "leshrac_greater_lightning_storm" }) do
  local ab = bot:GetAbilityByName(n) if ab then ab._cdLeft = 30 end
end
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(250, 0) })
local ctx = generic(H.ctx(bot, { foes = { v }, s = 1 }))
local o1 = H.think(ctx, "fight")
nova._toggle = true
-- the enemy walks away: off, but not within a second of turning it on
v._loc = V(3000, 0)
local ctx2 = generic(H.ctx(bot, { foes = {}, s = 1 }))
local o2 = H.think(ctx2, "fight")
H.advance(1.2)
local o3 = H.think(ctx2, "fight")
return { a = o1 and o1.why, b = o2 and o2.ability or "none", c = o3 and o3.why }
""")
    assert r["a"] == "toggle on damage", r
    assert r["b"] != "leshrac_pulse_nova", r
    assert r["c"] == "toggle off damage", r


def test_ally_heal_and_summons(hx):
    r = run(hx, """
local bot = H.hero("npc_dota_hero_omniknight", { team = RAD, loc = V(0, 0), level = 10 })
local a = H.hero("npc_dota_hero_sven", { team = RAD, loc = V(200, 0), hp = 400 })
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(350, 0) })
for _, n in ipairs({ "omniknight_hammer_of_purity" }) do local ab = bot:GetAbilityByName(n) if ab then ab._cdLeft = 9 end end
local ctx = generic(H.ctx(bot, { foes = { v }, allies = { a }, s = 1 }))
local o = H.think(ctx, "fight")
H.reset()
local lyc = H.hero("npc_dota_hero_lycan", { team = RAD, loc = V(0, 0), level = 10 })
for i = 1, 4 do H.creep(DIRE, V(300 + 40 * i, 50 * i), 400) end
local ctx2 = generic(H.ctx(lyc, { foes = {}, s = 1 }))
local o2 = H.think(ctx2, "farm")
return { heal = o and (o.ability .. ":" .. tostring(o.target == a)), wolves = o2 and o2.ability }
""")
    assert r["heal"] == "omniknight_purification:true", r
    assert r["wolves"] == "lycan_summon_wolves", r


def test_generic_fight_ignores_a_target_that_is_no_longer_live(hx):
    r = run(hx, """
local bot = H.hero("npc_dota_hero_lina", { team = RAD, loc = V(0, 0), level = 10 })
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(500, 0) })
local ctx = generic(H.ctx(bot, { foes = { v }, s = 1 }))
ctx.fight.target.live = false
return H.think(ctx, "fight") == nil
""")
    assert r is True


def test_every_hero_has_a_valid_skill_order_and_a_build(hx):
    r = run(hx, """
local G = require(GetScriptDirectory() .. "/kl/heroes/generic")
local bad, n, derived = {}, 0, {}
for name, hd in pairs(H.HeroData) do
  if type(hd) == "table" and hd.abilities then
    for pos = 1, 5 do
      n = n + 1
      local o = G.SkillOrder(name, pos)
      local seq = {}
      for _, lv in ipairs(G.POINT_LV) do if o[lv] then seq[#seq + 1] = o[lv] end end
      local basics, ult = G.Learnable(name)
      local ok = #seq >= math.min(15, #basics * 4 + (ult and 3 or 0))
      if #seq == 15 and ult then ok = ok and G.ValidOrder(seq, ult) end
      if o.src == "builds_data" then ok = ok and #seq == 15 end
      if o.src == "derived" then derived[name] = true end
      local b = G.Build(name, pos)
      if not ok or #b.build < 4 or #b.start < 2 then bad[#bad + 1] = name .. " pos " .. pos .. " " .. o.src .. " " .. #seq end
    end
  end
end
local d = {}
for k in pairs(derived) do d[#d + 1] = k end
table.sort(d)
return { n = n, bad = bad, derived = d }
""")
    assert r["n"] >= 600 and not r["bad"], r["bad"]
    derived = set((r["derived"] or {}).values())
    # every hero has builds_data rows now (allheroes added Lone Druid, Muerta and Bex); "derived" is left only where
    # a row's order does not pass ValidOrder
    for h in ("npc_dota_hero_dark_willow", "npc_dota_hero_wisp", "npc_dota_hero_muerta", "npc_dota_hero_lone_druid", "npc_dota_hero_bex"):
        assert h not in derived, derived


def test_derived_skill_order_and_next_skill(hx):
    r = run(hx, """
local G = require(GetScriptDirectory() .. "/kl/heroes/generic")
-- a hero without a builds_data row (Muerta has one since allheroes: taken out for this test)
local BD = require(GetScriptDirectory() .. "/kuro/builds_data")
G.BuildsRow("npc_dota_hero_muerta", 1)
local keep = BD.heroes["npc_dota_hero_muerta"]
BD.heroes["npc_dota_hero_muerta"] = nil
local o = G.SkillOrder("npc_dota_hero_muerta", 1)
BD.heroes["npc_dota_hero_muerta"] = keep
local bot = H.hero("npc_dota_hero_muerta", { team = RAD, loc = V(0, 0), level = 3, abLevels = {} })
for _, ab in pairs(bot._abilities.byName) do ab._lvl = 0 ab.CanAbilityBeUpgraded = function() return true end end
bot.GetAbilityPoints = function() return 1 end
local ctx = generic(H.ctx(bot, { s = 1 }))
local first = G.NextSkill(ctx, o)
bot:GetAbilityByName(o[1])._lvl = 1
local second = G.NextSkill(ctx, o)
return { o1 = o[1], o2 = o[2], o6 = o[6], first = first, second = second, ult6 = o[6] == "muerta_pierce_the_veil", src = o.src }
""")
    assert r["first"] == r["o1"] and r["second"] == r["o2"] and r["o1"] != r["o2"], r
    assert r["ult6"] and r["src"] == "derived", r


def test_kept_records_are_re_read_live(hx):
    r = run(hx, """
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local bot = H.hero("npc_dota_hero_legion_commander", { team = RAD, loc = V(0, 0), level = 12 })
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(150, 0) })
local ctx = H.ctx(bot, { foes = { v }, s = 1 })
local kept = ctx.foes[1]
local okNow = L.Fresh(ctx, kept) ~= nil
-- next frame: the enemy is out of sight (the view record says so); the kept table is the old one
local ctx2 = H.ctx(bot, { foes = { v }, s = 1 })
ctx2.view[kept.pid].live = false
local gone = L.Fresh(ctx2, kept) == nil
-- LC's queued Duel after a blink is dropped, not cast on a stale place
L.Mem(ctx2).duelOn, L.Mem(ctx2).duelTill = kept, H.G.GameTime() + 1
ctx2.foes = {}
local o = H.own(ctx2, "fight")
local handle = L.Fresh(ctx, v) == v
v._alive = false
ctx2.view[kept.pid].alive = false
return { okNow = okNow, gone = gone, duel = o and o.why or "none", handle = handle, dead = L.Fresh(ctx, v) == nil and L.Gone(ctx2, kept) }
""")
    assert r["okNow"] and r["gone"] and r["handle"] and r["dead"], r
    assert r["duel"] != "duel after blink", r
