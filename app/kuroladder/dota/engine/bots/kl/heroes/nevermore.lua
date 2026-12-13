-- Shadow Fiend (heroes2). Position: 2 (and 1).
--
-- Shadowraze (three no-target spells, 9 s cd each, 0.55 s cast point): 85-280 magic damage in 250 around a point 200,
--   450 or 700 in FRONT of him; each hit on a hero within 6 s adds damage to the next. Strong use: the raze whose circle
--   holds the target's spot after the cast point (he turns first), chained for the stack, waves / camps to farm and
--   the lane kill; weak use: razes into empty ground (wrong distance, wrong facing), all three on creeps before a fight.
-- Frenzy (no target, 7.42): attack and cast speed for 8 s and soul collection. Strong use: as he starts hitting a hero
--   or a big camp; weak use: walking.
-- Presence of the Dark Lord (passive aura). Necromastery (innate souls).
-- Requiem of Souls (ultimate, 1.67 s cast point, lines out to 1000 from his souls): damage, a fear and a slow. Strong
--   use: in the middle of two or more heroes (blink in, or after they are held), the closer the more lines hit;
--   weak use: started next to a stunner who is ready (cancelled), or with one hero far away.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_nevermore"

local RAZES = { "nevermore_shadowraze1", "nevermore_shadowraze2", "nevermore_shadowraze3" }
local FRENZY, REQUIEM = "nevermore_frenzy", "nevermore_requiem"
H.spells = { [FRENZY] = { manual = true }, [REQUIEM] = { manual = true } }
for _, r in ipairs(RAZES) do H.spells[r] = { manual = true } end
H.items = { bkb = { minHeroes = 2 }, blink = { mode = "init" }, item_cyclone = { mode = "self_requiem" } }

local function razeCenter(ctx, name)
	local d = Cast.Val(ctx, name, "shadowraze_range")
	if d <= 0 then d = (name == RAZES[1] and 200) or (name == RAZES[2] and 450) or 700 end
	local f = ctx.bot:GetFacing() * math.pi / 180
	return Vector(ctx.me.loc.x + math.cos(f) * d, ctx.me.loc.y + math.sin(f) * d, 0)
end
H.RazeCenter = razeCenter
local function razeR(ctx, name)
	local r = Cast.Val(ctx, name, "shadowraze_radius")
	return r > 0 and r or 250
end

-- the raze (ready) whose circle will hold v after the cast point; a sloppy bot accepts a wider miss
function H.RazeFor(ctx, v)
	local at = Cast.Lead(ctx, v, 0, Cast.CastPoint(ctx, RAZES[1])) or v.loc
	local slack = -30
	if L.Sloppy(ctx, "razeaim", 0.7, 4) then slack = 120 end
	for _, name in ipairs(RAZES) do
		if Cast.Ready(ctx, name) and U.dist(razeCenter(ctx, name), at) <= razeR(ctx, name) + slack then return name end
	end
	return nil
end

-- creeps the raze circle would hit
local function razeCount(ctx, name, units)
	return L.CountAt(units, razeCenter(ctx, name), razeR(ctx, name) - 20)
end

function H.Farm(ctx, group)
	if ctx.me.manaPct < 0.35 or #L.Foes(ctx, 1300) > 0 then return nil end
	local units = group and group.units or {}
	for _, name in ipairs(RAZES) do
		if Cast.Ready(ctx, name) and razeCount(ctx, name, units) >= 3 then return L.O(name, "self", "raze farm", 0.35) end
	end
	return nil
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local t = GameTime()

	-- queued: Requiem right after the blink
	if hm.reqAt ~= nil and t < hm.reqTill and Cast.Ready(ctx, REQUIEM) then
		hm.reqAt = nil
		return L.O(REQUIEM, "self", "requiem after blink", 0.95, { instant = true })
	end

	local foes = L.Foes(ctx, 1400)
	local go = (sit == "fight" or sit == "gank") and (F.shouldFight or F.targetWhy == "kill")

	-- 1. Requiem: two or more close, no ready stunner able to cancel it (a strong SF reads it; immune he goes anyway)
	if Cast.Ready(ctx, REQUIEM) and go and #foes > 0 then
		local close = L.Foes(ctx, 450)
		local cancel = false
		for _, v in ipairs(close) do if not L.Disabled(v) and not me.immune and L.DisableUp(v) then cancel = true end end
		if cancel and L.Sloppy(ctx, "reqcancel", 0.7, 8) then cancel = false end
		if #close >= 2 and not cancel then return L.O(REQUIEM, "self", "requiem " .. #close, 0.9) end
		if #close == 0 and L.Sloppy(ctx, "reqfar", 0.5, 8) and #foes >= 1 then return L.O(REQUIEM, "self", "requiem far", 0.6) end
		-- blink into the middle of two or more
		local blink = L.Blink(ctx)
		if blink ~= nil and #foes >= 2 then
			local loc, n = Cast.BestAoE(ctx, foes, 300, 1150)
			local risky = false
			if loc ~= nil then
				for _, v in ipairs(L.Foes(ctx, 450, loc)) do if not L.Disabled(v) and L.DisableUp(v) then risky = true end end
			end
			if risky and (me.immune or L.Sloppy(ctx, "reqcancel", 0.7, 8)) then risky = false end
			if loc ~= nil and n >= 2 and not risky and L.Knows(ctx, "blinkreq", 0.4) then
				hm.reqAt, hm.reqTill = t, t + 1.0
				return L.O(blink, "point", "blink requiem " .. n, 0.9, { loc = loc, instant = true })
			end
		end
	end

	-- 2. Razes on heroes: the kill in lane, the fight target, harass with mana kept
	if #foes > 0 then
		for _, v in ipairs(L.Foes(ctx, 950)) do
			if not L.Immune(v) then
				local name = H.RazeFor(ctx, v)
				if name ~= nil then
					local dmg = Cast.Damage(ctx, name, v)
					if L.Kills(ctx, "rz" .. v.pid, dmg, v, 0.6) then return L.O(name, "self", "raze kill", 0.88) end
					if go and F.target ~= nil and F.target.pid == v.pid then return L.O(name, "self", "raze", 0.75) end
					if sit == "lane" and me.manaPct > L.Est(ctx, "rzmana", 0.5) and ctx.danger < 0.85 then return L.O(name, "self", "raze harass", 0.5) end
				end
			end
		end
	end

	-- 3. Frenzy as he starts hitting a hero (or a camp)
	if Cast.Ready(ctx, FRENZY) then
		local v = F.target
		if go and v ~= nil and v.unit ~= nil and L.Dist(ctx, v) <= me.range + 100 then return L.O(FRENZY, "self", "frenzy", 0.6, { instant = true }) end
		if sit == "farm" and #foes == 0 and #(ctx.creeps.neutral or {}) >= 3 and me.manaPct > 0.5 then return L.O(FRENZY, "self", "frenzy farm", 0.3) end
	end

	-- 4. farm: razes on waves and camps
	if (sit == "farm" or sit == "push") and #foes == 0 then
		local o = H.Farm(ctx, { units = (#(ctx.creeps.neutral or {}) > 0) and ctx.creeps.neutral or ctx.creeps.enemy })
		if o ~= nil then return o end
	end
	return nil
end

-- lane: the mid who trades with razes and right-clicks
function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.4)
	return plan
end
return H
