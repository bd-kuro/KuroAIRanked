-- KuroLadder engine: what the three core roles (pos 1 carry, pos 2 mid, pos 3 offlane) share. Map clock (runes,
-- shrines, lotuses, Tormentor, neutral spawns), camps and their state as this bot has seen it, the hero's farming
-- kit, farm routes, the item it is saving for, where the team is fighting and what joining is worth, space on the
-- map, lane reads and lane manipulation (aggro draws). No decision here issues an order: the role files turn these
-- into intents, and the core executes them.
--
-- Rating: every judgment goes through J (judgment) below. The engine's best is what a tier-1 player would do with
-- the same information; a lower rating makes the same kinds of mistakes more often: it forgets a rune, does not
-- notice a stack, misreads what a fight is worth, stays greedy too long, reads a lane as fine when it is lost.
--
-- 7.41 / 7.42 facts used here (game patch notes, resource/localization/patchnotes, checked 13 Dec 2026):
--   bounty runes 0:00 then every 4:00 (7.38); water runes 2:00 and 4:00, power runes from 6:00 every 2:00;
--   Shrines of Wisdom in the offlane-side jungles, active every 7:00, 3 s within 300 to take (7.38), an enemy in the
--   area reverses the countdown (7.41), 200 + 200 per use XP (7.42); Lotus Pools near each offlane tower (7.41),
--   one Healing Lotus per 3:00 up to 6, collected within 350 of the centre (7.38); one Tormentor, first at 15:00
--   (7.42), at the Radiant corner at night and the Dire corner by day (7.38), starts bottom (7.41); neutral camps
--   respawn on the minute, stacked camps give 20% less gold/XP (7.39e); lane creeps pulled out of lane walk up to
--   25% slower, except pulls near the safelane tier 1 towers (7.42); every hero gets 50 XP a minute (7.42).
local U = require(GetScriptDirectory() .. "/kl/util")
local Rating = require(GetScriptDirectory() .. "/kl/rating")
local M = {}
local max, min, floor, abs = math.max, math.min, math.floor, math.abs

-- Optional API, looked up without tripping a strict global table (the engine's arena raises on names it does not
-- model; the game has them all). api(name) -> the global or nil; call(u, method, ...) -> its results or nil.
local function getg(name) return _G[name] end
local found = {}
function M.api(name)
	local v = found[name]
	if v ~= nil then return v end
	local ok, g = pcall(getg, name)
	if ok and g ~= nil then found[name] = g return g end
	return nil
end
local unpack = rawget(_G, "unpack") or table.unpack
local function callm(u, name, ...) return u[name](u, ...) end
function M.call(u, name, ...)
	if u == nil then return nil end
	local r = { pcall(callm, u, name, ...) }
	if r[1] then return unpack(r, 2) end
	return nil
end
local api, call = M.api, M.call

-- optional modules: loaded on first use so this file has no load-order ties to the core
local mods = {}
local function mod(path)
	local m = mods[path]
	if m == nil then
		local ok, d = pcall(require, GetScriptDirectory() .. path)
		m = (ok and type(d) == "table") and d or false
		mods[path] = m
	end
	return m or nil
end
M.mod = mod
function M.World() return mod("/kl/world") end
function M.Fight() return mod("/kl/fight") end
function M.Threat() return mod("/kl/threat") end
function M.HeroData() return mod("/kl/data/heroes") or {} end
function M.AbilityData() return mod("/kl/data/abilities") or {} end
function M.ItemData() return mod("/kl/data/items") or {} end

-- ------------------------------------------------------------------------------------------------ rating helpers
-- skill 0..1 (1 = the engine's best). kl_perfect gives 1.
function M.skill(ctx)
	local P = ctx.P
	if P == nil then return 0.5 end
	if P.perfect then return 1 end
	return U.clamp(P.s or 0.5, 0, 1)
end
-- a value between what a 0-MMR player does (lo) and what the best does (hi)
function M.by(ctx, lo, hi) return lo + (hi - lo) * M.skill(ctx) end

-- Does the bot think of / notice this now? Chance from lo (0 MMR) to hi (best), kept for `hold` seconds so a
-- forgotten rune stays forgotten. kl_perfect: always.
function M.notices(ctx, key, lo, hi, hold)
	if ctx.P and ctx.P.perfect then return true end
	return Rating.Roll(ctx.bot, "rc_" .. key, M.by(ctx, lo, hi), hold or 10)
end
-- a held judgment error (N(0,1) * scale * the bot's read error), 0 when perfect
function M.err(ctx, key, scale, hold)
	if ctx.P and ctx.P.perfect then return 0 end
	return Rating.Noise(ctx.bot, "rc_" .. key, hold or 8) * (ctx.P.readSd or 0.5) * (scale or 1)
end

function M.mem(ctx)
	local r = ctx.mem.role
	if r == nil then r = { camps = {}, lane = {}, seen = {} } ctx.mem.role = r end
	return r
end

-- trace in the KL style, at most once per `every` seconds per key
function M.note(ctx, key, text, every)
	if not U.every(ctx.mem, "rcn_" .. key, every or 6) then return end
	U.note(ctx.bot, "KLR p" .. (ctx.pos or 0) .. " " .. text)
end

-- ------------------------------------------------------------------------------------------------ the clock
M.T = {
	waterRunes = { 120, 240 },
	powerFirst = 360, powerEvery = 120,
	bountyEvery = 240,
	shrineFirst = 420, shrineEvery = 420,
	lotusEvery = 180, lotusMax = 6,
	tormentorFirst = 900,
	waveEvery = 30,
}

-- Next rune at or after t - grace: kind ("water" "power" "bounty"), time.
function M.NextRune(t, grace)
	grace = grace or 0
	local from = t - grace
	local best, kind
	for _, at in ipairs(M.T.waterRunes) do
		if at >= from and (best == nil or at < best) then best, kind = at, "water" end
	end
	local p = M.T.powerFirst
	if from > p then p = M.T.powerFirst + math.ceil((from - M.T.powerFirst) / M.T.powerEvery) * M.T.powerEvery end
	if best == nil or p < best then best, kind = p, "power" end
	local b = math.ceil(from / M.T.bountyEvery) * M.T.bountyEvery
	if b < 0 then b = 0 end
	if b < best then best, kind = b, "bounty" end
	return kind, best
end
function M.NextShrine(t, grace)
	local from = t - (grace or 0)
	if from <= M.T.shrineFirst then return M.T.shrineFirst end
	return M.T.shrineFirst + math.ceil((from - M.T.shrineFirst) / M.T.shrineEvery) * M.T.shrineEvery
end
-- lotuses a pool has made since the start, and the time of the next one
function M.LotusCount(t)
	if t < 0 then return 0, M.T.lotusEvery end
	local n = floor(t / M.T.lotusEvery)
	return n, (n + 1) * M.T.lotusEvery
end
-- seconds into the current minute (neutral camps respawn on the minute)
function M.sec(t) return t - floor(t / 60) * 60 end

-- ------------------------------------------------------------------------------------------------ map
function M.SafeLane(team) return team == TEAM_RADIANT and LANE_BOT or LANE_TOP end
function M.OffLane(team) return team == TEAM_RADIANT and LANE_TOP or LANE_BOT end

function M.Front(ctx, lane)
	local f = api("GetLaneFrontLocation")
	if f == nil then return nil end
	local ok, loc = pcall(f, ctx.team, lane, 0)
	if ok and loc ~= nil then return loc end
	return nil
end
-- 0 at our fountain .. 1 at theirs along that lane
function M.FrontAmount(ctx, lane)
	local f = api("GetLaneFrontAmount")
	if f ~= nil then
		local ok, a = pcall(f, ctx.team, lane, true)
		if ok and type(a) == "number" then return a end
	end
	-- without the API: how far along our base -> their base the front is
	local loc = M.Front(ctx, lane)
	if loc ~= nil then return M.Depth(ctx, loc) end
	return 0.5
end

-- how deep a place is toward the enemy base: 0 ours .. 1 theirs
function M.Depth(ctx, loc)
	local Th = M.Threat()
	if Th and Th.Depth then return Th.Depth(ctx, loc) end
	local a, b = ctx.base, ctx.enemyBase
	if a == nil or b == nil then return 0.5 end
	local dx, dy = b.x - a.x, b.y - a.y
	local l2 = dx * dx + dy * dy
	if l2 < 1 then return 0.5 end
	return U.clamp(((loc.x - a.x) * dx + (loc.y - a.y) * dy) / l2, 0, 1)
end

function M.Enemies(ctx)
	local W = M.World()
	if W and W.Enemies and ctx.view then return W.Enemies(ctx) end
	return ctx.foes or {}
end
function M.MaybeNear(ctx, loc, radius)
	local W = M.World()
	if W and W.MaybeNear and ctx.view then return W.MaybeNear(ctx, loc, radius) end
	local out = {}
	for _, v in ipairs(ctx.foes or {}) do
		if v.loc and U.dist(v.loc, loc) <= radius then out[#out + 1] = { v, 1 } end
	end
	return out
end
function M.Missing(ctx)
	local W = M.World()
	if W and W.Missing and ctx.view then return W.Missing(ctx) end
	return 0, {}
end

-- enemy heroes in sight within r of the bot
function M.FoesNear(ctx, r)
	local n = 0
	for _, v in ipairs(ctx.foes or {}) do
		if v.live and v.loc ~= nil and U.dist(v.loc, ctx.me.loc) <= r then n = n + 1 end
	end
	return n
end

-- Risk of standing at loc for a while, from what this bot knows: 0 calm .. 1+ deadly. Enemies in sight that reach
-- it, enemies it lost that may be there (by their chance), how deep it is, our level against theirs.
function M.Risk(ctx, loc, radius)
	local near = M.MaybeNear(ctx, loc, radius or 1600)
	local r = 0
	local myLvl = (ctx.me and ctx.me.level) or 1
	for i = 1, #near do
		local v, p = near[i][1], near[i][2]
		local lv = (v.level or myLvl) / max(1, myLvl)
		r = r + p * 0.45 * U.clamp(lv, 0.6, 1.6)
	end
	local depth = M.Depth(ctx, loc)
	if depth > 0.5 then r = r + (depth - 0.5) * U.knob("rc_depth_risk", 0.8) end
	return r
end

-- Enemies this bot knows to be far from loc right now (seen in the last `recent` s): the space the team has made.
function M.Space(ctx, loc, far, recent)
	far, recent = far or 4500, recent or 10
	local t = GameTime()
	local n, dead = 0, 0
	for _, v in ipairs(M.Enemies(ctx)) do
		if v.loc ~= nil then
			local fresh = v.live or (v.at ~= nil and t - v.at < recent) or (v.lostAt ~= nil and t - v.lostAt < recent)
			if fresh and U.dist(v.loc, loc) > far then n = n + 1 end
		end
	end
	local W = ctx.W
	if W and W.enemies then
		for _, E in pairs(ctx.view or {}) do if not E.alive then dead = dead + 1 end end
	end
	return n + dead, n, dead
end

-- ------------------------------------------------------------------------------------------------ the hero
function M.HasItem(ctx, name)
	local slot = call(ctx.bot, "FindItemSlot", name)
	if type(slot) ~= "number" or slot < 0 then return false end
	return slot <= 8 or slot == 15 or slot == 16
end
function M.ItemReady(ctx, name)
	local slot = call(ctx.bot, "FindItemSlot", name)
	if type(slot) ~= "number" or slot < 0 or (slot > 5 and slot ~= 15 and slot ~= 16) then return false end
	local it = call(ctx.bot, "GetItemInSlot", slot)
	return it ~= nil and call(it, "IsFullyCastable") == true
end
function M.TPReady(ctx) return M.ItemReady(ctx, "item_tpscroll") or M.ItemReady(ctx, "item_travel_boots") or M.ItemReady(ctx, "item_travel_boots_2") end
function M.HasMod(ctx, name)
	return call(ctx.bot, "HasModifier", name) == true
end
-- a power rune buff that makes a gank: haste, invisibility, amplify damage, illusions (7.42 invis also disguises)
M.GANK_RUNES = { modifier_rune_haste = 1.0, modifier_rune_invis = 1.0, modifier_rune_doubledamage = 0.7, modifier_rune_illusion = 0.4,
	modifier_rune_arcane = 0.5, modifier_rune_shield = 0.4 }
function M.RuneBuff(ctx)
	local best, w = nil, 0
	for name, v in pairs(M.GANK_RUNES) do
		if v > w and M.HasMod(ctx, name) then best, w = name, v end
	end
	return best, w
end

local CLEAVE = { item_bfury = 0.7, item_quelling_blade = 0.05, item_maelstrom = 0.45, item_mjollnir = 0.6, item_gungir = 0.5, item_radiance = 0.6,
	item_shivas_guard = 0.3, item_mage_slayer = 0, item_midas = 0, item_hand_of_midas = 0.15 }
-- How fast this hero clears neutrals: { dps (vs. a camp), aoe 0..1, spells (farm spells trained), sustain }
function M.FarmKit(ctx)
	local r = M.mem(ctx)
	local t = GameTime()
	if r.kit ~= nil and t - r.kitAt < 5 and t >= r.kitAt then return r.kit end
	local me = ctx.me
	local kit = { dps = (me.dmg or 50) / max(0.3, me.aps or 1.5), aoe = 0, spells = 0, sustain = 0 }
	for name, a in pairs(CLEAVE) do
		if a > 0 and M.HasItem(ctx, name) then kit.aoe = kit.aoe + a end
	end
	local hd = M.HeroData()[ctx.name]
	local AD = M.AbilityData()
	if hd and hd.abilities then
		for _, ab in ipairs(hd.abilities) do
			local row = AD[ab]
			if row and row.tags and row.behavior ~= "passive" then
				local farm, aoe, nuke = false, false, false
				for _, tg in ipairs(row.tags) do
					if tg == "farm" then farm = true elseif tg == "aoe" then aoe = true elseif tg == "nuke" or tg == "dot" then nuke = true end
				end
				if farm or (aoe and nuke) then
					local h = call(ctx.bot, "GetAbilityByName", ab)
					local lvl = h ~= nil and call(h, "GetLevel") or 0
					if lvl > 0 then
						kit.spells = kit.spells + 1
						kit.aoe = kit.aoe + 0.25 + 0.08 * lvl
					end
				end
			end
		end
	end
	kit.aoe = min(1.2, kit.aoe)
	if M.HasItem(ctx, "item_mask_of_madness") or M.HasItem(ctx, "item_satanic") or M.HasItem(ctx, "item_vladmir") then kit.sustain = 0.5 end
	r.kit, r.kitAt = kit, t
	return kit
end

-- camp sizes, in total health and gold, by tier (7.42 at 0:00; both grow with the 7:30 upgrades). Knobbed estimates.
M.CAMP = {
	small = { hp = 1000, gold = 95, n = 3 }, medium = { hp = 1400, gold = 140, n = 3 },
	large = { hp = 2100, gold = 200, n = 3 }, ancient = { hp = 3300, gold = 300, n = 3 },
}
function M.CampValue(tier, t, stacks)
	local c = M.CAMP[tier] or M.CAMP.medium
	local up = floor(max(0, t) / 450)
	local one = (c.gold + 3 * up) * U.knob("rc_camp_gold", 1)
	stacks = stacks or 1
	if stacks > 1 then return one + (stacks - 1) * one * 0.8 end      -- stacked creeps give 20% less (7.39e)
	return one
end
function M.CampHp(tier, t, stacks)
	local c = M.CAMP[tier] or M.CAMP.medium
	return (c.hp + 30 * c.n * floor(max(0, t) / 450)) * (stacks or 1)
end
-- seconds to clear a camp of that tier (with its stacks) with this kit
function M.ClearTime(ctx, tier, stacks)
	local kit = M.FarmKit(ctx)
	stacks = stacks or 1
	local hp = M.CampHp(tier, ctx.t or DotaTime(), 1)
	-- area damage hits the whole stack at once: a stack takes less than its count times as long
	if stacks > 1 then hp = hp * stacks ^ (1 - 0.5 * min(1, kit.aoe)) end
	local eff = kit.dps * (1 + kit.aoe * 1.6) + kit.spells * (20 + 6 * (ctx.me.level or 1))
	return hp / max(20, eff)
end
-- Can it take this tier now? Health it would lose against what it has; ancients want a real kit.
function M.CanFarm(ctx, tier, stacks)
	local me = ctx.me
	local ct = M.ClearTime(ctx, tier, stacks)
	local limit = U.knob("rc_clear_" .. tier, (tier == "ancient" and 28) or (tier == "large" and 30) or 32)
	if ct > limit then return false, ct end
	local hpNeed = (tier == "ancient" and 0.55) or (tier == "large" and 0.45) or 0.35
	if (me.hpPct or 1) < hpNeed then return false, ct end
	if tier == "ancient" and (me.level or 1) < U.knob("rc_ancient_lvl", 9) then return false, ct end
	return true, ct
end

-- ------------------------------------------------------------------------------------------------ camps
local CampList = nil
function M.Camps()
	if CampList ~= nil then return CampList end
	local list = {}
	local f = api("GetNeutralSpawners")
	local ok, raw = false, nil
	if f ~= nil then ok, raw = pcall(f) end
	if ok and type(raw) == "table" then
		for i, c in pairs(raw) do
			if type(c) == "table" then
				local loc = c.location
				if loc == nil and c.min ~= nil and c.max ~= nil then loc = Vector((c.min.x + c.max.x) / 2, (c.min.y + c.max.y) / 2, 0) end
				if loc ~= nil then
					local tier = c.type
					if tier == "basic" then tier = "small" end
					if tier ~= "small" and tier ~= "medium" and tier ~= "large" and tier ~= "ancient" then tier = "medium" end
					list[#list + 1] = { idx = c.idx or i, team = c.team, tier = tier, loc = loc }
				end
			end
		end
	end
	CampList = list
	return list
end
function M.ResetCamps() CampList = nil end

-- What this bot has seen at its camps: called on decision ticks. A camp seen empty stays empty until the next
-- minute; a camp seen with about twice its creeps or more is stacked. Allies' stack intents mark camps too.
function M.SeeCamps(ctx)
	local r = M.mem(ctx)
	local t = ctx.t or DotaTime()
	local me = ctx.me.loc
	local camps = M.Camps()
	local neutrals = ctx.creeps and ctx.creeps.neutral or {}
	for _, c in ipairs(camps) do
		local d = U.dist(me, c.loc)
		if d < U.knob("rc_camp_see", 700) then
			local n = 0
			for _, u in ipairs(neutrals) do
				if U.valid(u) and U.dist(u:GetLocation(), c.loc) < 500 then n = n + 1 end
			end
			local st = r.camps[c.idx] or {}
			st.n, st.at = n, t
			if n == 0 then
				st.empty = floor(t / 60)
				st.stacks = nil
			else
				st.empty = nil
				local base = (M.CAMP[c.tier] or M.CAMP.medium).n
				st.stacks = max(1, floor(n / base + 0.34))
			end
			r.camps[c.idx] = st
		end
	end
	-- a supporter who just stacked a camp (its intent is "stack" at that place): count it as stacked after the minute
	if ctx.W and ctx.W.allies then
		for _, a in pairs(ctx.W.allies) do
			local it = a.intent
			if it ~= nil and it.kind == "stack" and it.loc ~= nil and a.unit ~= ctx.bot then
				for _, c in ipairs(camps) do
					if U.dist(c.loc, it.loc) < 700 then
						local st = r.camps[c.idx] or {}
						if st.stackMinute ~= floor(t / 60) then
							st.stackMinute = floor(t / 60)
							st.allyStacks = (st.allyStacks or 1) + 1
						end
						r.camps[c.idx] = st
					end
				end
			end
		end
	end
end

-- Lane fronts this bot reached with no enemy creeps there: that wave is gone; the next one is ~30 s away.
function M.SeeWaves(ctx)
	local r = M.mem(ctx)
	r.waveGone = r.waveGone or {}
	local t = ctx.t or DotaTime()
	for _, lane in ipairs({ LANE_TOP, LANE_MID, LANE_BOT }) do
		local f = M.Front(ctx, lane)
		if f ~= nil and U.dist(f, ctx.me.loc) < U.knob("rc_wave_see", 700) then
			local any = false
			for _, c in ipairs(ctx.creeps.enemy or {}) do
				if U.valid(c) and U.dist(c:GetLocation(), f) < 1100 then any = true break end
			end
			if not any then r.waveGone[lane] = t elseif r.waveGone[lane] ~= nil and t - r.waveGone[lane] > 3 then r.waveGone[lane] = nil end
		end
	end
end
function M.WaveThere(ctx, lane)
	local r = M.mem(ctx)
	local g = r.waveGone and r.waveGone[lane]
	return g == nil or (ctx.t or DotaTime()) - g > U.knob("rc_wave_gone", 20)
end

-- A camp's state as this bot believes it: alive (bool), stacks (n).
function M.CampState(ctx, c)
	local r = M.mem(ctx)
	local st = r.camps[c.idx]
	local t = ctx.t or DotaTime()
	if t < 60 then return false, 0 end                     -- first neutrals at 1:00
	if st == nil then return true, 1 end
	if st.empty ~= nil and st.empty == floor(t / 60) then return false, 0 end
	local stacks = st.stacks or 1
	if st.allyStacks and st.stackMinute and floor(t / 60) > st.stackMinute then stacks = max(stacks, st.allyStacks) end
	if st.empty ~= nil then stacks = 1 end
	return true, stacks
end
function M.CampTaken(ctx, c)
	local r = M.mem(ctx)
	local st = r.camps[c.idx] or {}
	st.empty = floor((ctx.t or DotaTime()) / 60)
	st.stacks, st.allyStacks = nil, nil
	r.camps[c.idx] = st
end

-- ------------------------------------------------------------------------------------------------ farm routes
-- Candidates: waves on `opt.lanes` (whose front is on our half or shallow and safe), our camps, their camps when
-- `opt.deep` (space). Each scored gold per second of walking and clearing, cut by risk; a greedy route of up to 3
-- steps. The lower the rating the noisier the scores (inefficient routes) and the likelier a stack goes unnoticed.
function M.Route(ctx, opt)
	opt = opt or {}
	local t = ctx.t or DotaTime()
	local me = ctx.me
	local ms = max(250, me.ms or 300)
	local out = {}
	local cands = {}
	for _, lane in ipairs(opt.lanes or {}) do
		local f = M.Front(ctx, lane)
		if f ~= nil and M.WaveThere(ctx, lane) then
			if M.FrontAmount(ctx, lane) < (opt.maxWaveDepth or 0.62) then
				local value = U.knob("rc_wave_gold", 175) * (1 + floor(max(0, t) / 450) * 0.02)
				cands[#cands + 1] = { kind = "wave", loc = f, lane = lane, value = value, clear = 8 + 1200 / max(60, M.FarmKit(ctx).dps * (1 + M.FarmKit(ctx).aoe)) }
			end
		end
	end
	local spotStacks = opt.stacks ~= false and M.notices(ctx, "stacks", 0.2, 0.97, 30)
	for _, c in ipairs(M.Camps()) do
		local ours = c.team == ctx.team
		if ours or opt.deep then
			local alive, stacks = M.CampState(ctx, c)
			if not spotStacks then stacks = min(stacks, 1) end
			if alive then
				local ok, ct = M.CanFarm(ctx, c.tier, stacks)
				if not ok and stacks > 1 then ok, ct = M.CanFarm(ctx, c.tier, 1) stacks = ok and stacks or 1 end
				if ok and (c.tier ~= "ancient" or opt.ancients ~= false) then
					cands[#cands + 1] = { kind = "camp", loc = c.loc, camp = c, value = M.CampValue(c.tier, t, stacks), clear = ct, stacks = stacks, enemy = not ours }
				end
			end
		end
	end
	-- (late game, roles/late.lua) opt.near / opt.nearR: only what lies near the team's next objective or group (all of it
	-- when nothing does); opt.maxDepth: nothing deeper toward their base than that (the behind team's own side)
	if opt.near ~= nil or opt.maxDepth ~= nil then
		local keep = {}
		for _, cd in ipairs(cands) do
			local okN = opt.near == nil or U.dist(cd.loc, opt.near) <= (opt.nearR or 4000)
			local okD = opt.maxDepth == nil or M.Depth(ctx, cd.loc) <= opt.maxDepth
			if okN and okD then keep[#keep + 1] = cd end
		end
		if #keep > 0 or opt.maxDepth ~= nil then cands = keep end
	end
	local from = me.loc
	local used = {}
	for step = 1, opt.steps or 3 do
		local best, bestS
		for i, cd in ipairs(cands) do
			if not used[i] then
				local walk = U.dist(from, cd.loc) / ms
				local risk = M.Risk(ctx, cd.loc, 1400)
				local s = cd.value / (walk + cd.clear + 2) * max(0, 1 - risk * U.knob("rc_route_risk", 0.9))
				if cd.enemy then s = s * U.knob("rc_enemy_camp", 0.85) end
				-- noise: weaker players pick worse orders (held 20 s so the route does not flicker)
				s = s * (1 + M.err(ctx, "route" .. i, 0.35, 20))
				if s > 0 and (bestS == nil or s > bestS) then best, bestS = i, s end
			end
		end
		if best == nil then break end
		used[best] = true
		local cd = cands[best]
		out[#out + 1] = { kind = cd.kind, loc = cd.loc, lane = cd.lane, camp = cd.camp, value = cd.value, stacks = cd.stacks, rate = bestS }
		from = cd.loc
	end
	return out
end

-- ------------------------------------------------------------------------------------------------ items
-- The build this bot follows (kuro/builds_data: the position's list; 'c' = core). The next big item it is saving
-- for, its cost, and how many core items it has finished.
local Builds = nil
local function buildsData()
	if Builds == nil then
		local ok, d = pcall(require, GetScriptDirectory() .. "/kuro/builds_data")
		Builds = (ok and type(d) == "table") and d or false
	end
	return Builds or nil
end
function M.Cost(name)
	local f = api("GetItemCost")
	local c = f ~= nil and select(2, pcall(f, name)) or nil
	if type(c) == "number" and c > 0 then return c end
	local row = M.ItemData()[name]
	if row and type(row.cost) == "number" then return row.cost end
	return 0
end
local BIG = 2500                                     -- the benchmarks' "core item": a finished item of 2500+ gold
function M.Build(ctx)
	local r = M.mem(ctx)
	if r.build ~= nil then return r.build end
	local list = {}
	local B = buildsData()
	local h = B and B.heroes and B.heroes[ctx.name]
	local row = h and (h[ctx.pos] or h[1])
	if row and row.build then
		for _, e in ipairs(row.build) do
			local name, cls = e[1], e[2]
			if cls == "c" or cls == "d" or (cls ~= "b" and cls ~= "e" and cls ~= "x" and M.Cost(name) >= BIG) then list[#list + 1] = name end
		end
	end
	r.build = list
	return list
end
-- owned: the item itself, or an item it was built into (pers -> battle fury, yasha -> manta)
function M.Owned(ctx, name, depth)
	if M.HasItem(ctx, name) then return true end
	depth = depth or 0
	if depth >= 3 then return false end
	local B = buildsData()
	if B and B.parts then
		for whole, parts in pairs(B.parts) do
			if parts[name] and M.Owned(ctx, whole, depth + 1) then return true end
		end
	end
	return false
end
-- next core item not owned: name, cost, gold still missing; done = core items owned
function M.NextItem(ctx)
	local r = M.mem(ctx)
	local t = GameTime()
	local c = r.nextItem
	if c == nil or t - c.at >= 1 or t < c.at then
		-- cached for a second: the parts walk is the heaviest thing a role does
		c = { at = t, done = 0 }
		for _, name in ipairs(M.Build(ctx)) do
			if M.Owned(ctx, name) then c.done = c.done + 1
			elseif c.name == nil then c.name, c.cost = name, M.Cost(name) end
		end
		r.nextItem = c
	end
	if c.name == nil then return nil, 0, 0, c.done end
	return c.name, c.cost, max(0, c.cost - (ctx.me.gold or 0)), c.done
end
-- Watches for a finished core item: returns seconds since the last one was finished (a power spike), or nil.
function M.Spike(ctx)
	local r = M.mem(ctx)
	local _, _, _, done = M.NextItem(ctx)
	local lvl = ctx.me.level or 1
	if r.doneN == nil then r.doneN, r.lvl6 = done, lvl >= 6 end
	local t = GameTime()
	if done > r.doneN then r.doneN, r.spikeAt, r.spikeWhy = done, t, "item" end
	if lvl >= 6 and not r.lvl6 then r.lvl6, r.spikeAt, r.spikeWhy = true, t, "level 6" end
	if r.spikeAt == nil then return nil end
	return t - r.spikeAt, r.spikeWhy
end

-- ------------------------------------------------------------------------------------------------ fights on the map
-- Where our team is fighting (or about to): an ally with a fight / gank / defend intent, or with enemies this bot
-- knows of within 1200 of it. Returns { loc, allies, enemies, dist } for the nearest such place, or nil.
function M.TeamFight(ctx)
	local W = ctx.W
	if W == nil or W.allies == nil then return nil end
	local enemies = M.Enemies(ctx)
	local t = GameTime()
	local best
	for _, a in pairs(W.allies) do
		if a.alive and a.unit ~= ctx.bot and a.loc ~= nil then
			local it = a.intent
			local busy = it ~= nil and (it.kind == "fight" or it.kind == "gank" or it.kind == "defend")
			local en = 0
			for _, v in ipairs(enemies) do
				if v.loc ~= nil and (v.live or (v.at and t - v.at < 4)) and U.dist(v.loc, a.loc) < 1200 then en = en + 1 end
			end
			if busy or en > 0 then
				local d = U.dist(ctx.me.loc, a.loc)
				if best == nil or d < best.dist then best = { loc = a.loc, dist = d, enemies = en, lead = a } end
			end
		end
	end
	if best == nil then return nil end
	local n = 0
	for _, a in pairs(W.allies) do
		if a.alive and a.unit ~= ctx.bot and a.loc and U.dist(a.loc, best.loc) < 1500 then n = n + 1 end
	end
	best.allies = n
	return best
end

-- What joining a fight at `spot` is worth: odds there with this bot, without it, and its eta (seconds).
-- Uses the core's fight model (Fight.Read at the spot, minus this bot's own power for "without").
function M.JoinValue(ctx, spot)
	local Fight = M.Fight()
	local eta = spot.dist / max(250, ctx.me.ms or 300)
	if spot.dist > U.knob("kl_tp_min", 3500) and M.TPReady(ctx) then eta = min(eta, 4.5 + 3) end
	if Fight == nil or Fight.Read == nil then return 0, 0.5, eta end
	local okR, F = pcall(Fight.Read, ctx, spot.loc, 1300)
	if not okR or type(F) ~= "table" then return 0, 0.5, eta end
	local with = F.odds or 0.5
	local without = with
	if Fight.Power and Fight.Odds and F.us and F.them then
		local okP, p = pcall(Fight.Power, ctx, ctx)
		if okP and type(p) == "table" then
			local us = {}
			for k, v in pairs(F.us) do us[k] = v end
			us.n = max(0, (us.n or 1) - 1)
			us.hp = max(0, (us.hp or 0) - (p.ehp or 0))
			us.dps = max(0, (us.dps or 0) - (p.dps or 0))
			us.burst = max(0, (us.burst or 0) - (p.burst or 0))
			us.lock = max(0, (us.lock or 0) - (p.lock or 0))
			us.tower = us.tower or 0
			F.them.tower = F.them.tower or 0
			local okO, o = pcall(Fight.Odds, us, F.them)
			if okO and type(o) == "number" then
				-- the bot's read error applies to both the same way
				without = U.clamp(o + (with - (F.oddsTrue or with)), 0.01, 0.99)
			end
		end
	end
	return with - without, with, eta
end

-- ------------------------------------------------------------------------------------------------ the lane
-- This bot's lane read, held over time: pressure (seconds of the last 2 minutes it spent in a lane it reads as lost),
-- deaths in lane, last hits against what it should have. Updated on decision ticks while laning.
function M.LaneRead(ctx)
	local r = M.mem(ctx).lane
	local t = GameTime()
	local dt = r.at and min(1, max(0, t - r.at)) or 0
	r.at = t
	local F = ctx.fight
	local foes = 0
	for _, v in ipairs(ctx.foes or {}) do if v.live then foes = foes + 1 end end
	local bad = foes > 0 and F ~= nil and (F.odds or 0.5) < U.knob("rc_lane_bad", 0.35)
	-- exponential window of about two minutes
	local k = math.exp(-dt / 120)
	r.pressure = (r.pressure or 0) * k + (bad and dt or 0)
	r.good = (r.good or 0) * k + ((foes > 0 and F ~= nil and (F.odds or 0.5) > 0.6) and dt or 0)
	local deaths = call(ctx.bot, "GetDeaths")
	if type(deaths) ~= "number" then
		local f = api("GetHeroDeaths")
		deaths = f ~= nil and select(2, pcall(f, ctx.pid)) or 0
		if type(deaths) ~= "number" then deaths = 0 end
	end
	r.deaths = deaths
	local lh = call(ctx.bot, "GetLastHits")
	r.lh = type(lh) == "number" and lh or 0
	return r
end

-- Expected last hits by now for this position at this rating (bench: pos 1 at 10:00 is 33 for Herald, 48 Divine,
-- 66 tier-1; pos 3 29 / 46 / 55; pos 2 36 / 51 / 60). Linear in lane time after the first wave.
function M.LhPace(ctx)
	local t = ctx.t or DotaTime()
	local at10 = ({ M.by(ctx, 33, 66), M.by(ctx, 36, 60), M.by(ctx, 29, 55) })[ctx.pos] or 40
	return max(0, (t - 25) / 575) * at10
end

-- The most extra stand-off a lane plan may ask for without putting the bot out of last-hit reach (reviews 13, 14:
-- the soak and lost plans stood offlaners and OD 450 back, where attack.lua no longer lets them walk in). The core's
-- lane spot is `back` behind their creeps (melee 230, ranged range - 60, at least 300); the bot still takes a last
-- hit within its reach plus a short walk (rc_reach_walk_s seconds at its speed).
function M.MaxStandOff(ctx)
	local me = ctx.me
	local range = me.range or 150
	local back = me.melee and 230 or max(300, range - 60)
	local reach = range + 2 * (me.hull or 24) + U.knob("rc_reach_walk_s", 0.4) * max(250, me.ms or 300)
	return max(0, reach - back)
end

-- Aggro draw: hit an enemy hero while their creeps are near, then walk back toward our tower: their creeps follow
-- for a couple of seconds and the wave meets nearer our side. Returns an intent or nil. `why` says the purpose.
function M.AggroDraw(ctx, why)
	local me = ctx.me
	local tw = ctx.towers and ctx.towers.enemy
	local foe
	for _, v in ipairs(ctx.foes or {}) do
		if v.live and v.unit ~= nil and v.loc ~= nil and U.dist(v.loc, me.loc) < (me.range or 150) + 250 then foe = v break end
	end
	if foe == nil then return nil end
	local near = 0
	for _, c in ipairs(ctx.creeps.enemy or {}) do
		if U.valid(c) and U.dist(c:GetLocation(), me.loc) < 500 then near = near + 1 end
	end
	if near < 2 then return nil end
	-- never under their tower, never on low health
	if tw ~= nil and U.valid(tw) and U.dist(tw:GetLocation(), foe.loc) < 900 then return nil end
	if (me.hpPct or 1) < U.knob("rc_aggro_hp", 0.55) then return nil end
	local back = ctx.base and U.toward(me.loc, ctx.base, 450) or nil
	if back == nil then return nil end
	local r = M.mem(ctx)
	return { kind = "custom", score = 0.57, src = "role", ttl = 2.5, why = why, target = foe, loc = back, modeKind = "laning", atWave = true,
		data = { stage = "hit", start = GameTime(), back = back },
		act = function(c2, it)
			local d = it.data
			local now = GameTime()
			if d.stage == "hit" then
				local v = it.target
				if v == nil or v.unit == nil or not U.seen(v.unit) or now - d.start > 1.5 then d.stage = "drag" d.dragAt = now
				else
					if c2.act.attack(v.unit, { kind = "harass" }) then
						if c2.acted == "attack" then d.stage = "drag" d.dragAt = now + 0.35 end
						return true
					end
					return false
				end
			end
			if d.stage == "drag" then
				if now < (d.dragAt or now) then return true end
				if now - (d.dragAt or now) > U.knob("rc_aggro_drag", 1.8) then d.stage = "done" r.aggroAt = now return false end
				return c2.act.move(d.back)
			end
			return false
		end }
end

-- the act for an intent kind the core may not execute yet: the core's executor when it exists, else `fallback`
function M.Exec(kind, fallback)
	return function(ctx, intent)
		local Acts = mod("/kl/acts")
		local f = Acts and Acts[kind]
		if f ~= nil then return f(ctx, intent) end
		return fallback(ctx, intent)
	end
end

-- go to a place and wait there (a shrine, a rune spot until the rune is up, a lotus pool)
function M.GoHold(radius)
	return function(ctx, intent)
		local loc = intent.loc
		if loc == nil then return false end
		if U.dist(ctx.me.loc, loc) > (radius or 120) then return ctx.act.safeMove(loc) end
		if ctx.act.spells and ctx.act.spells() then return true end
		return true
	end
end

-- ------------------------------------------------------------------------------------------------ map objects
-- Wisdom Shrines, Lotus Pools, the Tormentor and outposts are not in the bot API as places. They are found by name
-- in the unit lists (npc_dota_xp_fountain, npc_dota_lotus_pool, npc_dota_miniboss, npc_dota_watch_tower) and by
-- GetOutposts(); knobs rc_obj_<kind>_<team>_x / _y can place them by hand. Returns { kind = { {loc, team, unit} } }.
local Objects = { shrine = {}, lotus = {}, tormentor = {}, outpost = {} }
local objAt = nil
local NAMES = { npc_dota_xp_fountain = "shrine", npc_dota_lotus_pool = "lotus", npc_dota_miniboss = "tormentor", npc_dota_watch_tower = "outpost" }
local function addObj(kind, loc, team, unit)
	local list = Objects[kind]
	for _, o in ipairs(list) do
		if U.dist(o.loc, loc) < 300 then o.unit, o.team, o.seenAt = unit or o.unit, team or o.team, GameTime() return end
	end
	list[#list + 1] = { loc = loc, team = team, unit = unit, seenAt = GameTime() }
end
function M.Objects()
	local t = GameTime()
	if objAt ~= nil and t - objAt < 15 and t >= objAt then return Objects end
	objAt = t
	for _, kind in ipairs({ "shrine", "lotus", "tormentor", "outpost" }) do
		for _, team in ipairs({ TEAM_RADIANT, TEAM_DIRE }) do
			local x = U.knob("rc_obj_" .. kind .. "_" .. team .. "_x", nil)
			local y = U.knob("rc_obj_" .. kind .. "_" .. team .. "_y", nil)
			if x ~= nil and y ~= nil then addObj(kind, Vector(x, y, 0), team) end
		end
	end
	local fo = api("GetOutposts")
	local outs = fo ~= nil and select(2, pcall(fo)) or nil
	if type(outs) == "table" then
		for _, u in pairs(outs) do
			if type(u) == "table" and call(u, "IsNull") == false then addObj("outpost", call(u, "GetLocation"), call(u, "GetTeam"), u) end
		end
	end
	local fl, all = api("GetUnitList"), nil
	if fl ~= nil and api("UNIT_LIST_ALL") ~= nil then all = select(2, pcall(fl, api("UNIT_LIST_ALL"))) end
	if type(all) == "table" then
		for _, u in pairs(all) do
			if type(u) == "table" and call(u, "IsNull") == false then
				local kind = NAMES[call(u, "GetUnitName") or ""]
				local loc = kind and call(u, "GetLocation")
				if loc ~= nil then addObj(kind, loc, call(u, "GetTeam"), u) end
			end
		end
	end
	return Objects
end
function M.ResetObjects() Objects = { shrine = {}, lotus = {}, tormentor = {}, outpost = {} } objAt = nil end
-- the object of that kind nearest to loc (optionally only on the given team's side: nearer its base)
function M.NearestObject(ctx, kind, loc, side)
	local best, bd
	for _, o in ipairs(M.Objects()[kind] or {}) do
		local okSide = side == nil or (ctx.base and ctx.enemyBase and ((side == ctx.team) == (U.dist(o.loc, ctx.base) < U.dist(o.loc, ctx.enemyBase))))
		if okSide then
			local d = U.dist(loc, o.loc)
			if bd == nil or d < bd then best, bd = o, d end
		end
	end
	return best, bd
end

-- ------------------------------------------------------------------------------------------------ buyback
-- Should this core buy back now? Only when it changes the game: their push on our high ground (or a fight there),
-- a won fight it reaches, a long respawn late. Keeps a carry's buyback for the high ground late in the game.
function M.Buyback(ctx, respawnIn, cost)
	local t = ctx.t or DotaTime()
	if respawnIn == nil or respawnIn < U.knob("rc_bb_min_respawn", 18) then return false, "short respawn" end
	if (ctx.me.gold or 0) < (cost or 0) then return false, "no gold" end
	local W = ctx.W
	local base = ctx.base
	local threat = 0
	if base ~= nil then
		for _, v in ipairs(M.Enemies(ctx)) do
			if v.loc ~= nil and v.live and U.dist(v.loc, base) < U.knob("rc_bb_base", 3200) then threat = threat + 1 end
		end
	end
	if threat >= 2 then return true, "high ground: " .. threat .. " enemies at our base" end
	local spot = M.TeamFight(ctx)
	if spot ~= nil and t > 25 * 60 and spot.allies >= 3 and respawnIn > 40 and M.Depth(ctx, spot.loc) < 0.45 then
		return M.notices(ctx, "bbfight", 0.3, 0.85, 20), "fight on our side"
	end
	return false, "nothing worth it"
end
-- Gold to keep for buyback late in the game (a tier-1 carry keeps it from about 30:00).
function M.BuybackReserve(ctx, cost)
	local t = ctx.t or DotaTime()
	if t < U.knob("rc_bb_keep_from", 1800) then return 0 end
	return M.notices(ctx, "bbkeep", 0.15, 0.9, 120) and (cost or 0) or 0
end

-- ------------------------------------------------------------------------------------------------ guard
-- The core calls Lane / Weights / Stance / FarmRoute outside its own pcall. A role error there must not take the bot
-- down: it is counted and traced, and a plain answer is used. Knob rc_strict = 1 (tests) lets the error through.
local FALLBACK = {
	Lane = function() return { posture = "farm", lastHit = 1, deny = 0.8, harass = 0.2, equilibrium = "hold", standOff = 0 } end,
	Stance = function() return { line = "mid", first = "follow" } end,
	Weights = function() return nil end, FarmRoute = function() return nil end, Buyback = function() return false end,
}
function M.Guard(R)
	for name, fb in pairs(FALLBACK) do
		local f = R[name]
		if type(f) == "function" then
			R[name] = function(ctx, ...)
				local r = { pcall(f, ctx, ...) }
				if r[1] then return unpack(r, 2) end
				if U.knob("rc_strict", 0) == 1 then error(r[2], 0) end
				if ctx.stats then ctx.stats.errors = (ctx.stats.errors or 0) + 1 end
				ctx.mem.lastError = "role " .. name .. ": " .. tostring(r[2])
				M.note(ctx, "err" .. name, "role error in " .. name .. ": " .. string.sub(tostring(r[2]), 1, 60), 10)
				return fb(ctx, ...)
			end
		end
	end
	return R
end

return M
