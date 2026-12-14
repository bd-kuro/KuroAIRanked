-- Phantom Assassin (heroes1). Position: 1.
--
-- Stifling Dagger (unit 700-1150, 6 s cd, base + % of her attack as physical, 50% slow, attack effects): the lane's
--   long last hit (a creep she cannot reach in time, the ranged creep under their tower) and harass, the slow on a
--   runner, a kill from range, camp pulls when farming. Weak PAs throw it at heroes while creeps die uncontested.
-- Phantom Strike (unit 650-950, friend or enemy, attack speed on an enemy): the gap close onto the fight target or
--   the kill; out of a fight onto a team-mate or a creep away from danger.
-- Blur (innate active, 20 s: unseen until near enemy heroes / towers, disjoints projectiles, speed): the escape and
--   the walk into a fight unseen; disjoints a tracking spell aimed at her.
-- Coup de Grace / Immaterial: passive. Fan of Knives (scepter): the AoE when two or more are around.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_phantom_assassin"

local DAGGER, STRIKE, BLUR, FAN = "phantom_assassin_stifling_dagger", "phantom_assassin_phantom_strike", "phantom_assassin_blur",
	"phantom_assassin_fan_of_knives"
H.spells = { [DAGGER] = { manual = true }, [STRIKE] = { manual = true }, [BLUR] = { manual = true }, [FAN] = { manual = true } }
H.items = { bkb = { minHeroes = 2 } }

-- dagger damage on a unit: base + attack_factor% of her attack (GUESS on the key: attack_factor or attack_factor_tooltip)
function H.DaggerDmg(ctx, u)
	local f = Cast.Val(ctx, DAGGER, "attack_factor_tooltip")
	if f <= 0 then f = Cast.Val(ctx, DAGGER, "attack_factor") + 100 end
	local raw = Cast.Val(ctx, DAGGER, "base_damage") + ctx.me.dmg * f / 100
	return Cast.Resist(u, raw, "physical")
end

-- a creep about to die that her hit cannot take in time: the dagger's last hit
function H.LastHit(ctx, creep, hpAtHit)
	if not U.seen(creep) then return nil end                -- rev 4: every unit checked with U.seen
	if not Cast.Ready(ctx, DAGGER) or ctx.me.manaPct < 0.25 then return nil end
	local d = U.dist(ctx.me.loc, creep:GetLocation())
	if d <= ctx.me.range + 150 then return nil end
	if not Cast.InRange(ctx, DAGGER, creep, 0) then return nil end
	if H.DaggerDmg(ctx, creep) >= (hpAtHit or creep:GetHealth()) then
		return L.O(DAGGER, "target", "dagger last hit", 0.6, { target = creep, walk = false })
	end
	return nil
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1300)

	if sit == "retreat" then
		local near = foes[1]
		if near ~= nil and Cast.Ready(ctx, BLUR) and L.Dist(ctx, near) < 1000 then return L.O(BLUR, "self", "blur out", 0.88) end
		if near ~= nil and Cast.Ready(ctx, STRIKE) and L.Dist(ctx, near) < 700 then
			-- onto a team-mate or a creep further from them
			local best, bd
			local cands = {}
			for _, a in ipairs(L.Allies(ctx, Cast.Range(ctx, STRIKE))) do cands[#cands + 1] = a.unit end
			for _, c in ipairs(ctx.creeps.ally) do cands[#cands + 1] = c end
			for _, c in ipairs(ctx.creeps.neutral or {}) do cands[#cands + 1] = c end
			for _, u in ipairs(cands) do
				if U.valid(u) and Cast.InRange(ctx, STRIKE, u, 0) then
					local gain = U.dist(u:GetLocation(), near.loc) - L.Dist(ctx, near)
					if gain > 400 and (bd == nil or gain > bd) then best, bd = u, gain end
				end
			end
			if best ~= nil then return L.O(STRIKE, "target", "strike away", 0.86, { target = best, walk = false }) end
		end
		if near ~= nil and Cast.Ready(ctx, DAGGER) and L.Dist(ctx, near) < 800 then
			return L.O(DAGGER, "target", "dagger chaser", 0.8, { target = near.unit, walk = false })
		end
		return nil
	end

	if sit == "fight" and (F.shouldFight or F.targetWhy == "kill") then
		local v = F.target
		if v ~= nil and v.unit ~= nil then
			local d = L.Dist(ctx, v)
			if Cast.Ready(ctx, FAN) and #L.Foes(ctx, Cast.Radius(ctx, FAN) - 50) >= 2 then return L.O(FAN, "self", "fan", 0.7) end
			if Cast.Ready(ctx, STRIKE) and d > me.range + 120 and Cast.InRange(ctx, STRIKE, v, 0) then
				return L.O(STRIKE, "target", "strike in", 0.8, { target = v.unit })
			end
			-- dagger: the runner, or a kill from range
			if Cast.Ready(ctx, DAGGER) and Cast.InRange(ctx, DAGGER, v, 0) and (d > me.range + 150 or L.Kills(ctx, "dk" .. v.pid, H.DaggerDmg(ctx, v), v, 0.3)) then
				return L.O(DAGGER, "target", "dagger focus", 0.7, { target = v.unit })
			end
			-- Blur on the way in from far (unseen approach), a strong PA's habit
			if Cast.Ready(ctx, BLUR) and d > 1100 and L.Knows(ctx, "blurin", 0.5) then return L.O(BLUR, "self", "blur in", 0.5) end
		end
		return nil
	end

	if sit == "lane" and Cast.Ready(ctx, DAGGER) then
		-- harass only with mana to spare (the dagger is her last-hit tool first); weak PAs throw it at heroes anyway
		for _, v in ipairs(foes) do
			if Cast.InRange(ctx, DAGGER, v, 0) then
				if L.Kills(ctx, "dl" .. v.pid, H.DaggerDmg(ctx, v), v, 0.3) then return L.O(DAGGER, "target", "dagger kill", 0.8, { target = v.unit, walk = false }) end
				if (me.manaPct > L.Est(ctx, "dm", 0.8) and ctx.danger < 0.7) or L.Sloppy(ctx, "daggerspam", 0.5, 5) then
					return L.O(DAGGER, "target", "dagger harass", 0.45, { target = v.unit, walk = false })
				end
			end
		end
		-- the long last hit (until the core asks H.LastHit itself)
		for _, c in ipairs(ctx.creeps.enemy) do
			if U.valid(c) then
				local o = H.LastHit(ctx, c, c:GetHealth())
				if o ~= nil then return o end
			end
		end
	end
	if (sit == "farm") and Cast.Ready(ctx, DAGGER) and #foes == 0 and me.manaPct > 0.5 then
		local n = ctx.creeps.neutral or {}
		if #n > 0 and U.valid(n[1]) and U.dist(me.loc, n[1]:GetLocation()) > 400 and Cast.InRange(ctx, DAGGER, n[1], 0) then
			return L.O(DAGGER, "target", "dagger pull camp", 0.3, { target = n[1], walk = false })
		end
	end
	return nil
end
return H
