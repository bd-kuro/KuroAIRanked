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
function M.Line(ctx, minute)
	local s, bot = ctx.stats, ctx.bot
	local m = ctx.mem
	return string.format("KLS %d pos=%d lh=%d dn=%d seen=%d tried=%d miss=%d den=%d/%d hit=%d casts=%d combos=%d/%d fights=%d/%d left=%d tp=%d glance=%d laps=%d",
		minute, ctx.pos or 0, bot:GetLastHits(), bot:GetDenies(), s.lhSeen, s.lhTried, s.lhMiss, s.denySeen, s.denyTried, s.harass, s.casts,
		s.combos, s.combosDone, s.fightsJoined, s.fightsWon, s.left, s.tps, m.glances or 0, m.lapses or 0)
end

function M.Tick(ctx)
	local s = ctx.stats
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
