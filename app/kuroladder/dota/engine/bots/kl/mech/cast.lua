-- KuroLadder engine: casting. Orders from the hero layer and the item layer go through here: the spell's spec
-- (data tables over the live API), range and walk-in, cast point (nothing else is ordered until it has passed),
-- channels, placing AoEs, leading a moving target, and running combos step by step. The rating is applied here:
-- reaction time before a new cast, aim error on ground targets, the gap between combo steps, a fumbled step.
local U = require(GetScriptDirectory() .. "/kl/util")
local Rating = require(GetScriptDirectory() .. "/kl/rating")
local M = {}
local max, min, floor = math.max, math.min, math.floor

local function opt(path)
	local ok, d = pcall(require, GetScriptDirectory() .. path)
	return (ok and type(d) == "table") and d or {}
end
local Data = opt("/kl/data/abilities")
local Items = opt("/kl/data/items")
local Builtin = opt("/kl/data/builtin")
M.Data, M.ItemData, M.Builtin = Data, Items, Builtin

local function bit(v, flag) return floor((v or 0) / flag) % 2 == 1 end
local B_PASSIVE, B_NOTARGET, B_UNIT, B_POINT, B_AOE, B_CHANNEL, B_TOGGLE = 2, 4, 8, 16, 32, 128, 512

local function lvl(row, n)
	if type(row) == "table" then
		if #row == 0 then return nil end
		return row[max(1, min(n, #row))]
	end
	return row
end
M.AtLevel = lvl

-- ------------------------------------------------------------------------------------------- handles
local ITEM_SLOTS = { 0, 1, 2, 3, 4, 5, 15, 16 }
function M.Handle(ctx, name)
	if type(name) ~= "string" then return name end
	local bot = ctx.bot
	if name:sub(1, 5) == "item_" then
		for i = 1, #ITEM_SLOTS do
			local it = bot:GetItemInSlot(ITEM_SLOTS[i])
			if it ~= nil and it:GetName() == name then return it end
		end
		return nil
	end
	return bot:GetAbilityByName(name)
end
function M.Level(ctx, name)
	local ab = M.Handle(ctx, name)
	if ab == nil then return 0 end
	return ab:GetLevel()
end
-- trained, shown, off cooldown, mana there, and the bot able to cast (not silenced for spells, not muted-by-hex)
function M.Ready(ctx, name)
	local ab = M.Handle(ctx, name)
	if ab == nil then return nil end
	local isItem = type(name) == "string" and name:sub(1, 5) == "item_"
	if not isItem then
		if ab:GetLevel() < 1 or ab:IsHidden() or ab:IsPassive() then return nil end
		if ctx.me.silenced then return nil end
	end
	if ctx.me.stunned or ctx.me.hexed then return nil end
	if not ab:IsFullyCastable() then return nil end
	return ab
end

-- ------------------------------------------------------------------------------------------- specs
-- The merged spec of an ability: data table row, the built-in row, the hero module's H.spells row on top.
local specCache = {}
function M.Spec(ctx, name)
	local hero = ctx.hero
	local key = (hero and hero.name or "?") .. ":" .. name
	local s = specCache[key]
	if s ~= nil then return s end
	s = {}
	local base = Data[name] or Items[name]
	if base ~= nil then for k, v in pairs(base) do s[k] = v end end
	local bi = Builtin[name]
	if bi ~= nil then for k, v in pairs(bi) do s[k] = v end end
	local hs = hero and hero.spells and hero.spells[name]
	if hs ~= nil then for k, v in pairs(hs) do s[k] = v end end
	s.name = name
	s.effect = s.effect or {}
	s.tagset = {}
	if s.tags ~= nil then for _, tg in ipairs(s.tags) do s.tagset[tg] = true end end
	-- what the tables do not say, the live ability does (behaviour, team, damage type)
	local ab = M.Handle(ctx, name)
	if ab ~= nil then
		if s.behavior == nil then
			local ok, b = pcall(ab.GetBehavior, ab)
			b = ok and b or 0
			if bit(b, B_PASSIVE) then s.behavior = "passive"
			elseif bit(b, B_TOGGLE) then s.behavior = "toggle"
			elseif bit(b, B_UNIT) then s.behavior = "target"
			elseif bit(b, B_POINT) then s.behavior = "point"
			else s.behavior = "none" end
			s.flags = s.flags or {}
			if bit(b, B_CHANNEL) then s.flags.channel = true end
			if bit(b, B_AOE) then s.flags.aoe = true end
		end
		if s.team == nil then
			local ok, tt = pcall(ab.GetTargetTeam, ab)
			if ok and tt == 1 then s.team = "ally" elseif ok and tt == 3 then s.team = "both" else s.team = "enemy" end
		end
		if s.dmgType == nil then
			local ok, dt = pcall(ab.GetDamageType, ab)
			if ok and dt == DAMAGE_TYPE_PHYSICAL then s.dmgType = "physical" elseif ok and dt == DAMAGE_TYPE_PURE then s.dmgType = "pure"
			elseif ok and dt == DAMAGE_TYPE_MAGICAL then s.dmgType = "magical" end
		end
		specCache[key] = s
	end
	s.flags = s.flags or {}
	return s
end
function M.ClearSpecs() specCache = {} end

-- a value at the ability's current level: the live special value first (talents and items change it), then the table
function M.Val(ctx, name, key)
	local ab = M.Handle(ctx, name)
	if ab ~= nil then
		local ok, v = pcall(ab.GetSpecialValueFloat, ab, key)
		if ok and type(v) == "number" and v ~= 0 then return v end
	end
	local s = M.Spec(ctx, name)
	local n = ab and max(1, ab:GetLevel()) or 1
	local row = (s.values and s.values[key]) or s[key]
	return lvl(row, n) or 0
end
function M.Range(ctx, name)
	local ab = M.Handle(ctx, name)
	local s = M.Spec(ctx, name)
	local r = 0
	if ab ~= nil then
		local ok, v = pcall(ab.GetCastRange, ab)
		if ok and type(v) == "number" then r = v end
	end
	if r <= 0 then r = lvl(s.castRange, ab and ab:GetLevel() or 1) or 0 end
	return r
end
function M.Radius(ctx, name)
	local s = M.Spec(ctx, name)
	local ab = M.Handle(ctx, name)
	local r = lvl(s.radius, ab and ab:GetLevel() or 1)
	if r == nil and ab ~= nil then
		local ok, v = pcall(ab.GetAOERadius, ab)
		if ok and type(v) == "number" and v > 0 then r = v end
	end
	return r or 0
end
function M.CastPoint(ctx, name)
	local ab = M.Handle(ctx, name)
	if ab ~= nil then
		local ok, v = pcall(ab.GetCastPoint, ab)
		if ok and type(v) == "number" then return v end
	end
	return lvl(M.Spec(ctx, name).castPoint, 1) or 0.3
end

local function resist(target, raw, kind)
	if kind == "pure" then return raw end
	if U.isRec(target) and target.unit == nil then        -- an E record without a handle
		if kind == "physical" then
			local a = target.armor or 0
			return raw * (1 - 0.06 * a / (1 + 0.06 * math.abs(a)))
		end
		return raw * (1 - (target.magicRes or 0.25))
	end
	local u = U.isRec(target) and target.unit or target
	if u == nil then return raw end
	return u:GetActualIncomingDamage(raw, kind == "physical" and DAMAGE_TYPE_PHYSICAL or DAMAGE_TYPE_MAGICAL)
end
M.Resist = resist
-- expected damage of one cast on target (immediate part + up to 3 s of its damage over time)
function M.Damage(ctx, name, target)
	local ab = M.Handle(ctx, name)
	if ab == nil then return 0 end
	local s = M.Spec(ctx, name)
	local n = max(1, ab:GetLevel())
	local raw = lvl(s.damage, n)
	if raw == nil then
		local ok, v = pcall(ab.GetAbilityDamage, ab)
		raw = (ok and type(v) == "number") and v or 0
	end
	local dps = lvl(s.dps, n)
	if dps ~= nil then raw = raw + dps * min(3, lvl(s.duration, n) or 3) end
	if raw <= 0 then return 0 end
	if target ~= nil and (s.dmgType or "magical") == "magical" then
		local imm = U.isRec(target) and target.immune
		if imm and not s.pierce then return 0 end
	end
	return resist(target, raw, s.dmgType or "magical")
end

-- ------------------------------------------------------------------------------------------- geometry
local function locOf(x)
	if x == nil then return nil end
	if U.isRec(x) then return x.loc end
	return x:GetLocation()
end
local function unitOf(x)
	if x == nil then return nil end
	if U.isRec(x) then return x.unit end
	return x
end
M.LocOf, M.UnitOf = locOf, unitOf

-- where a moving target will be when something with `speed` (0 = instant) lands after `delay` seconds
function M.Lead(ctx, target, speed, delay)
	local u = unitOf(target)
	local p = locOf(target)
	if u == nil or p == nil or not U.seen(u) then return p end
	local t = delay or 0
	if speed ~= nil and speed > 0 then t = t + U.dist(ctx.me.loc, p) / speed end
	local q = u:GetExtrapolatedLocation(t * ctx.P.leadQ)
	if speed ~= nil and speed > 0 then                    -- once more with the travel to the new point
		t = (delay or 0) + U.dist(ctx.me.loc, q) / speed
		q = u:GetExtrapolatedLocation(t * ctx.P.leadQ)
	end
	return q
end

-- best centre for a circle of `radius` over these units, no further than `range` from the bot: loc, count
function M.BestAoE(ctx, units, radius, range)
	local pts, n = {}, 0
	for i = 1, min(#units, 14) do
		local p = locOf(units[i])
		if p ~= nil then n = n + 1 pts[n] = p end
	end
	if n == 0 then return nil, 0 end
	local best, bestN = nil, 0
	local r2 = radius * radius
	local function try(c)
		if range ~= nil and U.dist(ctx.me.loc, c) > range then
			c = U.toward(ctx.me.loc, c, range)
		end
		local k = 0
		for i = 1, n do if U.dist2(pts[i], c) <= r2 then k = k + 1 end end
		if k > bestN then best, bestN = c, k end
	end
	for i = 1, n do
		try(pts[i])
		for j = i + 1, n do
			if U.dist2(pts[i], pts[j]) <= 4 * r2 then try(Vector((pts[i].x + pts[j].x) / 2, (pts[i].y + pts[j].y) / 2, 0)) end
		end
	end
	return best, bestN
end
-- best direction for a line of `width` and `length` from the bot: end point, count
function M.BestLine(ctx, units, width, length)
	local me = ctx.me.loc
	local best, bestN = nil, 0
	for i = 1, min(#units, 14) do
		local p = locOf(units[i])
		if p ~= nil then
			local dx, dy, l = U.dir(me, p)
			if l > 1 and l <= length + width then
				local k = 0
				for j = 1, #units do
					local q = locOf(units[j])
					if q ~= nil then
						local ax, ay = q.x - me.x, q.y - me.y
						local along = ax * dx + ay * dy
						local off = math.abs(ax * dy - ay * dx)
						if along >= 0 and along <= length and off <= width then k = k + 1 end
					end
				end
				if k > bestN then best, bestN = Vector(me.x + dx * length, me.y + dy * length, 0), k end
			end
		end
	end
	return best, bestN
end
function M.InRange(ctx, name, target, pad)
	local p = locOf(target)
	if p == nil then return false end
	local r = M.Range(ctx, name)
	local u = unitOf(target)
	local hull = u and U.hull(u) or 24
	return U.dist(ctx.me.loc, p) <= r + ctx.me.hull + hull + (pad or 0)
end
function M.Killable(ctx, name, target)
	local hp
	if U.isRec(target) then hp = target.hp else hp = target:GetHealth() end
	return hp ~= nil and M.Damage(ctx, name, target) >= hp
end
function M.Units(ctx, what, range)
	local out = {}
	local me = ctx.me.loc
	if what == "enemy_heroes" then
		for _, v in ipairs(ctx.foes) do if v.live and v.loc and U.dist(me, v.loc) <= range then out[#out + 1] = v end end
	elseif what == "ally_heroes" then
		for _, a in ipairs(ctx.allies) do if a.alive and U.dist(me, a.loc) <= range then out[#out + 1] = a end end
	else
		local list = (what == "enemy_creeps" and ctx.creeps.enemy) or (what == "neutrals" and ctx.creeps.neutral) or ctx.creeps.ally
		for i = 1, #list do
			if U.valid(list[i]) and U.dist(me, list[i]:GetLocation()) <= range then out[#out + 1] = list[i] end
		end
	end
	return out
end

-- ------------------------------------------------------------------------------------------- issuing
-- Is the bot inside a cast point or a channel? (No other order may be given.)
function M.Busy(ctx)
	local c = ctx.mem.casting
	local t = GameTime()
	if c ~= nil and t < c.till then return true end
	if ctx.me.channeling then return true end
	-- the game's own word: still turning to, or inside, the cast point of the spell just ordered
	-- (L13 5v5 arena: a cast whose turn took longer than estimated was cut by the lane's next step a second
	-- after `till`.) For three seconds past it the game's word stands.
	if c ~= nil and t < c.till + 3.0 and ctx.me.casting then return true end
	return false
end
function M.Channeling(ctx)
	local c = ctx.mem.casting
	return ctx.me.channeling or (c ~= nil and c.channel and GameTime() < c.till)
end

-- Issue one order. Returns "cast" (issued), "walk" (moving into range), "wait" (reaction time or busy), or nil
-- (cannot be done). The caller treats anything but nil as "this order has the bot this frame".
function M.Issue(ctx, order)
	local bot, P, me = ctx.bot, ctx.P, ctx.me
	local name = type(order.ability) == "string" and order.ability or order.ability:GetName()
	local ab = M.Ready(ctx, name)
	if ab == nil then return nil end
	if M.Busy(ctx) then return "wait" end
	if ctx.swingCommitted then return "wait" end
	local spec = M.Spec(ctx, name)
	local on = order.on
	if on == nil then
		if spec.behavior == "target" then on = "target" elseif spec.behavior == "point" then on = "point"
		elseif spec.behavior == "toggle" then on = "toggle" else on = "self" end
	end
	local t = GameTime()
	local target = unitOf(order.target)
	local loc = order.loc
	if on == "target" then
		if target == nil or not U.seen(target) then return nil end
		loc = target:GetLocation()
	elseif on == "point" then
		if loc == nil and order.target ~= nil then loc = locOf(order.target) end
		if loc == nil then return nil end
		if order.aim == "lead" and order.target ~= nil then
			loc = M.Lead(ctx, order.target, lvl(spec.speed, 1), M.CastPoint(ctx, name) + (lvl(spec.delay, 1) or 0)) or loc
		end
	end
	-- the bot's reaction: a cast it has only just had reason for waits its reaction time
	local key = name .. ":" .. (target and tostring(target:GetPlayerID()) or on)
	local pend = ctx.mem.castPend
	if pend == nil or pend.key ~= key or t - pend.seen > 0.6 then
		pend = { key = key, since = t, seen = t }
		ctx.mem.castPend = pend
	end
	pend.seen = t
	if not order.instant and not Rating.Reacted(bot, "cast" .. key, pend.since) then return "wait" end
	-- range: walk in or give up
	if on == "target" or on == "point" then
		local range = M.Range(ctx, name)
		local d = U.dist(me.loc, loc)
		local hullPad = on == "target" and (me.hull + U.hull(target)) or 0
		if range > 0 and d > range + hullPad then
			if on == "point" and order.clamp then
				loc = U.toward(me.loc, loc, range - 10)
			elseif order.walk == false then
				return nil
			else
				bot:Action_MoveToLocation(U.toward(me.loc, loc, d - range - hullPad + 30))
				ctx.acted = "walk"
				return "walk"
			end
		end
	end
	local turn = (loc ~= nil) and U.turnTime(bot, loc, ctx.turnRate) or 0
	if order.attack then
		-- an attack modifier is a swing: it waits for the attack to be ready and commits like one
		local Attack = require(GetScriptDirectory() .. "/kl/mech/attack")
		if Attack.Cooldown(ctx) > 0.05 or Attack.InBackswing(ctx) then return nil end
		bot:Action_UseAbilityOnEntity(ab, target)
		Attack.Note(ctx, target, "orb")
		ctx.mem.casting = { name = name, at = t, till = t + turn + math.max(me.ap, M.CastPoint(ctx, name)) + 0.05, target = order.target }
		ctx.mem.castPend = nil
		ctx.acted = "cast"
		ctx.stats.casts = ctx.stats.casts + 1
		return "cast"
	end
	if on == "target" then
		bot:Action_UseAbilityOnEntity(ab, target)
	elseif on == "point" then
		-- hands: a ground target lands off by the aim error (more the further it is)
		if (order.aim ~= nil or spec.travel == "linear" or spec.travel == "delay") and P.aimErr > 0 then
			local d = U.dist(me.loc, loc)
			local e = P.aimErr * max(0.25, d / 1000)
			loc = Vector(loc.x + Rating.Noise(bot, "aimx" .. key, 0.5) * e * 0.7, loc.y + Rating.Noise(bot, "aimy" .. key, 0.5) * e * 0.7, 0)
		end
		bot:Action_UseAbilityOnLocation(ab, loc)
	elseif on == "tree" then
		bot:Action_UseAbilityOnTree(ab, order.tree)
	else
		bot:Action_UseAbility(ab)
	end
	local swing = ctx.mem.sw
	if swing ~= nil and swing.target ~= nil and not swing.fired then
		if ctx.mem.try ~= nil then ctx.mem.dropWhy = "cast" end
		swing.target, swing.animAt = nil, nil
	end     -- the cast replaced an attack order not yet begun
	local cp = M.CastPoint(ctx, name)
	local hold = order.hold
	local channel = false
	if hold == nil and spec.flags.channel then
		local okC, ch = pcall(ab.GetChannelTime, ab)
		hold = (okC and type(ch) == "number" and ch > 0) and ch or (lvl(spec.channel, ab:GetLevel()) or 0)
		channel = hold > 0
	end
	ctx.mem.casting = { name = name, at = t, till = t + turn + cp + 0.05 + (hold or 0), channel = channel, target = order.target }
	ctx.mem.castPend = nil
	ctx.mem.lastCast = { name = name, at = t }
	ctx.acted = "cast"
	ctx.stats.casts = ctx.stats.casts + 1
	if order.why and U.knob("kl_trace_cast", 0) == 1 then U.note(bot, "KLC " .. name .. " " .. order.why) end
	return "cast"
end

-- ------------------------------------------------------------------------------------------- combos
local function stepOrder(ctx, step, target)
	local name = step[1]
	local o = { ability = name, why = "combo", instant = true }
	local on = step.on or "target"
	local tl = locOf(target)
	if on == "target" then o.on, o.target = "target", target
	elseif on == "self" then o.on = "self"
	elseif on == "target_loc" then o.on, o.target, o.aim = "point", target, "lead"
	elseif on == "near_target" then
		if tl == nil then return nil end
		o.on, o.loc, o.clamp = "point", U.toward(tl, ctx.me.loc, step.dist or 200), true
	elseif on == "target_dir" then
		if tl == nil then return nil end
		o.on, o.loc, o.clamp = "point", tl, true
	elseif on == "toggle" then o.on = "toggle"
	else o.on = on o.target = target end
	if step.walk ~= nil then o.walk = step.walk end
	return o
end

-- Can every step be cast (mana for all of it)?
function M.ComboReady(ctx, combo)
	if combo.minRating ~= nil and ctx.P.s < combo.minRating then return false end
	local mana = 0
	for _, step in ipairs(combo.steps) do
		local ab = M.Ready(ctx, step[1])
		if ab == nil then
			if not step.optional then return false end
		else
			mana = mana + ab:GetManaCost()
		end
	end
	return mana <= ctx.me.mana
end
function M.StartCombo(ctx, combo, target)
	if ctx.mem.combo ~= nil then return false end
	ctx.mem.combo = { combo = combo, i = 1, target = target, nextAt = GameTime(), startedAt = GameTime() }
	ctx.stats.combos = ctx.stats.combos + 1
	return true
end
-- Runs the combo in progress. Returns true while it has the bot.
function M.RunCombo(ctx)
	local c = ctx.mem.combo
	if c == nil then return false end
	local t = GameTime()
	local tu = unitOf(c.target)
	local alive = (tu ~= nil and U.valid(tu)) or (U.isRec(c.target) and c.target.alive and c.target.loc ~= nil)
	if not alive or t - c.startedAt > 8 or ctx.me.stunned or ctx.me.hexed then ctx.mem.combo = nil return false end
	if M.Busy(ctx) then return true end
	if t < c.nextAt then return true end
	local step = c.combo.steps[c.i]
	if step == nil then
		ctx.mem.combo = nil
		ctx.stats.combosDone = ctx.stats.combosDone + 1
		return false
	end
	if M.Ready(ctx, step[1]) == nil then
		if step.optional then c.i = c.i + 1 return true end
		ctx.mem.combo = nil
		return false
	end
	local o = stepOrder(ctx, step, c.target)
	local res = o and M.Issue(ctx, o)
	if res == "cast" then
		c.i = c.i + 1
		local gap = ctx.P.comboGap + (step.wait or 0)
		if ctx.P.comboDrop > 0 and U.rand(ctx.bot) < ctx.P.comboDrop then gap = gap + 1.0 ctx.stats.fumbles = ctx.stats.fumbles + 1 end
		c.nextAt = t + gap
		return true
	elseif res == "walk" or res == "wait" then
		return true
	end
	ctx.mem.combo = nil
	return false
end

return M
