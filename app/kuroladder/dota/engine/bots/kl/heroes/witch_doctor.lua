-- Witch Doctor (heroes1). Positions: 5 (and 4).
--
-- Paralyzing Cask (unit 600, bounces 3-6 times between enemy units within 575, 0.8 s stun each hit, more damage per
--   bounce): best between two heroes standing close, or on a hero with one creep next to him (it comes back). In lane
--   a strong WD casks when few creeps are around the hero (so the bounces hit him again); a weak one into the wave.
--   Also: a channel interrupt, the chaser.
-- Voodoo Restoration (toggle, 650 aura heal, mana per second): on while team-mates around are hurt in or after a
--   fight; off otherwise (it burns mana). Weak WDs leave it on.
-- Maledict (point 600, 200 radius, damage per second + bursts by hp lost): at the start of a fight on the clump or on
--   the hero the team is about to hit; the lane kill with the partner.
-- Death Ward (point 500, channel 8 s, pure-damage ward hitting heroes in ~600-650): the teamfight; a strong WD drops it
--   from the back with two heroes in reach and nobody on him (or with BKB), a weak one in front of everyone.
-- Voodoo Switcheroo (shard): the self-save when caught.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_witch_doctor"

local CASK, HEAL, MAL, WARD, SWITCH = "witch_doctor_paralyzing_cask", "witch_doctor_voodoo_restoration", "witch_doctor_maledict",
	"witch_doctor_death_ward", "witch_doctor_voodoo_switcheroo"
H.spells = { [CASK] = { manual = true }, [HEAL] = { manual = true }, [MAL] = { manual = true }, [WARD] = { manual = true },
	[SWITCH] = { manual = true } }
H.items = { bkb = { minHeroes = 2 }, item_glimmer_cape = { mode = "save" } }

local function wardReach(ctx)
	local r = Cast.Val(ctx, WARD, "attack_range_tooltip")
	return r > 0 and r or 600
end

-- units the cask can bounce to near v (heroes and creeps of theirs within 575)
local function bounceSpots(ctx, v)
	local br = Cast.Val(ctx, CASK, "bounce_range")
	if br <= 0 then br = 575 end
	local heroes = #L.Foes(ctx, br, v.loc) - 1
	local creeps = L.CountAt(ctx.creeps.enemy, v.loc, br)
	return heroes, creeps
end
H.BounceSpots = bounceSpots

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1400)

	-- 0. Voodoo Restoration on / off
	if Cast.Level(ctx, HEAL) > 0 then
		local on = L.ToggleOn(ctx, HEAL)
		local r = Cast.Radius(ctx, HEAL)
		local hurt = me.hpPct < 0.75 and 1 or 0
		for _, a in ipairs(L.Allies(ctx, r - 50)) do if a.hpPct < 0.75 then hurt = hurt + 1 end end
		local want = hurt > 0 and me.manaPct > 0.12 and (sit == "fight" or sit == "retreat" or #foes > 0 or hurt >= 2)
		if want and not on and Cast.Ready(ctx, HEAL) then return L.O(HEAL, "toggle", "voodoo on " .. hurt, 0.55) end
		if on and not want and not L.Sloppy(ctx, "healon", 0.7, 15) then return L.O(HEAL, "toggle", "voodoo off", 0.3, { instant = true }) end
	end

	-- 1. caught: Switcheroo
	if Cast.Ready(ctx, SWITCH) and me.hpPct < 0.3 and me.lastHitByHero < 0.8 and (sit == "retreat" or sit == "fight") then
		return L.O(SWITCH, "self", "switcheroo", 0.9)
	end
	if #foes == 0 then return nil end

	-- 2. Cask: channels, the peel, the fight, the chaser, the lane
	if Cast.Ready(ctx, CASK) then
		for _, v in ipairs(foes) do
			if L.Channeling(v) and Cast.InRange(ctx, CASK, v, 60) then return L.O(CASK, "target", "cask channel", 0.9, { target = v.unit }) end
		end
		local a = (sit == "fight" or sit == "retreat") and Fight.Save(ctx) or nil
		if a ~= nil then
			local v = L.Foes(ctx, 450, a.loc)[1]
			if v ~= nil and not L.Immune(v) and Cast.InRange(ctx, CASK, v, 100) then return L.O(CASK, "target", "cask peel", 0.88, { target = v.unit }) end
		end
		if sit == "fight" and (F.shouldFight or F.targetWhy == "kill") then
			-- the hero with another hero next to him first (the bounces chain stuns between them)
			local best, bs
			for _, v in ipairs(L.Foes(ctx, Cast.Range(ctx, CASK) + 200)) do
				if not L.Immune(v) then
					local nh, nc = bounceSpots(ctx, v)
					local sc = nh * 2 + math.min(nc, 1) * 0.6 - nc * 0.15 + (v == F.target and 0.5 or 0)
					if bs == nil or sc > bs then best, bs = v, sc end
				end
			end
			if best ~= nil then return L.O(CASK, "target", "cask fight", 0.78, { target = best.unit }) end
		elseif sit == "retreat" then
			local v = foes[1]
			if v ~= nil and L.Dist(ctx, v) < 650 and not L.Disabled(v) then return L.O(CASK, "target", "cask chaser", 0.85, { target = v.unit, walk = false }) end
		elseif sit == "lane" and me.manaPct > L.Est(ctx, "cm", 0.5) and ctx.danger < 0.9 then
			for _, v in ipairs(L.Foes(ctx, Cast.Range(ctx, CASK) + 50)) do
				local nh, nc = bounceSpots(ctx, v)
				-- one or two creeps by him: the cask bounces back onto him; a whole wave eats the bounces
				local good = nh >= 1 or (nc >= 1 and nc <= 2) or L.Sloppy(ctx, "caskwave", 0.6, 8)
				if good and not L.Immune(v) then return L.O(CASK, "target", "cask lane " .. nh .. "/" .. nc, 0.55, { target = v.unit, walk = false }) end
			end
		end
	end

	-- 3. Maledict at the start of a fight
	if Cast.Ready(ctx, MAL) and (sit == "fight" or (sit == "lane" and (F.killChance or 0) > 0.5)) and (F.shouldFight or F.targetWhy == "kill" or sit == "lane") then
		local r = Cast.Radius(ctx, MAL)
		local range = Cast.Range(ctx, MAL)
		local loc, n = Cast.BestAoE(ctx, L.Foes(ctx, range + r), r - 20, range)
		if loc ~= nil and n >= 1 then return L.O(MAL, "point", "maledict " .. n, 0.72, { loc = loc, aim = "aoe" }) end
	end

	-- 4. Death Ward
	if Cast.Ready(ctx, WARD) and sit == "fight" and (F.shouldFight or F.targetWhy == "kill") then
		local reach = wardReach(ctx)
		local range = Cast.Range(ctx, WARD)
		local heroes = L.Foes(ctx, range + reach)
		local loc, n = Cast.BestAoE(ctx, heroes, reach - 150, range)
		local onMe = #L.Foes(ctx, 500)
		local safe = onMe == 0 or me.immune or (F.them.lock or 0) < 0.5
		if not safe and L.Sloppy(ctx, "wardfront", 0.7, 8) then safe = true end
		local kill = F.target ~= nil and L.HpPct(F.target) < 0.5
		if loc ~= nil and safe and (n >= 2 or kill or L.Sloppy(ctx, "wardone", 0.5, 8)) then
			-- from the back: the ward goes between WD and them, WD stays where he is
			return L.O(WARD, "point", "death ward " .. n, 0.8, { loc = U.toward(me.loc, loc, math.min(range - 20, U.dist(me.loc, loc))) })
		end
	end
	return nil
end

-- Lane: a support with a 550 attack: trades with the partner, stays out of the creep aggro.
function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.35)
	return plan
end
return H
