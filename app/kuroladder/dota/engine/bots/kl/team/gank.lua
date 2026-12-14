-- KuroLadder engine, team brain: pick-offs and smokes. About two thirds of real deaths after the lanes are pick-offs:
-- a hero seen alone, away from its friends and its towers, and two or three of the other team on top of it.
--   * positions 2, 3 and 4 (and the carry or the hard support if they stand right there) collapse on an enemy hero
--     the bot that spots it can see, alone within 1500, off its towers: two of them, or three more often the better
--     they are (real gank size: 2.3 heroes at Herald, 2.7 at Divine). The spotter judges it with the core's fight
--     read: its kill chance on the target with the ones who come, and the fight there with them;
--   * with a smoke due, the hero holding it and whoever stands with it go under smoke, at a hero they see or, failing
--     that, to where one was last seen; how many smokes and when the first comes are the real medians per medal
--     (274 games on 7.42, reports/dota_objectives.md; 362 replays for Herald/Guardian, findings/dota-macro.md);
--   * it is called off when the target gets away, reaches a tower, or more of them turn up than came for it (sooner
--     for a better caller; a misread call is seen through to the end).
-- Ported from kuro/gank.lua and kuro/support.lua (script 3.1) onto the core's view and fight read.
local U = require(GetScriptDirectory() .. "/kl/util")
local Rating = require(GetScriptDirectory() .. "/kl/rating")
local World = require(GetScriptDirectory() .. "/kl/world")
local St = require(GetScriptDirectory() .. "/kl/team/state")
local Coord = require(GetScriptDirectory() .. "/kl/team/coord")
local M = {}
local max, min, floor = math.max, math.min, math.floor
local knob, slope = U.knob, Coord.slope

local function fight() return require(GetScriptDirectory() .. "/kl/fight") end

function M.Rec(team)
	local tm = St.Mem(team)
	tm.gank = tm.gank or { lastEnd = -1000, count = 0, smokeUsed = 0, smokeOn = false }
	return tm.gank
end

-- ------------------------------------------------------------------------------------------------ smokes
local MEDAL_S = { 0.064, 0.19, 0.32, 0.45, 0.58, 0.71, 0.84, 0.95 }
local SMOKES = { 0.4, 0.7, 2.0, 4.5, 5.0, 6.0, 5.5, 6.0 }             -- used per team per game
local SMOKE_FIRST = { 18.6, 19.7, 15.7, 12.3, 10.6, 10.3, 9.2, 7.4 }  -- minute of the team's first
local function curve(tbl, s)
	if s <= MEDAL_S[1] then return tbl[1] end
	for i = 2, #MEDAL_S do
		if s <= MEDAL_S[i] then
			local f = (s - MEDAL_S[i - 1]) / (MEDAL_S[i] - MEDAL_S[i - 1])
			return tbl[i - 1] + (tbl[i] - tbl[i - 1]) * f
		end
	end
	return tbl[#tbl]
end
M.Curve, M.SMOKES, M.SMOKE_FIRST = curve, SMOKES, SMOKE_FIRST

-- The hard support (who buys it) sets the team's habit: how many smokes this game and when the first is due.
function M.SmokePlan(S)
	local g = M.Rec(S.team)
	if g.plan ~= nil then return g.plan end
	local who = nil
	for _, a in ipairs(S.allies) do if a.isBot and a.pos == 5 then who = a end end
	who = who or S.byPid[S.caller and S.caller:GetPlayerID() or -1]
	if who == nil then return nil end
	local s = who.s or 0.5
	local per = Coord.Persona(who.unit)
	local n = curve(SMOKES, s) * knob("smoke_mult", 1) * (0.7 + 0.6 * (per.team or 0.5))
	local whole = floor(n)
	if U.rand(who.unit) < n - whole then whole = whole + 1 end
	local first = 60 * (curve(SMOKE_FIRST, s) + knob("smoke_first_shift", 0) + (2 * U.rand(who.unit) - 1) * knob("smoke_first_jitter", 2))
	local last = max(first + 240, 60 * knob("smoke_last", 42))
	g.plan = { n = whole, first = max(120, first), gap = (last - first) / max(1, whole - 1) }
	return g.plan
end
-- a smoke in use shows as a buff on the heroes under it; each new one counts once for the team (the person's too)
function M.NoteSmokes(S)
	local g = M.Rec(S.team)
	local on = false
	for _, a in ipairs(S.allies) do
		if a.alive and a.unit:HasModifier("modifier_smoke_of_deceit") then on = true break end
	end
	if on and not g.smokeOn and S.t > 0 then g.smokeUsed, g.smokeAt = g.smokeUsed + 1, S.t end
	g.smokeOn = on
	return g
end
function M.SmokeDue(S, ahead)
	if knob("smokes", 1) ~= 1 then return false end
	local plan = M.SmokePlan(S)
	if plan == nil then return false end
	local g = M.Rec(S.team)
	if g.smokeAt ~= nil and S.t - g.smokeAt < knob("smoke_gap", 150) then return false end
	local t = S.t + (ahead or 0)
	if plan.n <= 0 or t < plan.first then return false end
	return min(plan.n, 1 + floor((t - plan.first) / plan.gap)) > g.smokeUsed
end
local function holdsSmoke(u)
	local slot = u:FindItemSlot("item_smoke_of_deceit")
	return slot ~= nil and slot >= 0 and slot <= 5
end

-- ------------------------------------------------------------------------------------------------ pick-offs
local TOWERS = nil
local function nearTheirTower(S, loc, range)
	if TOWERS == nil then TOWERS = { TOWER_TOP_1, TOWER_TOP_2, TOWER_TOP_3, TOWER_MID_1, TOWER_MID_2, TOWER_MID_3, TOWER_BOT_1, TOWER_BOT_2, TOWER_BOT_3 } end
	for _, id in ipairs(TOWERS) do
		local tw = GetTower(S.other, id)
		if St.Standing(tw) and U.dist(tw:GetLocation(), loc) < range then return true end
	end
	return S.ancientLoc ~= nil and U.dist(S.ancientLoc, loc) < knob("gank_base", 3800)
end
M.NearTheirTower = nearTheirTower

local function fit(a)
	return a ~= nil and a.isBot and a.alive and a.hpPct >= knob("gank_hp", 0.5)
		and (a.unit:GetActiveMode() ~= BOT_MODE_RETREAT)
end

-- Look for a pick-off. ctx: the bot that spots it and makes the call (an engine bot on its decision tick).
-- Returns the gank record or nil, why.
function M.Scan(ctx, S, plan)
	local g = M.Rec(S.team)
	local t = S.t
	if knob("ganks", 1) ~= 1 then return nil, "off" end
	if g.gank ~= nil then return nil, "on" end
	if t < 60 * knob("gank_from", 10) then return nil, "early" end
	if plan ~= nil then return nil, "plan " .. tostring(plan.goal) end
	local bot = ctx.bot
	local me = S.byPid[ctx.pid]
	if me == nil or not fit(me) then return nil, "unfit" end
	local s = Coord.Skill(bot)
	local per = Coord.Persona(bot)
	-- nearly the same at every rank: real teams make about 3 pick-offs per 10 minutes from Herald to Immortal (one
	-- made every 200 s; an attempt every 80-90 s leaves room for the ones that come to nothing)
	local gap = slope("gank_gap", 90, 75, s) * (1.3 - 0.6 * (per.aggr or 0.5))
	if t - g.lastEnd < gap then return nil, "gap" end
	local mis = Coord.Misread(bot)
	if mis == "under" then return nil, "misread under" end              -- sees it and lets it go
	-- a smoke that is due, in the pack of someone with a friend beside them: they lead
	local lead, smoke = me, false
	if M.SmokeDue(S, 0) then
		for _, a in ipairs(S.allies) do
			if fit(a) and holdsSmoke(a.unit) then
				local mates, foes = 0, 0
				for _, o in ipairs(S.allies) do if o.alive and U.dist(o.loc, a.loc) < knob("smoke_group_range", 1100) then mates = mates + 1 end end
				for _, v in ipairs(S.seen) do if v.loc and U.dist(v.loc, a.loc) < 1600 then foes = foes + 1 end end
				if mates >= 2 and foes == 0 then lead, smoke = a, true break end
			end
		end
	end
	if not smoke and (me.pos < 2 or me.pos > 4) then return nil, "position" end
	local reach = smoke and knob("smoke_reach", 6500) or knob("gank_reach", 4000)
	-- a smurf core goes for a pick-off he is close to, not one across the map (his farm is worth more to his team)
	if not smoke then reach = reach * (1 - knob("smurf_gank_cut", 0.6) * Coord.Smurf(bot)) end
	local towerR = slope("gank_tower", 900, 1400, s)
	if mis == "over" then towerR = knob("gank_tower_over", 450) end
	-- how likely this player is to have looked for the missing before going
	local looks = min(1, (knob("gank_look_lo", 0.15) + (knob("gank_look_hi", 0.95) - knob("gank_look_lo", 0.15)) * s) * (0.6 + 0.8 * (per.aware or 0.5)))
	local careful = mis ~= "over" and Rating.Roll(bot, "gank_look", looks, 5)
	-- aimed at the objective: among the heroes alone enough, the one nearest it; the more the bot weighs the
	-- objective, the less it goes for one far from it. A kill-chaser takes whoever is nearest.
	local o = St.Mem(S.team).obj
	local objLoc = o and o.loc or nil
	local Obj = require(GetScriptDirectory() .. "/kl/team/objective")
	local focus = objLoc and Obj.Focus(s, per) or 0
	local skipFar = objLoc ~= nil and Rating.Roll(bot, "gank_far", focus, 5)
	-- the heroes it knows where they are: on its screen, or on the minimap at its last look (World.View)
	local foes = {}
	for _, v in pairs(ctx.view) do
		if v.alive and v.loc ~= nil and not v.forgot and (v.live or v.visible) then foes[#foes + 1] = v end
	end
	local best, bestD, bestOthers = nil, 1e9, 0
	for _, v in ipairs(foes) do
		local d = U.dist(lead.loc, v.loc)
		local fromObj = objLoc ~= nil and U.dist(v.loc, objLoc) or 0
		local ok = d < reach and not (skipFar and fromObj > knob("obj_gank_far", 5000))
		d = d + knob("obj_gank_w", 1.0) * focus * fromObj
		-- (prolane PL-WIN) play through the lane that is winning: a target by our core that is ahead counts nearer,
		-- one in a lane we have lost farther (knob kl_pl_wingank)
		local okW, PLm = pcall(require, GetScriptDirectory() .. "/kl/roles/prolane")
		if okW and type(PLm) == "table" and PLm.WinBonus then d = d - knob("gank_win_d", 5000) * PLm.WinBonus(ctx, v) end
		if ok and d < bestD and not nearTheirTower(S, v.loc, towerR) then
			local others = 0
			for _, w in ipairs(foes) do
				if w ~= v and U.dist(w.loc, v.loc) < knob("gank_alone", 1500) then others = others + 1 end
			end
			if careful then
				for _, pair in ipairs(World.MaybeNear(ctx, v.loc, knob("gank_missing_range", 2200))) do
					local w, p = pair[1], pair[2]
					if w ~= v and not w.live and p >= knob("gank_missing_p", 0.25) then others = others + 1 end
				end
			end
			if others == 0 or (mis == "over" and others <= 1) then best, bestD, bestOthers = v, d, others end
		end
	end
	local huntLoc = nil
	if best == nil then
		if not smoke then return nil, "nobody alone" end
		-- nobody in sight: a smoke goes hunting where one of them was last seen
		local newest = knob("smoke_hunt_seen", 30)
		for _, v in pairs(ctx.view) do
			if v.alive and v.loc ~= nil and not v.live and v.lostAt ~= nil then
				local ago = GameTime() - v.lostAt
				if ago < newest and U.dist(lead.loc, v.loc) < reach and not nearTheirTower(S, v.loc, 1400) then newest, huntLoc = ago, v.loc end
			end
		end
		if huntLoc == nil then return nil, "nobody to hunt" end
	end
	local loc = best ~= nil and best.loc or huntLoc
	-- the core's read of it: the kill with the ones who would come, and the fight there
	if best ~= nil and mis ~= "over" then
		local okK, kc = pcall(fight().KillChance, ctx, best)
		local F = fight().Read(ctx, best.loc, 1400)
		if okK and type(kc) == "number" and kc < knob("gank_kill_min", 0.25) and F.odds < knob("gank_odds", 0.6) then return nil, "no kill there" end
		if F.odds < knob("gank_odds_min", 0.45) then return nil, "loses there" end
	end
	-- who comes: two, or three (more often the better the caller); one more for each extra enemy it knows about
	local size = 2 + bestOthers
	if Rating.Roll(bot, "gank_three", slope("gank_three", 0.3, 0.7, s), 5) then size = size + 1 end
	local pl = { goal = smoke and "smoke" or "gank", made = t, loc = loc, leader = lead.pid, members = {} }
	pl.members[me.pid] = { on = true, at = t }
	pl.members[lead.pid] = { on = true, at = t }
	local cands = {}
	for _, a in ipairs(S.allies) do
		if fit(a) then
			local d = U.dist(a.loc, loc)
			local ok
			if smoke then ok = a == lead or U.dist(a.loc, lead.loc) < knob("smoke_group_range", 1100) + 200
			else ok = (a.pos >= 2 and a.pos <= 4 and d < reach * (1 - knob("smurf_gank_cut", 0.6) * Coord.Smurf(a.unit))) or d < knob("gank_join", 1500) end
			if ok and a ~= lead and a ~= me and not Coord.Joins(a.unit, pl) then ok = false end
			if ok then cands[#cands + 1] = { a, a == lead and -1 or d } end
		end
	end
	table.sort(cands, function(x, y) return x[2] < y[2] end)
	if #cands < 2 or #cands < 2 + bestOthers then return nil, "not enough" end
	local members, n = {}, 0
	for i = 1, min(size, #cands) do
		members[cands[i][1].pid] = true
		n = n + 1
	end
	if not smoke and not members[me.pid] then return nil, "not in it" end
	local gk = { target = best, pid = best and best.pid or nil, loc = loc, seenAt = t, start = t,
		till = t + knob("gank_time", 22) + (smoke and knob("smoke_walk", 20) or 0), members = members, n = n,
		smoke = smoke, hunt = best == nil, reckless = mis == "over", caller = s, by = me.pid, holder = smoke and lead.pid or nil, plan = pl }
	g.gank = gk
	g.count = g.count + 1
	U.note(bot, "KLK " .. (smoke and "smoke" or "gank") .. " " .. n .. (best and (" on " .. U.short(best.name or "?")) or " hunting") .. (gk.reckless and " (misread)" or ""))
	return gk
end

local function membersAlive(S, gk)
	local n = 0
	for _, a in ipairs(S.allies) do if a.alive and gk.members[a.pid] then n = n + 1 end end
	return n
end
local function anyMemberWithin(S, gk, loc, range)
	for _, a in ipairs(S.allies) do
		if a.alive and gk.members[a.pid] and U.dist(a.loc, loc) < range then return true end
	end
	return false
end
function M.Finish(S, why)
	local g = M.Rec(S.team)
	if g.gank ~= nil then
		g.last = { why = why, at = S.t, n = g.gank.n, smoke = g.gank.smoke, reckless = g.gank.reckless, hunt = g.gank.hunt }
		g.gank = nil
		g.lastEnd = S.t
	end
end
-- Keep a gank honest: every team tick. The target is followed in the team's vision (what anyone on the team sees).
function M.Check(S)
	local g = M.Rec(S.team)
	local gk = g.gank
	if gk == nil then return nil end
	local t = S.t
	if t > gk.till then M.Finish(S, "time") return nil end
	if membersAlive(S, gk) < 2 then M.Finish(S, "members") return nil end
	local W = S.W
	if gk.hunt and gk.pid == nil then
		-- under the smoke, on the way: the first hero that shows up alone enough
		for _, u in ipairs(S.visible) do
			local l = u:GetLocation()
			if anyMemberWithin(S, gk, l, 1500) then
				local others = 0
				for _, w in ipairs(S.visible) do if w ~= u and U.dist(w:GetLocation(), l) < 1300 then others = others + 1 end end
				if others + 2 <= gk.n then gk.pid, gk.loc, gk.seenAt = u:GetPlayerID(), l, t break end
			end
		end
		if gk.pid == nil then
			if anyMemberWithin(S, gk, gk.loc, 500) then M.Finish(S, "nobody there") end
			return g.gank
		end
	end
	if not IsHeroAlive(gk.pid) then M.Finish(S, "kill") return nil end
	local E = W and W.enemies and W.enemies[gk.pid]
	if E ~= nil and E.visible and E.loc ~= nil then gk.loc, gk.seenAt = E.loc, t
	elseif t - gk.seenAt > knob("gank_lost", 7) then M.Finish(S, "lost") return nil end
	if gk.reckless then return gk end                                -- a bad call is seen through to the end
	-- more of them than came for it, or it has made it to a tower: off, sooner for a better caller
	local others = 0
	for _, u in ipairs(S.visible) do
		if u:GetPlayerID() ~= gk.pid and U.dist(u:GetLocation(), gk.loc) < knob("gank_alone", 1500) - 200 then others = others + 1 end
	end
	local bad = (others > 0 and others + 1 >= membersAlive(S, gk)) or nearTheirTower(S, gk.loc, knob("gank_tower_lo", 900) - 150)
	if bad then
		gk.badSince = gk.badSince or t
		if t - gk.badSince >= (1 - gk.caller) * knob("gank_late", 4) then M.Finish(S, "called off") return nil end
	else
		gk.badSince = nil
	end
	return gk
end

-- This bot's part in the gank on: an intent, or nil.
function M.Intent(ctx, S, gk)
	if gk == nil or not gk.members[ctx.pid] then return nil end
	if ctx.me.hpPct < knob("gank_leave_hp", 0.35) then return nil end
	local s = Coord.Skill(ctx.bot)
	if not Coord.Heard(ctx.bot, "gank" .. gk.start, gk.start) and gk.by ~= ctx.pid then return nil end
	local score = slope("gank", 0.72, 0.86, s)
	local target = gk.pid and World.Enemy(ctx, gk.pid) or nil
	-- under smoke: the holder pops it once two of us are together and nobody of theirs sees it; until then the others
	-- come to the holder
	if gk.smoke and not M.Rec(S.team).smokeOn then
		local holder = S.byPid[gk.holder]
		if holder ~= nil and holder.alive then
			if ctx.pid == gk.holder then
				return { kind = "custom", score = score, src = "team", ttl = 1, why = "smoke: pop it", data = { smoke = true },
					act = function(c, it)
						local mates = 0
						for _, a in ipairs(c.allies) do if U.dist(a.loc, c.me.loc) < knob("smoke_group_range", 1100) then mates = mates + 1 end end
						if mates >= 1 and #c.foes == 0 and (c.towers.enemy == nil) then
							local r = c.act.item("item_smoke_of_deceit", { on = "self", why = "smoke", instant = false })
							if r == "cast" or r == "wait" then return true end
						end
						return c.act.safeMove(U.toward(c.me.loc, c.base or c.me.loc, 0))
					end }
			end
			return { kind = "follow", score = score, src = "team", ttl = 1, target = holder, data = { dist = 300 }, why = "smoke: with the holder" }
		end
	end
	return { kind = "gank", score = score, src = "team", ttl = 1.5, target = target, loc = gk.loc,
		data = { with = gk.members, smoke = gk.smoke }, why = (gk.smoke and "smoke " or "gank ") .. gk.n .. (target and (" on " .. U.short(target.name or "?")) or "") }
end

return M
