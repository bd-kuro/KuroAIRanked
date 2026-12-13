-- Ancient Apparition (heroes2). Position: 5 / 4.
--
-- Cold Feet (unit 700-1000, 9-15 s cd): 25-85 damage a second; if the target has not moved 725-800 from the spot after
--   4 s it is stunned 1.8-3 s. Strong use: on a hero who cannot walk away (stunned, rooted, slept, slowed in the
--   Vortex, channeling, a melee hero locked in a fight), lane harass that zones; weak use: on a hero who simply walks
--   off (the stun never comes).
-- Ice Vortex (point 1200, 275 radius, 4-10 s cd): slow, -14..-20% magic resistance, vision. Strong use: on the Cold
--   Feet target so it stays, on fights (amplifies the team's magic), lane harass, scouting; weak use: in empty ground.
-- Chilling Touch (attack modifier, +60-150 range): 40-160 magic damage and a 100% slow on a hit. Strong use: lane
--   harass from range on heroes; never on creeps.
-- Ice Blast (ultimate, point anywhere): a tracer flies at 1500/s; releasing it (Ice Blast Release) explodes 300 to 1000
--   wide where it is: damage, no healing for 10-12 s and anyone under 12-14% hp shatters. Strong use: on a fight
--   (here or anywhere a team-mate fights), led to where the heroes will be, released as the tracer reaches them; on a
--   healing hero; weak use: released early or late, or on one full-hp hero.
-- Bone Chill (innate passive). Ice Age (shard, 7.42, unsure) stays with the generic rules.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local World = require(GetScriptDirectory() .. "/kl/world")
local H = {}
H.name = "npc_dota_hero_ancient_apparition"

local FEET, VORTEX, TOUCH, BLAST, RELEASE = "ancient_apparition_cold_feet", "ancient_apparition_ice_vortex",
	"ancient_apparition_chilling_touch", "ancient_apparition_ice_blast", "ancient_apparition_ice_blast_release"
H.spells = { [FEET] = { manual = true }, [VORTEX] = { manual = true }, [TOUCH] = { manual = true }, [BLAST] = { manual = true },
	[RELEASE] = { manual = true } }
H.items = { item_glimmer_cape = { mode = "save" }, item_force_staff = { mode = "save" } }

local function blastSpeed(ctx)
	local s = Cast.Val(ctx, BLAST, "speed")
	return s > 0 and s or 1500
end

-- a hero that will not get 725+ away from where it stands within 4 s
local function stuck(ctx, v)
	if L.Disabled(v) or L.Rooted(v) or L.Channeling(v) then return true end
	local ok, slow = pcall(v.unit.HasModifier, v.unit, "modifier_ice_vortex")
	if ok and slow then return true end
	-- a melee hero hitting one of us in a fight stays (it would leave the fight to escape the stun)
	return v.melee == true and #L.Allies(ctx, 250, v.loc) > 0
end
H.Stuck = stuck

-- the place for the blast: the fight target's led spot (here), else a seen enemy near a hurt team-mate anywhere
local function blastAim(ctx, sit)
	local F = ctx.fight
	local v = F.target
	if (sit == "fight" or sit == "gank") and (F.shouldFight or F.targetWhy == "kill") and v ~= nil and v.unit ~= nil and v.live then
		local heroes = L.Foes(ctx, 1600, v.loc)
		local n = 0
		for _, w in ipairs(heroes) do if U.dist(w.loc, v.loc) < 500 then n = n + 1 end end
		local lowOne = L.HpPct(v) < 0.4
		if n >= 2 or lowOne then return v, n end
		return nil
	end
	-- a team-mate's fight elsewhere: a live enemy within 900 of an engine ally below 60% hp
	for _, a in pairs(ctx.W.allies or {}) do
		if a.alive and a.loc ~= nil and a.unit ~= ctx.bot and (a.hpPct or 1) < 0.6 then
			for _, w in ipairs(World.Enemies(ctx)) do
				if w.live and w.loc ~= nil and U.dist(w.loc, a.loc) < 900 and L.HpPct(w) < 0.5 and L.Knows(ctx, "globalblast", 0.45) then return w, 1 end
			end
		end
	end
	return nil
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local t = GameTime()

	-- 0. the tracer in flight: release it as it reaches the spot (a weak AA is early or late by its held error)
	if hm.blast ~= nil then
		local b = hm.blast
		if t - b.at > 6 then hm.blast = nil
		elseif Cast.Ready(ctx, RELEASE) then
			local flown = (t - b.at) * b.speed
			local want = L.Est(ctx, "release", b.len)
			if flown >= want - 40 then
				hm.blast = nil
				return L.O(RELEASE, "self", "release blast", 0.95, { instant = true })
			end
		end
	end

	-- 1. Ice Blast
	if Cast.Ready(ctx, BLAST) and sit ~= "retreat" then
		local v, n = blastAim(ctx, sit)
		if v ~= nil and not L.Immune(v) then
			local d = U.dist(me.loc, v.loc)
			local at = Cast.Lead(ctx, v, blastSpeed(ctx), Cast.CastPoint(ctx, BLAST)) or v.loc
			hm.blast = { at = t + Cast.CastPoint(ctx, BLAST) + ctx.P.react, len = U.dist(me.loc, at), speed = blastSpeed(ctx) }
			return L.O(BLAST, "point", "ice blast " .. (n or 1), 0.88, { loc = at, walk = false })
		end
	end

	local foes = L.Foes(ctx, 1400)
	if #foes == 0 then return nil end
	local go = (sit == "fight" or sit == "gank") and (F.shouldFight or F.targetWhy == "kill")

	-- 2. Cold Feet: on a hero who will not walk out (channels first); a weak AA on whoever is in front
	if Cast.Ready(ctx, FEET) then
		local range = Cast.Range(ctx, FEET) + 100
		local best
		for _, v in ipairs(L.Foes(ctx, range)) do
			if not L.Immune(v) and (stuck(ctx, v) or L.Sloppy(ctx, "feetfree", 0.6, 6)) then
				if L.Channeling(v) or L.Disabled(v) then best = v break end
				if best == nil and (go or sit == "lane" or sit == "defend") then best = v end
			end
		end
		if best ~= nil then return L.O(FEET, "target", "cold feet", 0.8, { target = best.unit }) end
	end

	-- 3. Ice Vortex: under the hero with Cold Feet, on a fight's clump, lane harass
	if Cast.Ready(ctx, VORTEX) then
		local range = Cast.Range(ctx, VORTEX)
		local r = Cast.Radius(ctx, VORTEX)
		if r <= 0 then r = 275 end
		local loc, n = Cast.BestAoE(ctx, L.Foes(ctx, range + r), r - 40, range)
		if loc ~= nil then
			if go or sit == "retreat" then return L.O(VORTEX, "point", "vortex " .. n, 0.65, { loc = loc }) end
			if sit == "lane" and me.manaPct > L.Est(ctx, "vxmana", 0.5) then return L.O(VORTEX, "point", "vortex harass", 0.45, { loc = loc, walk = false }) end
		end
	end

	-- 4. Chilling Touch on a hero in his (longer) reach
	if Cast.Ready(ctx, TOUCH) then
		local v = F.target
		local reach = me.range + Cast.Val(ctx, TOUCH, "attack_range_bonus") + me.hull + 30
		if v ~= nil and v.unit ~= nil and not L.Immune(v) and L.Dist(ctx, v) <= reach then
			if go or (sit == "lane" and me.manaPct > 0.35 and ctx.danger < 0.85) or sit == "retreat" then
				return L.O(TOUCH, "target", "chilling touch", 0.55, { target = v.unit, attack = true, walk = false })
			end
		end
	end
	return nil
end

function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.45)
	return plan
end
return H
