-- Necrophos (heroes2). Position: 2 / 3 (and 1).
--
-- Death Pulse (no target, 500 around, 5-8 s cd): 100-280 to enemies and 70-130 heal to allies around. Strong use: lane
--   harass plus last hits on the wave, the heal in fights (himself and team-mates), farm; weak use: pulses with nothing
--   to hit or heal until the mana for Shroud / Scythe is gone.
-- Ghost Shroud (no target, 16-28 s cd): he turns ethereal 3-4.5 s (no physical damage in or out, more magic taken),
--   heals more, slows enemies in 700. Strong use: when right-clickers are on him, to run; weak use: against a magic
--   burst (it amplifies it).
-- Heartstopper Aura (passive), Sadist (innate). Death Seeker (shard) stays with the generic rules.
-- Reaper's Scythe (ultimate, unit 600): stuns 1.5 s, then deals 0.7-0.9 x the target's missing hp. Strong use: when the
--   missing hp kills (counting the stun's 1.5 s of his team's hits), on the low core; weak use: on a full-hp hero (it
--   does almost nothing) or a hero who would have died anyway.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_necrolyte"

local PULSE, SHROUD, SCYTHE = "necrolyte_death_pulse", "necrolyte_ghost_shroud", "necrolyte_reapers_scythe"
H.spells = { [PULSE] = { manual = true }, [SHROUD] = { manual = true }, [SCYTHE] = { manual = true } }
H.items = { bkb = { minHeroes = 2 }, blink = { mode = "init" } }

local function pulseR(ctx)
	local r = Cast.Val(ctx, PULSE, "area_of_effect")
	return r > 0 and r or 500
end

-- does a Scythe kill v? (missing hp at the end of the stun x the factor, the stun's 1.5 s of hits counted)
function H.ScytheKills(ctx, v)
	local k = Cast.Val(ctx, SCYTHE, "damage_per_health")
	if k <= 0 then k = 0.7 end
	local stun = Cast.Val(ctx, SCYTHE, "stun_duration")
	if stun <= 0 then stun = 1.5 end
	local team = L.Dps(ctx, v)
	for _, a in ipairs(L.Allies(ctx, 900, v.loc)) do team = team + 60 end
	if not L.Knows(ctx, "scythestun", 0.35) then team = 0 end
	local hpThen = math.max(1, L.Hp(v) - team * stun)
	local mx = v.maxHp or 1000
	local dmg = Cast.Resist(v, (mx - hpThen) * k, "magical")
	return L.Est(ctx, "scythe" .. v.pid, dmg) >= hpThen, hpThen
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1400)
	local go = (sit == "fight" or sit == "gank" or sit == "lane") and (F.shouldFight or F.targetWhy == "kill" or sit == "lane")

	-- 1. Reaper's Scythe: the kill (not on a hero the team kills anyway in the stun's time)
	if Cast.Ready(ctx, SCYTHE) and go and #foes > 0 then
		local best, bv
		for _, v in ipairs(L.Foes(ctx, Cast.Range(ctx, SCYTHE) + 250)) do
			if not L.Immune(v) and not v.unit:IsInvulnerable() then
				local kills = H.ScytheKills(ctx, v)
				if kills or (sit ~= "lane" and L.Sloppy(ctx, "scythefull", 0.5, 8)) then
					local val = (v.dmg or 50) + (v.level or 1) * 5
					if bv == nil or val > bv then best, bv = v, val end
				end
			end
		end
		if best ~= nil then return L.O(SCYTHE, "target", "scythe", 0.9, { target = best.unit }) end
	end

	-- 2. Ghost Shroud: right-clickers on him (a weak Necro also shrouds into a magic burst)
	if Cast.Ready(ctx, SHROUD) and #foes > 0 and (sit == "fight" or sit == "retreat") and me.lastHitByHero < 1.5 then
		local phys = 0
		for _, v in ipairs(L.Foes(ctx, 700)) do if (v.dmg or 0) / math.max(0.4, v.aps or 1.5) > 60 or v.melee then phys = phys + 1 end end
		if (phys > 0 and me.hpPct < 0.6) or (sit == "retreat" and me.hpPct < 0.4) or L.Sloppy(ctx, "shroudmagic", 0.4, 6) then
			return L.O(SHROUD, "self", "ghost shroud", 0.85, { instant = true })
		end
	end

	-- 3. Death Pulse: heroes in reach, hurt team-mates, the wave
	if Cast.Ready(ctx, PULSE) then
		local r = pulseR(ctx)
		local heroes = #L.Foes(ctx, r - 30)
		local hurt = 0
		for _, a in ipairs(L.Allies(ctx, r - 30)) do if (a.hpPct or 1) < 0.75 then hurt = hurt + 1 end end
		if me.hpPct < 0.75 then hurt = hurt + 1 end
		local creeps = L.CountAt(ctx.creeps.enemy, me.loc, r - 30)
		if (sit == "fight" or sit == "retreat") and (heroes > 0 or hurt > 0) then return L.O(PULSE, "self", "pulse fight", 0.65) end
		if sit == "lane" and heroes > 0 and me.manaPct > L.Est(ctx, "pulsemana", 0.45) then return L.O(PULSE, "self", "pulse harass", 0.5) end
		if (sit == "lane" or sit == "push" or sit == "farm") and creeps >= 3 and me.manaPct > 0.5 and #foes == 0 then return L.O(PULSE, "self", "pulse wave", 0.4) end
		if (sit == "farm") and #(ctx.creeps.neutral or {}) >= 3 and me.manaPct > 0.5 then return L.O(PULSE, "self", "pulse camp", 0.35) end
	end
	return nil
end

function H.Farm(ctx, group)
	if not Cast.Ready(ctx, PULSE) or ctx.me.manaPct < 0.5 then return nil end
	if L.CountAt(group and group.units or {}, ctx.me.loc, pulseR(ctx) - 30) >= 3 then return L.O(PULSE, "self", "pulse farm", 0.35) end
	return nil
end

function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.35)
	return plan
end
return H
