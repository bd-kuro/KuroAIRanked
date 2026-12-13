-- KuroLadder engine, team brain: fight calls. A bot in a fight its own read says to take (the core's fight read:
-- effective HP, damage, disables, cooldowns seen, numbers, towers, the fog) calls it; a team-mate being hit by heroes
-- calls for help. Team-mates in reach then decide with their own read of the fight there, counting themselves in
-- (Fight.Read at the call's place counts the reader as arriving): a fight it would win with it, it joins; one it
-- would lose anyway, it does not feed. When the caller's read turns (shouldLeave), the call becomes "back" and the
-- ones on their way turn round with it, so a lost fight is left together instead of one at a time.
-- The rating is in who hears the call and how soon (Coord.Heard), who answers at all (Coord.Joins), how far they
-- come from (call_eta), and in every read (the core's noise and bias): a low team misjudges, trickles in and out.
local U = require(GetScriptDirectory() .. "/kl/util")
local World = require(GetScriptDirectory() .. "/kl/world")
local St = require(GetScriptDirectory() .. "/kl/team/state")
local Coord = require(GetScriptDirectory() .. "/kl/team/coord")
local M = {}
local max, min = math.max, math.min
local knob, slope = U.knob, Coord.slope
local function Fight() return require(GetScriptDirectory() .. "/kl/fight") end

function M.Rec(team)
	local tm = St.Mem(team)
	tm.fight = tm.fight or { n = 0 }
	return tm.fight
end
local function newCall(r, t, loc, by, why)
	r.n = r.n + 1
	local c = { id = r.n, made = t, at = t, loc = loc, by = by, why = why, members = {}, goal = "fight" }
	r.call = c
	return c
end

-- This bot is in a fight: tell the team (on its decision tick).
function M.Post(ctx, S)
	local F = ctx.fight
	if F == nil or (F.seen or 0) == 0 then return nil end
	local r = M.Rec(S.team)
	local t = S.t
	local tg = F.target
	local engaged = (tg ~= nil and tg.loc ~= nil and U.dist(ctx.me.loc, tg.loc) <= ctx.me.range + knob("call_engaged", 700)) or (F.threatToMe or 0) > 0
	if not engaged then return nil end
	local c = r.call
	local here = c ~= nil and U.dist(c.loc, ctx.me.loc) < knob("call_same", 1800) and t - c.at < knob("call_life", 4)
	if F.shouldFight then
		if not here then c = newCall(r, t, ctx.me.loc, ctx.pid, "fight") end
		c.at, c.back = t, nil
		c.loc = tg and tg.loc and U.toward(ctx.me.loc, tg.loc, U.dist(ctx.me.loc, tg.loc) / 2) or ctx.me.loc
		c.odds, c.target, c.us, c.them = F.odds, tg and tg.pid or c.target, F.us.n, F.them.n
		c.members[ctx.pid] = { on = true, at = t }
		return c
	elseif F.shouldLeave and here and (c.by == ctx.pid or F.odds < knob("call_back_odds", 0.3)) then
		if c.back == nil then
			c.back = t
			U.note(ctx.bot, string.format("KLF back: odds %.2f", F.odds))
		end
		c.at = t
		return c
	end
	return nil
end

-- Team tick: a team-mate (the person too) taking hero damage with enemies seen by him calls for help; old calls end.
function M.Update(S)
	local r = M.Rec(S.team)
	local t = S.t
	local c = r.call
	if c ~= nil and t - c.at > knob("call_life", 4) then r.call, c = nil, nil end
	if c ~= nil then return c end
	for _, a in ipairs(S.allies) do
		if a.alive and a.unit:WasRecentlyDamagedByAnyHero(1.5) then
			local near = 0
			for _, u in ipairs(S.visible) do if U.dist(u:GetLocation(), a.loc) < 1200 then near = near + 1 end end
			if near > 0 then
				c = newCall(r, t, a.loc, a.pid, a.isBot and "help" or "help the person")
				c.help, c.them = true, near
				return c
			end
		end
	end
	return nil
end

-- Does this bot go to the call? An intent, or nil. Bots already in the fight have the core's own fight intent.
function M.Join(ctx, S)
	local r = M.Rec(S.team)
	local c = r.call
	if c == nil or c.by == ctx.pid then return nil end
	local t = S.t
	local bot = ctx.bot
	local d = U.dist(ctx.me.loc, c.loc)
	if d < knob("call_in", 1100) and c.back == nil then return nil end       -- in it already: the core's fight read has it
	local s = Coord.Skill(bot)
	-- turned round: the ones on their way or at its edge pull back with the caller
	if c.back ~= nil then
		local mine = c.members[ctx.pid]
		if d < knob("call_back_range", 2200) and Coord.Heard(bot, "fb" .. c.id, c.back) and mine ~= nil and mine.on then
			return { kind = "retreat", score = knob("call_back_want", 0.8), src = "team", ttl = 1.5, why = "team: back from the fight" }
		end
		return nil
	end
	if not Coord.Heard(bot, "fc" .. c.id, c.made) then return nil end
	local eta = d / max(150, ctx.me.ms)
	if eta > slope("call_eta", 9, 15, s) then return nil end
	if ctx.me.hpPct < knob("call_hp", 0.4) then return nil end
	-- a smurf core comes for the fights that matter once he has his items, not across the map for one early
	local f = Coord.Smurf(bot)
	if f > 0 and t < 60 * knob("smurf_fight_from", 16) and d > knob("smurf_join_near", 3000) then return nil end
	if not Coord.Joins(bot, c) then return nil end
	-- its own read of the fight there, itself counted in (read again at most every half second)
	local tm = ctx.mem.team or {}
	local Fd = tm.joinRead
	if Fd == nil or tm.joinId ~= c.id or t - (tm.joinAt or -9) >= knob("call_read_every", 0.5) or t < (tm.joinAt or 0) then
		Fd = Fight().Read(ctx, c.loc, 1400)
		tm.joinRead, tm.joinId, tm.joinAt = Fd, c.id, t
	end
	local need = knob("call_join_odds", 0.55) - (f > 0 and knob("smurf_fight_gain", 0.3) * f * 0.2 or 0)
	if Fd.odds < need then return nil end
	c.members[ctx.pid] = c.members[ctx.pid] or { on = true, at = t }
	local target = c.target and World.Enemy(ctx, c.target) or nil
	return { kind = "fight", score = U.clamp(0.66 + 0.3 * (Fd.odds - need), 0.62, 0.84), src = "team", ttl = 1.5, loc = c.loc, target = target,
		why = string.format("team %s %.2f", c.help and "help" or "fight", Fd.odds) }
end

-- Team-level stance in a called fight: the call's target is the team's focus, and the initiator (the offlaner, else
-- the soft support, else the mid) goes first while the call is fresh.
function M.Stance(ctx, F, S)
	local r = M.Rec(ctx.team)
	local c = r.call
	if c == nil or c.back ~= nil or U.dist(ctx.me.loc, c.loc) > 1600 then return nil end
	local out = {}
	if c.target ~= nil and F ~= nil then
		for _, v in ipairs(F.them.heroes or {}) do
			if v.pid == c.target and v.live then out.focus = v end
		end
	end
	if S ~= nil and S.t - c.made < knob("call_init_window", 2.5) and (F == nil or F.odds > knob("call_init_odds", 0.6)) then
		local order = { 3, 4, 2, 1, 5 }
		for _, p in ipairs(order) do
			local found = nil
			for _, a in ipairs(S.allies) do
				if a.alive and a.pos == p and U.dist(a.loc, c.loc) < 1600 then found = a end
			end
			if found ~= nil then
				if found.pid == ctx.pid then out.first = "init" end
				break
			end
		end
	end
	if out.focus == nil and out.first == nil then return nil end
	return out
end

return M
