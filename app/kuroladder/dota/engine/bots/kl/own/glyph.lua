-- KuroLadder engine, full takeover: the team's two map buttons. Once per team tick, by whichever bot of the team
-- thinks first.
-- Glyph: a building of ours under siege that will fall within kl_glyph_ttd seconds (its health falling, enemy heroes
-- or a wave on it) and is worth saving: a tier 1 only before kl_glyph_t1_until, deeper buildings always. The
-- rating decides how soon the team notices and whether it notices at all (a Herald team often forgets the glyph).
-- Scan: when the team goes for a Roshan or a fight at an objective with enemies unaccounted for. The Valve bot API
-- may have no scan call; then this is written down once and nothing else happens.
local U = require(GetScriptDirectory() .. "/kl/util")
local Rating = require(GetScriptDirectory() .. "/kl/rating")
local M = {}

local teams = {}
local function st(team)
	local s = teams[team]
	if s == nil then s = { hp = {}, since = {}, scanAt = -1e9 } teams[team] = s end
	return s
end
function M.Reset() teams = {} end

local BUILDINGS = nil
local function buildings()
	if BUILDINGS == nil then
		BUILDINGS = {}
		local function add(kind, id, tier, name) if id ~= nil then BUILDINGS[#BUILDINGS + 1] = { kind = kind, id = id, tier = tier, name = name } end end
		pcall(function()
			add("tower", TOWER_TOP_1, 1, "top1") add("tower", TOWER_MID_1, 1, "mid1") add("tower", TOWER_BOT_1, 1, "bot1")
			add("tower", TOWER_TOP_2, 2, "top2") add("tower", TOWER_MID_2, 2, "mid2") add("tower", TOWER_BOT_2, 2, "bot2")
			add("tower", TOWER_TOP_3, 3, "top3") add("tower", TOWER_MID_3, 3, "mid3") add("tower", TOWER_BOT_3, 3, "bot3")
			add("tower", TOWER_BASE_1, 4, "base1") add("tower", TOWER_BASE_2, 4, "base2")
			add("rax", BARRACKS_TOP_MELEE, 3, "top rax") add("rax", BARRACKS_MID_MELEE, 3, "mid rax") add("rax", BARRACKS_BOT_MELEE, 3, "bot rax")
		end)
	end
	return BUILDINGS
end

local function humanOnTeam()
	for i = 1, 5 do
		local u = GetTeamMember(i)
		if u ~= nil then
			local ok, b = pcall(u.IsBot, u)
			if ok and b == false then return true end
		end
	end
	return false
end

-- ------------------------------------------------------------------------------------------------ glyph
local THRESH = { 0.3, 0.35, 0.45, 0.5 }
function M.Glyph(ctx, s)
	local okG, cd = pcall(GetGlyphCooldown)
	if not okG or type(cd) ~= "number" or cd > 0 then return false end
	if U.knob("kl_glyph_with_human", 0) ~= 1 and humanOnTeam() then return false end
	local t = GameTime()
	for _, b in ipairs(buildings()) do
		local okU, u = pcall(b.kind == "tower" and GetTower or GetBarracks, ctx.team, b.id)
		local k = b.name
		if okU and u ~= nil and U.seen(u) then
			local hp, maxHp = u:GetHealth(), math.max(1, u:GetMaxHealth())
			local prev = s.hp[k]
			s.hp[k] = { hp = hp, t = t, prev = prev }
			local dps = 0
			if prev ~= nil and t > prev.t then
				-- the fall over the last two ticks (one tick alone is noisy)
				local p0 = prev.prev or prev
				if t - p0.t > 0 then dps = math.max(0, (p0.hp - hp) / (t - p0.t)) end
			end
			local okH, byHero = pcall(u.WasRecentlyDamagedByAnyHero, u, 1.5)
			local okC, creeps = pcall(u.GetNearbyLaneCreeps, u, 800, true)
			local nCreeps = (okC and type(creeps) == "table") and #creeps or 0
			local worth = b.tier >= 2 or ctx.t < 60 * U.knob("kl_glyph_t1_until", 20)
			local ttd = dps > 0 and hp / dps or 1e9
			local siege = (okH and byHero) or nCreeps >= U.knob("kl_glyph_creeps", 4)
			if worth and siege and hp / maxHp < THRESH[math.min(4, b.tier)] and ttd < U.knob("kl_glyph_ttd", 10) then
				local since = s.since[k]
				if since == nil or t - since > 30 or t < since then since = t s.since[k] = t end
				local P = ctx.P
				local notice = P.perfect and 0 or (P.react or 0.3) * (1 + 3 * (1 - (P.s or 0.5)))
				local forgets = not P.perfect and Rating.Roll(ctx.bot, "glyphMiss" .. k, U.clamp(0.6 * (1 - (P.s or 0.5)) ^ 1.5, 0, 0.6), 30)
				if t - since >= notice and not forgets then
					ctx.bot:ActionImmediate_Glyph()
					s.since[k] = nil
					ctx.stats.glyphs = (ctx.stats.glyphs or 0) + 1
					U.note(ctx.bot, string.format("KLG glyph %s %.0f%% ttd %.1f", k, 100 * hp / maxHp, ttd))
					return true
				end
			else
				s.since[k] = nil
			end
		end
	end
	return false
end

-- ------------------------------------------------------------------------------------------------ scan
local function scanApi(bot)
	local ok, f = pcall(function() return bot.ActionImmediate_Scan end)
	if ok and type(f) == "function" then return f end
	return nil
end
local function scanReady(s)
	local ok, cd = pcall(function() return GetScanCooldown() end)
	if ok and type(cd) == "number" then return cd <= 0 end
	return GameTime() - s.scanAt >= U.knob("kl_scan_cd", 210)
end
-- Where the team wants to look: the Roshan pit on a Roshan call, or the objective of a siege / high ground call,
-- with at least kl_scan_missing enemies unaccounted for and two of ours there.
function M.ScanSpot(ctx)
	local W = ctx.W
	local plan = W and W.plan
	if plan == nil or (W.missing or 0) < U.knob("kl_scan_missing", 3) then return nil end
	local loc = nil
	if plan.kind == "roshan" then
		local T = ctx.teamMod
		local S = T and T.State and T.State() or nil
		loc = (S and S.pit) or plan.loc
	elseif plan.kind == "siege" or plan.kind == "highground" or plan.kind == "push" then
		loc = plan.loc
	end
	if loc == nil then return nil end
	local near = 0
	for _, a in pairs(W.allies or {}) do
		if a.alive and a.loc and U.dist(a.loc, loc) < 1600 then near = near + 1 end
	end
	if near < 2 then return nil end
	return loc
end
function M.Scan(ctx, s)
	local loc = M.ScanSpot(ctx)
	if loc == nil or not scanReady(s) then return false end
	local f = scanApi(ctx.bot)
	if f == nil then
		if not s.noScanNoted then
			s.noScanNoted = true
			U.note(ctx.bot, "KLG scan wanted, the bot API has no scan")
		end
		return false
	end
	if not ctx.P.perfect and not Rating.Roll(ctx.bot, "scanUse", U.clamp(0.2 + 0.8 * (ctx.P.s or 0.5), 0, 1), 60) then return false end
	local ok = pcall(f, ctx.bot, loc)
	if ok then
		s.scanAt = GameTime()
		ctx.stats.scans = (ctx.stats.scans or 0) + 1
		U.note(ctx.bot, "KLG scan " .. ((ctx.W.plan and ctx.W.plan.kind) or "?"))
	end
	return ok
end

-- Called by every takeover bot every frame; acts once per team tick.
function M.Think(ctx)
	local s = st(ctx.team)
	local t = GameTime()
	if s.at ~= nil and t - s.at < U.knob("kl_glyph_tick", 0.5) and t >= s.at then return end
	s.at = t
	if M.Glyph(ctx, s) then return end
	M.Scan(ctx, s)
end

return M
