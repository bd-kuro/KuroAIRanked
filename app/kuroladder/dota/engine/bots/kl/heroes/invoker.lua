-- Invoker (heroes1). Position: 2 (mid).
--
-- Three orbs (Quas Q, Wex W, Exort E; up to 8 levels each), three instances held at a time, Invoke turns the three
-- held instances into one of ten spells (the newest goes in slot D, the one before moves to F). Invoke's cooldown is
-- 7 s minus 0.3 per orb level. Spells (instances in any order):
--   QQQ Cold Snap (unit 1000, repeated freezes when hit)       QQW Ghost Walk (invisible, slows around)
--   QWW Tornado (point, line, lifts 1.2-2.8 s by Quas)         WWW E.M.P. (point, 2.9 s, burns mana, damage)
--   WWE Alacrity (ally, attack speed + damage)                 WEE Chaos Meteor (point, lands 1.3 s, rolls, burns)
--   EEE Sun Strike (global, 1.7 s, pure)                       QEE Forge Spirit (summons)
--   QQE Ice Wall (in front of him, slow)                       QWE Deafening Blast (point, knockback, disarm)
-- The build is read from his orb levels: an Exort Invoker (QE / WE) farms with Forge Spirits and Alacrity, kills
-- with Sun Strike and fights with Meteor + Blast; a Wex Invoker (QW) fights with Tornado + EMP, Cold Snap, and runs
-- with Ghost Walk.
-- What a strong Invoker does here: keeps the two spells he will need next invoked (pre-invoke) so a fight starts with
-- a cast, not three orbs and an Invoke; times the follow-up to the Tornado (EMP to go off as they land, Meteor to
-- land with them, Blast to arrive after the Meteor), Sun Strikes only what will be there in 1.7 s (stunned, rooted,
-- channeling, standing still or walking straight), and holds the right orbs (Exort to hit, Wex to run, Quas to heal).
-- A weak one invokes in the fight (slowly, sometimes the wrong spell), throws Meteor under a Tornado that has just
-- lifted them (it lands before they do), Sun Strikes walking heroes and forgets his orbs.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_invoker"

local Q, W, E, INVOKE = "invoker_quas", "invoker_wex", "invoker_exort", "invoker_invoke"
local SNAP, GHOST, TORNADO, EMP, ALAC, METEOR, SUN, FORGE, WALL, BLAST = "invoker_cold_snap", "invoker_ghost_walk", "invoker_tornado",
	"invoker_emp", "invoker_alacrity", "invoker_chaos_meteor", "invoker_sun_strike", "invoker_forge_spirit", "invoker_ice_wall", "invoker_deafening_blast"
H.RECIPE = {
	[SNAP] = { Q, Q, Q }, [GHOST] = { Q, Q, W }, [TORNADO] = { Q, W, W }, [EMP] = { W, W, W }, [ALAC] = { W, W, E },
	[METEOR] = { W, E, E }, [SUN] = { E, E, E }, [FORGE] = { Q, E, E }, [WALL] = { Q, Q, E }, [BLAST] = { Q, W, E },
}
H.spells = {}
for name in pairs(H.RECIPE) do H.spells[name] = { manual = true } end
H.spells[Q], H.spells[W], H.spells[E], H.spells[INVOKE] = { manual = true }, { manual = true }, { manual = true }, { manual = true }
H.items = { blink = { mode = "both" }, bkb = { minHeroes = 2 } }

-- ------------------------------------------------------------------------------------------- state
local function lv(ctx, orb) return Cast.Level(ctx, orb) end
-- "QE" "WE" "QW" "QWE": the two (or three) orbs he has levelled most
function H.Build(ctx)
	local q, w, e = lv(ctx, Q), lv(ctx, W), lv(ctx, E)
	local lo = math.min(q, w, e)
	if q + w + e >= 15 and lo >= 4 then return "QWE" end
	if lo == q and lo < math.min(w, e) then return "WE" end
	if lo == e then return "QW" end
	if lo == w then return "QE" end
	return "QE"
end

-- the spells in D and F now
local function invoked(ctx)
	local out = {}
	for slot = 3, 4 do
		local ab = ctx.bot:GetAbilityInSlot(slot)
		if ab ~= nil then
			local n = ab:GetName()
			if H.RECIPE[n] then out[#out + 1] = n end
		end
	end
	return out
end
H.Invoked = invoked
local function isInvoked(ctx, name)
	for _, n in ipairs(invoked(ctx)) do if n == name then return true end end
	return false
end
-- off cooldown and mana there, whether invoked or not (the spell keeps its cooldown while it is not on the bar)
local function spellUp(ctx, name)
	local ab = ctx.bot:GetAbilityByName(name)
	if ab == nil then return false end
	local ok, cd = pcall(ab.GetCooldownTimeRemaining, ab)
	if ok and type(cd) == "number" and cd > 0 then return false end
	local okM, mana = pcall(ab.GetManaCost, ab)
	return ctx.me.mana >= ((okM and mana) or 0)
end
H.SpellUp = spellUp
-- can he have `name` ready to cast now or after an invoke?
local function canGet(ctx, name)
	if not spellUp(ctx, name) then return false end
	for _, orb in ipairs(H.RECIPE[name]) do if lv(ctx, orb) < 1 then return false end end
	if isInvoked(ctx, name) then return Cast.Ready(ctx, name) ~= nil end
	return Cast.Ready(ctx, INVOKE) ~= nil
end
H.CanGet = canGet

-- ------------------------------------------------------------------------------------------- the step queue
-- hm.q: orders to give one after the other (orb presses, Invoke, the cast); each waits the bot's combo gap.
local function push(hm, o) hm.q = hm.q or {} hm.q[#hm.q + 1] = o end
local function invokeSteps(ctx, hm, name)
	local recipe = H.RECIPE[name]
	-- a weak Invoker presses a wrong orb now and then (and invokes the wrong spell)
	local r = { recipe[1], recipe[2], recipe[3] }
	if L.Sloppy(ctx, "fumble" .. name, 0.25, 6) then r[2] = (r[2] == Q and E) or Q end
	for i = 1, 3 do push(hm, L.O(r[i], "self", "orb", 0.95, { instant = true })) end
	push(hm, L.O(INVOKE, "self", "invoke " .. name:sub(9), 0.95, { instant = true }))
	hm.orbs = { r[1], r[2], r[3] }
end
local function stepFromQueue(ctx, hm)
	local q = hm.q
	if q == nil or q[1] == nil then return nil end
	local t = GameTime()
	if t > (hm.qTill or 0) then hm.q = nil return nil end
	if t < (hm.qNext or 0) then return nil end
	local o = table.remove(q, 1)
	-- a cast step whose spell did not come up (wrong invoke, mana) is dropped
	if H.RECIPE[o.ability] ~= nil and Cast.Ready(ctx, o.ability) == nil then return stepFromQueue(ctx, hm) end
	hm.qNext = t + ((o.ability == Q or o.ability == W or o.ability == E) and 0.04 or 0.05) + ctx.P.comboGap * 0.5
	if q[1] == nil then hm.q = nil end
	return o
end
-- cast `name` with order fields `o`: now if invoked, else invoke first (queued)
local function get(ctx, name, o)
	local hm = L.Mem(ctx)
	o.ability = name
	if Cast.Ready(ctx, name) ~= nil then return o end
	if not canGet(ctx, name) then return nil end
	hm.q = {}
	invokeSteps(ctx, hm, name)
	o.instant = true
	push(hm, o)
	hm.qTill, hm.qNext = GameTime() + 2.5, GameTime()
	return stepFromQueue(ctx, hm)
end
H.Get = get

-- ------------------------------------------------------------------------------------------- the Tornado follow-ups
-- after a Tornado on v at distance d: when they land, and when each follow-up must be cast to meet them
local function tornadoPlan(ctx, v)
	local d = L.Dist(ctx, v)
	local speed = Cast.Val(ctx, TORNADO, "travel_speed")
	if speed <= 0 then speed = 1000 end
	local lift = Cast.Val(ctx, TORNADO, "lift_duration")
	if lift <= 0 then lift = 1.5 end
	local t = GameTime()
	local land = t + 0.05 + d / speed + lift
	return { pid = v.pid, spot = v.loc, land = land,
		[EMP] = land - 2.9, [METEOR] = land - Cast.Val(ctx, METEOR, "land_time"), [BLAST] = land - d / 1100 + 0.15, [SUN] = land - 1.7,
		[SNAP] = land }
end

-- ------------------------------------------------------------------------------------------- orbs held
local function stance(ctx, sit)
	local b = H.Build(ctx)
	if sit == "retreat" or sit == "travel" then return W end
	if sit == "heal" or (sit == "idle" and ctx.me.hpPct < 0.7) then return Q end
	if b == "QW" then return (sit == "fight" and W) or Q end
	return E
end

-- would an Invoke now push out (from slot F) a follow-up that is still to be cast?
local function pendingInF(ctx, tp)
	local ab = ctx.bot:GetAbilityInSlot(4)
	local n = ab and ab:GetName()
	return n ~= nil and tp[n] ~= nil and not tp["done" .. n] and n ~= TORNADO and spellUp(ctx, n)
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local t = GameTime()
	local step = stepFromQueue(ctx, hm)
	if step ~= nil then return step end
	local b = H.Build(ctx)
	local foes = L.Foes(ctx, 1600)

	-- 1. the Tornado's follow-ups, each at its moment
	local tp = hm.tornado
	if tp ~= nil and t < tp.land + 1.0 then
		local v = nil
		for _, f in ipairs(foes) do if f.pid == tp.pid then v = f end end
		for _, name in ipairs({ EMP, METEOR, BLAST, SNAP }) do
			if not tp["done" .. name] and canGet(ctx, name) and (name ~= SNAP or v ~= nil) then
				local at = tp[name]
				local early = not L.Knows(ctx, "tornadotime", 0.5)        -- casts at once, under the Tornado
				if early or t >= at - 0.05 then
					tp["done" .. name] = true
					local o
					if name == SNAP then o = { on = "target", target = v.unit, why = "tornado snap" }
					else o = { on = "point", loc = tp.spot, why = "tornado " .. name:sub(9) } end
					o.prio = 0.85
					local r = get(ctx, name, o)
					if r ~= nil then return r end
				elseif not isInvoked(ctx, name) and L.Knows(ctx, "preinv", 0.55) and Cast.Ready(ctx, INVOKE) and at - t > 0.5
					and not pendingInF(ctx, tp) then
					-- invoke it while they are in the air
					hm.q, hm.qTill, hm.qNext = {}, t + 2, t
					invokeSteps(ctx, hm, name)
					return stepFromQueue(ctx, hm)
				end
			end
		end
	elseif tp ~= nil then
		hm.tornado = nil
	end

	-- 2. Sun Strike: what will still be there in 1.7 s (anywhere the bot can see)
	if (sit ~= "retreat") and lv(ctx, E) >= 1 and canGet(ctx, SUN) then
		local dmg = Cast.Val(ctx, SUN, "damage")
		for _, v in pairs(ctx.view or {}) do
			if v.alive and v.visible and v.loc ~= nil and t - (v.at or t) < 1 then
				local held = L.Disabled(v) or L.Rooted(v) or L.Channeling(v) or (v.tpAt ~= nil and t - v.tpAt < 2)
				local still = held or L.Steady(v) > 0.9
				if (still or L.Sloppy(ctx, "sswalk", 0.6, 6)) and L.Kills(ctx, "ss" .. v.pid, dmg, v, 1.8) then
					local o = get(ctx, SUN, { on = "point", target = v, aim = still and "lead" or nil, loc = v.loc, why = "sun strike kill", prio = 0.8 })
					if o ~= nil then return o end
				end
			end
		end
	end

	-- 3. running
	if sit == "retreat" then
		local near = foes[1]
		if near ~= nil and L.Dist(ctx, near) < 800 then
			if canGet(ctx, GHOST) and me.lastHitByHero > 0.3 and (L.Dist(ctx, near) > 350 or isInvoked(ctx, GHOST)) then
				local o = get(ctx, GHOST, { on = "self", why = "ghost walk", prio = 0.9 })
				if o then return o end
			end
			if canGet(ctx, TORNADO) and not L.Disabled(near) then
				local o = get(ctx, TORNADO, { on = "point", target = near, aim = "lead", why = "tornado chaser", prio = 0.88, walk = false })
				if o then return o end
			end
			if canGet(ctx, SNAP) and Cast.InRange(ctx, SNAP, near, 0) then
				local o = get(ctx, SNAP, { on = "target", target = near.unit, why = "snap chaser", prio = 0.86, walk = false })
				if o then return o end
			end
		end
		return H.Orbs(ctx, sit)
	end

	-- 4. a channel to break
	for _, v in ipairs(foes) do
		if L.Channeling(v) and not L.Immune(v) then
			if canGet(ctx, SNAP) and Cast.InRange(ctx, SNAP, v, 0) then
				local o = get(ctx, SNAP, { on = "target", target = v.unit, why = "snap channel", prio = 0.9 })
				if o then return o end
			end
			if canGet(ctx, TORNADO) and L.Dist(ctx, v) < 1600 then
				local o = get(ctx, TORNADO, { on = "point", target = v, aim = "lead", why = "tornado channel", prio = 0.9 })
				if o then return o end
			end
		end
	end

	-- 5. the fight
	if sit == "fight" and (F.shouldFight or F.targetWhy == "kill") and #foes > 0 then
		local v = F.target
		if v ~= nil and v.unit ~= nil and not L.Immune(v) then
			-- Tornado opens (a Wex Invoker, or anyone with Tornado and a follow-up up)
			if (b == "QW" or b == "QWE" or b == "WE") and canGet(ctx, TORNADO) and L.Dist(ctx, v) > 400 and not L.Disabled(v)
				and (canGet(ctx, EMP) or canGet(ctx, METEOR) or canGet(ctx, BLAST)) then
				local o = get(ctx, TORNADO, { on = "point", target = v, aim = "lead", why = "tornado open", prio = 0.82 })
				if o ~= nil then
					hm.tornado = tornadoPlan(ctx, v)
					return o
				end
			end
			-- Cold Snap: the lock on the focus while the team hits it
			if canGet(ctx, SNAP) and Cast.InRange(ctx, SNAP, v, 150) then
				local o = get(ctx, SNAP, { on = "target", target = v.unit, why = "snap focus", prio = 0.75 })
				if o then return o end
			end
			-- Forge Spirits at the start (Exort)
			if b ~= "QW" and canGet(ctx, FORGE) and L.Dist(ctx, v) < 900 then
				local o = get(ctx, FORGE, { on = "self", why = "forge fight", prio = 0.6 })
				if o then return o end
			end
			-- Meteor on a held hero or the clump, Blast on the clump / right-clickers
			local r = Cast.Val(ctx, METEOR, "area_of_effect")
			local loc, n = Cast.BestAoE(ctx, L.Foes(ctx, 1000), (r > 0 and r or 275), 700)
			if canGet(ctx, METEOR) and loc ~= nil and (n >= 2 or L.Disabled(v) or L.Rooted(v)) then
				local o = get(ctx, METEOR, { on = "point", loc = (n >= 2 and loc) or v.loc, why = "meteor " .. n, prio = 0.75 })
				if o then return o end
			end
			if canGet(ctx, BLAST) and L.Dist(ctx, v) < 900 and (n or 0) >= 2 then
				local o = get(ctx, BLAST, { on = "point", target = v, aim = "lead", why = "blast", prio = 0.7 })
				if o then return o end
			end
			if canGet(ctx, ALAC) and b ~= "QW" then
				local o = get(ctx, ALAC, { on = "target", target = ctx.bot, why = "alacrity", prio = 0.55 })
				if o then return o end
			end
			if canGet(ctx, EMP) and (v.mana or 0) > 200 and L.Dist(ctx, v) < 900 then
				local o = get(ctx, EMP, { on = "point", target = v, aim = "lead", why = "emp", prio = 0.6 })
				if o then return o end
			end
		end
		return H.Orbs(ctx, sit)
	end

	-- 6. lane / farm: Forge Spirits and Alacrity for an Exort Invoker; Cold Snap harass for a Quas one
	if (sit == "farm" or sit == "push") and #foes == 0 and b ~= "QW" then
		local units = #ctx.creeps.enemy + #(ctx.creeps.neutral or {})
		if units >= 3 and canGet(ctx, FORGE) and me.manaPct > 0.35 then
			local o = get(ctx, FORGE, { on = "self", why = "forge farm", prio = 0.4 })
			if o then return o end
		end
		if units >= 3 and canGet(ctx, ALAC) and me.manaPct > 0.5 and L.Knows(ctx, "alacfarm", 0.4) then
			local o = get(ctx, ALAC, { on = "target", target = ctx.bot, why = "alacrity farm", prio = 0.35 })
			if o then return o end
		end
	end
	if sit == "lane" and #foes > 0 and me.manaPct > 0.6 and lv(ctx, Q) >= 2 then
		local v = L.Weakest(foes)
		if v ~= nil and isInvoked(ctx, SNAP) and Cast.Ready(ctx, SNAP) and Cast.InRange(ctx, SNAP, v, 0) and ctx.danger < 0.8 then
			return L.O(SNAP, "target", "snap harass", 0.5, { target = v.unit, walk = false })
		end
	end
	return H.PreInvoke(ctx, sit) or H.Orbs(ctx, sit)
end

-- hold the orbs the moment wants (one orb at a time, at most every 0.8 s)
function H.Orbs(ctx, sit)
	local hm = L.Mem(ctx)
	if L.Sloppy(ctx, "orbs", 0.8, 20) then return nil end
	local want = stance(ctx, sit)
	if lv(ctx, want) < 1 then return nil end
	hm.orbs = hm.orbs or {}
	local n = 0
	for _, o in ipairs(hm.orbs) do if o == want then n = n + 1 end end
	if n >= 3 or not U.every(ctx.mem, "invorb", 0.8) then return nil end
	table.insert(hm.orbs, want)
	if #hm.orbs > 3 then table.remove(hm.orbs, 1) end
	return L.O(want, "self", "orb " .. want:sub(9), 0.2, { instant = true })
end

-- out of fights: the two spells the build will want first, invoked ahead
H.PRE = { QE = { SUN, SNAP }, WE = { SUN, METEOR }, QW = { TORNADO, SNAP }, QWE = { TORNADO, METEOR } }
H.PRE_LATE = { QE = { METEOR, SUN }, WE = { METEOR, BLAST }, QW = { TORNADO, EMP }, QWE = { METEOR, BLAST } }
function H.PreInvoke(ctx, sit)
	if #ctx.foes > 0 or sit == "fight" or sit == "retreat" then return nil end
	if not L.Knows(ctx, "preinvoke", 0.5) then return nil end
	if Cast.Ready(ctx, INVOKE) == nil or not U.every(ctx.mem, "preinv", 3) then return nil end
	local b = H.Build(ctx)
	local want = (ctx.me.level >= 16 and H.PRE_LATE[b]) or H.PRE[b]
	local hasA, hasB = isInvoked(ctx, want[1]), isInvoked(ctx, want[2])
	if hasA and hasB then return nil end
	-- the second first, then the first (so the first ends up in D and the second in F)
	local name = ((not hasA) and hasB) and want[1] or want[2]
	for _, orb in ipairs(H.RECIPE[name]) do if lv(ctx, orb) < 1 then return nil end end
	local hm = L.Mem(ctx)
	hm.q, hm.qTill, hm.qNext = {}, GameTime() + 2, GameTime()
	invokeSteps(ctx, hm, name)
	return stepFromQueue(ctx, hm)
end

-- Lane: a 600-range mid with Exort damage: trades and keeps the wave his.
function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, H.Build(ctx) == "QW" and 0.3 or 0.45)
	return plan
end
return H
