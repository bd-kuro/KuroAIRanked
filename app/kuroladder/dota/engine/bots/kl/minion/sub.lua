-- KuroLadder engine, minion layer: the hero-like units. Lone Druid's Spirit Bear, Arc Warden's Tempest Double and
-- Meepo's clones carry items, cast spells and (as the old base assumed, GUESS: not yet seen in a game) run the bot
-- script themselves with GetBot() == the unit. They are played with the engine itself: their own ctx (their own
-- view and fight read), the owner's rating profile and seat, the hero layer for their spells (meepo.lua for clones,
-- arc_warden / generic for the double, lone_druid_bear.lua or the built-in rules for the bear) and the engine's
-- executors (fight, farm, push, follow, retreat) for the walking and hitting. What they do is chosen here, not by
-- the role brain (a role would send every clone to the same lane spot and buy items for the double):
--   Tempest Double (18-24 s, worth 100 gold to them): fights next to Arc Warden (twice the spells and items), else a
--     strong player sends it to push a far lane; it runs before it dies.
--   Meepo clone: fights with the main Meepo (the hero module poofs and nets), else farms a camp or wave of its own
--     (claimed per player, so no two Meepos stand on one camp); each Meepo leaves when the LOWEST Meepo is low,
--     because one Meepo dying kills them all.
--   Spirit Bear: hits the Druid's focus only inside the 1100 leash (no scepter), Fetch / Roar / Return from the
--     bear module, farms and pushes next to the Druid (Demolish on towers), harasses the lane hero when the lane is
--     won, walks back or Returns when lost or low.
-- A hero module may override the choice: H.Sub(ctx, octx, kind) -> intent or nil (ctx = the unit's, octx = owner's).
-- If the game hands such a unit to MinionThink instead, the same code runs from there (ctx.bot = the unit).
local U = require(GetScriptDirectory() .. "/kl/util")
local Rating = require(GetScriptDirectory() .. "/kl/rating")
local Ctl = require(GetScriptDirectory() .. "/kl/minion/control")
local M = {}
local call = Ctl.call

local Brain, Heroes, Cast, Minion = nil, nil, nil, nil
local function deps()
	if Brain == nil then
		Brain = require(GetScriptDirectory() .. "/kl/brain")
		Heroes = require(GetScriptDirectory() .. "/kl/heroes/init")
		Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
		Minion = require(GetScriptDirectory() .. "/kl/minion/init")
	end
end

-- ------------------------------------------------------------------------------------------- who is a sub-unit
local function member(pred)
	for i = 1, 5 do
		local ok, u = pcall(GetTeamMember, i)
		if ok and u ~= nil and type(u.IsNull) == "function" and not u:IsNull() and pred(u) then return u end
	end
	return nil
end
-- kind ("bear" | "tempest" | "clone"), owner handle; nil when the bot is a player's own hero. Cached on the handle.
function M.Of(bot)
	local c = bot.klSubOf
	if c == false then return nil end
	if c ~= nil and c.owner ~= nil and not c.owner:IsNull() then return c.kind, c.owner end
	local name = call(bot, "GetUnitName") or ""
	local pid = call(bot, "GetPlayerID")
	local kind, owner = nil, nil
	if name:find("lone_druid_bear", 1, true) then
		kind = "bear"
		local opid = call(bot, "GetPlayerOwnerID")
		owner = member(function(u) return u:GetUnitName() == "npc_dota_hero_lone_druid" and (u:GetPlayerID() == pid or u:GetPlayerID() == opid) end)
			or member(function(u) return u:GetUnitName() == "npc_dota_hero_lone_druid" end)
	elseif call(bot, "IsIllusion") ~= true and call(bot, "IsHero") == true then
		local isMember = member(function(u) return u == bot end) ~= nil
		if not isMember then
			owner = member(function(u) return u:GetPlayerID() == pid end)
			if owner ~= nil then
				if call(bot, "HasModifier", "modifier_arc_warden_tempest_double") == true or name == "npc_dota_hero_arc_warden" then kind = "tempest"
				elseif name == owner:GetUnitName() then kind = "clone" end
			end
		end
	end
	if kind == nil or owner == nil then
		-- only remembered once the team is complete (early frames may not have every member yet)
		if GameTime() > 5 then bot.klSubOf = false end
		return nil
	end
	bot.klSubOf = { kind = kind, owner = owner }
	bot.klKind = kind
	return kind, owner
end

-- ------------------------------------------------------------------------------------------- choosing the intent
local function rec(v) return v ~= nil and v.live and v.unit ~= nil and v.loc ~= nil and v.alive end
local LANES = { LANE_TOP, LANE_MID, LANE_BOT }

local function fightIntent(ctx, octx, why)
	local v = nil
	local of = octx and octx.fight and octx.fight.target or nil
	if rec(of) then v = ctx.view[of.pid] or of end
	if not rec(v) then v = ctx.fight.target end
	return { kind = "fight", score = 0.7, target = rec(v) and v or nil, loc = v and v.loc or nil, why = why }
end
local function retreatIntent(ctx, to, why)
	return { kind = "retreat", score = 0.9, loc = to, urgent = ctx.me.hpPct < 0.25, why = why }
end
local function ownerFighting(octx)
	if octx == nil then return false end
	local it = octx.intent
	return it ~= nil and (it.kind == "fight" or it.kind == "gank")
end

-- a camp or wave of its own for this unit (claims shared with the owner's other units)
local function ownJob(ctx, octx, bot)
	deps()
	local st = Ctl.State(octx.bot)
	local r = Ctl.Rec(st, bot)
	r.kind = r.kind or bot.klKind
	local info = { here = ctx.me.loc, rec = r, P = ctx.P, s = ctx.P.perfect and 1 or ctx.P.s, row = { split = true }, kind = bot.klKind }
	return Minion.SplitJob(octx, st, bot, info)
end

local function tempest(ctx, octx, bot)
	local me, F = ctx.me, ctx.fight
	if (me.hpPct < 0.3 and #ctx.foes > 0) or (F.seen or 0) > 0 and F.shouldLeave and me.hpPct < 0.6 then
		return retreatIntent(ctx, nil, "double: leave before it dies")
	end
	if ownerFighting(octx) and U.dist(octx.me.loc, me.loc) < 2500 then return fightIntent(ctx, octx, "double: fight with Arc Warden") end
	if #ctx.foes > 0 and F.shouldFight then return fightIntent(ctx, octx, "double: fight") end
	local s = ctx.P.perfect and 1 or ctx.P.s
	if s >= U.knob("kl_minion_split", 0.6) and octx ~= nil then
		local job = ownJob(ctx, octx, bot)
		if job ~= nil and job.kind == "lane" then return { kind = "push", score = 0.5, lane = job.lane, loc = job.loc, why = "double: push " .. (job.name or "") } end
		if job ~= nil then return { kind = "farm", score = 0.5, loc = job.loc, why = "double: farm camp" } end
	end
	if octx ~= nil then return { kind = "farm", score = 0.4, loc = octx.me.loc, why = "double: farm with Arc Warden" } end
	return { kind = "push", score = 0.4, lane = ctx.lane, why = "double: push" }
end

-- every Meepo of this player (main first), for the shared retreat
local function meepos(owner)
	local out = { owner }
	local list = Ctl.list("UNIT_LIST_ALLIED_HEROES")
	if list ~= nil then
		for _, u in ipairs(list) do
			if u ~= owner and U.seen(u) and u:GetUnitName() == owner:GetUnitName() and u:GetPlayerID() == owner:GetPlayerID() then out[#out + 1] = u end
		end
	end
	return out
end
M.Meepos = meepos

local function clone(ctx, octx, bot)
	local me, F = ctx.me, ctx.fight
	local owner = octx.bot
	-- the lowest Meepo: if it is low with enemies on it, every Meepo leaves (one dies, all die)
	local low, lowHp = nil, 1
	for _, u in ipairs(meepos(owner)) do
		if U.seen(u) then
			local h = u:GetHealth() / math.max(1, u:GetMaxHealth())
			if h < lowHp then low, lowHp = u, h end
		end
	end
	local lowFoes = 0
	if low ~= nil then
		local near = call(low, "GetNearbyHeroes", 900, true, BOT_MODE_NONE)
		lowFoes = type(near) == "table" and #near or 0
	end
	if (lowHp < U.knob("kl_meepo_leave", 0.3) and lowFoes > 0) or (me.hpPct < 0.35 and #ctx.foes > 0) then
		return retreatIntent(ctx, nil, string.format("meepo: lowest meepo at %.0f%%", lowHp * 100))
	end
	if ownerFighting(octx) and U.dist(octx.me.loc, me.loc) < 1600 then return fightIntent(ctx, octx, "meepo: fight with the main") end
	if #ctx.foes > 0 and F.shouldFight then return fightIntent(ctx, octx, "meepo: fight") end
	if #ctx.foes > 0 and F.shouldLeave then return retreatIntent(ctx, nil, "meepo: losing read") end
	local s = ctx.P.perfect and 1 or ctx.P.s
	local laning = DotaTime() < U.knob("kl_meepo_lane_end", 600)
	if laning and s < 0.5 then return { kind = "lane", score = 0.5, lane = octx.lane, why = "meepo: lane with the main" } end
	local job = ownJob(ctx, octx, bot)
	if job ~= nil then
		if job.kind == "lane" and not laning then return { kind = "push", score = 0.5, lane = job.lane, loc = job.loc, why = "meepo: own wave " .. (job.name or "") } end
		if job.kind == "camp" then return { kind = "farm", score = 0.5, loc = job.loc, why = "meepo: own camp" } end
	end
	if laning then return { kind = "lane", score = 0.5, lane = octx.lane, why = "meepo: lane" } end
	return { kind = "farm", score = 0.4, loc = octx.me.loc, why = "meepo: farm near the main" }
end

local function bearLeash(octx)
	deps()
	if octx ~= nil and call(octx.bot, "HasScepter") == true then return 1e9 end
	local v = 0
	if octx ~= nil then
		local ok, x = pcall(Cast.Val, octx, "lone_druid_spirit_bear", "bear_attack_leash_range")
		if ok and type(x) == "number" then v = x end
	end
	return v > 0 and v or 1100
end
M.BearLeash = bearLeash

local function bear(ctx, octx, bot)
	local me, F = ctx.me, ctx.fight
	if octx == nil or not octx.bot:IsAlive() then
		if call(bot, "HasScepter") == true and (F.seen or 0) > 0 and F.shouldFight then return fightIntent(ctx, nil, "bear: fight alone") end
		return retreatIntent(ctx, nil, "bear: druid dead")
	end
	local leash = bearLeash(octx)
	local dl = octx.me.loc
	local d = U.dist(me.loc, dl)
	local s = ctx.P.perfect and 1 or ctx.P.s
	if (me.hpPct < 0.25 and #ctx.foes > 0) or octx.sit == "retreat" then
		return retreatIntent(ctx, U.toward(dl, me.loc, 250), "bear: with the druid")
	end
	if d > leash - 100 then
		return { kind = "follow", score = 0.6, target = octx.bot, data = { dist = 300 }, why = "bear: back on the leash" }
	end
	if ownerFighting(octx) or (#ctx.foes > 0 and F.shouldFight) then
		local it = fightIntent(ctx, octx, "bear: druid's focus")
		if it.target ~= nil and U.dist(it.target.loc, dl) > leash then
			return { kind = "follow", score = 0.6, target = octx.bot, data = { dist = 300 }, why = "bear: focus past the leash" }
		end
		return it
	end
	local sit = octx.sit
	if sit == "push" or sit == "defend" then return { kind = "push", score = 0.5, lane = octx.intent and octx.intent.lane or octx.lane, loc = dl, why = "bear: push with the druid" } end
	if sit == "farm" then return { kind = "farm", score = 0.5, loc = dl, why = "bear: farm with the druid" } end
	if sit == "lane" then
		-- the lane: harass their hero when the lane is ours and no tower of theirs covers him (strong players)
		local tw = ctx.towers.enemy
		local v = ctx.fight.target
		if s >= 0.5 and rec(v) and F.odds > 0.55 and U.dist(v.loc, dl) < leash - 200 and (tw == nil or not U.seen(tw) or U.dist(tw:GetLocation(), v.loc) > 900) then
			return { kind = "fight", score = 0.5, target = v, why = "bear: lane harass" }
		end
		return { kind = "follow", score = 0.4, target = octx.bot, data = { dist = 250 }, why = "bear: lane with the druid" }
	end
	return { kind = "follow", score = 0.4, target = octx.bot, data = { dist = 300 }, why = "bear: with the druid" }
end

local CHOOSE = { tempest = tempest, clone = clone, bear = bear }
M.CHOOSE = CHOOSE

-- the KLS lines and minute pings stay the owner's: the sub-unit's stats never print
local ALL_MARKED = setmetatable({}, { __index = function() return true end, __newindex = function() end })

-- ------------------------------------------------------------------------------------------- Think
function M.Think(bot, owner)
	deps()
	local kind = nil
	if owner == nil then kind, owner = M.Of(bot) else kind = M.Of(bot) or bot.klKind end
	if owner == nil or kind == nil or not bot:IsAlive() then return false end
	-- the owner's rating, persona and seat
	local P = Rating.Profile(owner)
	bot.klProfile = P
	bot.kuroPersona = owner.kuroPersona
	if bot.assignedRole == nil then bot.assignedRole = owner.assignedRole end
	local ctx = Brain.Context(bot)
	ctx.stats.marks = ALL_MARKED
	if kind == "bear" and rawget(ctx, "bearHero") == nil then
		local mod, own = Heroes.Load("npc_dota_hero_lone_druid_bear")
		ctx.bearHero = true
		if own then ctx.hero = mod end
	end
	local octx = nil
	if owner:IsAlive() then octx = Brain.Context(owner) end
	local intent = nil
	local H = ctx.hero
	if H ~= nil and H.Sub ~= nil then
		local ok, it = pcall(H.Sub, ctx, octx, kind)
		if ok and type(it) == "table" and it.kind ~= nil then intent = it end
	end
	if intent == nil then
		if octx == nil and kind ~= "bear" then
			intent = retreatIntent(ctx, nil, kind .. ": owner dead")
			if kind == "clone" or (ctx.fight.seen or 0) == 0 then intent = { kind = "farm", score = 0.3, loc = ctx.me.loc, why = kind .. ": owner dead" } end
		else
			intent = CHOOSE[kind](ctx, octx, bot)
		end
	end
	intent.src = intent.src or "minion"
	-- hand it to the engine's own executors
	local m = U.mem(bot)
	local t = GameTime()
	local cur = m.intent
	if cur ~= nil and cur.kind == intent.kind then intent.since = cur.since else intent.since = t m.subSwitches = (m.subSwitches or 0) + 1 end
	intent.till = t + 1
	m.intent = intent
	m.decAt = t
	m.modeKind = Brain.MODE[intent.kind] or "roam"
	if U.knob("kl_trace_minion", 0) == 1 and (cur == nil or cur.kind ~= intent.kind) then
		U.note(owner, "KLM " .. kind .. " " .. intent.kind .. " " .. (intent.why or ""))
	end
	Brain.Act(bot)
	return true
end

return M
