-- KuroLadder engine: playing a hero from data. For every castable spell the spec (tags, effect, behaviour; from
-- kl/data/abilities.lua, the built-in table, the hero module's H.spells, or the live ability when nothing else
-- knows it) decides which situations it is for; this file turns that into one order per frame.
-- A hero module's `use` table for a spell overrides the defaults below:
--   use = { fight = true | { minHeroes = n, orKill = true }, harass = { minMana = 0.5 } | false,
--           lasthit = { minKills = 1 } | false, farm = { minUnits = 3, minMana = 0.4 } | false,
--           escape = true, save = true, chaser = true, buff = true }
local U = require(GetScriptDirectory() .. "/kl/util")
local Rating = require(GetScriptDirectory() .. "/kl/rating")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local M = {}
local max, min = math.max, math.min

local DISABLE = { "stun", "hex", "root", "sleep", "taunt", "fear", "silence" }

-- The situations a spell is for, from its spec.
local function uses(spec)
	if spec.useDone then return spec.use end
	local use = spec.use or {}
	local t, e = spec.tagset or {}, spec.effect or {}
	local function def(k, v) if use[k] == nil then use[k] = v end end
	local disable = false
	for _, d in ipairs(DISABLE) do if e[d] ~= nil or t[d] then disable = true end end
	spec.isDisable = disable and (e.stun ~= nil or e.hex ~= nil or e.root ~= nil or e.sleep ~= nil or e.taunt ~= nil or e.fear ~= nil
		or t.stun or t.hex or t.root)
	local dmg = spec.damage ~= nil or spec.dps ~= nil or t.nuke or t.dot
	local team = spec.team or "enemy"
	if team == "enemy" or team == "both" then
		if disable or dmg or t.debuff or t.slow or e.slow ~= nil then def("fight", true) end
		if disable or e.slow ~= nil or t.slow then def("chaser", true) end
		if dmg and not spec.ult then
			def("harass", { minMana = 0.55 })
			if spec.flags and spec.flags.aoe or t.aoe or spec.behavior == "none" or t.farm or t.wave then def("farm", { minUnits = 3, minMana = 0.45 }) end
		end
		if use.fight == nil and not (t.escape or t.save or t.heal or t.buff or t.summon) then def("fight", true) end      -- unknown enemy spell: a fight spell
	end
	if t.escape or e.blink ~= nil or e.invis ~= nil then def("escape", true) end
	if t.save or t.heal or e.heal ~= nil or e.shield ~= nil then def("save", true) end
	if t.steroid or t.buff or e.haste ~= nil or e.immune ~= nil then def("buff", true) end
	if team == "self" and next(use) == nil and spec.behavior == "none" then def("buff", true) end
	spec.use, spec.useDone = use, true
	return use
end
M.Uses = uses

-- castable spells this frame: { {name, ab, spec, use} ... } (names re-read every 2 s)
local function kit(ctx)
	local m = ctx.mem
	if m.kitNames == nil or U.every(m, "kit", 2.0) then
		local names = {}
		for slot = 0, 5 do
			local ab = ctx.bot:GetAbilityInSlot(slot)
			if ab ~= nil and not ab:IsPassive() and not ab:IsHidden() and not ab:IsTalent() then names[#names + 1] = ab:GetName() end
		end
		m.kitNames = names
	end
	local out = {}
	local reserve = 0
	if ctx.hero and ctx.hero.Reserve then
		local okR, r = pcall(ctx.hero.Reserve, ctx)
		if okR and type(r) == "number" then reserve = r end
	end
	for i = 1, #m.kitNames do
		local name = m.kitNames[i]
		local ab = Cast.Ready(ctx, name)
		if ab ~= nil and reserve > 0 and ctx.me.mana - ab:GetManaCost() < reserve then ab = nil end
		if ab ~= nil then
			local spec = Cast.Spec(ctx, name)
			if spec.ult == nil then spec.ult = ab:IsUltimate() end
			if spec.behavior ~= "passive" and not spec.manual then
				out[#out + 1] = { name = name, ab = ab, spec = spec, use = uses(spec) }
			end
		end
	end
	return out
end
M.Kit = kit

-- How the order is issued for this spec on a target (hero record or unit) or on a group.
local function aimAt(ctx, k, target)
	local spec = k.spec
	local o = { ability = k.name }
	if spec.behavior == "target" then
		o.on, o.target = "target", target
	elseif spec.behavior == "point" then
		o.on, o.target = "point", target
		if spec.aim == "cone" or spec.aim == "line" then o.clamp = true end
		o.aim = "lead"
	elseif spec.behavior == "toggle" then
		o.on = "toggle"
	else
		o.on = "self"
		-- a no-target spell only counts when the target is inside its radius
		local r = Cast.Radius(ctx, k.name)
		local p = Cast.LocOf(target)
		if r > 0 and p ~= nil and U.dist(ctx.me.loc, p) > r - 20 then return nil end
	end
	return o
end

local function inCast(ctx, k, target, pad)
	if k.spec.behavior == "none" or k.spec.behavior == "toggle" then
		local r = Cast.Radius(ctx, k.name)
		if r <= 0 then r = max(250, ctx.me.range + 100) end
		local p = Cast.LocOf(target)
		return p ~= nil and U.dist(ctx.me.loc, p) <= r - 20
	end
	return Cast.InRange(ctx, k.name, target, pad)
end

function M.Think(ctx, sit)
	local K = kit(ctx)
	if #K == 0 then return nil end
	local me, P, F = ctx.me, ctx.P, ctx.fight

	if sit == "fight" or sit == "retreat" then
		-- an ally who dies without help
		local a = Fight.Save(ctx)
		if a ~= nil then
			for _, k in ipairs(K) do
				if k.use.save and (k.spec.team == "ally" or k.spec.team == "both") and k.spec.behavior == "target" and Cast.InRange(ctx, k.name, a.unit, 100) then
					return { ability = k.name, on = "target", target = a.unit, why = "save", prio = 0.9 }
				end
			end
		end
	end

	if sit == "retreat" then
		local n, near, nd = 0, nil, nil
		for _, v in ipairs(ctx.foes) do
			if v.live and v.loc then
				local d = U.dist(me.loc, v.loc)
				n = n + 1
				if nd == nil or d < nd then near, nd = v, d end
			end
		end
		if near == nil then return nil end
		for _, k in ipairs(K) do
			if k.use.escape and nd < 900 then
				if k.spec.behavior == "point" and ctx.safe ~= nil then
					return { ability = k.name, on = "point", loc = U.toward(me.loc, ctx.safe, max(300, Cast.Range(ctx, k.name) - 20)), why = "escape", prio = 0.9 }
				elseif k.spec.behavior ~= "target" then
					return { ability = k.name, on = "self", why = "escape", prio = 0.9 }
				end
			end
		end
		for _, k in ipairs(K) do
			if k.use.chaser and nd < 600 and not near.stunned and not (near.immune and not k.spec.pierce) and inCast(ctx, k, near, 0) then
				local o = aimAt(ctx, k, near)
				if o ~= nil then o.why, o.prio, o.walk = "stop chaser", 0.85, false return o end
			end
		end
		for _, k in ipairs(K) do
			if k.use.save and (k.spec.team == "self" or k.spec.behavior == "none") and me.hpPct < 0.5 then
				return { ability = k.name, on = "self", why = "self save", prio = 0.8 }
			end
		end
		return nil
	end

	if sit == "fight" then
		local v = F.target
		if v == nil or v.unit == nil then return nil end
		local d = U.dist(me.loc, v.loc)
		local commit = F.shouldFight or F.targetWhy == "kill"
		if not commit then return nil end
		-- 1. lock the target down (not on top of another disable)
		for _, k in ipairs(K) do
			if k.use.fight and k.spec.isDisable and not v.stunned and not (v.immune and not k.spec.pierce) then
				if not (k.spec.ult and F.them.n < 1.5 and F.targetWhy ~= "kill" and (F.ttk[v.pid] or 9) > 4) then
					local o
					if k.spec.behavior == "point" and (k.spec.flags.aoe or Cast.Radius(ctx, k.name) > 0) then
						local loc, cnt = Cast.BestAoE(ctx, Cast.Units(ctx, "enemy_heroes", Cast.Range(ctx, k.name) + Cast.Radius(ctx, k.name)), max(150, Cast.Radius(ctx, k.name)), Cast.Range(ctx, k.name))
						if loc ~= nil and cnt >= 1 then o = { ability = k.name, on = "point", loc = loc, aim = "aoe" } end
					else
						o = aimAt(ctx, k, v)
					end
					if o ~= nil then o.why, o.prio = "disable " .. (F.targetWhy or ""), 0.8 return o end
				end
			end
		end
		-- 2. steroids at the start
		for _, k in ipairs(K) do
			if k.use.buff and (k.spec.team == "self" or k.spec.team == "ally" or k.spec.behavior == "none") and d < me.range + 500 then
				if k.spec.behavior == "target" then return { ability = k.name, on = "target", target = ctx.bot, why = "buff", prio = 0.6 } end
				return { ability = k.name, on = "self", why = "buff", prio = 0.6 }
			end
		end
		-- 3. damage: AoE where it hits most, single target on the focus; the ultimate needs a reason
		for _, k in ipairs(K) do
			if k.use.fight and not k.spec.isDisable and not (v.immune and not k.spec.pierce and (k.spec.dmgType or "magical") == "magical") then
				local uf = type(k.use.fight) == "table" and k.use.fight or {}
				local need = uf.minHeroes or (k.spec.ult and 2 or 1)
				local kill = Cast.Killable(ctx, k.name, v)
				local o, cnt
				if k.spec.behavior == "point" and (k.spec.flags.aoe or Cast.Radius(ctx, k.name) > 0) and k.spec.aim == nil then
					local r = max(150, Cast.Radius(ctx, k.name))
					local loc
					loc, cnt = Cast.BestAoE(ctx, Cast.Units(ctx, "enemy_heroes", Cast.Range(ctx, k.name) + r), r, Cast.Range(ctx, k.name))
					if loc ~= nil then o = { ability = k.name, on = "point", loc = loc, aim = "aoe" } end
				else
					o = aimAt(ctx, k, v)
					cnt = 1
					if o ~= nil and k.spec.behavior == "none" then
						cnt = #Cast.Units(ctx, "enemy_heroes", max(150, Cast.Radius(ctx, k.name)))
					end
				end
				if o ~= nil and ((cnt or 0) >= need or (kill and uf.orKill ~= false and (not k.spec.ult or (F.ttk[v.pid] or 0) > 1.5))) then
					o.why, o.prio = kill and "kill" or "damage", kill and 0.8 or 0.6
					return o
				end
			end
		end
		return nil
	end

	if sit == "lane" then
		if me.manaPct < 0.25 then return nil end
		-- harass: a cheap nuke on a hero in range, as the bot's mana and its nerve allow
		for _, k in ipairs(K) do
			local h = k.use.harass
			if h and not k.spec.ult then
				local minMana = type(h) == "table" and h.minMana or 0.55
				if me.manaPct >= minMana and Rating.Roll(ctx.bot, "har" .. k.name, 0.35 + 0.5 * P.s, 6) then
					for _, v in ipairs(ctx.foes) do
						if v.live and v.unit and not v.immune and inCast(ctx, k, v, 0) and ctx.danger < 0.9 then
							local o = aimAt(ctx, k, v)
							if o ~= nil then o.why, o.prio, o.walk = "harass", 0.5, false return o end
						end
					end
				end
			end
		end
		return nil
	end

	if sit == "farm" or sit == "push" then
		if #ctx.foes > 0 then return nil end
		for _, k in ipairs(K) do
			local f = k.use.farm
			if f and not k.spec.ult then
				local minUnits = type(f) == "table" and f.minUnits or 3
				local minMana = type(f) == "table" and f.minMana or 0.45
				if me.manaPct >= minMana then
					local r = max(200, Cast.Radius(ctx, k.name))
					local range = k.spec.behavior == "none" and 0 or Cast.Range(ctx, k.name)
					local units = Cast.Units(ctx, "enemy_creeps", range + r)
					for _, nu in ipairs(Cast.Units(ctx, "neutrals", range + r)) do units[#units + 1] = nu end
					if #units >= minUnits then
						if k.spec.behavior == "point" then
							local loc, cnt = Cast.BestAoE(ctx, units, r, range)
							if loc ~= nil and cnt >= minUnits then return { ability = k.name, on = "point", loc = loc, why = "clear " .. cnt, prio = 0.4 } end
						elseif k.spec.behavior == "none" then
							local cnt = #Cast.Units(ctx, "enemy_creeps", r) + #Cast.Units(ctx, "neutrals", r)
							if cnt >= minUnits then return { ability = k.name, on = "self", why = "clear " .. cnt, prio = 0.4 } end
						elseif k.spec.behavior == "target" and (k.spec.flags.aoe or k.spec.tagset.aoe) then
							return { ability = k.name, on = "target", target = units[1], why = "clear", prio = 0.4 }
						end
					end
				end
			end
		end
	end
	return nil
end

return M
