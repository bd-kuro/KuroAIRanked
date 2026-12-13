-- KuroLadder pick-offs. About two thirds of real deaths after the lanes are pick-offs: a hero seen alone, away from
-- its friends and its towers, and two or three of the other team on top of it. Open Hyper AI never goes looking
-- for one after the lanes (its lane-gank rule only runs during them). This adds it:
--   * positions 2, 3 and 4 (and the carry or hard support if they stand right there) collapse on an enemy hero
--     the team can see, alone within 1500, off its towers: two of them, or three more often the better they are
--     (real gank size: 2.3 heroes at Herald, 2.7 at Divine);
--   * with a smoke due (kuro/support.lua) the hero holding it and whoever stands with it go under smoke, at a hero
--     they can see or, failing that, to where one was last seen;
--   * it is called off when the target gets away, reaches a tower, or more of them turn up than came for it.
-- Everything is judged on what a player has: heroes on screen for the team and where the missing were last seen.
-- A better player checks the map for the missing before going; a misread makes the call a bad one (a hero that is
-- not alone, or one sitting under its tower), and the players who came then stay too long.
local G = {}
local okS, S = pcall(require, GetScriptDirectory() .. '/kuro/skill')
local okU, Sup = pcall(require, GetScriptDirectory() .. '/kuro/support')

local function knob(name, default)
	if okS and S and S.Knob then return S.Knob(name, default) end
	return default
end
local function slope(name, lo, hi, s) local a = knob(name .. "_lo", lo) return a + (knob(name .. "_hi", hi) - a) * s end

local function skillOf(bot)
	if not (okS and S and S.Skill) then return nil end
	local ok, s = pcall(S.Skill, bot)
	if ok and type(s) == "number" then return s end
	return nil
end
local function smurfOf(bot)
	if not (okS and S and S.Smurf) then return 0 end
	local ok, f = pcall(S.Smurf, bot)
	if ok and type(f) == "number" then return f end
	return 0
end
local function posOf(bot)
	local ok, p = pcall(S.Position, bot)
	if ok and p ~= nil then return p end
	return tonumber(bot.assignedRole) or 1
end
local function persona(bot)
	if knob("persona", 1) == 1 then
		local ok, p = pcall(S.Persona, bot)
		if ok and type(p) == "table" then return p end
	end
	return { aggr = 0.5, greed = 0.5, aware = 0.5, team = 0.5 }
end
local function misread(bot, s)
	local ok, m = pcall(S.Misread, bot, s)
	if ok then return m end
	return nil
end
local function dist2(a, b)
	local dx, dy = a.x - b.x, a.y - b.y
	return math.sqrt(dx * dx + dy * dy)
end

local teams = {}
local function rec(bot)
	local r = teams[bot:GetTeam()]
	if r == nil then
		r = { gank = nil, nextScan = 0, lastEnd = -1000, count = 0, checkAt = -1000 }
		teams[bot:GetTeam()] = r
	end
	return r
end
function G.Team(bot) return rec(bot) end

local TOWERS = { TOWER_TOP_1, TOWER_TOP_2, TOWER_TOP_3, TOWER_MID_1, TOWER_MID_2, TOWER_MID_3, TOWER_BOT_1, TOWER_BOT_2, TOWER_BOT_3 }
local function nearTheirTower(loc, range)
	local other = GetOpposingTeam()
	for _, id in ipairs(TOWERS) do
		local tw = GetTower(other, id)
		if tw ~= nil and not tw:IsNull() and tw:IsAlive() and GetUnitToLocationDistance(tw, loc) < range then return true end
	end
	local anc = GetAncient(other)
	if anc ~= nil and GetUnitToLocationDistance(anc, loc) < knob("gank_base", 3800) then return true end
	return false
end

-- Enemy heroes the team can see right now.
local function visibleFoes()
	local out = {}
	for _, u in pairs(GetUnitList(UNIT_LIST_ENEMY_HEROES)) do
		if u ~= nil and not u:IsNull() and u:IsAlive() and u:CanBeSeen() then out[#out + 1] = u end
	end
	return out
end
local function othersNear(loc, foes, range, except)
	local n = 0
	for _, f in ipairs(foes) do
		if f ~= except and GetUnitToLocationDistance(f, loc) < range then n = n + 1 end
	end
	return n
end
-- Enemies nobody can see now, last seen near this place a moment ago (what the minimap told a player who looked).
local function missingNear(loc, foes, range, seconds, except)
	local shown = {}
	for _, f in ipairs(foes) do shown[f:GetPlayerID()] = true end
	local n = 0
	for _, pid in pairs(GetTeamPlayers(GetOpposingTeam())) do
		if pid ~= except and not shown[pid] and IsHeroAlive(pid) then
			local info = GetHeroLastSeenInfo(pid)
			local e = type(info) == "table" and info[1] or nil
			if type(e) == "table" and e.location ~= nil and type(e.time_since_seen) == "number"
			and e.time_since_seen < seconds and dist2(e.location, loc) < range then n = n + 1 end
		end
	end
	return n
end

local function fit(m)
	return m ~= nil and m:IsBot() and m:IsAlive() and not m:IsIllusion() and skillOf(m) ~= nil
		and m:GetHealth() >= knob("gank_hp", 0.5) * m:GetMaxHealth() and m:GetActiveMode() ~= BOT_MODE_RETREAT
end
local function holdsSmoke(m)
	local slot = m:FindItemSlot("item_smoke_of_deceit")
	return slot ~= nil and slot >= 0 and slot <= 5
end

local function plansOn() return knob("plans", 1) == 1 and okS and S and S.PlanMake ~= nil end
local function finish(r, why)
	if r.gank ~= nil and plansOn() and r.bot ~= nil then
		pcall(S.PlanDrop, r.bot, r.gank.smoke and "smoke" or "gank", why)
	end
	if r.gank ~= nil then
		r.last = { why = why, at = DotaTime(), n = r.gank.n, smoke = r.gank.smoke, reckless = r.gank.reckless, hunt = r.gank.hunt }
		r.gank = nil
		r.lastEnd = DotaTime()
	end
end

-- Look for a pick-off. `bot` is the one who spots it and makes the call.
local function scan(bot, r, s)
	local t = DotaTime()
	local p = persona(bot)
	local mis = misread(bot, s)
	if mis == "under" then return end                                  -- sees it and lets it go
	-- a smoke that is due, in the pack of someone who has a friend beside them: they lead
	local lead, smoke = bot, false
	if okU and type(Sup) == "table" and Sup.SmokeDue and Sup.SmokeDue(bot, 0) then
		for i = 1, 5 do
			local m = GetTeamMember(i)
			if fit(m) and holdsSmoke(m) then
				local mates = m:GetNearbyHeroes(knob("smoke_group_range", 1100), false, BOT_MODE_NONE)
				local foes = m:GetNearbyHeroes(1600, true, BOT_MODE_NONE)
				if mates ~= nil and #mates >= 2 and (foes == nil or #foes == 0) then lead, smoke = m, true break end
			end
		end
	end
	local pos = posOf(bot)
	if not smoke and (pos < 2 or pos > 4) then return end
	local reach = smoke and knob("smoke_reach", 6500) or knob("gank_reach", 4000)
	-- a smurf core goes for a pick-off he is close to, not one across the map (his farm is worth more to his team)
	if not smoke then reach = reach * (1 - knob("smurf_gank_cut", 0.6) * smurfOf(bot)) end
	local foes = visibleFoes()
	local towerR = slope("gank_tower", 900, 1400, s)
	if mis == "over" then towerR = knob("gank_tower_over", 450) end
	-- how likely this player is to have looked for the ones who are missing before going
	local looks = math.min(1, (knob("gank_look_lo", 0.15) + (knob("gank_look_hi", 0.95) - knob("gank_look_lo", 0.15)) * s) * (0.6 + 0.8 * p.aware))
	local careful = mis ~= "over" and RandomFloat(0, 1) < looks
	-- Aimed at the objective: among the heroes alone enough, the one nearest the team's objective, and (the more the
	-- caller weighs the objective) none far from it. A kill-chaser takes whoever is nearest.
	local objLoc, focus = nil, 0
	if S.Objective and S.ObjFocus then
		local okO, o = pcall(S.Objective, bot)
		if okO and o ~= nil and o.loc ~= nil then
			objLoc = o.loc
			local okF, f = pcall(S.ObjFocus, bot, s)
			if okF and type(f) == "number" then focus = f end
		end
	end
	local skipFar = objLoc ~= nil and RandomFloat(0, 1) < focus
	local best, bestD, bestOthers = nil, 1e9, 0
	for _, f in ipairs(foes) do
		local loc = f:GetLocation()
		local d = GetUnitToLocationDistance(lead, loc)
		local fromObj = objLoc ~= nil and GetUnitToLocationDistance(f, objLoc) or 0
		local ok = d < reach and not (skipFar and fromObj > knob("obj_gank_far", 5000))
		d = d + knob("obj_gank_w", 1.0) * focus * fromObj
		if ok and d < bestD and not nearTheirTower(loc, towerR) then
			local others = othersNear(loc, foes, knob("gank_alone", 1500), f)
			if careful then others = others + missingNear(loc, foes, knob("gank_missing_range", 2200), knob("gank_missing_s", 12), f:GetPlayerID()) end
			if others == 0 or (mis == "over" and others <= 1) then best, bestD, bestOthers = f, d, others end
		end
	end
	local huntLoc = nil
	if best == nil then
		if not smoke then return end
		-- nobody in sight: a smoke goes hunting where one of them was last seen
		local newest = knob("smoke_hunt_seen", 30)
		for _, pid in pairs(GetTeamPlayers(GetOpposingTeam())) do
			if IsHeroAlive(pid) then
				local info = GetHeroLastSeenInfo(pid)
				local e = type(info) == "table" and info[1] or nil
				if type(e) == "table" and e.location ~= nil and type(e.time_since_seen) == "number" and e.time_since_seen < newest
				and GetUnitToLocationDistance(lead, e.location) < reach and not nearTheirTower(e.location, 1400) then
					newest, huntLoc = e.time_since_seen, e.location
				end
			end
		end
		if huntLoc == nil then return end
	end
	local loc = best ~= nil and best:GetLocation() or huntLoc
	-- who comes: two, or three (more often the better the caller); one more for each extra enemy it knows about
	local size = 2 + bestOthers
	if RandomFloat(0, 1) < slope("gank_three", 0.3, 0.7, s) then size = size + 1 end
	-- with plans on, a pick-off is the team's plan while it runs: one only when no other plan is on, and who answers
	-- is the plan's (S.PlanMember) instead of the roll below
	local plan = nil
	if plansOn() then
		local okO, cur = pcall(S.PlanOf, bot)
		if okO and cur ~= nil then return end
		local okM, pl = pcall(S.PlanMake, bot, smoke and "smoke" or "gank", nil, knob("gank_time", 22) + (smoke and knob("smoke_walk", 20) or 0) + 5, smoke and "smoke" or "one alone", true)
		if not okM or pl == nil then return end
		plan = pl
		pl.members[bot:GetPlayerID()] = { on = true, at = t }
		pl.members[lead:GetPlayerID()] = { on = true, at = t }
	end
	local cands = {}
	for i = 1, 5 do
		local m = GetTeamMember(i)
		if fit(m) then
			local d, mp = GetUnitToLocationDistance(m, loc), posOf(m)
			local ok
			if smoke then ok = m == lead or GetUnitToUnitDistance(m, lead) < knob("smoke_group_range", 1100) + 200
			else ok = (mp >= 2 and mp <= 4 and d < reach * (1 - knob("smurf_gank_cut", 0.6) * smurfOf(m))) or d < knob("gank_join", 1500) end
			-- some do their own thing instead of answering the call
			if ok and m ~= lead then
				if plan ~= nil then
					local okJ, on = pcall(S.PlanMember, m)
					if not (okJ and on) then ok = false end
				elseif RandomFloat(0, 1) < (1 - persona(m).team) * knob("gank_solo", 0.3) then ok = false end
			end
			if ok then cands[#cands + 1] = { m, m == lead and -1 or d } end
		end
	end
	table.sort(cands, function(a, b) return a[2] < b[2] end)
	local function nogo()
		if plan ~= nil then pcall(S.PlanDrop, bot, nil, "not enough", true) end
	end
	if #cands < 2 or #cands < 2 + bestOthers then return nogo() end
	local members, n = {}, 0
	for i = 1, math.min(size, #cands) do
		members[cands[i][1]:GetPlayerID()] = true
		n = n + 1
	end
	if not smoke and not members[bot:GetPlayerID()] then return nogo() end
	r.bot = bot
	if plan ~= nil then pcall(S.PlanAnnounce, bot) end
	r.gank = { target = best, pid = best ~= nil and best:GetPlayerID() or nil, loc = loc, seenAt = t, start = t,
		till = t + knob("gank_time", 22) + (smoke and knob("smoke_walk", 20) or 0), members = members, n = n,
		smoke = smoke, hunt = best == nil, reckless = mis == "over", caller = s }
	r.count = r.count + 1
	if smoke then lead.kuroSmokeWant = t + knob("smoke_want", 8) end
	if S.Call then pcall(S.Call, bot, smoke and "smoke, come with me" or (n .. " on the one alone here"), loc) end
end

local function membersAlive(g)
	local n = 0
	for i = 1, 5 do
		local m = GetTeamMember(i)
		if m ~= nil and m:IsAlive() and g.members[m:GetPlayerID()] then n = n + 1 end
	end
	return n
end
local function anyMemberWithin(g, loc, range)
	for i = 1, 5 do
		local m = GetTeamMember(i)
		if m ~= nil and m:IsAlive() and g.members[m:GetPlayerID()] and GetUnitToLocationDistance(m, loc) < range then return true end
	end
	return false
end

-- Keep a gank honest: twice a second, for the whole team.
local function check(r)
	local g, t = r.gank, DotaTime()
	if g == nil or t - r.checkAt < 0.5 then return end
	r.checkAt = t
	if t > g.till then return finish(r, "time") end
	if membersAlive(g) < 2 then return finish(r, "members") end
	local foes = visibleFoes()
	if g.hunt and g.target == nil then
		-- under the smoke, on the way: take the first hero that shows up alone enough
		for _, f in ipairs(foes) do
			if anyMemberWithin(g, f:GetLocation(), 1500) and othersNear(f:GetLocation(), foes, 1300, f) + 2 <= g.n then
				g.target, g.pid, g.loc, g.seenAt = f, f:GetPlayerID(), f:GetLocation(), t
				break
			end
		end
		if g.target == nil then
			if anyMemberWithin(g, g.loc, 500) then return finish(r, "nobody there") end
			return
		end
	end
	if not IsHeroAlive(g.pid) then return finish(r, "kill") end
	local tg = g.target
	if tg ~= nil and not tg:IsNull() and tg:IsAlive() and tg:CanBeSeen() then
		g.loc, g.seenAt = tg:GetLocation(), t
	elseif t - g.seenAt > knob("gank_lost", 7) then
		return finish(r, "lost")
	end
	if g.reckless then return end                                       -- a bad call is seen through to the end
	-- more of them than came for it, or it has made it to a tower: off, sooner for a better caller
	local others = othersNear(g.loc, foes, knob("gank_alone", 1500) - 200, tg)
	local bad = (others > 0 and others + 1 >= membersAlive(g)) or nearTheirTower(g.loc, knob("gank_tower_lo", 900) - 150)
	if bad then
		g.badSince = g.badSince or t
		if t - g.badSince >= (1 - g.caller) * knob("gank_late", 4) then return finish(r, "called off") end
	else
		g.badSince = nil
	end
end

-- Defending (a team plan, kuro/skill.lua PlanThink): its followers go to the building and take on whoever is at it.
local function defendPlan(bot)
	if not plansOn() then return nil end
	local ok, p = pcall(S.PlanOf, bot)
	if not ok or p == nil or p.goal ~= "defend" or p.loc == nil then return nil end
	local okM, on = pcall(S.PlanMember, bot)
	if not (okM and on) then return nil end
	return p
end
-- The desire to go on the gank right now, or nil to leave the roam mode's own answer alone.
function G.Desire(bot, base)
	if not (okS and S) then return nil end
	local s = skillOf(bot)
	if s == nil then return nil end
	local dp = defendPlan(bot)
	if dp ~= nil then
		if type(base) == "number" and base >= 0.9 then return nil end
		if not bot:IsAlive() or bot:GetHealth() < knob("gank_leave_hp", 0.35) * bot:GetMaxHealth() then return nil end
		return slope("def", 0.78, 0.86, s)
	end
	if knob("ganks", 1) ~= 1 then return nil end
	local r, t = rec(bot), DotaTime()
	if S.Closing then
		local okC, lane = pcall(S.Closing, bot)
		if okC and lane ~= nil then finish(r, "closing") return nil end   -- the base is there to take: not now
	end
	if S.RoshanState then
		local okR, rs = pcall(S.RoshanState, bot)
		if okR and type(rs) == "table" and (rs.latch ~= nil or (rs.call ~= nil and S.RoshanBusy and S.RoshanBusy(bot))) then finish(r, "roshan") return nil end
	end
	if S.Group then
		local okG, gl = pcall(S.Group, bot)
		if okG and gl ~= nil then finish(r, "grouping") return nil end
	end
	check(r)
	-- one look a second for the callers (positions 2 to 4) and one for the others, who only ever lead a smoke
	local pos = posOf(bot)
	local key = (pos >= 2 and pos <= 4) and "nextScan" or "nextScanOther"
	if r.gank == nil and t >= (r[key] or 0) and bot:IsAlive() and t >= 60 * knob("gank_from", 10) then
		r[key] = t + knob("gank_scan", 1)
		-- nearly the same at every rank: real teams make about 3 pick-offs per 10 minutes from Herald to Immortal
		-- (about one made every 200 s; an attempt every 80-90 s leaves room for the ones that come to nothing without
		-- keeping the mid and the offlaner off their farm)
		local gap = slope("gank_gap", 90, 75, s) * (1.3 - 0.6 * persona(bot).aggr)
		if t - r.lastEnd >= gap and fit(bot) then
			local okScan = pcall(scan, bot, r, s)
			if not okScan then r.gank = nil end
		end
	end
	local g = r.gank
	if g == nil or not g.members[bot:GetPlayerID()] then return nil end
	if type(base) == "number" and base >= 0.9 then return nil end          -- something urgent of the base script's
	if not bot:IsAlive() or bot:GetHealth() < knob("gank_leave_hp", 0.35) * bot:GetMaxHealth() then return nil end
	return slope("gank", 0.72, 0.86, s)
end
function G.Active(bot)
	if defendPlan(bot) ~= nil and bot:IsAlive() then return true end
	local g = rec(bot).gank
	return g ~= nil and g.members[bot:GetPlayerID()] == true and bot:IsAlive()
end
function G.Think(bot)
	local dp = defendPlan(bot)
	if dp ~= nil then
		local best, hp = nil, 1e9
		for _, f in ipairs(visibleFoes()) do
			if GetUnitToLocationDistance(f, dp.loc) < knob("def_range", 1600) + 300 and f:GetHealth() < hp then best, hp = f, f:GetHealth() end
		end
		if best ~= nil and GetUnitToUnitDistance(bot, best) < 1600 then
			bot:SetTarget(best)
			if GetUnitToUnitDistance(bot, best) > bot:GetAttackRange() + 150 then bot:Action_MoveToLocation(best:GetLocation())
			else bot:Action_AttackUnit(best, true) end
			return
		end
		bot:Action_MoveToLocation(dp.loc)
		return
	end
	local g = rec(bot).gank
	if g == nil then return end
	local tg = g.target
	if tg ~= nil and not tg:IsNull() and tg:IsAlive() and tg:CanBeSeen() then
		bot:SetTarget(tg)                                                   -- its spells go on the same hero
		if GetUnitToUnitDistance(bot, tg) > bot:GetAttackRange() + 150 then
			bot:Action_MoveToLocation(tg:GetLocation())
		else
			bot:Action_AttackUnit(tg, true)
		end
		return
	end
	bot:Action_MoveToLocation(g.loc)
end

return G
