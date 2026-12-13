"""The five mid modules (Ember, DK, QoP, SK, Storm) through the real brain loop in the physical arena
(tests/lua/kl_sim.lua): five minutes of mid lane against an engine Viper, each hero with its real 7.42a bar (values
from engine/herodata.json at its level). Nothing may raise (Think errors, and the hooks the core pcalls: LastHit,
Farm, Dodge, Lane, Propose), read hidden information, cancel a swing or a cast; the hero casts its spells and takes
last hits. Then a farm scene: the hero alone at a camp of neutrals clears it with its hooks."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lua"))
import kl_harness as kh  # noqa: E402

DATA = json.load(open(os.path.join(kh.ENGINE, "herodata.json")))
MIDS = ["npc_dota_hero_ember_spirit", "npc_dota_hero_dragon_knight", "npc_dota_hero_queenofpain", "npc_dota_hero_sand_king",
        "npc_dota_hero_storm_spirit"]
BLINKS = {"queenofpain_blink", "sandking_burrowstrike", "storm_spirit_ball_lightning", "ember_spirit_activate_fire_remnant"}


def at(row, n):
    if isinstance(row, list):
        return row[max(0, min(n, len(row)) - 1)] if row else None
    return row


def bar(name, level):
    h = DATA["heroes"][name]["engine"]
    out = []
    names = list(h["abilities"])
    if h.get("innate") and h["innate"] not in names:
        names.append(h["innate"])
    for an in names:
        a = DATA["abilities"][an].get("engine", DATA["abilities"][an])
        ult = a.get("ult")
        if ult:
            lv = 3 if level >= 18 else 2 if level >= 12 else 1 if level >= 6 else 0
        elif a.get("flags", {}).get("notLearnable"):
            lv = 1
        else:
            lv = min(a.get("maxLevel") or 4, (level + 1) // 2)
        lv = max(lv, 0)
        n = max(1, lv)
        beh = a.get("behavior") or "none"
        spec = {k: at(v, n) for k, v in (a.get("values") or {}).items() if isinstance(at(v, n), (int, float))}
        d = dict(name=an, behavior=beh if beh in ("passive", "none", "target", "point", "toggle") else "none", level=lv,
                 range=at(a.get("castRange"), n) or 0, castPoint=at(a.get("castPoint"), n) or 0.0, mana=at(a.get("mana"), n) or 0,
                 cd=at(a.get("cd"), n) or 0.5, ult=bool(ult), special=spec, hidden=bool(a.get("flags", {}).get("hidden")))
        dmg = at(a.get("damage"), n)
        if isinstance(dmg, (int, float)):
            d["damage"] = dmg
        r = at(a.get("radius"), n)
        if isinstance(r, (int, float)):
            d["radius"] = r
        if an in BLINKS:
            d["blink"] = True
        out.append(d)
    return out


LANE = r"""
local o = ...
S.W.time = 0
S.W.respawn = 20
S.W.front[LANE_MID] = Vector(0, 0, 0)
lane_towers()
local errs = {}
-- the hooks the core calls under pcall: record anything they raise
local Hm = require("bots/kl/heroes/" .. o.short)
for _, k in ipairs({ "LastHit", "Farm", "Dodge", "Lane", "Propose", "Think" }) do
	local f = Hm[k]
	if f ~= nil then
		Hm[k] = function(...)
			local r = { pcall(f, ...) }
			if not r[1] then errs[#errs + 1] = k .. ": " .. tostring(r[2]) error(r[2], 0) end
			return unpack(r, 2)
		end
	end
end
local abilities = {}
for i = 1, #o.abilities do abilities[i] = o.abilities[i] end
local me = S.hero({ name = o.name, team = TEAM_RADIANT, pid = 0, loc = { -1700, -1700 }, hp = 800, mana = 600, maxMana = 600, dmg = 58, dmgVar = 4,
	range = o.range, ap = o.ap, spa = 1.6, projSpeed = o.proj, pos = 2, level = o.level, hpRegen = 3, armor = 3, turn = o.turn, ms = o.ms, abilities = abilities })
local foe = S.hero({ name = "npc_dota_hero_viper", team = TEAM_DIRE, pid = 5, loc = { 1700, 1700 }, hp = 700, mana = 400, dmg = 56, dmgVar = 6,
	range = 575, ap = 0.33, spa = 1.6, projSpeed = 1200, pos = 2, level = o.level, hpRegen = 2.5, armor = 3,
	abilities = { { name = "viper_poison_attack", behavior = "target", range = 575, castPoint = 0.33, mana = 25, cd = 0, damage = 20 },
		{ name = "viper_nethertoxin", behavior = "point", range = 900, castPoint = 0.2, mana = 70, cd = 14, radius = 380, damage = 80 },
		{ name = "viper_corrosive_skin", behavior = "passive" } } })
local nextWave = 0
while S.W.time < o.minutes * 60 do
	if S.W.time >= nextWave then spawn_wave() nextWave = nextWave + 30 end
	S.frame(1 / 30, brain_think)
end
local casts = {}
for _, c in ipairs(me._casts or {}) do casts[c.name] = (casts[c.name] or 0) + 1 end
local st = Brain.Context and S.as(me, Brain.Context, me).stats or {}
return { errors = #S.W.errors + #errs, first = (errs[1] or S.W.errors[1] or ""), violations = #S.W.violations, vio1 = S.W.violations[1] or "",
	swingCancels = me._swingCancels or 0, castCancels = me._castCancels or 0, lh = me._lastHits or 0, casts = casts,
	engineErrors = st.errors or 0 }
"""


def lane(kind, name, mmr=6000, minutes=5, level=7):
    a = kh.Arena(kind, mmr=mmr, perfect=False)
    a.run(kh.WAVES)
    hd = DATA["heroes"][name]["engine"]
    o = dict(name=name, short=hd["short"], range=hd["range"], ap=hd["attackPoint"], proj=hd.get("projSpeed") or 0,
             level=level, minutes=minutes, abilities=bar(name, level), turn=hd["turn"], ms=hd["ms"])
    return dict(a.run(LANE, a.table(o)).items())


@pytest.mark.parametrize("kind", kh.RUNTIMES)
@pytest.mark.parametrize("name", MIDS)
def test_mid_lanes_five_minutes_cleanly(kind, name):
    r = lane(kind, name)
    casts = dict(r["casts"].items()) if r["casts"] is not None else {}
    assert r["errors"] == 0 and r["engineErrors"] == 0, (name, r["first"])
    assert r["violations"] == 0, (name, r["vio1"])
    assert r["swingCancels"] == 0 and r["castCancels"] == 0, (name, r)
    # the lane result itself is the core's (fight read, retreat): here only "it farms at all"
    assert r["lh"] >= 3, (name, r["lh"])
    assert sum(casts.values()) >= 1, (name, casts)


FARM = r"""
local o = ...
S.W.time = 900
local errs = {}
local Hm = require("bots/kl/heroes/" .. o.short)
local farm = Hm.Farm
local calls = 0
Hm.Farm = function(...)
	calls = calls + 1
	local r = { pcall(farm, ...) }
	if not r[1] then errs[#errs + 1] = tostring(r[2]) error(r[2], 0) end
	return unpack(r, 2)
end
local abilities = {}
for i = 1, #o.abilities do abilities[i] = o.abilities[i] end
local me = S.hero({ name = o.name, team = TEAM_RADIANT, pid = 0, loc = { -300, 0 }, hp = 1500, mana = 900, maxMana = 900, dmg = 90,
	range = o.range, ap = o.ap, spa = 1.3, projSpeed = o.proj, pos = 2, level = o.level, hpRegen = 6, armor = 6, abilities = abilities })
local camp = {}
for i = 1, 4 do camp[i] = S.neutral({ loc = { 100 + 40 * i, 30 * (i % 2) }, hp = 450, dmg = 18 }) end
local Brain = require("bots/kl/brain")
-- the farm intent at the camp, as a role would give it
local intentAt = { kind = "farm", loc = Vector(150, 0, 0), score = 0.9, src = "role", ttl = 2, why = "test camp" }
local role = require("bots/kl/roles/init")
local t0 = S.W.time
while S.W.time < t0 + 45 do
	local m = U.mem(me)
	S.frame(1 / 30, function(bot)
		if bot ~= me then return end
		local c = S.as(me, Brain.Context, me)
		c.role = { pos = 2, Propose = function(ctx, out) out[#out + 1] = { kind = "farm", loc = Vector(150, 0, 0), score = 0.9, src = "role", ttl = 2, why = "test camp" } end,
			Lane = function() return { posture = "farm", lastHit = 1 } end, Weights = function() return nil end }
		Brain.Decide(me)
		Brain.Act(me)
	end)
	local alive = 0
	for i = 1, 4 do if camp[i]._alive then alive = alive + 1 end end
	if alive == 0 then break end
end
local alive = 0
for i = 1, 4 do if camp[i]._alive then alive = alive + 1 end end
local casts = {}
for _, c in ipairs(me._casts or {}) do casts[c.name] = (casts[c.name] or 0) + 1 end
return { errors = #errs + #S.W.errors, first = errs[1] or S.W.errors[1] or "", alive = alive, calls = calls, casts = casts }
"""


@pytest.mark.parametrize("name", MIDS)
def test_mid_farms_a_camp_with_its_hook(name):
    a = kh.Arena("luajit21", mmr=7000, perfect=True)
    hd = DATA["heroes"][name]["engine"]
    o = dict(name=name, short=hd["short"], range=hd["range"], ap=hd["attackPoint"], proj=hd.get("projSpeed") or 0, level=12,
             abilities=bar(name, 12))
    r = dict(a.run(FARM, a.table(o)).items())
    casts = dict(r["casts"].items()) if r["casts"] is not None else {}
    assert r["errors"] == 0, (name, r["first"])
    assert r["calls"] > 0 and r["alive"] == 0, (name, r)
    assert sum(casts.values()) >= 1, (name, casts)
