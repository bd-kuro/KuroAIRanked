-- Meepo (heroes_d). Positions: 2, 1.
--
-- How the game runs him (GUESS, as the old base assumed): every Meepo clone is a hero unit that runs the bot script
-- on its own (GetBot() is that clone), so this module thinks once per clone. Clones of one player coordinate through
-- `shared[pid]` below (one team VM): who nets whom and when the root ends, where each clone farms.
--
-- Earthbind (point 750-1200, net at 1200/s, 16-10 s): roots 2 s in 220. Strong use: CHAIN the nets (the next clone
--   throws as the previous root ends), lead a runner, net from fog before the poofs land. Weak use: every clone nets
--   at once (8 s of roots become 2), nets at a juking hero's feet.
-- Poof (ally Meepo, 1.5 s cast, 12-6 s): teleports to another Meepo dealing 50-140 magic in 400 where he leaves and
--   where he lands. Strong use: every clone poofs onto the netted hero (the burst), poof-farm a camp, poof out to a
--   clone far away (the escape), poof onto a clone that is in trouble. Weak use: poofing in while the hero is not held
--   (1.5 s cast: he walks away), poofing into a clone that is itself dying.
-- Ransack (passive): steals hp from heroes on hit. Divided We Stand (ult, passive): the clones; one dies, all die.
-- Dig (shard; no target, 4 s invulnerable, 50% hp back): the clone about to die digs (it saves every Meepo).
-- MegaMeepo / Fling (scepter): left to generic (GUESS: rarely used by the build).
-- Combos: net -> every clone poofs onto the net -> hit; next clone nets as the root ends; dig the low clone.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_meepo"

local NET, POOF, DIG = "meepo_earthbind", "meepo_poof", "meepo_petrify"
H.spells = { [NET] = { manual = true }, [POOF] = { manual = true }, [DIG] = { manual = true } }
H.items = { blink = { mode = "init" }, bkb = { minHeroes = 2 } }

-- per player (all its clones): nets on each enemy pid -> root end time
local shared = {}
local function S(ctx)
	local s = shared[ctx.pid]
	if s == nil then s = { rootTill = {}, netAt = {} } shared[ctx.pid] = s end
	return s
end
H.Shared = S

-- the other Meepos of this player (handles), nearest first
function H.Clones(ctx)
	local out = {}
	local ok, list = pcall(GetUnitList, UNIT_LIST_ALLIED_HEROES)
	if ok and type(list) == "table" then
		for _, u in ipairs(list) do
			if u ~= ctx.bot and U.valid(u) and u:GetUnitName() == H.name and u:GetPlayerID() == ctx.pid then out[#out + 1] = u end
		end
	end
	table.sort(out, function(a, b) return U.dist2(a:GetLocation(), ctx.me.loc) < U.dist2(b:GetLocation(), ctx.me.loc) end)
	return out
end
local function hpPct(u) return u:GetHealth() / math.max(1, u:GetMaxHealth()) end

-- is v held long enough for a 1.5 s poof to land?
local function held(ctx, v, s)
	local t = GameTime()
	local till = s.rootTill[v.pid]
	if till ~= nil and till > t + Cast.CastPoint(ctx, POOF) * 0.8 then return true end
	return L.Disabled(v) and L.Knows(ctx, "poofheld", 0.2)
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local s = S(ctx)
	local t = GameTime()
	-- note our own nets (shared with the clones)
	local lc = ctx.mem.lastCast
	if lc ~= nil and lc.name == NET and lc.at ~= L.Mem(ctx).netSeen then
		L.Mem(ctx).netSeen = lc.at
		local c = ctx.mem.casting
		local tg = c and c.target
		if U.isRec(tg) and tg.pid ~= nil then
			local travel = L.Dist(ctx, tg) / 1200
			s.rootTill[tg.pid] = lc.at + Cast.CastPoint(ctx, NET) + travel + Cast.Val(ctx, NET, "duration")
		end
	end

	-- 1. Dig: this clone is about to die (it would take every Meepo with it)
	if Cast.Ready(ctx, DIG) and me.hpPct < 0.25 and me.lastHitByHero < 1.5 then return L.O(DIG, "self", "dig", 0.95, { instant = true }) end

	local clones = H.Clones(ctx)
	-- 2. escape: poof to a clone far from the enemies (a weak Meepo poofs to the nearest)
	if sit == "retreat" and Cast.Ready(ctx, POOF) and #L.Foes(ctx, 900) > 0 and #L.Foes(ctx, 350) == 0 then
		local best
		for _, c in ipairs(clones) do
			local cl = c:GetLocation()
			if U.dist(cl, me.loc) > 1500 and #L.Foes(ctx, 1000, cl) == 0 and hpPct(c) > 0.3 then best = c end
		end
		if best == nil and clones[1] ~= nil and L.Sloppy(ctx, "poofnear", 0.5, 6) then best = clones[1] end
		if best ~= nil then return L.O(POOF, "target", "poof out", 0.88, { target = best }) end
	end

	local foes = L.Foes(ctx, 1300)
	if sit == "fight" or sit == "gank" or (sit == "lane" and (F.killChance or 0) > 0.6) then
		local v = F.target
		if v ~= nil and (v.unit == nil or L.Immune(v)) then v = nil end
		if v ~= nil then
			local till = s.rootTill[v.pid]
			-- 3. Earthbind, chained: only when no root of ours is still running (a weak Meepo nets on top)
			if Cast.Ready(ctx, NET) and L.Dist(ctx, v) <= Cast.Range(ctx, NET) + 100 then
				local rooted = (till ~= nil and till > t + 0.35) or L.Rooted(v) or L.Disabled(v)
				local recent = s.netAt[v.pid] ~= nil and t - s.netAt[v.pid] < 0.6         -- a clone threw it this moment
				if (not rooted and not recent) or L.Sloppy(ctx, "netstack", 0.6, 4) then
					s.netAt[v.pid] = t
					return L.O(NET, "point", rooted and "net stack" or "net", 0.86, { loc = v.loc, target = v, aim = "lead" })
				end
			end
			-- 4. Poof onto the clone nearest the held target (or poof in place when he is in 400 of us)
			if Cast.Ready(ctx, POOF) and held(ctx, v, s) and L.Dist(ctx, v) > 300 then
				local best, bd
				for _, c in ipairs(clones) do
					local d = U.dist(c:GetLocation(), v.loc)
					if d < 350 and (bd == nil or d < bd) then best, bd = c, d end
				end
				if best ~= nil then return L.O(POOF, "target", "poof in", 0.84, { target = best }) end
			end
			if Cast.Ready(ctx, POOF) and L.Dist(ctx, v) <= 330 and (held(ctx, v, s) or L.Sloppy(ctx, "poofunheld", 0.5, 4)) then
				return L.O(POOF, "target", "poof here", 0.8, { target = ctx.bot })
			end
		end
		-- 5. a clone in trouble: poof to him with the fight read on our side
		if Cast.Ready(ctx, POOF) and me.hpPct > 0.5 then
			for _, c in ipairs(clones) do
				if hpPct(c) < 0.45 and U.dist(c:GetLocation(), me.loc) > 1200 and #L.Foes(ctx, 800, c:GetLocation()) > 0 and (F.odds or 0.5) > 0.5 then
					return L.O(POOF, "target", "poof help", 0.8, { target = c })
				end
			end
		end
		return nil
	end
	if (sit == "farm" or sit == "push") and #foes == 0 then return H.Farm(ctx, nil) end
	return nil
end

-- Farm: poof onto a clone already at a camp / wave of 3+ (both ends hit), else poof in place on 3+ around him
function H.Farm(ctx, group)
	if not Cast.Ready(ctx, POOF) or ctx.me.manaPct < 0.35 or #L.Foes(ctx, 1300) > 0 then return nil end
	if not L.Knows(ctx, "pooffarm", 0.3) then return nil end
	local here = L.CountAt((group and group.units) or ctx.creeps.neutral or {}, ctx.me.loc, 380) + L.CountAt(ctx.creeps.enemy, ctx.me.loc, 380)
	if here >= 3 then return L.O(POOF, "target", "poof farm " .. here, 0.4, { target = ctx.bot }) end
	return nil
end

-- ------------------------------------------------------------------------------------------- the shared retreat
-- One Meepo dies, all die: the main leaves when ANY Meepo is low with an enemy on it, not on its own hp alone (the
-- clones do the same in minion/sub.lua, on the same knob). A strong player watches every Meepo's bar; a weak one
-- notices only when it is nearly empty (GUESS: 0.15 instead of 0.3). The clones' own escape (poof to a far Meepo,
-- Dig) stays in H.Think. Only the main proposes this: a clone's intent comes from minion/sub.lua.
function H.LowestClone(ctx)
	local low, lowHp = nil, 1
	for _, u in ipairs(H.Clones(ctx)) do
		local h = hpPct(u)
		if h < lowHp then low, lowHp = u, h end
	end
	return low, lowHp
end
function H.Propose(ctx, out)
	if ctx.bot.klKind ~= nil then return end                      -- a clone run by minion/sub.lua
	local low, lowHp = H.LowestClone(ctx)
	if low == nil then return end
	local leave = U.knob("kl_meepo_leave", 0.3)
	if not L.Knows(ctx, "meepowatch", 0.35) then leave = leave * 0.5 end
	if lowHp >= leave or lowHp >= ctx.me.hpPct then return end    -- the main's own hp is the core's rule
	-- enemies on the low Meepo, as this team sees them (shared vision: the view)
	local cl, n = low:GetLocation(), 0
	for _, v in pairs(ctx.view or {}) do
		if v.alive and v.live and v.loc ~= nil and U.dist(v.loc, cl) <= 900 then n = n + 1 end
	end
	if n == 0 then return end
	out[#out + 1] = { kind = "retreat", score = 0.9, src = "hero", ttl = 1.5, urgent = true,
		why = string.format("meepo: a clone at %.0f%% with %d on it", lowHp * 100, n) }
end
return H
