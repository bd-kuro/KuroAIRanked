-- KuroLadder engine, minion layer: illusions, summons, dominated creeps and the hero-like units of an engine bot.
-- Way in: entry.MinionThink(owner, unit) -> M.Think (Dota calls MinionThink once per unit per frame from the
-- owner's bot_generic.lua), and entry.TakeoverThink(bot) -> M.SubThink for the units that run a bot script of
-- their own (Spirit Bear, Tempest Double, Meepo's clones: minion/sub.lua).
--
-- Per unit and look (minion/control.lua gates every look with the owner's rating):
--   1. the unit's kind (minion/kinds.lua; the hero module may declare its own units in H.units);
--   2. the job: what a player at this rating does with it now. Under kl_minion_micro (0.35) a player does not
--      micro: his units a-move with him. Above it they fight the hero's focus, run with him, farm with him; above
--      kl_minion_split (0.6) they are sent away to push and farm lanes and camps of their own when that is safe,
--      and to vision spots (kl_minion_scout 0.55); images fake into the fog when he runs;
--   3. the order: a hero module's H.Minion(ctx, unit, info), else the unit's spells (minion/spells.lua), else the
--      kind's own logic and the job (minion/behave.lua);
--   4. control.lua issues it with the owner's reaction time, a shared orders-per-minute budget and no reorders inside
--      a cast point; units that do not answer orders are left to the game.
--
-- WHAT HERO MODULES CAN DECLARE / CALL (all optional; nothing declared = the defaults above):
--   H.units = { ["<part of the unit name>"] = { kind = "<a kind from minion/kinds.lua KIND>",
--                                              spells = { [ability] = { use = ..., shape = ..., radius = ... } } } }
--   H.Minion(ctx, unit, info) -> order | nil | false
--        ctx = the OWNER's ctx (for brewlings: a ctx centred on the brewlings); info = { kind, row, idx, here, P, s,
--        sit, focus (E), fighting, farming, job, want (the layer's own job for it), rec }. nil = the layer decides,
--        false = leave the unit alone this look. Order shape: minion/control.lua (the hlib_heroes_d D.MO shape).
--   H.MinionJob(ctx, kind, unit, info) -> "fight" | "follow" | "farm" | "split" | "scout" | "retreat" | "amove" | nil
--   H.Sub(ctx, octx, kind) -> intent | nil      for the bear / tempest / clones (minion/sub.lua)
--   Minion.Job(ctx, what, job, seconds)         what = a kind or "all": e.g. Naga after Song: ("illusion", "split", 20)
--   Minion.Order(ctx, unit, order, seconds)     an order that stands for one unit for `seconds` (through the rating gate)
--   Minion.Owned(ctx, kind) -> { {unit, kind, rec}, ... }      Minion.Controlled(ctx, unit) -> false if deaf
local U = require(GetScriptDirectory() .. "/kl/util")
local Rating = require(GetScriptDirectory() .. "/kl/rating")
local World = require(GetScriptDirectory() .. "/kl/world")
local Kinds = require(GetScriptDirectory() .. "/kl/minion/kinds")
local Ctl = require(GetScriptDirectory() .. "/kl/minion/control")
local Spells = require(GetScriptDirectory() .. "/kl/minion/spells")
local Behave = require(GetScriptDirectory() .. "/kl/minion/behave")
local M = {}
local max, min = math.max, math.min
local call = Ctl.call
M.Kinds, M.Control, M.Spells, M.Behave = Kinds, Ctl, Spells, Behave

local Brain, Fight, Sub = nil, nil, nil
-- the heroes_d helpers' own default minion behaviour (D.Basic) steps aside for this layer
do
	local okD, D = pcall(require, GetScriptDirectory() .. "/kl/heroes/lib/hlib_heroes_d")
	if okD and type(D) == "table" then D.layer = true end
end
local function brain()
	if Brain == nil then
		Brain = require(GetScriptDirectory() .. "/kl/brain")
		Fight = require(GetScriptDirectory() .. "/kl/fight")
	end
	return Brain
end
local function sub()
	if Sub == nil then Sub = require(GetScriptDirectory() .. "/kl/minion/sub") end
	return Sub
end

-- ------------------------------------------------------------------------------------------- hero-module API
local function stOf(x)
	if type(x) == "table" and rawget(x, "bot") ~= nil and rawget(x, "mem") ~= nil then return Ctl.State(rawget(x, "bot")) end
	return Ctl.State(x)
end
function M.Job(ctx, what, job, seconds, data)
	local st = stOf(ctx)
	st.intents[what] = { job = job, till = GameTime() + (seconds or 5), data = data }
end
function M.Order(ctx, unit, order, seconds)
	local st = stOf(ctx)
	st.queue[unit] = { o = order, till = GameTime() + (seconds or 1.5) }
end
function M.Owned(ctx, kind)
	local st = stOf(ctx)
	local out = {}
	for u, r in pairs(st.units) do
		if U.seen(u) and (kind == nil or r.kind == kind) then out[#out + 1] = { unit = u, kind = r.kind, rec = r } end
	end
	table.sort(out, function(a, b) return a.rec.idx < b.rec.idx end)
	return out
end
function M.Controlled(ctx, unit)
	local r = stOf(ctx).units[unit]
	return r == nil or not r.uncontrolled
end

-- ------------------------------------------------------------------------------------------- jobs away from the hero
local okW, WardSpots = pcall(require, GetScriptDirectory() .. "/kl/data/wardspots")
if not okW or type(WardSpots) ~= "table" then WardSpots = nil end
local CAMPS = nil
local function camps()
	if CAMPS ~= nil then return CAMPS end
	local out = {}
	local f = Ctl.const("GetNeutralSpawners")
	local ok, raw = false, nil
	if type(f) == "function" then ok, raw = pcall(f) end
	if ok and type(raw) == "table" then
		for i, c in pairs(raw) do
			if type(c) == "table" then
				local loc = c.location
				if loc == nil and c.min ~= nil and c.max ~= nil then loc = Vector((c.min.x + c.max.x) / 2, (c.min.y + c.max.y) / 2, 0) end
				if loc ~= nil then out[#out + 1] = { key = "camp" .. tostring(i), loc = loc, team = c.team, tier = c.type } end
			end
		end
	end
	table.sort(out, function(a, b) return a.key < b.key end)
	CAMPS = out
	return out
end
M.ResetCamps = function() CAMPS = nil end

-- how likely enemies are at a place, as the owner reads the map (seen ones count 1, guesses by their chance)
function M.Danger(ctx, loc, r)
	local d = 0
	local ok, list = pcall(World.MaybeNear, ctx, loc, r or 1300)
	if ok and type(list) == "table" then
		for _, e in ipairs(list) do d = d + e[2] end
	end
	return d
end

local function claimed(st, key, unit, t)
	local c = st.claims[key]
	if c == nil then return false end
	if c.unit == unit then return false end
	if t - c.at > 6 or not U.seen(c.unit) then st.claims[key] = nil return false end
	return true
end

-- a split job for a unit: a lane front or a camp nobody else of ours has, safe enough for this player, reachable in
-- the unit's lifespan
function M.SplitJob(ctx, st, unit, info)
	local t = GameTime()
	local r = info.rec
	if r.job ~= nil and r.job.kind ~= "scout" and t - r.job.at < 5 and not r.job.abandon and not r.job.done then
		st.claims[r.job.key] = { unit = unit, at = t }
		return r.job
	end
	local here = info.here
	local allow = U.lerp(U.knob("kl_minion_risk_lo", 1.2), U.knob("kl_minion_risk_hi", 0.35), info.s)
	if info.P.perfect then allow = U.knob("kl_minion_risk_hi", 0.35) end
	local ms = max(150, call(unit, "GetCurrentMovementSpeed") or 300)
	local life = call(unit, "GetRemainingLifespan")
	if type(life) ~= "number" or life <= 0 then life = 9999 end
	local reachable = ms * max(0, life - 8)
	local best, bs = nil, nil
	local function consider(key, loc, kind, name, lane, bonus)
		if loc == nil or claimed(st, key, unit, t) then return end
		local old = st.claims[key]
		if r.abandoned ~= nil and r.abandoned[key] ~= nil and t - r.abandoned[key] < 15 then return end
		local d = U.dist(here, loc)
		if d > reachable then return end
		if M.Danger(ctx, loc, 1300) > allow then return end
		-- near and away from the hero's own farm (he farms there himself)
		local score = d - 0.25 * min(3000, U.dist(ctx.me.loc, loc)) - (bonus or 0)
		if bs == nil or score < bs then best, bs = { key = key, loc = loc, kind = kind, name = name, lane = lane }, score end
	end
	for _, lane in ipairs({ LANE_TOP, LANE_MID, LANE_BOT }) do
		local ok, loc = pcall(GetLaneFrontLocation, ctx.team, lane, -150)
		if ok and loc ~= nil then consider("lane" .. lane, loc, "lane", ({ [LANE_TOP] = "top", [LANE_MID] = "mid", [LANE_BOT] = "bot" })[lane], lane, 300) end
	end
	if info.row.split and info.kind ~= "illusion" or info.s >= 0.7 then
		for _, c in ipairs(camps()) do
			if c.team == ctx.team or info.s >= U.knob("kl_minion_enemy_camps", 0.85) then consider(c.key, c.loc, "camp", "camp", nil, 0) end
		end
	end
	if best ~= nil then
		best.at = t
		st.claims[best.key] = { unit = unit, at = t }
		r.job = best
	else
		r.job = nil
	end
	return best
end

-- a vision spot: where pros ward in this phase, not covered by our wards, not taken by another scout of ours
function M.ScoutJob(ctx, st, unit, info)
	local t = GameTime()
	local r = info.rec
	if r.job ~= nil and r.job.kind == "scout" and not r.job.abandon and t - r.job.at < 20 then
		st.claims[r.job.key] = { unit = unit, at = t }
		return r.job
	end
	if WardSpots == nil or WardSpots.obs == nil then return nil end
	local team = ctx.team
	local dt = DotaTime()
	local ph = (dt < 60 and "start") or (dt < 600 and "lane") or (dt < 1500 and "mid") or "late"
	local list = WardSpots.obs[team] and WardSpots.obs[team][ph] or {}
	local wards = {}
	local units = Ctl.list("UNIT_LIST_ALLIED_WARDS")
	if units ~= nil then
		for _, w in ipairs(units) do if U.seen(w) then wards[#wards + 1] = w:GetLocation() end end
	end
	local nScouts = 0
	for key, c in pairs(st.claims) do
		if key:sub(1, 5) == "scout" and c.unit ~= unit and U.seen(c.unit) and t - c.at < 6 then nScouts = nScouts + 1 end
	end
	if nScouts >= U.knob("kl_minion_scouts", 1) then return nil end
	local best, bs = nil, nil
	for i, s in ipairs(list) do
		local loc = Vector(s.x, s.y, 0)
		local key = "scout" .. i
		local covered = false
		for _, w in ipairs(wards) do if U.dist(w, loc) < 1100 then covered = true break end end
		if not covered and not claimed(st, key, unit, t) then
			local d = U.dist(info.here, loc)
			if d < 5000 and M.Danger(ctx, loc, 1000) < 0.5 then
				local score = d / 1000 - 20 * (s.f or 0.02)
				if bs == nil or score < bs then best, bs = { key = key, loc = loc, kind = "scout", name = "spot" .. i }, score end
			end
		end
	end
	if best ~= nil then
		best.at = t
		st.claims[best.key] = { unit = unit, at = t }
		r.job = best
	end
	return best
end

-- ------------------------------------------------------------------------------------------- the owner's view
local function ownerCtx(owner)
	local ok, ctx = pcall(function() return brain().Context(owner) end)
	if ok then return ctx end
	return nil
end

-- Brewmaster while split (and any owner whose units fight far from him): a ctx centred on the units, with the
-- foes and the fight read there. Cached per frame per owner.
local function centredCtx(ctx, st, center)
	local t = GameTime()
	local c = st.centred
	if c ~= nil and c.at == t then return c.ctx end
	local me = setmetatable({ loc = center }, { __index = ctx.me })
	local foes = Spells.FoesAt(ctx, center, 1600)
	local proxy = setmetatable({ me = me, foes = foes }, { __index = ctx })
	brain()
	local okF, F = pcall(Fight.Read, proxy, center, 1600)
	if okF and type(F) == "table" then rawset(proxy, "fight", F) end
	local sit = ctx.sit
	if #foes > 0 and sit ~= "retreat" then sit = "fight" end
	rawset(proxy, "sit", sit)
	st.centred = { at = t, ctx = proxy }
	return proxy
end

-- ------------------------------------------------------------------------------------------- the job
local COMBAT = { fight = true, gank = true }
local function chooseJob(ctx, unit, info, H)
	local s, kind, row = info.s, info.kind, info.row
	local sit = info.sit
	if info.ownerDead then
		if #Spells.FoesAt(ctx, info.here, 900) > 0 then return "retreat" end
		if row.split and s >= U.knob("kl_minion_split", 0.6) and M.SplitJob(ctx, info.st, unit, info) ~= nil then return "split" end
		return "retreat"
	end
	if s < U.knob("kl_minion_micro", 0.35) and not info.P.perfect then return "amove" end
	-- the hero module's call for this kind (or all its units)
	local st = info.st
	local t = GameTime()
	for _, key in ipairs({ kind, "all" }) do
		local j = st.intents[key]
		if j ~= nil and t < j.till then return j.job end
	end
	if H ~= nil and H.MinionJob ~= nil then
		local ok, j = pcall(H.MinionJob, ctx, kind, unit, info)
		if ok and type(j) == "string" then return j end
	end
	if sit == "retreat" then return "retreat" end
	if info.fighting then return "fight" end
	local quiet = #Spells.FoesAt(ctx, ctx.me.loc, 1400) == 0
	if quiet and row.scout and (kind == "hawk" or (s >= U.knob("kl_minion_scout", 0.55) and info.idx % 3 == 0)) then
		if M.ScoutJob(ctx, st, unit, info) ~= nil then return "scout" end
	end
	if quiet and row.split and (s >= U.knob("kl_minion_split", 0.6) or info.P.perfect) and sit ~= "lane" then
		if M.SplitJob(ctx, st, unit, info) ~= nil then return "split" end
	end
	if sit == "farm" or sit == "push" or sit == "defend" then return "farm" end
	if sit == "lane" and (kind == "swarm" or kind == "eidolon" or kind == "creep" or kind == "illusion") then return "farm" end
	return "follow"
end
M.ChooseJob = chooseJob

local SPECIAL = { hawk = Behave.hawk, familiar = Behave.familiar, sigil = Behave.sigil, healward = Behave.healward, ward = Behave.ward,
	brew_earth = Behave.brew, brew_storm = Behave.brew, brew_fire = Behave.brew, brew_void = Behave.brew }

-- ------------------------------------------------------------------------------------------- MinionThink
function M.Think(owner, unit)
	if unit == nil or type(unit.IsNull) ~= "function" or unit:IsNull() or not unit:IsAlive() then return end
	local okH, Hm = pcall(function() return require(GetScriptDirectory() .. "/kl/heroes/init").Load(owner:GetUnitName()) end)
	local H = okH and Hm or nil
	local kind, row = Kinds.Of(unit, H and H.units)
	if row.sub then return sub().Think(unit, owner) end
	if row.skip or (row.static and kind ~= "ward") then return end
	local st = Ctl.State(owner)
	local r = Ctl.Rec(st, unit)
	r.kind = kind
	local t = GameTime()
	Ctl.CheckAnswer(st, unit, r, t, owner)
	if r.uncontrolled then return end
	-- the owner's hands: one look per think gap
	local P = Rating.Profile(owner)
	local q = st.queue[unit]
	if r.next ~= nil and t < r.next and t >= (r.lookAt or 0) and q == nil then return end
	r.lookAt = t
	r.next = t + Ctl.ThinkGap(P, st)
	if Rating.Lapsed(owner) then return end
	local alive = owner:IsAlive()
	local ctx = ownerCtx(owner)
	if ctx == nil then return end
	local here = unit:GetLocation()
	if here == nil then return end
	-- tidy the records now and then
	if U.every(st, "tidy", 5) then
		for u in pairs(st.units) do
			if type(u.IsNull) ~= "function" or u:IsNull() or not u:IsAlive() then st.units[u] = nil st.queue[u] = nil end
		end
	end
	-- brewlings fight where they are, not where the hidden Brewmaster was
	if kind:sub(1, 5) == "brew_" then
		local sum, n = Vector(0, 0, 0), 0
		for u, rr in pairs(st.units) do
			if rr.kind ~= nil and rr.kind:sub(1, 5) == "brew_" and U.seen(u) then
				local p = u:GetLocation()
				sum = Vector(sum.x + p.x, sum.y + p.y, 0)
				n = n + 1
			end
		end
		if n > 0 then ctx = centredCtx(ctx, st, Vector(sum.x / n, sum.y / n, 0)) end
	end
	local F = alive and ctx.fight or nil
	local focus = F and F.target or nil
	if focus ~= nil and not (focus.live and focus.unit ~= nil and focus.loc ~= nil and focus.alive) then focus = nil end
	local sit = alive and (ctx.sit or "idle") or "dead"
	local nearFoe = Spells.FoesAt(ctx, here, 900)[1]
	local info = { kind = kind, row = row, idx = r.idx, here = here, P = P, s = P.perfect and 1 or (P.s or 0.5), st = st, rec = r,
		decl = H and H.units and (function()
			local name = unit:GetUnitName()
			for pat, d in pairs(H.units) do if name:find(pat, 1, true) and type(d) == "table" then return d.spells end end
			return nil
		end)() or nil,
		sit = sit, focus = focus, ownerDead = not alive, leash = row.leash or 1300,
		fighting = alive and (COMBAT[sit] == true or (nearFoe ~= nil and sit ~= "retreat" and F ~= nil and not F.shouldLeave)),
		farming = sit == "farm" or sit == "push" or sit == "lane" }
	info.skill = info.s
	if info.focus == nil and info.fighting and nearFoe ~= nil then info.focus = nearFoe end
	-- 1. a queued one-off order from the hero module
	local o = nil
	if q ~= nil then
		if t < q.till and t >= q.till - 60 then o = q.o else st.queue[unit] = nil end
	end
	-- 2. the job, the hero module's own order, the unit's spells, the kind's logic
	if o == nil then
		local want = chooseJob(ctx, unit, info, H)
		info.want = want
		if want == "split" then
			info.job = (r.job ~= nil and r.job.kind ~= "scout") and r.job or M.SplitJob(ctx, st, unit, info)
			if info.job == nil then want = "farm" end
		elseif want == "scout" then
			info.job = (r.job ~= nil and r.job.kind == "scout") and r.job or M.ScoutJob(ctx, st, unit, info)
			if info.job == nil then want = "follow" end
		end
		info.want = want
		if H ~= nil and H.Minion ~= nil and want ~= "split" and want ~= "scout" and alive then
			local okM, ho = pcall(H.Minion, ctx, unit, info)
			if okM and ho == false then return end
			if okM and type(ho) == "table" and ho.kind ~= nil then o = ho end
			if not okM then st.errors = (st.errors or 0) + 1 st.lastError = tostring(ho) end
		end
		if o == nil and want ~= "amove" and alive then o = Spells.Pick(ctx, unit, info) end
		if o == nil and SPECIAL[kind] ~= nil and alive and (want ~= "amove" or kind == "ward") then o = SPECIAL[kind](ctx, unit, info) end
		if o == nil then
			local f = Behave[want] or Behave.follow
			if alive or want == "retreat" or want == "split" then o = f(ctx, unit, info) end
		end
		if o ~= nil and want == "split" and r.job ~= nil and r.job.abandon ~= nil then
			r.abandoned = r.abandoned or {}
			r.abandoned[r.job.key] = r.job.abandon
			st.claims[r.job.key] = nil
			r.job = nil
		end
	end
	if o == nil then return end
	r.want = info.want
	Ctl.Issue(owner, st, unit, r, o, P, t)
end

-- ------------------------------------------------------------------------------------------- hero-like units
-- Is this bot a hero-like unit of another player's hero (Spirit Bear, Tempest Double, a Meepo clone)?
-- Returns kind, owner handle, or nil.
function M.SubOf(bot)
	return sub().Of(bot)
end
function M.SubThink(bot)
	return sub().Think(bot)
end

return M
