-- KuroLadder engine: the rating model. A bot's rating (MMR from the lineup, moved by its form on the day and by
-- tilt) and its persona become four groups of numbers: mechanical precision, information quality, judgment noise
-- and consistency. The engine itself plays its best; everything here only takes away from that. The same kinds
-- of mistakes at every rank (a late last hit, a stale map picture, a misread fight, a fumbled combo), only more
-- often and larger the lower the rating. Values at both ends are knobs r_<name>_lo (0 MMR) and r_<name>_hi (8000, tier 1).
local U = require(GetScriptDirectory() .. "/kl/util")
local M = {}
local max, min = math.max, math.min

-- name = { at 0 MMR, at 8000 (tier-1 pro), power of the curve (1 = straight line) }
-- UNVERIFIED defaults: core's estimates from the laning / macro findings and general play; the benchmarks job
-- replaces them per band through kl/data/bench.lua (see M.FromBench).
M.TABLE = {
	react      = { 0.65, 0.20, 1 },      -- s, seeing -> acting
	think      = { 0.35, 0.10, 1 },      -- s between decision ticks
	lhErr      = { 0.16, 0.022, 1.3 },   -- s, sd of last-hit timing error
	lhLapse    = { 0.30, 0.015, 1 },     -- chance a killable creep is not contested
	denyRate   = { 0.06, 0.30, 1 },      -- share of deny chances played. From the benchmarks: real cores deny 3 (Herald)
	                                     -- to 9 (tier 1) creeps in ten minutes; at 0.9 the arena denied 30+ and paid for it in last hits
	aaCancel   = { 0.0, 0.95, 1 },       -- share of the backswing cut by moving
	aimErr     = { 220, 25, 1 },         -- units of sd per 1000 range
	leadQ      = { 0.2, 0.97, 0.8 },     -- share of the target's movement that is led
	comboGap   = { 0.55, 0.03, 1 },      -- extra s between combo steps
	comboDrop  = { 0.25, 0.01, 1 },      -- chance a combo step is fumbled
	glance     = { 12, 1.2, 0.7 },       -- s between looks at the minimap
	glanceMiss = { 0.5, 0.04, 1 },       -- chance one look misses an off-screen fact
	memHalf    = { 6, 25, 1 },           -- s until an unseen enemy's place is half trusted
	trackN     = { 1, 5, 1 },            -- unseen enemies tracked at once
	cdTrack    = { 0.05, 0.9, 1 },       -- chance a seen enemy cast is remembered as a cooldown
	readSd     = { 1.1, 0.22, 1 },       -- sd of the fight-read error, log-odds
	greedBias  = { 0.25, 0.08, 1 },      -- how far persona moves commit thresholds
	posErr     = { 260, 40, 1 },         -- units of sd, where it stands
	lapse      = { 2.2, 0.08, 1 },       -- attention lapses per minute
	apm        = { 70, 420, 1 },         -- orders per minute ceiling
}
M.PERFECT = { react = 0, think = 0.05, lhErr = 0, lhLapse = 0, denyRate = 1, aaCancel = 1, aimErr = 0, leadQ = 1, comboGap = 0,
	comboDrop = 0, glance = 0.5, glanceMiss = 0, memHalf = 40, trackN = 5, cdTrack = 1, readSd = 0, greedBias = 0, posErr = 0,
	lapse = 0, apm = 600 }

local function perfect() return U.knob("kl_perfect", 0) == 1 end
M.IsPerfect = perfect

M.ROWS = {}
function M.Curve(name, s)
	local rows = M.ROWS[name]
	if rows ~= nil and U.knob("kl_bench_rating", 1) == 1 then
		local mmr = s * U.knob("kl_mmr_top", M.TOP)
		local a, b = rows[1], rows[#rows]
		for i = 1, #rows - 1 do
			if mmr >= rows[i][1] and mmr <= rows[i + 1][1] then a, b = rows[i], rows[i + 1] break end
		end
		if mmr <= rows[1][1] then return rows[1][2] end
		if mmr >= rows[#rows][1] then return rows[#rows][2] end
		return U.lerp(a[2], b[2], (mmr - a[1]) / max(1, b[1] - a[1]))
	end
	local row = M.TABLE[name]
	local lo, hi = U.knob("r_" .. name .. "_lo", row[1]), U.knob("r_" .. name .. "_hi", row[2])
	local f = U.clamp(s, 0, 1)
	if row[3] ~= 1 then f = f ^ row[3] end
	return lo + (hi - lo) * f
end

-- Rating 0..1 with form and tilt; nil = no lineup skill. The engine's scale runs to kl_mmr_top (8000 = tier-1 pro,
-- the engine at its best; 7000 = tier-2 pro, 6000 = Immortal: the benchmarks' bands). kuro/skill.lua owns the MMR,
-- seats and persona; its own 0..1 skill stops at 6000, so form and tilt are taken from it as the difference
-- between its skill and its plain rating, and added on this scale.
M.TOP = 8000
function M.Skill(bot)
	local S = U.skill()
	if not (S and S.MMR) then return nil end
	local ok, mmr = pcall(S.MMR, bot)
	if not ok or mmr == nil then return nil end
	local s = mmr / U.knob("kl_mmr_top", M.TOP)
	local delta = 0
	if S.Skill then
		local okS, ks = pcall(S.Skill, bot)
		local plain = mmr / 6000
		if okS and type(ks) == "number" then
			if plain < 0.97 and ks < 0.999 and ks > 0.001 then delta = ks - plain
			elseif type(bot.kuroPersona) == "table" and type(bot.kuroPersona.form) == "number" then delta = bot.kuroPersona.form end
		end
	end
	return U.clamp(s + delta * 0.75, 0, 1)
end
-- Nerve: how much risk the bot takes for a creep, 0 (a 3000 player and below) .. 1 (8000). Posture thresholds read
-- it: a better player stands closer for the same danger, walks further for a contested last hit, and comes back
-- sooner. (L10/L11: the last-hit ratio was flat across ratings because every posture rule was the same for all.)
function M.Nerve(bot)
	local P = M.Profile(bot)
	if P.perfect then return 1 end
	return U.clamp(((P.s or 0.5) - 0.375) / 0.625, 0, 1)
end
-- a threshold that goes from `lo` (no nerve) to `hi` (full nerve)
function M.ByNerve(bot, lo, hi) return lo + (hi - lo) * M.Nerve(bot) end

function M.Persona(bot)
	local S = U.skill()
	if S and S.Persona and U.knob("persona", 1) == 1 then
		local ok, p = pcall(S.Persona, bot)
		if ok and type(p) == "table" then return p end
	end
	return { aggr = 0.5, greed = 0.5, aware = 0.5, team = 0.5, form = 0 }
end

function M.Profile(bot)
	local P = bot.klProfile
	local t = GameTime()
	if P ~= nil and t - P.at < 2 and t >= P.at then return P end
	P = P or {}
	P.at = t
	local s = M.Skill(bot)
	if s == nil then s = 0.5 end
	local per = M.Persona(bot)
	P.persona = per
	if perfect() then
		P.s = 1
		for k, v in pairs(M.PERFECT) do P[k] = v end
		P.bias = 0
		P.perfect = true
		bot.klProfile = P
		return P
	end
	P.s = s
	for name in pairs(M.TABLE) do P[name] = M.Curve(name, s) end
	-- persona: awareness is map and fight reading, not hands
	local aw = per.aware or 0.5
	P.glance = P.glance * (1.3 - 0.6 * aw)
	P.glanceMiss = U.clamp(P.glanceMiss * (1.3 - 0.6 * aw), 0, 0.9)
	P.readSd = P.readSd * (1.2 - 0.4 * aw)
	P.trackN = max(1, math.floor(P.trackN + 0.5))
	-- optimism: + reads fights as better than they are (aggressive, tilted), - hangs back
	P.bias = ((per.aggr or 0.5) - 0.5) * 2 * P.greedBias
	P.greed = per.greed or 0.5
	P.aggr = per.aggr or 0.5
	P.teamish = per.team or 0.5
	P.perfect = false
	bot.klProfile = P
	return P
end

-- A N(0,1) draw that stays the same for `hold` seconds for this bot and key: a misjudgment lasts, it does not flicker.
function M.Noise(bot, key, hold)
	if perfect() then return 0 end
	local m = U.mem(bot)
	m.noise = m.noise or {}
	local e = m.noise[key]
	local t = GameTime()
	if e == nil or t >= e[2] or t < e[3] then
		e = { U.gauss(bot), t + (hold or 1), t }
		m.noise[key] = e
	end
	return e[1]
end
-- true with chance p, the answer kept for `hold` seconds
function M.Roll(bot, key, p, hold)
	if p <= 0 then return false end
	if p >= 1 then return true end
	local m = U.mem(bot)
	m.roll = m.roll or {}
	local e = m.roll[key]
	local t = GameTime()
	if e == nil or t >= e[2] or t < e[3] then
		e = { U.rand(bot) < p, t + (hold or 1), t }
		m.roll[key] = e
	end
	return e[1]
end
-- Has the bot reacted to something that happened at `since` (GameTime)? Each event key gets its own reaction time:
-- the profile's mean with a 25% spread, never under 60% of the mean.
function M.Reacted(bot, key, since)
	local P = M.Profile(bot)
	if P.react <= 0 then return true end
	local m = U.mem(bot)
	m.rt = m.rt or {}
	local e = m.rt[key]
	if e == nil or e[2] ~= since then
		e = { max(0.6 * P.react, P.react * (1 + 0.25 * U.gauss(bot))), since }
		m.rt[key] = e
	end
	return GameTime() - since >= e[1]
end
-- Attention lapses: for 0.6 to 2.5 s the bot takes no new decision (what it was doing carries on).
function M.Lapsed(bot)
	local P = M.Profile(bot)
	if P.lapse <= 0 then return false end
	local m = U.mem(bot)
	local t = GameTime()
	if m.lapseUntil ~= nil and t < m.lapseUntil then return true end
	if m.lapseNext == nil or t < (m.lapseSet or 0) then
		m.lapseSet = t
		m.lapseNext = t - math.log(max(1e-6, U.rand(bot))) * 60 / P.lapse
		return false
	end
	if t >= m.lapseNext then
		m.lapseUntil = t + 0.6 + 1.9 * U.rand(bot)
		m.lapseNext = m.lapseUntil - math.log(max(1e-6, U.rand(bot))) * 60 / P.lapse
		m.lapses = (m.lapses or 0) + 1
		return true
	end
	return false
end

-- The benchmarks table (kl/data/bench.lua), when it exists, may carry measured rows for the hand-speed parameters:
-- bench.rating = { react = { {mmr, value}, ... }, lhErr = ..., ... }. A row replaces the _lo/_hi line for that name.
function M.FromBench(bench)
	if type(bench) ~= "table" or type(bench.rating) ~= "table" then return 0 end
	local n = 0
	for name, rows in pairs(bench.rating) do
		if M.TABLE[name] ~= nil and type(rows) == "table" and #rows >= 2 then
			-- measured rows { mmr, value }: the curve becomes piecewise linear through them (M.Curve)
			M.ROWS[name] = rows
			n = n + 1
		end
	end
	return n
end
do
	local ok, b = pcall(require, GetScriptDirectory() .. "/kl/data/bench")
	if ok and type(b) == "table" then
		M.BenchTable = b
		pcall(M.FromBench, b)
	end
end

-- What real players of a rating do (kl/data/bench.lua, generated from bench/benchmarks.json):
-- Rating.Bench("lh10", pos, mmr) -> median, p25, p75, interpolated between the bands' MMR floors. nil = no data.
function M.Bench(metric, pos, mmr)
	local b = M.BenchTable
	local rows = b and b.metrics and b.metrics[metric] and b.metrics[metric][pos]
	if rows == nil then return nil end
	local bands = b.bands
	local lo, hi
	for i = 1, #bands do
		if rows[i] then
			if bands[i] <= mmr then lo = i elseif hi == nil then hi = i end
		end
	end
	if lo == nil then lo = hi end
	if lo == nil then return nil end
	if hi == nil or hi == lo then return rows[lo][2], rows[lo][1], rows[lo][3] end
	local f = U.clamp((mmr - bands[lo]) / max(1, bands[hi] - bands[lo]), 0, 1)
	return U.lerp(rows[lo][2], rows[hi][2], f), U.lerp(rows[lo][1], rows[hi][1], f), U.lerp(rows[lo][3], rows[hi][3], f)
end
-- The bot's own band target: Rating.Target(bot, "lh10", pos) (its lobby MMR, not form or tilt).
function M.Target(bot, metric, pos)
	local S = U.skill()
	local mmr = nil
	if S and S.MMR then
		local ok, v = pcall(S.MMR, bot)
		if ok then mmr = v end
	end
	if mmr == nil then return nil end
	return M.Bench(metric, pos, mmr)
end

return M
