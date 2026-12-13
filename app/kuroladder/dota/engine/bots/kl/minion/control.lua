-- KuroLadder engine, minion layer: the hands. Turns a minion order into the unit's own Action_* call, with the
-- owner's rating on it, the way a player's hands limit his micro:
--   * a unit is looked at every `think` seconds (1.4 s at 0 MMR, 0.15 s at the top, with a spread);
--   * a NEW order (another target, another place, a spell) waits for the owner's reaction time first;
--   * all of one hero's units share one orders-per-minute budget (kl_minion_apm_share of the hero's APM);
--   * nothing new while the owner is in an attention lapse;
--   * nothing is re-ordered inside a unit's cast point or channel, and the same order is not spammed;
--   * a unit that does not answer orders (moves nowhere, attacks nothing after several orders: the old base found
--     Visage's familiars broken this way in 7.37) is marked uncontrolled and left to the game's own AI.
-- Order: { kind = "attack" | "amove" | "move" | "cast" | "hold", target = unit handle or E record, loc = Vector,
--          ability = name or handle, on = "target" | "point" | "self" | "tree", tree = id, why = "trace text",
--          instant = true (no reaction delay: the continuation of what it is doing) }
local U = require(GetScriptDirectory() .. "/kl/util")
local Rating = require(GetScriptDirectory() .. "/kl/rating")
local M = {}
local max, min, floor, sqrt, log, cos = math.max, math.min, math.floor, math.sqrt, math.log, math.cos

local function index(u, f) return u[f] end
local function call(u, f, ...)
	if u == nil then return nil end
	local okI, fn = pcall(index, u, f)
	if not okI or type(fn) ~= "function" then return nil end
	local ok, v = pcall(fn, u, ...)
	if ok then return v end
	return nil
end
M.call = call

-- a global of the game API that may not exist (an older client, the test arenas): nil instead of an error
local G = _G
function M.const(name)
	local ok, v = pcall(function() return G[name] end)
	if ok then return v end
	return nil
end
-- GetUnitList(<constant name>) or nil when the API cannot answer
function M.list(constName)
	local k, f = M.const(constName), M.const("GetUnitList")
	if k == nil or type(f) ~= "function" then return nil end
	local ok, l = pcall(f, k)
	if ok and type(l) == "table" then return l end
	return nil
end

-- ------------------------------------------------------------------------------------------- randomness
-- The layer's own stream per owner (seeded like the engine's), so minions never shift the hero's own draws.
function M.rand(st)
	st.rs = (st.rs * 16807) % 2147483647
	return (st.rs - 1) / 2147483646
end
function M.gauss(st)
	local a, b = M.rand(st), M.rand(st)
	if a < 1e-9 then a = 1e-9 end
	return sqrt(-2 * log(a)) * cos(6.28318530718 * b)
end

-- Per-owner state of the layer (on the owner's engine memory).
function M.State(owner)
	local m = U.mem(owner)
	local st = m.minion
	if st == nil then
		local C = U.Customize
		local id = (C and tostring(C.KuroLineupId)) or "kl"
		st = { rs = U.hash(id .. ":minion:" .. tostring(call(owner, "GetPlayerID")) .. ":" .. tostring(call(owner, "GetUnitName"))) % 2147483646 + 1,
			orders = {}, units = {}, claims = {}, intents = {}, queue = {}, chain = {}, every = {}, n = 0, issued = 0, skipped = 0 }
		m.minion = st
	end
	return st
end

-- per-unit record
function M.Rec(st, unit)
	local r = st.units[unit]
	if r == nil then
		st.n = st.n + 1
		r = { idx = st.n, born = GameTime() }
		st.units[unit] = r
	end
	return r
end

-- ------------------------------------------------------------------------------------------- the rating gate
local function skill(P) return (P and P.s) or 0.5 end
-- seconds between looks at one unit
function M.ThinkGap(P, st)
	if P.perfect then return U.knob("kl_minion_think_top", 0.15) end
	local base = U.lerp(U.knob("kl_minion_think_lo", 1.4), U.knob("kl_minion_think_hi", 0.15), skill(P))
	return base * (0.75 + 0.5 * M.rand(st))
end
-- how many minion orders a minute the owner's hands allow
function M.Budget(P)
	return max(12, (P.apm or 200) * U.knob("kl_minion_apm_share", 0.5))
end
local function apmFree(st, P, t)
	local q = st.orders
	while #q > 0 and (t - q[1] > 6 or t < q[1]) do table.remove(q, 1) end
	return #q < M.Budget(P) / 10                       -- per 6 s window
end

-- an order's identity: a new identity is a new decision (reaction time), the same one is a continuation
local function sig(o)
	local tg = o.target
	if U.isRec(tg) then tg = tg.unit end
	local s = o.kind .. ":" .. tostring(tg or "") .. ":" .. tostring(o.ability or "")
	if o.loc ~= nil and o.kind ~= "attack" then s = s .. ":" .. floor(o.loc.x / 250) .. "," .. floor(o.loc.y / 250) end
	return s
end
M.Sig = sig

-- Is the unit inside something an order would break? (cast point, channel)
function M.Busy(unit)
	return call(unit, "IsCastingAbility") == true or call(unit, "IsChanneling") == true
end

-- ------------------------------------------------------------------------------------------- answering orders
-- After a move or attack order the unit should move or swing within kl_minion_check (1.5) s. kl_minion_dead_orders
-- (4) unanswered orders in a row: the unit is left to the game (KLM line once).
local function checkAnswer(st, unit, r, t, owner)
	local c = r.check
	if c == nil or t - c.at < U.knob("kl_minion_check", 1.5) then return end
	r.check = nil
	local here = call(unit, "GetLocation")
	local moved = here ~= nil and c.loc ~= nil and U.dist(here, c.loc) > 40
	local hit = call(unit, "GetAttackTarget") ~= nil or (call(unit, "GetLastAttackTime") or -1) > c.at
	local stuck = call(unit, "IsStunned") == true or call(unit, "IsRooted") == true or call(unit, "IsChanneling") == true
	local arrived = c.goal ~= nil and here ~= nil and U.dist(here, c.goal) < 150
	if moved or hit or stuck or arrived then
		r.deaf = 0
		return
	end
	r.deaf = (r.deaf or 0) + 1
	if r.deaf >= U.knob("kl_minion_dead_orders", 4) and not r.uncontrolled then
		r.uncontrolled = true
		st.uncontrolled = (st.uncontrolled or 0) + 1
		U.note(owner, "KLM uncontrolled " .. tostring(call(unit, "GetUnitName")))
	end
end
M.CheckAnswer = checkAnswer

-- ------------------------------------------------------------------------------------------- issuing
local function abilityOf(unit, a)
	if type(a) ~= "string" then return a end
	return call(unit, "GetAbilityByName", a)
end
function M.Castable(unit, a)
	local ab = abilityOf(unit, a)
	if ab == nil then return nil end
	local lv = call(ab, "GetLevel")
	if type(lv) == "number" and lv < 1 then return nil end
	if call(ab, "IsHidden") == true then return nil end
	if call(ab, "IsFullyCastable") ~= true then return nil end
	if call(unit, "IsSilenced") == true or call(unit, "IsStunned") == true or call(unit, "IsHexed") == true then return nil end
	return ab
end

-- Issue now, no gate. Returns true when an Action_* call was made.
function M.Raw(unit, o, P, st)
	local k = o.kind
	if k == "attack" then
		local tg = o.target
		if U.isRec(tg) then tg = tg.unit end
		if tg == nil or not U.seen(tg) then return false end
		if call(unit, "GetAttackTarget") == tg then return true end
		unit:Action_AttackUnit(tg, false)
		return true
	elseif k == "amove" then
		if o.loc == nil then return false end
		unit:Action_AttackMove(o.loc)
		return true
	elseif k == "move" then
		if o.loc == nil then return false end
		unit:Action_MoveToLocation(o.loc)
		return true
	elseif k == "hold" then
		unit:Action_ClearActions(true)
		return true
	elseif k == "cast" then
		local ab = M.Castable(unit, o.ability)
		if ab == nil then return false end
		local on = o.on or "self"
		if on == "target" then
			local tg = o.target
			if U.isRec(tg) then tg = tg.unit end
			if tg == nil or not U.seen(tg) then return false end
			unit:Action_UseAbilityOnEntity(ab, tg)
		elseif on == "point" then
			local loc = o.loc
			if loc == nil and o.target ~= nil then loc = U.isRec(o.target) and o.target.loc or call(o.target, "GetLocation") end
			if loc == nil then return false end
			-- aim error: the owner's, per 1000 units of throw
			if P ~= nil and not P.perfect and (P.aimErr or 0) > 0 and st ~= nil then
				local here = call(unit, "GetLocation")
				local d = here and U.dist(here, loc) or 500
				local e = P.aimErr * d / 1000
				loc = Vector(loc.x + M.gauss(st) * e, loc.y + M.gauss(st) * e, 0)
			end
			unit:Action_UseAbilityOnLocation(ab, loc)
		elseif on == "tree" then
			if o.tree == nil then return false end
			unit:Action_UseAbilityOnTree(ab, o.tree)
		else
			unit:Action_UseAbility(ab)
		end
		return true
	end
	return false
end

-- Through the gate. Returns "issued", "same" (already doing it), "wait" (reaction / budget / lapse / busy) or "fail".
function M.Issue(owner, st, unit, r, o, P, t)
	if r.uncontrolled then return "fail" end
	if M.Busy(unit) then return "wait" end
	local s = sig(o)
	local repeatGap = U.knob("kl_minion_repeat", 1.2)
	if r.sig == s and r.at ~= nil and t - r.at < repeatGap and t >= r.at then return "same" end
	if o.kind == "attack" then
		local tg = o.target
		if U.isRec(tg) then tg = tg.unit end
		if tg ~= nil and call(unit, "GetAttackTarget") == tg then r.sig, r.at = s, t return "same" end
	end
	-- a new decision waits the owner's reaction time (sampled per decision)
	if r.sig ~= s and not o.instant and not P.perfect then
		if r.pend ~= s then
			r.pend = s
			r.pendAt = t
			r.pendWait = max(0.6 * (P.react or 0.3), (P.react or 0.3) * (1 + 0.25 * M.gauss(st)))
		end
		if t - r.pendAt < r.pendWait and t >= r.pendAt then return "wait" end
	end
	if not P.perfect and not apmFree(st, P, t) then st.skipped = st.skipped + 1 return "wait" end
	local ok, done = pcall(M.Raw, unit, o, P, st)
	if not ok then
		st.errors = (st.errors or 0) + 1
		st.lastError = tostring(done)
		return "fail"
	end
	if not done then return "fail" end
	st.orders[#st.orders + 1] = t
	st.issued = st.issued + 1
	r.sig, r.at, r.pend = s, t, nil
	r.last = o
	if o.kind == "move" or o.kind == "amove" or o.kind == "attack" then
		local tg = o.target
		if U.isRec(tg) then tg = tg.unit end
		local goal = o.loc or (tg ~= nil and call(tg, "GetLocation")) or nil
		local here = call(unit, "GetLocation")
		if r.check == nil and here ~= nil and goal ~= nil and U.dist(here, goal) > 200 then
			r.check = { at = t, loc = here, goal = goal }
		end
	end
	if U.knob("kl_trace_minion", 0) == 1 and o.why ~= nil then
		U.note(owner, "KLM " .. tostring(call(unit, "GetUnitName")):gsub("^npc_dota_", "") .. " " .. o.kind .. " " .. o.why)
	end
	return "issued"
end

return M
