-- Lifestealer (heroes2). Position: 1 (and 3).
--
-- Rage (no target, 17-21 s cd; Unfettered is the facet version): debuff immunity 3-6 s (a dispel on cast), 80% magic
--   resistance, speed. Strong use: the moment a disable / nuke burst is on him or coming (seen casting, he is slowed or
--   rooted), to chase through slows, to walk out; weak use: pressed with nobody casting, so it is down when the stun
--   comes.
-- Open Wounds (unit 300-600, 15-30 s cd): a 50% slow that decays over 7 s, his team heals 20-50% of the damage done to
--   the target. Strong use: the catch on the fight target / a runner; weak use: on a hero already held.
-- Feast (passive), Ghoul Frenzy (innate passive).
-- Infest (ultimate, unit 150, ally or creep): he hides inside; Consume (shown while inside) bursts out for 150-400 in
--   600 around. Strong use: the escape into a team-mate or a creep away from them, the gank inside a team-mate (burst
--   out next to the target with the slow), the burst when it kills; weak use: bursting out with nothing near, or into
--   their team.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_life_stealer"

local RAGE, UNFET, WOUNDS, INFEST, CONSUME = "life_stealer_rage", "life_stealer_unfettered", "life_stealer_open_wounds", "life_stealer_infest",
	"life_stealer_consume"
H.spells = { [RAGE] = { manual = true }, [UNFET] = { manual = true }, [WOUNDS] = { manual = true }, [INFEST] = { manual = true },
	[CONSUME] = { manual = true } }
H.items = { bkb = { minHeroes = 3 }, item_abyssal_blade = { mode = "init" } }

local function rage(ctx) return Cast.Ready(ctx, RAGE) and RAGE or (Cast.Ready(ctx, UNFET) and UNFET or nil) end

-- an enemy in reach is seen casting (a player reads the animation) and the bot is close enough to be the target
local function castAtMe(ctx)
	for _, v in ipairs(L.Foes(ctx, 900)) do
		local ok, ab = pcall(v.unit.GetCurrentActiveAbility, v.unit)
		if ok and ab ~= nil then return true end
	end
	return false
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1400)

	-- 0. inside a host (Consume shown): burst out when it kills, the fight is on next to him, or the danger passed
	if Cast.Ready(ctx, CONSUME) then
		local dmg = Cast.Val(ctx, INFEST, "damage")
		local near = L.Foes(ctx, 550)
		for _, v in ipairs(near) do
			if not L.Immune(v) and L.Kills(ctx, "cons" .. v.pid, Cast.Resist(v, dmg, "magical") + L.Dps(ctx, v) * 1.5, v, 0.3) then
				return L.O(CONSUME, "self", "consume kill", 0.9, { instant = true })
			end
		end
		if #near > 0 and (sit == "fight" or sit == "gank") and F.shouldFight and #near <= #L.Allies(ctx, 900) + 1 then
			return L.O(CONSUME, "self", "consume fight", 0.8, { instant = true })
		end
		if #foes == 0 and me.hpPct > 0.6 and L.Knows(ctx, "consumesafe", 0.2) then return L.O(CONSUME, "self", "consume safe", 0.5) end
		return nil
	end

	-- 1. Rage: a disable or a burst on him now; a weak Lifestealer presses it early
	local r = rage(ctx)
	if r ~= nil and #foes > 0 and (sit == "fight" or sit == "retreat" or sit == "gank") then
		local held = me.rooted or me.lastHitByHero < 0.5 and (F.threatToMe or 0) > me.hp * 0.25
		if held or (castAtMe(ctx) and L.Knows(ctx, "ragecast", 0.35)) then return L.O(r, "self", "rage", 0.92, { instant = true }) end
		if sit == "fight" and L.Sloppy(ctx, "rageearly", 0.6, 8) then return L.O(r, "self", "rage early", 0.6) end
	end

	-- 2. Infest out: into a team-mate or a creep further from them, about to die
	if Cast.Ready(ctx, INFEST) and sit == "retreat" and #foes > 0 and me.hpPct < 0.3 and me.lastHitByHero < 2 then
		local near = foes[1]
		local best, bg
		local cands = {}
		for _, a in ipairs(L.Allies(ctx, 600)) do cands[#cands + 1] = a.unit end
		for _, c in ipairs(ctx.creeps.ally) do cands[#cands + 1] = c end
		for _, c in ipairs(ctx.creeps.neutral or {}) do cands[#cands + 1] = c end
		for _, u in ipairs(cands) do
			if U.valid(u) and U.dist(me.loc, u:GetLocation()) < 450 then
				local gain = U.dist(u:GetLocation(), near.loc) - L.Dist(ctx, near)
				if bg == nil or gain > bg then best, bg = u, gain end
			end
		end
		if best ~= nil and bg > -150 then return L.O(INFEST, "target", "infest out", 0.88, { target = best }) end
	end

	-- 3. Open Wounds: the catch on the target (not one already held)
	if Cast.Ready(ctx, WOUNDS) and #foes > 0 then
		local v = F.target
		local go = (sit == "fight" or sit == "gank") and (F.shouldFight or F.targetWhy == "kill")
		if go and v ~= nil and v.unit ~= nil and not L.Immune(v) and (not L.Disabled(v) or L.Sloppy(ctx, "woundsheld", 0.5, 6))
			and L.Dist(ctx, v) < Cast.Range(ctx, WOUNDS) + 250 then
			return L.O(WOUNDS, "target", "open wounds", 0.75, { target = v.unit })
		end
		if sit == "lane" and v ~= nil and v.unit ~= nil and L.Kills(ctx, "owl" .. v.pid, L.Dps(ctx, v) * 4, v, 1) then
			return L.O(WOUNDS, "target", "wounds lane kill", 0.7, { target = v.unit })
		end
	end
	return nil
end
-- Dodge: Rage (debuff immunity) before a disable in flight lands
function H.Dodge(ctx, th)
	local r = rage(ctx)
	if th.kind ~= "tracking" or th.eta < 0.05 or r == nil or not L.ThreatBad(th, 350) then return nil end
	if not L.Knows(ctx, "ragedodge", 0.35) then return nil end
	return L.O(r, "self", "rage dodge", 0.95)
end

return H
