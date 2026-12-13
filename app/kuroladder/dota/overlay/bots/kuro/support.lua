-- KuroLadder support play. What positions 4 and 5 do for the team, by rank: Smoke of Deceit (how many a game and
-- when the first one comes), stacking jungle camps, and the wards the base script never buys (the hard support's
-- sentries, the soft support's observers). Open Hyper AI's own rules: the pos 5 buys a smoke whenever one is in
-- stock and uses it only in roam mode with two friends beside it or at the Roshan pit; nobody stacks or pulls;
-- pos 5 buys observers only and pos 4 sentries only. Real medians per medal (274 games on 7.42,
-- reports/dota_objectives.md) are the tables below; every one is scaled by a knob.
-- Nothing here runs for a bot without a skill in the lineup file.
local Sup = {}
local okS, S = pcall(require, GetScriptDirectory() .. '/kuro/skill')
local okB, Builds = pcall(require, GetScriptDirectory() .. '/kuro/builds')

local function knob(name, default)
	if okS and S and S.Knob then return S.Knob(name, default) end
	return default
end

-- Medians by medal, Herald .. Immortal, read at the skill in the middle of each medal and joined by straight lines.
local MEDAL_S = { 0.064, 0.19, 0.32, 0.45, 0.58, 0.71, 0.84, 0.95 }
-- (Herald and Guardian: the median game has none, but team rates of 0.2-0.4 per 10 minutes after 10:00 were measured
-- on 362 replays, findings/dota-macro.md: some games have one. The rest agree between the two samples.)
local SMOKES = { 0.4, 0.7, 2.0, 4.5, 5.0, 6.0, 5.5, 6.0 }             -- used per team per game
local SMOKE_FIRST = { 18.6, 19.7, 15.7, 12.3, 10.6, 10.3, 9.2, 7.4 }  -- minute of the team's first
local STACKS = { 1.5, 2.0, 2.5, 3.0, 3.5, 5.5, 5.5, 7.0 }             -- camps stacked per team per game
local SENTRY5 = { 3.0, 2.4, 3.3, 3.2, 3.2, 3.8, 3.3, 4.3 }            -- pos 5 sentries per 10 minutes
local OBS4 = { 1.3, 1.2, 1.0, 1.5, 1.5, 1.5, 1.5, 1.6 }               -- pos 4 observers per 10 minutes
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
Sup.Curve = curve

local function skillOf(bot)
	if not (okS and S and S.Skill) then return nil end
	local ok, s = pcall(S.Skill, bot)
	if ok and type(s) == "number" then return s end
	return nil
end
local function posOf(bot)
	local ok, p = pcall(S.Position, bot)
	if ok and p ~= nil then return p end
	return tonumber(bot.assignedRole) or 1
end
local function teamTrait(bot)
	if knob("persona", 1) ~= 1 then return 0.5 end
	local ok, p = pcall(S.Persona, bot)
	if ok and type(p) == "table" and type(p.team) == "number" then return p.team end
	return 0.5
end
local function closing(bot)                    -- the team has something bigger on: closing out, grouping, killing Roshan
	if S.Group then
		local okG, gl = pcall(S.Group, bot)
		if okG and gl ~= nil then return true end
	end
	if S.RoshanState then
		local okR, rs = pcall(S.RoshanState, bot)
		if okR and type(rs) == "table" and (rs.latch ~= nil or (rs.call ~= nil and S.RoshanBusy and S.RoshanBusy(bot))) then return true end
	end
	if not S.Closing then return false end
	local ok, lane = pcall(S.Closing, bot)
	return ok and lane ~= nil
end

-- One record per team (each team's scripts are their own Lua state in Dota; keyed by team all the same).
local teams = {}
local function teamRec(bot)
	local r = teams[bot:GetTeam()]
	if r == nil then
		r = { smokeUsed = 0, smokeOn = false, smokeSeenAt = -1000, stackAt = {}, stacks = 0 }
		teams[bot:GetTeam()] = r
	end
	return r
end
function Sup.Team(bot) return teamRec(bot) end

-- ------------------------------------------------------------------------------------------------ Smoke of Deceit
-- The hard support (who buys it) sets the team's habit: how many smokes this game and when the first is due.
local function supportOf(bot)
	for i = 1, 5 do
		local m = GetTeamMember(i)
		if m ~= nil and m:IsBot() and posOf(m) == 5 and skillOf(m) ~= nil then return m end
	end
	return bot
end
local function smokePlan(bot)
	local r = teamRec(bot)
	if r.plan ~= nil then return r.plan end
	local who = supportOf(bot)
	local s = skillOf(who)
	if s == nil then return nil end
	local n = curve(SMOKES, s) * knob("smoke_mult", 1) * (0.7 + 0.6 * teamTrait(who))
	local whole = math.floor(n)
	if RandomFloat(0, 1) < n - whole then whole = whole + 1 end
	local first = 60 * (curve(SMOKE_FIRST, s) + knob("smoke_first_shift", 0) + RandomFloat(-1, 1) * knob("smoke_first_jitter", 2))
	local last = math.max(first + 240, 60 * knob("smoke_last", 42))
	r.plan = { n = whole, first = math.max(120, first), gap = (last - first) / math.max(1, whole - 1) }
	return r.plan
end
-- A smoke in use shows as a buff on the heroes under it; each new one after the horn counts once for the team,
-- whoever used it (a person on the team too).
local function noteSmokes(bot)
	local r, t = teamRec(bot), DotaTime()
	if t - r.smokeSeenAt < 1 then return r end
	r.smokeSeenAt = t
	local on = false
	for i = 1, 5 do
		local m = GetTeamMember(i)
		if m ~= nil and m:IsAlive() and m:HasModifier("modifier_smoke_of_deceit") then on = true break end
	end
	if on and not r.smokeOn and t > 0 then
		r.smokeUsed = r.smokeUsed + 1
		r.smokeAt = t
	end
	r.smokeOn = on
	return r
end
-- How many smokes the team may have used by now, and whether the next one is due.
local function smokesBy(plan, t)
	if plan.n <= 0 or t < plan.first then return 0 end
	return math.min(plan.n, 1 + math.floor((t - plan.first) / plan.gap))
end
function Sup.SmokeDue(bot, ahead)
	if knob("smokes", 1) ~= 1 then return false end
	local plan = smokePlan(bot)
	if plan == nil then return false end
	local r = noteSmokes(bot)
	if r.smokeAt ~= nil and DotaTime() - r.smokeAt < knob("smoke_gap", 150) then return false end
	return smokesBy(plan, DotaTime() + (ahead or 0)) > r.smokeUsed
end
-- item_purchase_generic.lua asks before it buys one.
function Sup.SmokeBuy(bot)
	if knob("smokes", 1) ~= 1 then return true end
	local s = skillOf(bot)
	if s == nil then return true end
	if DotaTime() < 0 then return s >= knob("smoke_pre_from", 0.4) end       -- the smoke walked out with at the horn
	return Sup.SmokeDue(bot, knob("smoke_buy_ahead", 90))
end
-- Around Open Hyper AI's own rule for using it (a, b, c, d = what it answered). Returns nothing to leave that
-- answer alone. A team that is not due one keeps it in the pack; a team that is uses it when a gank has been
-- called (bot.kuroSmokeWant, set by the pick-off rule) and nobody on the other team can see them do it.
function Sup.Smoke(bot, a, b, c, d)
	if knob("smokes", 1) ~= 1 or DotaTime() < 0 then return nil end
	if skillOf(bot) == nil then return nil end
	if not Sup.SmokeDue(bot, 0) then return BOT_ACTION_DESIRE_NONE, b, c, d end
	if type(a) == "number" and a > 0 then return nil end
	local t = DotaTime()
	if bot.kuroSmokeWant == nil or t > bot.kuroSmokeWant or not bot:IsAlive() then return nil end
	local foes = bot:GetNearbyHeroes(1600, true, BOT_MODE_NONE)
	if foes ~= nil and #foes > 0 then return nil end
	local towers = bot:GetNearbyTowers(1300, true)
	if towers ~= nil and #towers > 0 then return nil end
	local mates = bot:GetNearbyHeroes(knob("smoke_group_range", 1100), false, BOT_MODE_NONE)
	if mates == nil or #mates < 2 then return nil end                      -- itself and one more: a smoke carries two
	return BOT_ACTION_DESIRE_HIGH, bot, 'none', 'kuro_smoke'
end

-- ------------------------------------------------------------------------------------------------ wards
local function emptySlots(bot)
	local n = 0
	for i = 0, 8 do
		if bot:GetItemInSlot(i) == nil then n = n + 1 end
	end
	return n
end
local function buyWard(bot, name, perTen, leave)
	local t = DotaTime()
	local key = "kuroWardAt_" .. name
	if perTen <= 0 or (bot[key] ~= nil and t < bot[key]) then return false end
	if GetItemStockCount(name) <= leave or bot:GetGold() < GetItemCost(name) then
		bot[key] = t + 10
		return false
	end
	if bot:FindItemSlot(name) >= 0 or emptySlots(bot) < 2 then               -- still holding the last one: plant it first
		bot[key] = t + 10
		return false
	end
	local res = bot:ActionImmediate_PurchaseItem(name)
	bot[key] = t + (res == PURCHASE_ITEM_SUCCESS and 600 / perTen or 15)
	return res == PURCHASE_ITEM_SUCCESS
end
-- Called from item_purchase_generic.lua once a think. The base script's ward mode plants whatever a support holds.
function Sup.BuyThink(bot)
	if knob("sup_wards", 1) ~= 1 or not bot:IsAlive() then return end
	local s = skillOf(bot)
	if s == nil then return end
	local t = DotaTime()
	if bot.kuroSupBuyAt ~= nil and t - bot.kuroSupBuyAt < 3 then return end
	bot.kuroSupBuyAt = t
	if bot:GetCourierValue() > 0 then return end
	local pos = posOf(bot)
	local lean = 0.7 + 0.6 * teamTrait(bot)
	if pos == 5 and t > 60 * knob("sup_sentry_from", 4) then
		if okB and type(Builds) == "table" and Builds.Allow and not Builds.Allow(bot, "sentry") then return end
		buyWard(bot, "item_ward_sentry", curve(SENTRY5, s) * knob("sup_sentry_mult", 1) * lean, 0)
	elseif pos == 4 and t > 60 * knob("sup_obs_from", 6) then
		if okB and type(Builds) == "table" and Builds.Allow and not Builds.Allow(bot, "obs") then return end
		buyWard(bot, "item_ward_observer", curve(OBS4, s) * knob("sup_obs_mult", 1) * lean, 1)   -- one stays in the shop for the pos 5
	end
end

-- ------------------------------------------------------------------------------------------------ stacking
local camps = nil
local function ownCamps(bot)
	if camps == nil then
		camps = {}
		local okC, list = pcall(GetNeutralSpawners)
		if okC and type(list) == "table" then
			for _, c in pairs(list) do
				if type(c) == "table" and c.location ~= nil then camps[#camps + 1] = c end
			end
		end
	end
	return camps
end
local BUSY = nil
local function busy(bot)
	if BUSY == nil then
		BUSY = {}
		for _, m in pairs({ BOT_MODE_RETREAT, BOT_MODE_ATTACK, BOT_MODE_DEFEND_ALLY, BOT_MODE_EVASIVE_MANEUVERS, BOT_MODE_ROSHAN,
			BOT_MODE_DEFEND_TOWER_TOP, BOT_MODE_DEFEND_TOWER_MID, BOT_MODE_DEFEND_TOWER_BOT }) do BUSY[m] = true end
	end
	return BUSY[bot:GetActiveMode()] == true
end
local function calm(bot)
	if not bot:IsAlive() or bot:IsChanneling() then return false end
	if bot:GetHealth() < knob("stack_hp", 0.5) * bot:GetMaxHealth() then return false end
	if bot:WasRecentlyDamagedByAnyHero(3) then return false end
	local foes = bot:GetNearbyHeroes(1600, true, BOT_MODE_NONE)
	return foes == nil or #foes == 0
end
-- The chance, each minute a support is free, that it goes and stacks. The medians are per team per game; a team
-- has two supports and (measured in the harness' model of a game, see the test) about stack_chances free minutes
-- near a camp between them.
function Sup.StackChance(bot, s)
	local pos = posOf(bot)
	local share = pos == 4 and knob("stack_pos4", 0.6) or pos == 5 and (1 - knob("stack_pos4", 0.6)) or 0
	return curve(STACKS, s) * knob("stack_mult", 1) * (0.6 + 0.8 * teamTrait(bot)) * 2 * share / knob("stack_chances", 22)
end
local function pickCamp(bot, r, secLeft)
	local reach = math.min(knob("stack_range", 3200), bot:GetCurrentMovementSpeed() * math.max(0, secLeft))
	local minute, best, bestD = math.floor(DotaTime() / 60), nil, reach
	for i, c in ipairs(ownCamps(bot)) do
		if c.team == bot:GetTeam() and c.type ~= "small" and r.stackAt[i] ~= minute then
			local d = GetUnitToLocationDistance(bot, c.location)
			if d < bestD then best, bestD = i, d end
		end
	end
	return best
end
-- The desire to go and stack right now, or nil to leave the farm mode's answer alone.
function Sup.Desire(bot, base)
	local st = bot.kuroStack
	if knob("stacks", 1) ~= 1 or not (okS and S) then bot.kuroStack = nil return nil end
	local s = skillOf(bot)
	if s == nil then bot.kuroStack = nil return nil end
	if type(base) == "number" and base >= 0.9 then bot.kuroStack = nil return nil end
	local t = DotaTime()
	local minute, sec = math.floor(t / 60), t % 60
	if st ~= nil then
		-- under way: it lasts from the walk over until a few seconds past the minute, unless something comes up
		local over = (minute > st.minute and sec >= knob("stack_done", 3)) or minute > st.minute + 1 or minute < st.minute
		if over or not calm(bot) or busy(bot) or closing(bot) then
			bot.kuroStack = nil
			return nil
		end
		return knob("stack_desire", 0.62)
	end
	local pos = posOf(bot)
	if pos < 4 or t < 60 * knob("stack_from", 2) or t > 60 * knob("stack_until", 40) then return nil end
	local walkFrom = knob("stack_walk", 36)
	if sec < walkFrom or sec > 50 or bot.kuroStackRoll == minute then return nil end
	bot.kuroStackRoll = minute
	if RandomFloat(0, 1) >= Sup.StackChance(bot, s) then return nil end
	if not calm(bot) or busy(bot) or closing(bot) then return nil end
	local r = teamRec(bot)
	local idx = pickCamp(bot, r, 52 - sec)
	if idx == nil then return nil end
	r.stackAt[idx] = minute
	-- the pull has to start within about a second of the right moment: a weaker player is early or late more often
	local err = (1 - s) * knob("stack_err", 2.5) * (RandomFloat(0, 1) + RandomFloat(0, 1) - 1)
	bot.kuroStack = { idx = idx, minute = minute, loc = camps[idx].location, hitAt = knob("stack_hit", 53.3) + err }
	bot.kuroStackTries = (bot.kuroStackTries or 0) + 1
	return knob("stack_desire", 0.62)
end
-- Wards ahead of the objective (hook on FunLib/aba_ward_utility.lua): among the base script's free spots within
-- obj_ward_reach of the support, the one that minimises its walk + obj_ward_w (0 at the bottom .. 1.5 at the top) x the
-- spot's distance to the objective's approach (the objective pulled obj_ward_back toward our side). nil = the base
-- script's own nearest spot.
function Sup.WardSpot(bot, spots)
	if knob("obj_wards", 1) ~= 1 or type(spots) ~= "table" or not (okS and S and S.Objective) then return nil end
	local s = skillOf(bot)
	if s == nil then return nil end
	local okO, o = pcall(S.Objective, bot)
	if not okO or o == nil or o.loc == nil then return nil end
	local w = knob("obj_ward_w_lo", 0) + (knob("obj_ward_w_hi", 1.5) - knob("obj_ward_w_lo", 0)) * s
	if w <= 0 then return nil end
	local home = GetAncient(bot:GetTeam()):GetLocation()
	local dx, dy = home.x - o.loc.x, home.y - o.loc.y
	local len = math.max(1, math.sqrt(dx * dx + dy * dy))
	local back = math.min(knob("obj_ward_back", 1500), len)
	local ax, ay = o.loc.x + dx / len * back, o.loc.y + dy / len * back
	local best, bestV = nil, 1e12
	for _, spot in pairs(spots) do
		local loc = type(spot) == "table" and spot.location or nil
		if loc ~= nil then
			local d = GetUnitToLocationDistance(bot, loc)
			if d <= knob("obj_ward_reach", 3200) then
				local v = d + w * math.sqrt((loc.x - ax) ^ 2 + (loc.y - ay) ^ 2)
				if v < bestV then best, bestV = spot, v end
			end
		end
	end
	return best
end

function Sup.Active(bot)
	return bot.kuroStack ~= nil
end
local function nearest(bot, list)
	local best, bestD = nil, 1e9
	for _, u in pairs(list) do
		if u ~= nil and not u:IsNull() and u:IsAlive() then
			local d = GetUnitToUnitDistance(bot, u)
			if d < bestD then best, bestD = u, d end
		end
	end
	return best
end
function Sup.Think(bot)
	local st = bot.kuroStack
	if st == nil then return end
	local t = DotaTime()
	local minute, sec = math.floor(t / 60), t % 60
	local stand = math.max(350, math.min(650, bot:GetAttackRange() + 100))
	local d = GetUnitToLocationDistance(bot, st.loc)
	if minute == st.minute and sec < st.hitAt then
		if d > stand then bot:Action_MoveToLocation(st.loc) end              -- walk over and wait in sight of the camp
		return
	end
	if minute == st.minute and not st.away and sec < st.hitAt + knob("stack_swing", 1.2) then
		local u = nearest(bot, bot:GetNearbyNeutralCreeps(900) or {})
		if u == nil then
			if d > stand then bot:Action_MoveToLocation(st.loc) return end
			bot.kuroStack = nil                                              -- nothing there to stack
			return
		end
		st.hit = true
		bot:Action_AttackUnit(u, true)
		return
	end
	if not st.hit then bot.kuroStack = nil return end
	if not st.away then
		-- lead them out the way it came (straight back from the camp), or towards its own base when it stood on top of them
		local here = bot:GetLocation()
		local dx, dy = here.x - st.loc.x, here.y - st.loc.y
		local len = math.sqrt(dx * dx + dy * dy)
		if len < 200 then
			local home = GetAncient(bot:GetTeam()):GetLocation()
			dx, dy = home.x - st.loc.x, home.y - st.loc.y
			len = math.max(1, math.sqrt(dx * dx + dy * dy))
		end
		local far = knob("stack_lead", 1500)
		st.away = Vector(st.loc.x + dx / len * far, st.loc.y + dy / len * far, 0)
		local r = teamRec(bot)
		r.stacks = r.stacks + 1
	end
	bot:Action_MoveToLocation(st.away)
end

return Sup
