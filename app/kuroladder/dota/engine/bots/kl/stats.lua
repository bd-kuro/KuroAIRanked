-- KuroLadder engine: per-bot counters and the trace lines the grader reads (INTERFACES.md section 9.2).
local U = require(GetScriptDirectory() .. "/kl/util")
local M = {}

local FIELDS = { "lhSeen", "lhTried", "lhMiss", "denySeen", "denyTried", "harass", "casts", "combos", "combosDone", "fumbles",
	"fightsJoined", "fightsWon", "left", "tps", "misreads", "errors" }

function M.Get(bot)
	local s = bot.klStats
	if s == nil then
		s = { marks = {} }
		for _, f in ipairs(FIELDS) do s[f] = 0 end
		bot.klStats = s
	end
	return s
end

local MARKS = { 5, 10, 20, 30, 40, 50 }
local SHARE = { "lane", "fight", "retreat", "heal", "base", "other" }
function M.Line(ctx, minute)
	local s, bot = ctx.stats, ctx.bot
	local m = ctx.mem
	local function n(k) return s[k] or 0 end
	local tot = 0
	for _, k in ipairs(SHARE) do tot = tot + n("t_" .. k) end
	tot = math.max(1, tot + n("t_dead"))
	local function pct(k) return math.floor(100 * n("t_" .. k) / tot + 0.5) end
	local err = n("tryErrN") > 0 and math.floor(1000 * n("tryErrSum") / n("tryErrN") + 0.5) or 0
	return string.format("KLS %d pos=%d lh=%d dn=%d seen=%d tried=%d miss=%d den=%d/%d hit=%d casts=%d fights=%d left=%d sw=%d tp=%d near=%d"
		.. " try=%d/%d/%d/%d/%d dtry=%d/%d/%d/%d/%d err=%d bias=%d lead=%d t=%d/%d/%d/%d/%d/%d/%d ln=%d/%d/%d/%d/%d/%d/%d/%d ns=%d/%d/%d/%d/%d/%d/%d laps=%d dr=%d/%d/%d/%d/%d/%d/%d/%d/%d/%d/%d/%d stuck=%d aw=%d/%d/%d/%d/%d pr=%d/%d/%d un=%d/%d",
		minute, ctx.pos or 0, bot:GetLastHits(), bot:GetDenies(), s.lhSeen, s.lhTried, s.lhMiss, s.denySeen, s.denyTried, s.harass, s.casts,
		s.fightsJoined, s.left, n("switches"), s.tps, n("creepsNear"),
		n("lh_got"), n("lh_early"), n("lh_late"), n("lh_lost"), n("lh_dropped"),
		n("dn_got"), n("dn_early"), n("dn_late"), n("dn_lost"), n("dn_dropped"), err, math.floor(1000 * (m.swingBias or 0) + 0.5), math.floor(1000 * (m.lhLead or 0) + 0.5),
		pct("lane"), pct("fight"), pct("retreat"), pct("heal"), pct("base"), pct("other"), math.floor(100 * n("t_dead") / tot + 0.5),
		-- ln = mean distance to their creeps while laning / % of lane time careful / overrun / safe by plan / no creeps in sight
		math.floor(n("laneDist") / math.max(1, n("laneT")) + 0.5), math.floor(100 * n("laneCarefulT") / math.max(1, n("laneT") + n("laneEmptyT")) + 0.5),
		math.floor(100 * n("laneOverrunT") / math.max(1, n("laneT") + n("laneEmptyT")) + 0.5), math.floor(100 * n("laneSafeT") / math.max(1, n("laneT") + n("laneEmptyT")) + 0.5),
		math.floor(100 * n("laneEmptyT") / math.max(1, n("laneT") + n("laneEmptyT")) + 0.5),
		math.floor(100 * n("laneTravelT") / math.max(1, n("laneT") + n("laneEmptyT")) + 0.5),
		-- (review 3) ... before the first wave / a real gap at the lane. Only the last is a positioning number.
		math.floor(100 * n("lanePreT") / math.max(1, n("laneT") + n("laneEmptyT")) + 0.5),
		math.floor(100 * n("laneGapT") / math.max(1, n("laneT") + n("laneEmptyT")) + 0.5),
		-- ns = creeps that died near and were never judged takeable, by reason:
		-- not in the lane executor / plan forbade / outside the scan / attention lapse / too long a walk / no moment came / other
		n("ns_notlane"), n("ns_plan"), n("ns_far"), n("ns_lapse"), n("ns_walk"), n("ns_wait"), n("ns_noeval") + n("ns_noscan"), m.lapses or 0,
		-- dr = dropped tries by reason: intent changed / plan no longer held / another target / never in reach /
		-- swing never came / four seconds / other (also while dead)
		n("drop_intent"), n("drop_replan"), n("drop_swap"), n("drop_reach"), n("drop_slow"), n("drop_time"), n("drop_other") + n("drop_dead"),
		-- (L9: Jugg had 22 "other".) ... a spell or item cast replaced the order / a move did / stunned, disarmed or hexed
		n("drop_cast"), n("drop_move"), n("drop_stun"), n("drop_disarm"), n("drop_hex"), n("stuck"),
		-- aw = seconds off the wave for safety, by rule: exposed / careful / retreat / walked out of the creeps / the role's stand-back
		n("away_exposed"), n("away_careful"), n("away_retreat"), n("away_drag"), n("away_role"),
		-- pr = priming hits issued / then got / then lost; un = enemy creeps that died within 700 of the living bot /
		-- of those not taken by it (the number to drive to zero; why: ns= and try=)
		n("prime"), n("prime_got"), n("prime_lost"), n("died700"), math.max(0, n("died700") - bot:GetLastHits()))
end
-- Where the time goes and how many enemy creeps died within 900 of the bot (once a frame, also while dead).
function M.Clock(bot, ctx, kind, dt)
	local s = M.Get(bot)
	if dt == nil or dt <= 0 or dt > 1 then return end
	local k = (kind == "lane" or kind == "fight" or kind == "retreat" or kind == "heal" or kind == "base") and kind or (kind == "dead" and "dead" or "other")
	s["t_" .. k] = (s["t_" .. k] or 0) + dt
	if ctx == nil then return end
	local m = ctx.mem
	local prev = m.nearCreeps
	if prev ~= nil then
		for c in pairs(prev) do
			if c:IsNull() or not c:IsAlive() then
				s.creepsNear = (s.creepsNear or 0) + 1
				-- it died near the bot without ever being judged takeable: why
				if not (m.lhSet and m.lhSet[c]) then
					local r = "noeval"
					if kind ~= "lane" then r = "notlane"
					elseif m.lhScanAt == nil or GameTime() - m.lhScanAt > 0.5 then r = "noscan"
					elseif m.lhWhy and m.lhWhy[c] then r = m.lhWhy[c] end
					s["ns_" .. r] = (s["ns_" .. r] or 0) + 1
				end
			end
		end
	end
	-- within 700: died there (KLS un= sets the bot's last hits against it)
	local p7 = m.near700
	if p7 ~= nil then
		local died = 0
		for c in pairs(p7) do if c:IsNull() or not c:IsAlive() then died = died + 1 end end
		if died > 0 then
			s.died700 = (s.died700 or 0) + died
		end
	end
	local now, now7 = {}, {}
	for _, c in ipairs(ctx.creeps.enemy) do
		if U.seen(c) then
			local d = U.dist(c:GetLocation(), ctx.me.loc)
			if d < 900 then now[c] = true end
			if d < 700 then now7[c] = true end
		end
	end
	m.nearCreeps = now
	m.near700 = now7
end

function M.Tick(ctx)
	local s = ctx.stats
	local sec = DotaTime()
	for _, at in ipairs({ 90, 300 }) do
		if sec >= at and sec < at + 20 and not s.marks["a" .. at] then
			s.marks["a" .. at] = true
			local ok, Predict = pcall(require, GetScriptDirectory() .. "/kl/predict")
			if ok then U.note(ctx.bot, Predict.Probe()) end
		end
	end
	if ctx.bot.kuroPingQ ~= nil and #ctx.bot.kuroPingQ > 0 then
		local S = U.skill()
		if S and S.FlushPings then S.FlushPings(ctx.bot) end
	end
	local minute = DotaTime() / 60
	for _, mk in ipairs(MARKS) do
		if minute >= mk and minute < mk + 0.5 and not s.marks[mk] then
			s.marks[mk] = true
			U.note(ctx.bot, M.Line(ctx, mk))
			U.code(ctx.bot, U.PING.lh_seen, s.lhSeen)
			U.code(ctx.bot, U.PING.lh_tried, s.lhTried)
			U.code(ctx.bot, U.PING.lh_miss, s.lhMiss)
			U.code(ctx.bot, U.PING.deny_chances, s.denySeen)
			U.code(ctx.bot, U.PING.denies, ctx.bot:GetDenies())
			U.code(ctx.bot, U.PING.fights_joined, s.fightsJoined)
			U.code(ctx.bot, U.PING.fights_won, s.fightsWon)
		end
	end
end

return M
