-- Kunkka (heroes_a). Positions: 3, 2, 1.
--
-- Torrent (point 1300: erupts 1.6 s after a 0.4 s cast, 250 radius: stun 1.4 s, 110-320, then a slow): the stun he must
--   aim ahead of time. Strong use: on the X-marked spot timed to the return, on a held / channelling hero, on a hero
--   standing still (last-hitting); weak use: on a moving hero's current spot (it erupts where he was).
-- Tidebringer (attack modifier, autocast: +35-140 and a cleave 650-1025 long): the lane's harass (hit a creep with
--   their hero in the cleave), the wave clear, the big first hit on a hero. Weak use: wasted on a lone creep in lane.
-- X Marks the Spot (unit 675-1000, enemy 3 s / ally 6 s; Return brings the unit back): on an enemy, the set-up for the
--   Torrent (X, Torrent on the spot, Return as it erupts); on an ally, the save (X him, Return him out of the stun /
--   dive). Weak use: X then nothing (the hero walks back himself), or Return too early / late.
-- Ghost Ship (ult, point 1000: the ship sails from behind him and crashes at the point 3.1 s later: 450 radius, stun
--   1.2 s, 350-550; his allies on the way get Rum): on two or more who are held / standing, on the X spot. Weak use:
--   on one hero who walks away.
-- Tidal Wave (shard): not cast. Admiral's Rum (innate): passive.
-- Combos: X Marks -> Torrent on the spot -> Return; Torrent -> Ghost Ship on a clump.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local A = require(GetScriptDirectory() .. "/kl/heroes/lib/hlib_heroes_a")
local H = {}
H.name = "npc_dota_hero_kunkka"

local TORRENT, TIDE, XMARK, WAVE, SHIP, RETURN = "kunkka_torrent", "kunkka_tidebringer", "kunkka_x_marks_the_spot", "kunkka_tidal_wave",
	"kunkka_ghostship", "kunkka_return"
H.spells = { [TORRENT] = { manual = true }, [TIDE] = { manual = true }, [XMARK] = { manual = true }, [WAVE] = { manual = true },
	[SHIP] = { manual = true }, [RETURN] = { manual = true }, kunkka_torrent_storm = { manual = true } }
H.items = { blink = { mode = "init" }, bkb = { minHeroes = 2 } }

local function torrentDelay(ctx) local d = Cast.Val(ctx, TORRENT, "delay") return d > 0 and d or 1.6 end
local function confirmed(ctx, name, since)
	local lc = ctx.mem.lastCast
	if lc ~= nil and lc.name == name and lc.at >= since then return lc.at end
	return nil
end

-- the X combo in progress: X (confirmed) -> Torrent on the spot -> Return as it erupts
local function combo(ctx)
	local m = L.Mem(ctx)
	local x = m.x
	if x == nil then return nil end
	local t = GameTime()
	x.xAt = x.xAt or confirmed(ctx, XMARK, x.created)      -- kept: a later cast replaces ctx.mem.lastCast
	local xAt = x.xAt
	if xAt == nil then
		if t - x.created > 1.5 then m.x = nil return nil end
		if Cast.Ready(ctx, XMARK) then                                         -- still being issued
			local tg = x.order and x.order.target
			if tg ~= nil and L.Fresh(ctx, tg) == nil then m.x = nil return nil end -- its target died / left sight (rule 9)
			return x.order
		end
		return nil
	end
	if t - xAt > 3.6 then m.x = nil return nil end
	if x.ally then
		-- the save: Return once the ally has had his moment (or is about to be hit again)
		if t - xAt >= x.hold and Cast.Ready(ctx, RETURN) then m.x = nil return L.O(RETURN, "self", "return ally", 0.92, { instant = true }) end
		return nil
	end
	if x.torrentCreated == nil then
		if Cast.Ready(ctx, TORRENT) and U.dist(ctx.me.loc, x.loc) < Cast.Range(ctx, TORRENT) + 100 then
			x.torrentCreated = t
			x.torrentOrder = L.O(TORRENT, "point", "torrent on x", 0.93, { loc = x.loc, instant = true })
			return x.torrentOrder
		end
		return nil
	end
	x.tAt = x.tAt or confirmed(ctx, TORRENT, x.torrentCreated)
	local tAt = x.tAt
	if tAt == nil then
		if Cast.Ready(ctx, TORRENT) and t - x.torrentCreated < 1.2 then return x.torrentOrder end
		return nil
	end
	-- the eruption: cast point + delay after the order; Return (0.2 s cast) lands the hero just before it
	local erupt = tAt + Cast.CastPoint(ctx, TORRENT) + torrentDelay(ctx)
	local lead = Cast.CastPoint(ctx, RETURN) + 0.1
	lead = L.Est(ctx, "xreturn", lead + 0.3) - 0.3
	if t >= erupt - lead and Cast.Ready(ctx, RETURN) then
		m.x = nil
		return L.O(RETURN, "self", "return into torrent", 0.95, { instant = true })
	end
	return nil
end
H.Combo = combo

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local m = L.Mem(ctx)
	local o = combo(ctx)
	if o ~= nil or m.x ~= nil then return o end
	local foes = L.Foes(ctx, 1500)
	local go = A.Go(ctx, sit)
	local v = A.Target(ctx)
	local t = GameTime()

	-- 1. X on the ally about to die (Return him out of it)
	if Cast.Ready(ctx, XMARK) and #foes > 0 then
		local a = Fight.Save(ctx)
		if a ~= nil and a.unit ~= nil and L.Dist(ctx, a) < Cast.Range(ctx, XMARK) + 100 and L.Knows(ctx, "xsave", 0.4) then
			local ord = L.O(XMARK, "target", "x save", 0.88, { target = a.unit })
			m.x = { created = t, ally = true, hold = 1.0, order = ord }
			return ord
		end
	end
	if #foes == 0 then return nil end

	-- 2. Torrent on a channel / a held hero
	if Cast.Ready(ctx, TORRENT) then
		for _, w in ipairs(A.Hittable(ctx, Cast.Range(ctx, TORRENT) + 100)) do
			if L.Channeling(w) then return L.O(TORRENT, "point", "torrent channel", 0.88, { loc = w.loc }) end
		end
	end
	-- 3. Ghost Ship: two or more (held / slow ones best); a weak Kunkka sails it at one
	if Cast.Ready(ctx, SHIP) and (go or sit == "defend" or sit == "retreat") then
		local loc, n = A.Clump(ctx, 380, Cast.Range(ctx, SHIP))
		local need = 2
		if L.Sloppy(ctx, "shipone", 0.6, 8) then need = 1 end
		if loc ~= nil and n >= need then return L.O(SHIP, "point", "ghost ship " .. n, 0.85, { loc = loc, clamp = true }) end
	end
	-- 4. the X -> Torrent combo on the fight target (X first: it holds the spot)
	if go and v ~= nil and not L.Immune(v) and Cast.Ready(ctx, XMARK) and Cast.Ready(ctx, TORRENT) and L.Dist(ctx, v) < Cast.Range(ctx, XMARK) + 50
		and L.Knows(ctx, "xtorrent", 0.3) then
		local ord = L.O(XMARK, "target", "x mark", 0.86, { target = v.unit })
		m.x = { created = t, loc = v.loc, order = ord }
		return ord
	end
	-- 5. Torrent: held / standing target; a weak Kunkka throws it at a moving hero's spot
	if Cast.Ready(ctx, TORRENT) and (go or sit == "lane" or sit == "retreat") then
		local range = Cast.Range(ctx, TORRENT) + 100
		for _, w in ipairs(A.Hittable(ctx, range)) do
			local still = A.Held(w)
			if not still and w.unit ~= nil then
				local ok, vel = pcall(w.unit.GetVelocity, w.unit)
				still = ok and vel ~= nil and math.abs(vel.x) + math.abs(vel.y) < 5
			end
			if still or (w == v and L.Sloppy(ctx, "torrentmoving", 0.6, 5)) then
				if sit ~= "lane" or me.manaPct > 0.5 then return L.O(TORRENT, "point", still and "torrent" or "torrent moving", 0.78, { loc = w.loc }) end
			end
		end
	end
	-- 6. Tidebringer: lane harass through a creep onto their hero (the cleave cone)
	if Cast.Ready(ctx, TIDE) and (sit == "lane" or go) then
		local len = Cast.Val(ctx, TIDE, "cleave_distance")
		if len <= 0 then len = 650 end
		for _, c in ipairs(ctx.creeps.enemy) do
			if U.valid(c) and U.dist(me.loc, c:GetLocation()) < me.range + 100 then
				for _, w in ipairs(L.Foes(ctx, len + 150)) do
					if L.InCone(me.loc, c:GetLocation(), w.loc, 30, len) then
						return L.O(TIDE, "target", "tidebringer cleave", 0.5, { target = c, attack = true, walk = false })
					end
				end
			end
		end
		if go and v ~= nil and U.dist(me.loc, v.loc) < me.range + 100 then return L.O(TIDE, "target", "tidebringer hero", 0.55, { target = v.unit, attack = true }) end
	end
	return nil
end

-- the wave: Tidebringer on the front creep with three in the cleave
function H.Farm(ctx, group)
	if not Cast.Ready(ctx, TIDE) then return nil end
	local len = Cast.Val(ctx, TIDE, "cleave_distance")
	if len <= 0 then len = 650 end
	for _, c in ipairs(group.units or {}) do
		if U.valid(c) and U.dist(ctx.me.loc, c:GetLocation()) < ctx.me.range + 80 then
			local n = 0
			for _, d in ipairs(group.units) do
				if d ~= c and U.valid(d) and L.InCone(ctx.me.loc, c:GetLocation(), d:GetLocation(), 30, len) then n = n + 1 end
			end
			if n >= 2 then return L.O(TIDE, "target", "tidebringer wave " .. (n + 1), 0.4, { target = c, attack = true }) end
		end
	end
	return nil
end
function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.35)
	return plan
end
return H
