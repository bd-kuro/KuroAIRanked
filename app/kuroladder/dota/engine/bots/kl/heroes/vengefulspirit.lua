-- Vengeful Spirit (heroes2; was core's reference module: the swap save is kept). Position: 5 / 4 (and 1).
--
-- Magic Missile (unit 650, 11-14 s cd): 100-340 damage and a 1.2-1.8 s stun. Strong use: a channel, the start of the
--   kill (the stun others follow up on), the chaser on a team-mate or on herself, the lane kill; weak use: lane harass
--   that leaves no stun for the gank, on a hero already stunned.
-- Wave of Terror (point 1400, 325 wide line at 2000/s, 10-16 s cd): 60-120 damage, -3..-6 armor and less attack for
--   the heroes it crosses, vision. Strong use: through two heroes at the start of a fight, lane harass with mana to
--   spare, scouting; weak use: at nothing.
-- Command Aura (passive), Retribution (innate).
-- Nether Swap (ultimate, unit 850-1100, ally or enemy): swaps places, 150-450 damage on an enemy. Strong use: the save
--   of a team-mate about to die (she is healthier and further back), pulling a lone enemy hero into her team (her team
--   around her, that hero cut off from his); weak use: swapping into their team herself with nobody to follow.
-- (Wave's armor / attack reduction is not in the data table: the numbers above are the tooltip as remembered, GUESS.)
-- Roles: as pos 5 / 4 the Missile is the lane kill and the peel, Wave harasses with spare mana, the swap saves the
--   cores (pos 1-3 only); as pos 1 (right-click under her own aura) the same spell rules, the build (builds_data for
--   her position) is what changes.
-- Combo: Missile (stun) -> Swap the lone hero into her team -> Wave through them; the steps follow from the order of
--   the rules below on consecutive frames (Missile first, then the pull, then Wave at whoever is lined up).
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_vengefulspirit"

local MISSILE, WAVE, SWAP = "vengefulspirit_magic_missile", "vengefulspirit_wave_of_terror", "vengefulspirit_nether_swap"
H.spells = { [MISSILE] = { manual = true }, [WAVE] = { manual = true }, [SWAP] = { manual = true } }
H.items = { item_force_staff = { mode = "save" }, item_glimmer_cape = { mode = "save" } }

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1400)

	-- 1. Nether Swap as a save: a core about to die is swapped out when she is healthier and further back
	if (sit == "fight" or sit == "retreat") and Cast.Ready(ctx, SWAP) then
		local a = Fight.Save(ctx)
		if a ~= nil and a.unit ~= nil and (a.pos or 5) <= 3 and me.hpPct > 0.5 and Cast.InRange(ctx, SWAP, a.unit)
			and ctx.base ~= nil and U.dist(me.loc, ctx.base) < U.dist(a.loc, ctx.base) - 300 then
			return L.O(SWAP, "target", "swap save", 0.95, { target = a.unit })
		end
	end
	if #foes == 0 then return nil end
	local go = (sit == "fight" or sit == "gank") and (F.shouldFight or F.targetWhy == "kill")
	local v = F.target
	if v ~= nil and (v.unit == nil or not v.live) then v = nil end

	-- 2. Magic Missile: channel, chaser, the start of the kill (not on a stunned hero at the top)
	if Cast.Ready(ctx, MISSILE) then
		local range = Cast.Range(ctx, MISSILE) + 100
		for _, w in ipairs(L.Foes(ctx, range)) do
			if L.Channeling(w) and not L.Immune(w) then return L.O(MISSILE, "target", "missile channel", 0.92, { target = w.unit }) end
		end
		if sit == "retreat" and L.Dist(ctx, foes[1]) < 500 and not L.Immune(foes[1]) then
			return L.O(MISSILE, "target", "missile chaser", 0.86, { target = foes[1].unit, walk = false })
		end
		-- peel: the enemy on a hurt team-mate (a hero within reach of him, not already held); a weak VS forgets
		if (sit == "fight" or sit == "retreat" or sit == "lane") and L.Knows(ctx, "vspeel", 0.35) then
			for _, a in ipairs(L.Allies(ctx, range + 400)) do
				if (a.hpPct or 1) < L.Est(ctx, "vspeelhp", 0.45) then
					for _, w in ipairs(L.Foes(ctx, range, me.loc)) do
						if U.dist(w.loc, a.loc) < (w.melee and 350 or (w.range or 500) + 100) and not L.Immune(w) and not L.Disabled(w) then
							return L.O(MISSILE, "target", "missile peel", 0.88, { target = w.unit })
						end
					end
				end
			end
		end
		if go and v ~= nil and not L.Immune(v) and L.Dist(ctx, v) < range + 150 and (not L.Disabled(v) or L.Sloppy(ctx, "vsstack", 0.6, 5)) then
			return L.O(MISSILE, "target", "missile", 0.8, { target = v.unit })
		end
		if sit == "lane" then
			for _, w in ipairs(L.Foes(ctx, range)) do
				if not L.Immune(w) and L.Kills(ctx, "mm" .. w.pid, Cast.Damage(ctx, MISSILE, w) + L.Dps(ctx, w) * 2, w, 1) then
					return L.O(MISSILE, "target", "missile lane kill", 0.8, { target = w.unit, walk = false })
				end
				if L.Sloppy(ctx, "vsharass", 0.5, 8) then return L.O(MISSILE, "target", "missile harass", 0.45, { target = w.unit, walk = false }) end
			end
		end
	end

	-- 3. Nether Swap: pull a lone enemy into her team (two or more team-mates by her, none of his by him)
	if go and Cast.Ready(ctx, SWAP) and v ~= nil and not L.Immune(v) and Cast.InRange(ctx, SWAP, v, 0) and L.Dist(ctx, v) > 500 then
		local mine = #L.Allies(ctx, 700)
		local his = #L.Foes(ctx, 900, v.loc) - 1
		if (mine >= 2 and his == 0) or L.Sloppy(ctx, "swapinto", 0.4, 10) then return L.O(SWAP, "target", "swap pull", 0.8, { target = v.unit }) end
	end

	-- 4. Wave of Terror: two in the line in a fight, lane harass with mana
	if Cast.Ready(ctx, WAVE) then
		local range = Cast.Range(ctx, WAVE)
		local w = Cast.Val(ctx, WAVE, "wave_width")
		if w <= 0 then w = 325 end
		local endp, n = Cast.BestLine(ctx, L.Foes(ctx, range), w / 2, range)
		if endp ~= nil and n >= 1 then
			if go then return L.O(WAVE, "point", "wave " .. n, 0.6, { loc = endp }) end
			if sit == "lane" and me.manaPct > L.Est(ctx, "wtmana", 0.6) and ctx.danger < 0.85 then return L.O(WAVE, "point", "wave harass", 0.45, { loc = endp, walk = false }) end
		end
	end
	return nil
end
return H
