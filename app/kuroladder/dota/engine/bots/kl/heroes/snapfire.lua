-- Snapfire (heroes_b). Positions: 4, 5, 2.
--
-- Scatterblast (point 800, cone 250 -> 400 wide, cast point 0.4): 100-280 magic, +25% inside 450, 100% move and
--   attack slow for 1 s. Strong use: a hero in the cone at short range (bonus damage), the slow on a chaser, a wave.
--   Weak use: from max range at a hero walking out of the cone, or spent on creeps with the kill on.
-- Firesnap Cookie (unit 650, allies or herself, cast point 0.2): the fed unit hops 425 FORWARD (the way it faces) and
--   lands stunning 1-2.2 s in 300. Strong use: on herself or a team-mate facing them so the landing is on the enemy
--   (initiation, a channel stopped); on a team-mate running away and facing away from them (the hop is 425 of free
--   distance: the escape). Weak use: a cookie on herself facing away, landing on nobody.
-- Lil' Shredder (no target): 5 fast attacks with +range and armor shred. Strong use: lane harass from range, a hero in
--   the fight, towers, camps; weak use: cast with nothing to shoot.
-- Mortimer Kisses (ult, point 600-3000, 5.5 s, 8 globs; she stands still): strong use on a clump or a held hero from
--   behind her team; weak use on one running hero far away.
-- Boomstick (innate): her attacks hit harder close in. Gobble Up / Spit Creep (scepter): not handled (manual, never cast).
-- Combos: cookie onto them -> Scatterblast point-blank -> Shredder; Mortimer on the cookie's stun.
-- Roles: pos 4/5 harass with Scatterblast + Shredder and cookie team-mates in and out; pos 2 the same with more farm.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_snapfire"

local BLAST, COOKIE, SHRED, KISS = "snapfire_scatterblast", "snapfire_firesnap_cookie", "snapfire_lil_shredder", "snapfire_mortimer_kisses"
H.spells = { [BLAST] = { manual = true }, [COOKIE] = { manual = true }, [SHRED] = { manual = true }, [KISS] = { manual = true },
	snapfire_gobble_up = { manual = true }, snapfire_spit_creep = { manual = true } }
H.items = { item_glimmer_cape = { mode = "save" }, item_force_staff = { mode = "save" } }

-- where a cookied unit lands: its place + its facing x the hop distance
function H.CookieLanding(ctx, u)
	local p = u:GetLocation()
	local f = u:GetFacing() * math.pi / 180
	local hop = Cast.Val(ctx, COOKIE, "jump_horizontal_distance")
	if hop <= 0 then hop = 425 end
	return Vector(p.x + math.cos(f) * hop, p.y + math.sin(f) * hop, 0)
end

-- the best unit to feed (herself or a team-mate in range) for a landing on enemy heroes: unit, count
local function cookieStun(ctx)
	local r = Cast.Val(ctx, COOKIE, "impact_radius")
	if r <= 0 then r = 300 end
	local cands = { ctx.bot }
	for _, a in ipairs(L.Allies(ctx, Cast.Range(ctx, COOKIE))) do cands[#cands + 1] = a.unit end
	local foes = L.Foes(ctx, 1500)
	local best, bn = nil, 0
	for _, u in ipairs(cands) do
		local land = H.CookieLanding(ctx, u)
		local n = 0
		for _, v in ipairs(foes) do
			local reach = r - (L.Disabled(v) and 20 or (v.ms or 300) * 0.4)
			if not L.Immune(v) and U.dist(land, v.loc) <= reach then n = n + 1 end
		end
		if n > bn then best, bn = u, n end
	end
	return best, bn
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1500)

	-- 1. Cookie: a landing on a channel / the fight; a weak Snapfire feeds herself with the enemy near, facing anywhere
	if Cast.Ready(ctx, COOKIE) and #foes > 0 then
		local u, n = cookieStun(ctx)
		local channel = false
		for _, v in ipairs(foes) do if L.Channeling(v) then channel = true end end
		if u ~= nil and n >= 1 and (channel or ((sit == "fight" or sit == "gank") and F.shouldFight) or (sit == "lane" and F.shouldFight)) then
			return L.O(COOKIE, "target", "cookie stun " .. n, 0.86, { target = u })
		end
		if u == nil and (sit == "fight" or sit == "lane") and #L.Foes(ctx, 600) > 0 and L.Sloppy(ctx, "cookieblind", 0.8, 6) then
			return L.O(COOKIE, "target", "cookie (blind)", 0.6, { target = ctx.bot })
		end
		-- the escape hop: a team-mate (or she) being chased and facing away from them
		if sit == "retreat" or sit == "fight" then
			local a = Fight.Save(ctx)
			local who = a and a.unit
			if who == nil and sit == "retreat" and me.lastHitByHero < 2 then who = ctx.bot end
			if who ~= nil and L.Knows(ctx, "cookiesave", 0.4) then
				local land = H.CookieLanding(ctx, who)
				local near = foes[1]
				if near ~= nil and U.dist(land, near.loc) > U.dist(who:GetLocation(), near.loc) + 250 then
					return L.O(COOKIE, "target", "cookie escape", 0.88, { target = who })
				end
			end
		end
	end

	-- 2. Mortimer Kisses: a clump or a held hero, from 600+ away; she stands for it
	if Cast.Ready(ctx, KISS) and (sit == "fight" or sit == "gank") and F.shouldFight and #L.Foes(ctx, 450) == 0 then
		local minR = Cast.Val(ctx, KISS, "min_range")
		if minR <= 0 then minR = 600 end
		local cand = {}
		for _, v in ipairs(L.Foes(ctx, 1600)) do if L.Dist(ctx, v) >= minR then cand[#cand + 1] = v end end
		local loc, n = Cast.BestAoE(ctx, cand, 260, Cast.Range(ctx, KISS))
		local held = false
		for _, v in ipairs(cand) do if L.Disabled(v) or L.Rooted(v) then held, loc = true, v.loc end end
		if loc ~= nil and (n >= 2 or held or L.Sloppy(ctx, "kissone", 0.6, 8)) then
			return L.O(KISS, "point", "mortimer " .. n, 0.8, { loc = loc, hold = Cast.Val(ctx, KISS, "duration_tooltip") })
		end
	end

	-- 3. Scatterblast: heroes in the cone (point-blank best), chasers
	if Cast.Ready(ctx, BLAST) and #foes > 0 then
		local range = Cast.Range(ctx, BLAST)
		local v = (sit == "retreat") and foes[1] or F.target
		if v == nil or not v.live then v = foes[1] end
		if v ~= nil and v.live and v.unit ~= nil and not L.Immune(v) then
			local d = L.Dist(ctx, v)
			local pb = Cast.Val(ctx, BLAST, "point_blank_range")
			if pb <= 0 then pb = 450 end
			if sit == "retreat" and d < 550 and me.lastHitByHero < 2 then return L.O(BLAST, "point", "blast chaser", 0.85, { loc = v.loc }) end
			if (sit == "fight" or sit == "gank") and F.shouldFight and d <= range - 50 then
				return L.O(BLAST, "point", "scatterblast", 0.78, { target = v, aim = "lead", loc = v.loc })
			end
			if sit == "lane" and me.manaPct > L.Est(ctx, "blastlane", 0.5) and (d <= pb or L.Sloppy(ctx, "blastfar", 0.6, 6)) and d <= range - 50 then
				return L.O(BLAST, "point", "blast harass", 0.55, { loc = v.loc, walk = false })
			end
		end
	end

	-- 4. Lil' Shredder: a hero in reach of the long shots, or a tower / camp
	if Cast.Ready(ctx, SHRED) then
		local reach = me.range + Cast.Val(ctx, SHRED, "attack_range_bonus")
		local heroIn = #L.Foes(ctx, reach) > 0
		if heroIn and ((sit == "fight" and F.shouldFight) or (sit == "lane" and me.manaPct > 0.45 and L.Knows(ctx, "shredlane", 0.35))) then
			return L.O(SHRED, "self", "shredder hero", 0.6)
		end
		if (sit == "push" or sit == "farm") and #foes == 0 then
			local tw = ctx.towers and ctx.towers.enemy
			if (tw ~= nil and U.valid(tw) and U.dist(me.loc, tw:GetLocation()) <= reach) or
				L.CountAt(ctx.creeps.neutral or {}, me.loc, reach) >= 2 then
				return L.O(SHRED, "self", "shredder farm", 0.35)
			end
		end
	end

	-- 5. farm: Scatterblast a wave
	if (sit == "farm" or sit == "push") and #foes == 0 then return H.Farm(ctx, nil) end
	return nil
end

function H.Farm(ctx, group)
	if not Cast.Ready(ctx, BLAST) or ctx.me.manaPct < 0.5 or #L.Foes(ctx, 1300) > 0 then return nil end
	local units = {}
	for _, c in ipairs(ctx.creeps.enemy) do if U.valid(c) then units[#units + 1] = c end end
	for _, c in ipairs(ctx.creeps.neutral or {}) do if U.valid(c) then units[#units + 1] = c end end
	local loc, n = Cast.BestLine(ctx, units, 160, 700)
	if loc ~= nil and n >= 3 then return L.O(BLAST, "point", "blast farm " .. n, 0.35, { loc = loc }) end
	return nil
end

-- Lane: a ranged support who trades with Scatterblast / Shredder.
function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.4)
	return plan
end
return H
