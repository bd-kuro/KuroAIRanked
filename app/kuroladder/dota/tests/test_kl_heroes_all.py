"""All 128 heroes (allheroes integration): every hero in the 7.42a data (kl/data/heroes.lua) has a module of its own
(or is played by heroes/generic), the module loads, and it runs seven situations at the top and at the bottom of the
ladder without an error, through the real Cast.Issue, together with its hooks (Farm, LastHit, Dodge, Propose, Lane,
Minion).

Each situation is two frames. Frame 1: a busy scene (three enemies, one channelling; two allies, one hurt; both waves; a
camp; trees). Frame 2, 0.6 s later: one enemy has died, one has gone into the fog, an enemy creep is gone (its handle is
no more) and an ally is dead. Their handles are strict: anything but the questions U.seen asks (and the hero's name /
player id / team while the handle still exists) raises. So a module that keeps a unit or record across frames and uses
it without re-checking (INTERFACES rev 3 point 9, rev 4: U.seen), or targets something that is no longer there, fails
here. Team-mates' positions come from the records (rev 6: U.position / W.allies[pid].pos), never the handle."""
import os
import re

import pytest

from kl_heroes_common import ENGINE, RUNTIMES, Harness, table

HERODATA = os.path.join(ENGINE, "data", "heroes.lua")
HEROES_DIR = os.path.join(ENGINE, "heroes")
SITS = ("lane", "fight", "retreat", "farm", "push", "defend", "travel")


def all_heroes():
    src = open(HERODATA, encoding="utf-8").read()
    return sorted(set(re.findall(r"^  (npc_dota_hero_[a-z_]+) = \{", src, re.M)))


HEROES = all_heroes()
_HX = {}


def harness(kind):
    if kind not in _HX:
        _HX[kind] = Harness(kind)
    return _HX[kind]


def test_the_data_has_128_heroes_and_each_has_a_module():
    assert len(HEROES) == 128, len(HEROES)
    missing = [h for h in HEROES if not os.path.exists(os.path.join(HEROES_DIR, h[len("npc_dota_hero_"):] + ".lua"))]
    # A hero without a file would be played by heroes/generic (covered below with generic=True); today none is.
    assert missing == [], missing


SCENE = r"""
local NAME, GENERIC = ...
local V = H.V
local U = H.U
local errs, bad = {}, {}

-- a handle that is no longer usable: "dead" (an enemy hero that died), "fog" (out of sight), "gone" (removed unit)
local function strict(u, mode)
  local mt = getmetatable(u)
  local ok = {
    IsNull = function() return mode == "gone" end,
    IsAlive = function() return mode == "fog" end,
    CanBeSeen = function() return false end,
  }
  if mode ~= "gone" then
    ok.GetPlayerID = function(self) return rawget(self, "_pid") end
    ok.GetUnitName = function(self) return rawget(self, "_name") end
    ok.GetTeam = function(self) return rawget(self, "_team") end
  end
  setmetatable(u, { __index = function(t, k)
    if ok[k] ~= nil then return ok[k] end
    if type(k) == "string" and k:sub(1, 1) == "_" then return nil end
    local base = mt.__index
    local v = type(base) == "function" and base(t, k) or (type(base) == "table" and base[k]) or nil
    if type(v) == "function" then
      return function() error("stale " .. mode .. " handle asked " .. tostring(k), 2) end
    end
    return v
  end, __eq = mt.__eq })
end

local function hooks(ctx, tag)
  local Hm = ctx.hero
  local function try(name, ...)
    if type(Hm[name]) == "function" then
      local okH, e = pcall(Hm[name], ctx, ...)
      if not okH then errs[#errs + 1] = tag .. " " .. name .. ": " .. tostring(e) end
    end
  end
  try("Farm", { units = ctx.creeps.enemy, loc = V(400, 0), hp = 1500 })
  try("Propose", {})
  try("Lane", { lastHit = 1, deny = 1, harass = 0.5, posture = "normal" })
  local c = ctx.creeps.enemy[1]
  if c ~= nil then try("LastHit", c, 60) end
  local f = ctx.foes[1]
  if f ~= nil and f.unit ~= nil then
    local ab = f.unit:GetAbilityInSlot(0)
    try("Dodge", { kind = "tracking", src = f.unit, ability = ab, loc = V(250, 0), eta = 0.5 })
    try("Dodge", { kind = "linear", src = f.unit, ability = ab, loc = V(200, 0), eta = 0.4, radius = 120, off = 40,
                   dir = V(-1, 0) })
  end
  local summon = ctx.creeps.ally[1]
  if summon ~= nil then try("Minion", summon) end
end

for _, s in ipairs({ 1, 0.1 }) do
  for _, sit in ipairs({ "lane", "fight", "retreat", "farm", "push", "defend", "travel" }) do
    H.reset()
    local bot = H.hero(NAME, { team = 2, loc = V(0, 0), level = 16, hp = 1100,
                               items = { "item_blink", "item_black_king_bar", "item_force_staff" } })
    local a = H.hero("npc_dota_hero_lina", { team = 3, loc = V(500, 100), hp = 600, level = 15 })
    local b = H.hero("npc_dota_hero_sven", { team = 3, loc = V(650, -150), level = 15 })
    local c = H.hero("npc_dota_hero_crystal_maiden", { team = 3, loc = V(900, 300), level = 14, channeling = true })
    local al = H.hero("npc_dota_hero_sniper", { team = 2, loc = V(-200, 100), hp = 400, hitAgo = 0.5, level = 15 })
    local al2 = H.hero("npc_dota_hero_juggernaut", { team = 2, loc = V(150, -250), hp = 900, level = 16 })
    al._pos, al2._pos = 2, 1
    local ec = {}
    for i = 1, 4 do ec[i] = H.creep(3, V(300 + 60 * i, 20), 300) H.creep(2, V(200 + 50 * i, -20)) end
    local nc = H.neutral(V(900, 900))
    H.trees[1] = V(400, 400) H.trees[2] = V(450, 420) H.trees[3] = V(-300, 500)
    local function wallies(ctx, list)
      for _, u in ipairs(list) do
        ctx.W.allies[u._pid] = { pid = u._pid, ally = true, unit = u, name = u._name, alive = u._alive, loc = u._loc,
          hp = u._hp, maxHp = u._maxHp, hpPct = u._hp / u._maxHp, mana = 500, maxMana = 1000, manaPct = 0.5,
          level = u._level, pos = u._pos, posAt = 0, engine = true }
      end
    end
    local tag = (GENERIC and "generic " or "") .. "s=" .. s .. " " .. sit
    -- frame 1
    local ctx = H.ctx(bot, { foes = { a, b, c }, allies = { al, al2 }, s = s, perfect = s >= 1, pos = 2 })
    wallies(ctx, { al, al2 })
    if GENERIC then ctx.hero = { name = NAME } end
    local ok, o = pcall(H.think, ctx, sit)
    if not ok then errs[#errs + 1] = tag .. " f1: " .. tostring(o) end
    if ok and o ~= nil then
      local ok2, e2 = pcall(H.issue, ctx, o)
      if not ok2 then errs[#errs + 1] = tag .. " f1 issue " .. tostring(o.ability) .. ": " .. tostring(e2) end
    end
    hooks(ctx, tag .. " f1")
    -- frame 2: a died, b in the fog, a creep gone, al2 dead
    H.advance(0.6)
    a._alive, a._hp, a._hidden = false, 0, true
    b._hidden = true
    ec[1]._alive, ec[1]._hp = false, 0
    al2._alive, al2._hp = false, 0
    strict(a, "dead") strict(b, "fog") strict(ec[1], "gone")
    local stale = { [a] = "dead lina", [b] = "fogged sven", [ec[1]] = "gone creep", [al2] = "dead ally" }
    H.actions = {}
    ctx = H.ctx(bot, { foes = { c, b, a }, allies = { al }, s = s, perfect = s >= 1, pos = 2 })
    wallies(ctx, { al, al2 })
    -- as brain.lua builds them: the dead one only in the view, the fogged one kept 2 s with its last place
    ctx.view[b._pid].lostAt = ctx.t - 0.6
    ctx.foes = { ctx.view[c._pid], ctx.view[b._pid] }
    ctx.fight.them.n = 2
    -- the core's lists never hold what is not in sight
    local keep = {}
    for _, u in ipairs(H.units) do if u ~= b and u ~= a and u ~= ec[1] and u ~= al2 then keep[#keep + 1] = u end end
    H.units = keep
    if GENERIC then ctx.hero = { name = NAME } end
    ok, o = pcall(H.think, ctx, sit)
    if not ok then errs[#errs + 1] = tag .. " f2: " .. tostring(o) end
    if ok and o ~= nil then
      local tgt = o.target
      if type(tgt) == "table" and rawget(tgt, "enemy") == true then
        -- a record: what it stands for now (by pid), whatever handle it carries
        local byPid = { [a._pid] = a, [b._pid] = b, [c._pid] = c }
        tgt = byPid[tgt.pid] or tgt.unit
      end
      if type(tgt) == "table" and rawget(tgt, "ally") == true then tgt = tgt.unit end
      if tgt ~= nil and stale[tgt] ~= nil then bad[#bad + 1] = tag .. " f2 order " .. tostring(o.ability) .. " on " .. stale[tgt] end
      local ok2, e2 = pcall(H.issue, ctx, o)
      if not ok2 then errs[#errs + 1] = tag .. " f2 issue " .. tostring(o.ability) .. ": " .. tostring(e2) end
    end
    hooks(ctx, tag .. " f2")
    for _, act in ipairs(H.actions) do
      if act.who == NAME and ((act.a ~= nil and stale[act.a] ~= nil) or (act.b ~= nil and stale[act.b] ~= nil)) then
        bad[#bad + 1] = tag .. " f2 " .. act.name .. " on " .. (stale[act.a] or stale[act.b])
      end
    end
  end
end
return { nerr = #errs, errs = table.concat(errs, " | "), nbad = #bad, bad = table.concat(bad, " | ") }
"""


def run(kind, hero, generic):
    hx = harness(kind)
    f = hx.lua.eval("function(src, H, a, b) local f = assert(loadstring(src)) "
                    "setfenv(f, setmetatable({ H = H }, { __index = H.G })) return f(a, b) end")
    return table(f(SCENE, hx.H, hero, generic))


@pytest.mark.parametrize("kind", RUNTIMES)
@pytest.mark.parametrize("hero", HEROES)
def test_hero_module_runs_seven_situations_top_and_bottom(kind, hero):
    r = run(kind, hero, False)
    assert r["nerr"] == 0, r["errs"]
    assert r["nbad"] == 0, r["bad"]


@pytest.mark.parametrize("kind", RUNTIMES)
@pytest.mark.parametrize("hero", HEROES)
def test_generic_plays_every_hero_too(kind, hero):
    """The fallback (a hero whose module failed to load, or a hero added by a patch) plays the same scene."""
    r = run(kind, hero, True)
    assert r["nerr"] == 0, r["errs"]
    assert r["nbad"] == 0, r["bad"]


@pytest.mark.parametrize("kind", RUNTIMES)
def test_positions_of_team_mates_and_enemies(kind):
    """rev 6: a team-mate's position comes from its record (U.position), never assignedRole off the handle; an
    enemy record has no pos in the real game, so hlib reads it as a player does (hero roles, level against the rest)."""
    hx = harness(kind)
    r = table(hx.lua_("""
H.reset()
local V = H.V
local L = H.G.require("bots/kl/heroes/hlib")
local bot = H.hero("npc_dota_hero_lion", { team = 2, loc = V(0, 0), level = 10 })
local am = H.hero("npc_dota_hero_antimage", { team = 3, loc = V(500, 0), level = 13 })
local cm = H.hero("npc_dota_hero_crystal_maiden", { team = 3, loc = V(600, 0), level = 8 })
local al = H.hero("npc_dota_hero_sniper", { team = 2, loc = V(-100, 0) })
al._pos = 2
local ctx = H.ctx(bot, { foes = { am, cm }, allies = { al } })
for _, v in pairs(ctx.view) do v.pos = nil end
return { am = L.PosOf(ctx.view[am._pid], ctx), cm = L.PosOf(ctx.view[cm._pid], ctx), al = L.PosOf(ctx.allies[1], ctx),
         mv = L.MostValuable(ctx.foes, ctx).name }
"""))
    assert r["am"] <= 2 and r["cm"] >= 4 and r["al"] == 2, r
    assert r["mv"] == "npc_dota_hero_antimage", r


@pytest.mark.parametrize("kind", RUNTIMES)
def test_takeover_fallbacks_skill_and_build_for_every_hero(kind):
    """kl/own/skills.lua and kl/own/shop.lua fall back to Heroes.NextSkill(ctx) -> ability name and
    Heroes.Build(ctx) -> { start, build } when the ladder has no build: stable for every hero and position, also with
    the bare ctx (bot, name, pid, pos, mem) those files may pass."""
    hx = harness(kind)
    r = table(hx.lua_("""
local Heroes = H.G.require("bots/kl/heroes/init")
local names = {}
for name, row in pairs(H.HeroData) do if type(row) == "table" and name:find("^npc_dota_hero_") then names[#names + 1] = name end end
local bad, n = {}, 0
for _, name in ipairs(names) do
  for pos = 1, 5 do
    H.reset()
    local bot = H.hero(name, { team = 2, level = 1 })
    for _, ab in pairs(bot._abilities.byName) do ab._lvl = 0 ab.CanAbilityBeUpgraded = function() return true end end
    bot.GetAbilityPoints = function() return 1 end
    local ctx = { bot = bot, name = name, pid = bot._pid, pos = pos, mem = {}, hero = Heroes.Load(name) }
    local ok, s = pcall(Heroes.NextSkill, ctx)
    local ok2, b = pcall(Heroes.Build, ctx)
    n = n + 1
    if not ok or type(s) ~= "string" or bot:GetAbilityByName(s) == nil then bad[#bad + 1] = name .. "/" .. pos .. " skill " .. tostring(s) end
    if not ok2 or type(b) ~= "table" or type(b.build) ~= "table" or #b.build == 0 then bad[#bad + 1] = name .. "/" .. pos .. " build " .. tostring(b) end
  end
end
return { n = n, bad = table.concat(bad, " | "), nbad = #bad }
"""))
    assert r["n"] == 128 * 5, r["n"]
    assert r["nbad"] == 0, r["bad"]


@pytest.mark.parametrize("kind", RUNTIMES)
def test_minion_layer_reaches_the_batch_helper_in_lib(kind):
    """minion/init.lua switches hlib_heroes_d's D.Basic off (D.layer) through a pcall'd require: after the helper
    moved to heroes/lib/ a wrong path would fail silently and both defaults would order the same units."""
    hx = harness(kind)
    r = hx.lua_("""
H.G.require("bots/kl/minion/init")
return H.G.require("bots/kl/heroes/lib/hlib_heroes_d").layer == true
""")
    assert r is True
