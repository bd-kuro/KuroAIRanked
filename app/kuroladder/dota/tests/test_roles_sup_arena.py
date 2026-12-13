"""Support brains through the real engine loop (Brain.Decide / Brain.Act) in the core's physical arena
(tests/lua/kl_sim.lua): a pos 5 pulls its camp on time and leads it to the lane; a pos 5 walks to a pro ward spot and
plants an observer. The arena gets the few map API functions the supports use (camps, lane paths, lane fronts,
ward stock), set as plain globals by SUP_API below."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lua"))
import kl_harness as kh  # noqa: E402

SUP_API = r"""
UNIT_LIST_ALLIED_WARDS, UNIT_LIST_ENEMY_WARDS = 4, 9
SUP_CAMPS = {}
-- neutrals and wards in the unit list (the arena models heroes only); only what the team can see
local heroesOnly = GetUnitList
function GetUnitList(kind)
	if kind == UNIT_LIST_NEUTRAL_CREEPS then
		local out = {}
		for _, u in ipairs(S.W.units) do
			if u._alive and u._kind == "neutral" and S.visibleTo(u, S.W.current._team) then out[#out + 1] = u end
		end
		return out
	end
	if kind == UNIT_LIST_ALLIED_WARDS or kind == UNIT_LIST_ENEMY_WARDS then return {} end
	return heroesOnly(kind)
end
function GetNeutralSpawners() return SUP_CAMPS end
function GetItemStockCount(name) return 0 end
function GetRoshanKillTime() return 0 end
SUP_FRONT = 0.6
function GetLaneFrontAmount(team, lane, ignore) return SUP_FRONT end
local LANES = {
	[1] = { Vector(-6600, -4200, 0), Vector(-6300, 5900, 0), Vector(4200, 6200, 0) },
	[2] = { Vector(-4500, -4100, 0), Vector(4200, 3700, 0) },
	[3] = { Vector(-4200, -6600, 0), Vector(6200, -6300, 0), Vector(6400, 4100, 0) },
}
function GetLocationAlongLane(lane, a)
	local pts = LANES[lane]
	local seg, total = {}, 0
	for i = 1, #pts - 1 do seg[i] = S.dist(pts[i], pts[i + 1]) total = total + seg[i] end
	local want = a * total
	for i = 1, #pts - 1 do
		if want <= seg[i] or i == #pts - 1 then
			local f = math.min(1, want / seg[i])
			return Vector(pts[i].x + (pts[i + 1].x - pts[i].x) * f, pts[i].y + (pts[i + 1].y - pts[i].y) * f, 0)
		end
		want = want - seg[i]
	end
end
"""


def arena(kind):
    a = kh.Arena(kind, perfect=True)
    a.run(SUP_API)
    return a


def test_pos5_pulls_on_time_through_the_brain(kind="luajit21"):
    for kind in kh.RUNTIMES:
        a = arena(kind)
        t_hit, moved = a.run("""
            S.W.time = 126
            SUP_CAMPS = { { type = "small", team = TEAM_RADIANT, location = Vector(3100, -5300, 0) } }
            S.hero({ name = "npc_dota_hero_sven", team = TEAM_RADIANT, pid = 1, loc = { 3700, -6400 }, pos = 1, lane = LANE_BOT, script = function() end })
            hero = S.hero({ name = "npc_dota_hero_vengefulspirit", team = TEAM_RADIANT, pid = 0, loc = { 3100, -6250 }, pos = 5, lane = LANE_BOT,
                range = 400, ap = 0.33, spa = 1.7, projSpeed = 1500, hp = 600, level = 2, facing = 90 })
            local n = S.neutral({ loc = { 3100, -5300 }, hp = 400 })
            local hitAt
            S.run(14, brain_think, 1/30, function()
                if hitAt == nil and n._hp < 400 then hitAt = S.W.time end
                return false
            end)
            return hitAt or -1, hero._loc.y""")
        assert 134.8 <= t_hit <= 136.5, (kind, t_hit)
        assert moved < -5700, (kind, moved)        # led them back toward the lane


def test_pos5_plants_an_observer_on_a_pro_spot():
    for kind in kh.RUNTIMES:
        a = arena(kind)
        casts = a.run("""
            S.W.time = 400
            hero = S.hero({ name = "npc_dota_hero_vengefulspirit", team = TEAM_RADIANT, pid = 0, loc = { 1500, -5200 }, pos = 5, lane = LANE_BOT,
                range = 400, ap = 0.33, spa = 1.7, projSpeed = 1500, hp = 600, level = 6, facing = 90,
                items = { [0] = { name = "item_ward_observer", behavior = "point", range = 500, castPoint = 0, cd = 1, effect = function() end } } })
            S.run(40, brain_think, 1/15, function() return hero._casts ~= nil end)
            local out = {}
            for _, c in ipairs(hero._casts or {}) do out[#out + 1] = c.name .. "@" .. math.floor(c.loc.x) .. "," .. math.floor(c.loc.y) end
            return table.concat(out, ";")""")
        assert casts.startswith("item_ward_observer@"), (kind, casts)
        x, y = [int(v) for v in casts.split("@")[1].split(";")[0].split(",")]
        spots = open(os.path.join(kh.ENGINE, "bots", "kl", "data", "wardspots.lua"), encoding="utf-8").read()
        assert "x = %d, y = %d," % (x, y) in spots, (kind, x, y)
