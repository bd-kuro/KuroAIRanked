-- KuroLadder engine, minion layer: the spells of controlled units (dominated and persuaded creeps, Brewmaster's
-- spirits, Lycan's Hightail, the hawk's dive, the raptor's lob ...). What each spell is for comes from
-- minion/kinds.lua (SpellUse: the hero module's declaration, the built-in table, else the data row); how it is cast
-- (unit target, ground, no target) from the live ability where the API answers.
-- Rating: a weak player forgets his units' spells (kl_minion_spell_lo 0.15 chance a spell is even thought of at
-- 0 MMR, 1 at the top), does not chain disables (casts a stun on a stunned hero) and uses heals late.
-- Only what a player sees: enemy records from the owner's view, and the visible state of enemy units.
local U = require(GetScriptDirectory() .. "/kl/util")
local Rating = require(GetScriptDirectory() .. "/kl/rating")
local Kinds = require(GetScriptDirectory() .. "/kl/minion/kinds")
local Ctl = require(GetScriptDirectory() .. "/kl/minion/control")
local M = {}
local floor = math.floor

local okD, Data = pcall(require, GetScriptDirectory() .. "/kl/data/abilities")
if not okD or type(Data) ~= "table" then Data = {} end
M.Data = Data
local call = Ctl.call
local B_NOTARGET, B_UNIT, B_POINT, B_PASSIVE, B_TOGGLE = 4, 8, 16, 2, 512
local function bit(v, f) return floor((v or 0) / f) % 2 == 1 end
local function lvl(row, n)
	if type(row) ~= "table" then return row end
	if #row == 0 then return nil end
	return row[math.max(1, math.min(n or 1, #row))]
end

-- the unit's abilities that can be cast now: { {name, ab, spec, range, radius, shape} }
function M.Ready(unit, decl)
	local out = {}
	for slot = 0, 8 do
		local ab = call(unit, "GetAbilityInSlot", slot)
		if ab ~= nil then
			local name = call(ab, "GetName")
			if type(name) == "string" then
				local row = Data[name]
				local spec = Kinds.SpellUse(name, row, decl)
				if spec ~= nil and spec.use ~= "skip" and spec.use ~= "manual" and Ctl.Castable(unit, ab) ~= nil then
					local b = call(ab, "GetBehavior")
					local shape = spec.shape
					if type(b) == "number" and b > 0 then
						if bit(b, B_PASSIVE) or bit(b, B_TOGGLE) then shape = nil
						elseif bit(b, B_UNIT) then shape = "target"
						elseif bit(b, B_POINT) then shape = "point"
						elseif bit(b, B_NOTARGET) then shape = "self" end
					end
					if shape ~= nil then
						local n = call(ab, "GetLevel") or 1
						local range = call(ab, "GetCastRange")
						if type(range) ~= "number" or range <= 0 then range = lvl(row and row.castRange, n) or 0 end
						local radius = spec.radius or lvl(row and row.radius, n)
						if radius == nil or radius <= 0 then
							local r2 = call(ab, "GetAOERadius")
							radius = (type(r2) == "number" and r2 > 0) and r2 or 250
						end
						local effect = row and row.effect or {}
						local dur = lvl(effect.stun, n) or lvl(effect.root, n) or lvl(effect.cyclone, n) or lvl(effect.hex, n) or 1
						out[#out + 1] = { name = name, ab = ab, spec = spec, range = range, radius = radius, shape = shape,
							delay = spec.delay or 0, dur = dur, pierce = spec.pierce or (row and row.pierce == true) }
					end
				end
			end
		end
	end
	return out
end

-- Enemy heroes in sight: the owner's own view (on his screen), plus what the team sees now elsewhere (through these
-- very units: a player microing a unit far away looks at it). The team's records are wrapped as live records.
-- Cached per frame on the ctx.
function M.Seen(ctx)
	local t = GameTime()
	local c = rawget(ctx, "klSeen")
	if c ~= nil and c.at == t then return c.list end
	local list, have = {}, {}
	for _, v in pairs(ctx.view or {}) do
		if v.live and v.alive and v.unit ~= nil and v.loc ~= nil then list[#list + 1] = v have[v.pid] = true end
	end
	local W = ctx.W
	for pid, E in pairs(W and W.enemies or {}) do
		if not have[pid] and E.alive and E.visible and E.unit ~= nil and U.seen(E.unit) then
			local loc = E.unit:GetLocation()
			list[#list + 1] = setmetatable({ enemy = true, live = true, loc = loc, unit = E.unit, pid = pid }, { __index = E })
		end
	end
	rawset(ctx, "klSeen", { at = t, list = list })
	return list
end
local function foesAt(ctx, loc, r)
	local out = {}
	for _, v in ipairs(M.Seen(ctx)) do
		if U.dist(v.loc, loc) <= r then out[#out + 1] = v end
	end
	table.sort(out, function(a, b) return U.dist2(a.loc, loc) < U.dist2(b.loc, loc) end)
	return out
end
M.FoesAt = foesAt
local function immune(v) return v.immune == true or (v.unit ~= nil and call(v.unit, "IsMagicImmune") == true) end
local function held(v)
	local u = v.unit
	if u == nil then return v.stunned == true end
	return call(u, "IsStunned") == true or call(u, "IsHexed") == true or call(u, "IsRooted") == true or call(u, "IsNightmared") == true
end
local function channeling(v) return v.unit ~= nil and call(v.unit, "IsChanneling") == true end
M.Held, M.Immune = held, immune

-- the hero records of our side near a place (the owner included), hurt first
local function alliesAt(ctx, loc, r)
	local out = {}
	local W = ctx.W or {}
	for _, a in pairs(W.allies or {}) do
		if a.alive and a.unit ~= nil and a.loc ~= nil and U.dist(a.loc, loc) <= r then out[#out + 1] = a end
	end
	table.sort(out, function(a, b) return (a.hpPct or 1) < (b.hpPct or 1) end)
	return out
end
M.AlliesAt = alliesAt

-- enemy units (creeps, neutrals the owner can see) near a place, for farming spells
local function creepsAt(ctx, loc, r)
	local n = 0
	for _, list in ipairs({ ctx.creeps and ctx.creeps.enemy or {}, ctx.creeps and ctx.creeps.neutral or {} }) do
		for i = 1, #list do
			local c = list[i]
			if U.seen(c) and U.dist(c:GetLocation(), loc) <= r then n = n + 1 end
		end
	end
	return n
end
M.CreepsAt = creepsAt

-- The team's chain of disables on each enemy (per team VM): when the last one we saw land ends.
-- A strong player's next stun goes in as the last ends; a weak one throws it on top.
M.Chain = {}
function M.ChainEnds(pid) return M.Chain[pid] or 0 end
function M.ChainAdd(pid, till)
	if (M.Chain[pid] or 0) < till then M.Chain[pid] = till end
end

-- one order for this unit's spells, or nil. info = { kind, idx, here, P, st, decl, sit, focus (E), fighting }
function M.Pick(ctx, unit, info)
	local here = info.here
	local P = info.P
	local s = (P and P.s) or 0.5
	local st = info.st
	-- does the player think of his unit's spells at all right now (held a few seconds: he forgets, then remembers)
	if not P.perfect then
		local p = U.clamp(U.lerp(U.knob("kl_minion_spell_lo", 0.15), 1, s), 0, 1)
		local r = info.rec
		local t = GameTime()
		if r.spellRollAt == nil or t - r.spellRollAt > 3 or t < r.spellRollAt then
			r.spellRollAt = t
			r.spellOn = Ctl.rand(st) < p
		end
		if not r.spellOn then return nil end
	end
	local list = M.Ready(unit, info.decl)
	if #list == 0 then return nil end
	local t = GameTime()
	local chainSkill = P.perfect or s >= U.knob("kl_minion_chain_from", 0.45)
	local fighting = info.fighting
	local focus = info.focus
	local myHp = 1
	do
		local h, mh = call(unit, "GetHealth"), call(unit, "GetMaxHealth")
		if type(h) == "number" and type(mh) == "number" and mh > 0 then myHp = h / mh end
	end
	for _, sp in ipairs(list) do
		local use, reach = sp.spec.use, math.max(sp.range or 0, 150)
		local o = nil
		if use == "disable" or (use == "save" and sp.spec.alsoDisable and fighting) then
			-- channels first, then the focus, then whoever is nearest; never on one already held (when chaining is known)
			local cands = foesAt(ctx, here, (sp.shape == "self") and sp.radius or reach + 100)
			local best = nil
			for _, v in ipairs(cands) do
				if (sp.pierce or not immune(v)) and (channeling(v) or not chainSkill or (not held(v) and t >= M.ChainEnds(v.pid) - 0.25)) then
					if channeling(v) then best = v break end
					if best == nil or (focus ~= nil and v.pid == focus.pid) then best = v end
				end
			end
			if best ~= nil and (fighting or channeling(best)) then
				if sp.shape == "self" then
					local margin = (sp.delay or 0) > 0 and (best.ms or 300) * sp.delay * 0.5 or 30
					if U.dist(here, best.loc) <= sp.radius - margin then o = { kind = "cast", ability = sp.ab, on = "self" } end
				elseif sp.shape == "point" then
					o = { kind = "cast", ability = sp.ab, on = "point", loc = best.loc }
				else
					o = { kind = "cast", ability = sp.ab, on = "target", target = best }
				end
				if o ~= nil then
					o.why = "disable " .. sp.name
					M.ChainAdd(best.pid, t + (sp.delay or 0) + 0.3 + (sp.dur or 1))
				end
			end
		elseif use == "nuke" or use == "burn" or use == "purge" or use == "disarm" or use == "pull" then
			local v = nil
			if focus ~= nil and focus.live and focus.unit ~= nil and focus.loc ~= nil and U.dist(here, focus.loc) <= reach + 50 then v = focus end
			if v == nil and fighting then v = foesAt(ctx, here, reach + 50)[1] end
			if v ~= nil and not (immune(v) and not sp.pierce) then
				local ok = true
				if use == "burn" then ok = (v.mana or 0) > 100 end
				if use == "disarm" then ok = (v.range or 150) > 0 and (v.dmg or 0) > 40 end
				if use == "purge" then ok = (v.hp or 1) / math.max(1, v.maxHp or 1) < 0.6 or not held(v) end
				if ok and (fighting or use == "nuke") then
					o = { kind = "cast", ability = sp.ab, on = sp.shape == "point" and "point" or (sp.shape == "self" and "self" or "target"),
						target = v, loc = v.loc, why = use .. " " .. sp.name }
				end
			elseif use == "nuke" and sp.spec.farm ~= nil and info.farming and s >= 0.5 and creepsAt(ctx, here, math.max(reach, 400)) >= sp.spec.farm then
				-- farm: on the creep pile (a strong player uses his creeps' nukes on camps)
				local best, bd
				for _, list in ipairs({ ctx.creeps.enemy or {}, ctx.creeps.neutral or {} }) do
					for i = 1, #list do
						local c = list[i]
						if U.seen(c) then
							local d = U.dist(here, c:GetLocation())
							if d <= reach and (bd == nil or d < bd) then best, bd = c, d end
						end
					end
				end
				if best ~= nil then
					o = { kind = "cast", ability = sp.ab, on = sp.shape == "point" and "point" or (sp.shape == "self" and "self" or "target"),
						target = best, loc = best:GetLocation(), why = "farm " .. sp.name }
				end
			end
		elseif use == "aoe" then
			local n = #foesAt(ctx, (sp.shape == "point" and focus ~= nil and focus.loc) or here, sp.radius - 30)
			if sp.shape == "point" then
				if focus ~= nil and focus.live and focus.loc ~= nil and U.dist(here, focus.loc) <= reach and fighting then
					o = { kind = "cast", ability = sp.ab, on = "point", loc = focus.loc, why = "aoe " .. sp.name }
				end
			elseif n >= 1 and fighting then
				o = { kind = "cast", ability = sp.ab, on = "self", why = "aoe " .. sp.name }
			elseif info.farming and s >= 0.5 and creepsAt(ctx, here, sp.radius - 30) >= 3 then
				o = { kind = "cast", ability = sp.ab, on = "self", why = "farm " .. sp.name }
			end
		elseif use == "heal" then
			for _, a in ipairs(alliesAt(ctx, here, reach + 200)) do
				local need = (#foesAt(ctx, a.loc, 900) > 0) and 0.6 or 0.8
				if not P.perfect then need = need - 0.15 * (1 - s) end              -- a weak player heals late
				if (a.hpPct or 1) < need then
					o = { kind = "cast", ability = sp.ab, on = sp.shape == "self" and "self" or "target", target = a.unit, why = "heal " .. (a.name or "") }
					break
				end
			end
		elseif use == "buff" then
			local every = sp.spec.every or 20
			local last = info.rec.buffAt or {}
			info.rec.buffAt = last
			for _, a in ipairs(alliesAt(ctx, here, reach + 200)) do
				local hit = a.unit ~= nil and (call(a.unit, "WasRecentlyDamagedByAnyHero", 2) == true or call(a.unit, "WasRecentlyDamagedByTower", 2) == true)
				if (fighting or hit) and (last[a.pid] == nil or t - last[a.pid] > every) then
					last[a.pid] = t
					o = { kind = "cast", ability = sp.ab, on = sp.shape == "self" and "self" or "target", target = a.unit, why = "buff " .. (a.name or "") }
					break
				end
			end
		elseif use == "save" then
			-- an enemy on a hurt ally: push / hide him (Hurricane, Cyclone, the bear's Roar)
			for _, a in ipairs(alliesAt(ctx, here, reach + 400)) do
				if (a.hpPct or 1) < 0.4 then
					local v = foesAt(ctx, a.loc, 350)[1]
					if v ~= nil and not immune(v) and U.dist(here, v.loc) <= ((sp.shape == "self") and sp.radius or reach + 50) then
						o = { kind = "cast", ability = sp.ab, on = sp.shape == "self" and "self" or "target", target = v, why = "save " .. (a.name or "") }
						break
					end
				end
			end
			if o == nil and sp.shape == "self" and myHp < 0.3 and #foesAt(ctx, here, sp.radius) > 0 then
				o = { kind = "cast", ability = sp.ab, on = "self", why = "save self " .. sp.name }
			end
		elseif use == "summon" then
			if fighting or (info.farming and creepsAt(ctx, here, 600) >= 2) then o = { kind = "cast", ability = sp.ab, on = "self", why = "summon " .. sp.name } end
		elseif use == "escape" then
			if myHp < 0.3 and #foesAt(ctx, here, 900) > 0 then o = { kind = "cast", ability = sp.ab, on = "self", why = "escape " .. sp.name } end
		elseif use == "dispel" then
			-- on enemy illusions and summons (Dispel Magic kills them) or our silenced / rooted heroes
			local n = 0
			local list = Ctl.list("UNIT_LIST_ENEMIES")
			local spot = nil
			if list ~= nil then
				for _, e in ipairs(list) do
					if U.seen(e) and (call(e, "IsIllusion") == true or (call(e, "IsHero") ~= true and call(e, "IsCreep") ~= true and call(e, "IsBuilding") ~= true))
						and U.dist(e:GetLocation(), here) <= reach + sp.radius then
						n = n + 1
						spot = spot or e:GetLocation()
					end
				end
			end
			if n >= 2 and spot ~= nil then
				o = { kind = "cast", ability = sp.ab, on = "point", loc = spot, why = "dispel images" }
			else
				for _, a in ipairs(alliesAt(ctx, here, reach + 200)) do
					if a.unit ~= nil and (call(a.unit, "IsSilenced") == true or call(a.unit, "IsRooted") == true) and fighting then
						o = { kind = "cast", ability = sp.ab, on = "point", loc = a.loc, why = "dispel ally" }
						break
					end
				end
			end
		elseif use == "tower" then
			local tw = ctx.towers and ctx.towers.enemy
			if tw ~= nil and U.seen(tw) and U.dist(tw:GetLocation(), here) <= reach + 100 and #foesAt(ctx, here, 900) == 0 then
				o = { kind = "cast", ability = sp.ab, on = "target", target = tw, why = "tower " .. sp.name }
			end
		end
		if o ~= nil then return o end
	end
	return nil
end

return M
