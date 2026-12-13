-- KuroLadder engine, minion layer: what a controlled unit does when the hero module does not say. One function per
-- job, chosen in minion/init.lua from the owner's situation, the unit's kind and the owner's rating:
--   amove   (weak players, and anyone not microing) the unit walks with the hero and hits what is near: an a-move
--   fight   hit the owner's focus (heroes first for slows and roots), absorb the hits aimed at a hurt owner
--   retreat run with the owner; a good player's illusions fan out into the fog to fake where he went
--   follow  stay at the hero's side, out of the creep wave in lane
--   farm    hit the creeps the owner farms
--   split   push / farm a lane or camp of its own (images, wolves, spiderlings, eidolons, creeps, clones)
--   scout   stand on a vision spot (wolves are invisible, hawks perch on a tree, familiars and images fly or walk)
-- plus the kind-specific ones: hawk, familiar, sigil, healing ward, attacking wards, brewlings' places.
-- Orders are minion/control.lua orders. Only visible enemies are used; unseen ones only as the owner's guesses.
local U = require(GetScriptDirectory() .. "/kl/util")
local World = require(GetScriptDirectory() .. "/kl/world")
local Spells = require(GetScriptDirectory() .. "/kl/minion/spells")
local Ctl = require(GetScriptDirectory() .. "/kl/minion/control")
local M = {}
local max, min = math.max, math.min
local call = Ctl.call

local function O(kind, why, extra)
	local o = { kind = kind, why = why }
	if extra ~= nil then for k, v in pairs(extra) do o[k] = v end end
	return o
end
M.O = O

local function hpPct(u)
	local h, mh = call(u, "GetHealth"), call(u, "GetMaxHealth")
	if type(h) == "number" and type(mh) == "number" and mh > 0 then return h / mh end
	return 1
end
M.HpPct = hpPct

-- creep (lane or neutral, enemy side) nearest a place within r, from the owner's lists, else the unit's own
local function creepNear(ctx, unit, loc, r)
	local best, bd
	local function scan(list)
		for i = 1, #list do
			local c = list[i]
			if U.seen(c) then
				local d = U.dist(loc, c:GetLocation())
				if d <= r and (bd == nil or d < bd) then best, bd = c, d end
			end
		end
	end
	scan(ctx.creeps and ctx.creeps.enemy or {})
	scan(ctx.creeps and ctx.creeps.neutral or {})
	if best == nil then
		local own = call(unit, "GetNearbyCreeps", min(r, 1600), true)
		if type(own) == "table" then scan(own) end
	end
	return best, bd
end
M.CreepNear = creepNear

-- the enemy building nearest the unit in r (for pushing)
local function towerNear(unit, r)
	local list = call(unit, "GetNearbyTowers", min(r, 1600), true)
	if type(list) == "table" then
		for _, tw in ipairs(list) do if U.seen(tw) then return tw end end
	end
	local rax = call(unit, "GetNearbyBarracks", min(r, 1600), true)
	if type(rax) == "table" then
		for _, b in ipairs(rax) do if U.seen(b) then return b end end
	end
	return nil
end
M.TowerNear = towerNear

-- ------------------------------------------------------------------------------------------- jobs
-- a-move with the hero: onto what the hero is hitting, else to the hero
function M.amove(ctx, unit, info)
	local tg = call(ctx.bot, "GetAttackTarget")
	if tg ~= nil and U.seen(tg) and U.dist(tg:GetLocation(), info.here) < 1500 then
		return O("amove", "a-move with hero", { loc = tg:GetLocation() })
	end
	if U.dist(info.here, ctx.me.loc) > 350 then return O("amove", "a-move to hero", { loc = ctx.me.loc }) end
	return nil
end

function M.fight(ctx, unit, info)
	local here, me = info.here, ctx.me
	local leash = info.leash
	-- absorb: the hero is being hit and hurt: hit whoever is on him (a good player body-blocks with his units)
	if info.skill >= 0.5 and me.hpPct < 0.5 and (me.lastHitByHero or 99) < 1.5 then
		local on = Spells.FoesAt(ctx, me.loc, 450)[1]
		if on ~= nil then return O("attack", "absorb: on the hero's attacker", { target = on, instant = info.skill > 0.8 }) end
	end
	local v = info.focus
	if info.row.heroes or v ~= nil then
		if v ~= nil and v.live and v.unit ~= nil and v.loc ~= nil and U.dist(v.loc, me.loc) <= leash then
			return O("attack", "hit focus", { target = v })
		end
	end
	local w = Spells.FoesAt(ctx, here, 800)[1]
	if w ~= nil and U.dist(w.loc, me.loc) <= leash then return O("attack", "hit nearest hero", { target = w }) end
	local c = creepNear(ctx, unit, here, 500)
	if c ~= nil then return O("attack", "hit creep in the fight", { target = c }) end
	if U.dist(here, me.loc) > 500 then return O("move", "to the fight", { loc = me.loc }) end
	return nil
end

function M.retreat(ctx, unit, info)
	local me = ctx.me
	local to = ctx.safe or ctx.fountain or me.loc
	-- a good player's images and invisible units fake: they run a different way than the hero, into the fog
	if info.kind == "illusion" and info.skill >= U.knob("kl_minion_fake_from", 0.55) and info.idx % 2 == 1 then
		local dx, dy = U.dir(me.loc, to)
		local side = (info.idx % 4 == 1) and 1 or -1
		local p = Vector(info.here.x + (dy * side * 0.8 - dx * 0.2) * 900, info.here.y + (-dx * side * 0.8 - dy * 0.2) * 900, 0)
		return O("move", "fake into the fog", { loc = p })
	end
	return O("move", "run with hero", { loc = to })
end

function M.follow(ctx, unit, info)
	local me = ctx.me
	if info.sit == "lane" then
		-- out of the creeps' way: just behind the hero, toward safety
		local spot = U.toward(me.loc, ctx.safe or ctx.fountain or me.loc, info.row.ranged and 250 or 150)
		if U.dist(info.here, spot) > 250 then return O("move", "behind hero", { loc = spot }) end
		return nil
	end
	if U.dist(info.here, me.loc) > 450 then return O("move", "follow hero", { loc = U.toward(me.loc, info.here, 150) }) end
	return nil
end

function M.farm(ctx, unit, info)
	local me = ctx.me
	local tg = call(ctx.bot, "GetAttackTarget")
	if tg ~= nil and U.seen(tg) and call(tg, "IsHero") ~= true and U.dist(tg:GetLocation(), info.here) < 1200 then
		return O("attack", "farm hero's creep", { target = tg })
	end
	local c = creepNear(ctx, unit, me.loc, 900)
	if c ~= nil then return O("attack", "farm with hero", { target = c }) end
	return M.follow(ctx, unit, info)
end

-- split: info.job = { loc, kind = "lane" | "camp", lane } from the layer's assignment
function M.split(ctx, unit, info)
	local job = info.job
	if job == nil then return M.farm(ctx, unit, info) end
	local here = info.here
	-- danger at the unit: an enemy hero in sight close, or a likely one: leave toward the fog / home
	local close = Spells.FoesAt(ctx, here, 900)[1]
	if close ~= nil then
		job.abandon = GameTime()
		local away = U.away(here, close.loc, 900)
		return O("move", "split: enemy close, away", { loc = away })
	end
	if U.dist(here, job.loc) > 450 then return O("move", "split to " .. (job.name or job.kind), { loc = job.loc }) end
	local c = creepNear(ctx, unit, here, 600)
	if c ~= nil then return O("attack", "split " .. (job.name or job.kind), { target = c }) end
	if job.kind == "lane" then
		local tw = towerNear(unit, 900)
		if tw ~= nil then return O("attack", "split: tower", { target = tw }) end
		-- the wave moved on: follow the front
		return O("amove", "split: lane front", { loc = job.loc })
	end
	job.done = GameTime()
	return nil
end

-- scout: stand on info.job.loc (a vision spot); a hawk perches on a tree there
function M.scout(ctx, unit, info)
	local job = info.job
	if job == nil then return M.follow(ctx, unit, info) end
	local here = info.here
	local close = Spells.FoesAt(ctx, here, 700)[1]
	if close ~= nil and info.kind ~= "wolf" then
		job.abandon = GameTime()
		return O("move", "scout: seen, away", { loc = U.away(here, close.loc, 700) })
	end
	if U.dist(here, job.loc) > 200 then return O("move", "scout " .. (job.name or "spot"), { loc = job.loc }) end
	return nil
end

-- the hawk (7.42: roams, dives, perches on trees): dive the focus in a fight, else perch near the vision spot
function M.hawk(ctx, unit, info)
	local here = info.here
	if info.fighting and info.focus ~= nil and info.focus.live and info.focus.unit ~= nil then
		local ab = Ctl.Castable(unit, "beastmaster_hawk_dive")
		if ab ~= nil and not Spells.Immune(info.focus) then
			return O("cast", "hawk dive", { ability = ab, on = "target", target = info.focus })
		end
	end
	local job = info.job
	if job ~= nil then
		if U.dist(here, job.loc) > 900 then return O("move", "hawk to " .. (job.name or "spot"), { loc = job.loc }) end
		local perch = Ctl.Castable(unit, "beastmaster_hawk_perch")
		if perch ~= nil and not info.rec.perched then
			local trees = call(unit, "GetNearbyTrees", 1000)
			local best, bd
			if type(trees) == "table" then
				for _, id in ipairs(trees) do
					local gt = Ctl.const("GetTreeLocation")
					local ok, p = false, nil
					if type(gt) == "function" then ok, p = pcall(gt, id) end
					if ok and p ~= nil then
						local d = U.dist(p, job.loc)
						if bd == nil or d < bd then best, bd = id, d end
					end
				end
			end
			if best ~= nil then
				info.rec.perched = GameTime()
				return O("cast", "hawk perch", { ability = perch, on = "tree", tree = best })
			end
		end
		return nil
	end
	return M.follow(ctx, unit, info)
end

-- Visage's familiars: stone the focus when on it and nobody else's stun is running; stone to heal when low
function M.familiar(ctx, unit, info)
	local here = info.here
	local stone = Ctl.Castable(unit, "visage_summon_familiars_stone_form")
	local t = GameTime()
	if stone ~= nil and hpPct(unit) < 0.3 and #Spells.FoesAt(ctx, here, 900) > 0 then
		return O("cast", "stone to heal", { ability = stone, on = "self" })
	end
	if info.fighting then
		local v = info.focus
		if v ~= nil and v.live and v.unit ~= nil and v.loc ~= nil then
			local chain = info.skill >= U.knob("kl_minion_chain_from", 0.45) or info.P.perfect
			local free = (not chain) or (not Spells.Held(v) and t >= Spells.ChainEnds(v.pid) - 0.2)
			-- the stone lands 0.55 s after the cast in 375: the target must still be well inside then
			if stone ~= nil and free and not Spells.Immune(v) and U.dist(here, v.loc) <= 375 - (v.ms or 300) * 0.55 * 0.5 then
				Spells.ChainAdd(v.pid, t + 0.55 + 1.0)
				return O("cast", "familiar stone", { ability = stone, on = "self" })
			end
			return O("attack", "familiar on focus", { target = v })
		end
	end
	return nil
end

-- Tusk's sigil: hang over the enemy it should slow (the focus, else the most heroes)
function M.sigil(ctx, unit, info)
	local v = info.focus
	if v == nil or not v.live or v.loc == nil then
		local list = Spells.FoesAt(ctx, info.here, 1600)
		v = list[1]
	end
	if v ~= nil and v.loc ~= nil then
		if U.dist(info.here, v.loc) > 100 then return O("move", "sigil over target", { loc = v.loc }) end
		return nil
	end
	return M.follow(ctx, unit, info)
end

-- Juggernaut's healing ward: onto the most hurt allies near the hero, away from enemies
function M.healward(ctx, unit, info)
	local list = Spells.AlliesAt(ctx, ctx.me.loc, 900)
	local best = nil
	for _, a in ipairs(list) do
		if (a.hpPct or 1) < 0.95 then best = a break end
	end
	local goal = best and best.loc or ctx.me.loc
	local foe = Spells.FoesAt(ctx, goal, 500)[1]
	if foe ~= nil then goal = U.away(goal, foe.loc, 200) end
	if U.dist(info.here, goal) > 120 then return O("move", "ward to the hurt", { loc = goal }) end
	return nil
end

-- Attacking wards (Serpent, Plague, Death Ward): the focus if in range, else the hero nearest
function M.ward(ctx, unit, info)
	local range = (call(unit, "GetAttackRange") or 600) + 50
	local v = info.focus
	if v ~= nil and v.live and v.unit ~= nil and U.dist(info.here, v.loc) <= range then return O("attack", "ward on focus", { target = v }) end
	local w = Spells.FoesAt(ctx, info.here, range)[1]
	if w ~= nil then return O("attack", "ward on hero", { target = w }) end
	return nil
end

-- Brewlings: Earth in front of the others, Storm and Void a step behind, Fire on the focus
function M.brew(ctx, unit, info)
	if info.sit == "retreat" then return M.retreat(ctx, unit, info) end
	local v = info.focus or Spells.FoesAt(ctx, info.here, 1200)[1]
	if v ~= nil and v.live and v.unit ~= nil and v.loc ~= nil then
		if info.kind == "brew_storm" or info.kind == "brew_void" then
			local d = U.dist(info.here, v.loc)
			if d < 350 and info.skill >= 0.5 then return O("move", "brewling back", { loc = U.away(info.here, v.loc, 250) }) end
		end
		return O("attack", "brewling on focus", { target = v })
	end
	return M.farm(ctx, unit, info)
end

return M
