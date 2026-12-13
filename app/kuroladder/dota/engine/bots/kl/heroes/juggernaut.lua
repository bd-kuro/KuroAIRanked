-- Juggernaut (heroes2). Position: 1.
--
-- Blade Fury (no target, 18-30 s cd): 5 s spin, debuff immune (a basic dispel on cast), 85-175 magic damage a second
--   in 260 around him; he can walk while spinning. Strong use: the escape (immune, dispels the slow / root on him),
--   the lane kill on a hero who cannot outrun him or is held, farming a wave / camp. Weak use: spinning a hero who
--   simply walks out of 260, spinning at full hp into nothing.
-- Healing Ward (point 350, 60 s cd): a ward that heals 2-5% max hp a second in 400 and follows orders. Strong use:
--   after a fight or a trade, behind himself (away from them), in a fight his team holds; weak use: dropped in front
--   where the enemy kills it with one hit.
-- Blade Dance (passive crit), Bladeform (innate passive).
-- Omnislash (unit 450, ultimate): invulnerable for 3-3.5 s and slashes units within 425 of the target, faster than
--   his attacks. Strong use: on an isolated target (no creeps and few heroes around it to take the slashes) that it
--   kills, and as a dodge (invulnerable) when a big spell is coming. Weak use: into a creep wave where the slashes go
--   to creeps, on a full-hp tank.
-- Swift Slash (scepter, unit 450): a 1 s Omnislash; the same reading, smaller.
-- Combos: Blade Fury on top of the target after a team-mate's stun; Omnislash once the target is alone; Healing Ward
--   with the fight still on so the team heals under it.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_juggernaut"

local FURY, WARD, OMNI, SWIFT = "juggernaut_blade_fury", "juggernaut_healing_ward", "juggernaut_omni_slash", "juggernaut_swift_slash"
H.spells = { [FURY] = { manual = true }, [WARD] = { manual = true }, [OMNI] = { manual = true }, [SWIFT] = { manual = true } }
H.items = { bkb = { minHeroes = 2 }, item_manta = { mode = "dodge" } }

local function furyR(ctx)
	local r = Cast.Val(ctx, FURY, "blade_fury_radius")
	return r > 0 and r or 260
end

-- units an Omnislash on v would spread its slashes over (v included): heroes and creeps within the slash radius
local function omniCrowd(ctx, v, radius)
	local n = 1
	for _, w in ipairs(L.Foes(ctx, radius, v.loc)) do if w ~= v then n = n + 1 end end
	n = n + L.CountAt(ctx.creeps.enemy, v.loc, radius) + L.CountAt(ctx.creeps.neutral or {}, v.loc, radius)
	return n
end

-- Expected Omnislash damage on v: slashes over the duration (faster than his attacks by the rate multiplier) with the
-- bonus damage and the average crit, shared out over the crowd. An estimate (GUESS on the slash rate formula).
function H.OmniDmg(ctx, v, name)
	name = name or OMNI
	local dur = Cast.Val(ctx, name, "duration")
	if dur <= 0 then dur = 3 end
	local mult = Cast.Val(ctx, OMNI, "attack_rate_multiplier")
	if mult <= 0 then mult = 1.4 end
	local per = ctx.me.dmg + Cast.Val(ctx, OMNI, "bonus_damage")
	local cm, cc = Cast.Val(ctx, "juggernaut_blade_dance", "blade_dance_crit_mult"), Cast.Val(ctx, "juggernaut_blade_dance", "blade_dance_crit_chance")
	if cm > 100 and cc > 0 then per = per * (1 + (cm / 100 - 1) * cc / 100) end
	local slashes = dur / math.max(0.15, ctx.me.aps / mult)
	local radius = Cast.Val(ctx, OMNI, "omni_slash_radius")
	if radius <= 0 then radius = 425 end
	local crowd = omniCrowd(ctx, v, radius)
	if L.Sloppy(ctx, "omnicrowd", 0.8, 8) then crowd = 1 end           -- a weak Jugg does not count the creeps
	return Cast.Resist(v, per * slashes / crowd, "physical"), crowd
end

-- seconds Blade Fury stays on v: held, slower than him, or melee and fighting
local function furyStick(ctx, v)
	if L.Disabled(v) or L.Rooted(v) then return 2.5 end
	if (ctx.me.ms or 300) >= (v.ms or 300) + 15 then return 4 end
	if v.melee then return 2 end
	return 1
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1300)
	local r = furyR(ctx)

	-- 1. Blade Fury out: hit, hurt, foes on him (also the dispel of a root / slow), or a disable in sight on a strong bot
	if Cast.Ready(ctx, FURY) and #foes > 0 then
		local close = #L.Foes(ctx, 700)
		local danger = (sit == "retreat" and close > 0 and me.lastHitByHero < 2) or (me.rooted and close > 0)
			or (sit == "fight" and me.hpPct < 0.35 and me.lastHitByHero < 1.2 and (F.threatToMe or 0) > me.hp * 0.2)
		if danger then return L.O(FURY, "self", "fury out", 0.9, { instant = true }) end
	end

	-- 2. Omnislash / Swift Slash: the kill on an isolated target, a weak Jugg into anything
	if sit == "fight" or sit == "lane" or sit == "gank" then
		for _, name in ipairs({ OMNI, SWIFT }) do
			if Cast.Ready(ctx, name) then
				local best, bd
				for _, v in ipairs(L.Foes(ctx, Cast.Range(ctx, name) + 250)) do
					if not v.unit:IsInvulnerable() then
						local dmg = H.OmniDmg(ctx, v, name) + (L.Disabled(v) and L.Dps(ctx, v) * 1 or 0)
						if L.Kills(ctx, "omni" .. v.pid, dmg, v, 1.0) and (bd == nil or L.Hp(v) < bd) then best, bd = v, L.Hp(v) end
					end
				end
				if best == nil and sit == "fight" and F.shouldFight and F.target ~= nil and F.target.unit ~= nil and L.Sloppy(ctx, "omniany", 0.6, 8)
					and L.Dist(ctx, F.target) < Cast.Range(ctx, name) + 200 then
					best = F.target
				end
				if best ~= nil then return L.O(name, "target", name == OMNI and "omnislash" or "swift slash", 0.88, { target = best.unit }) end
			end
		end
	end

	-- 3. Blade Fury for the kill: the target stays in the spin long enough
	if Cast.Ready(ctx, FURY) and (sit == "fight" or sit == "lane" or sit == "gank") then
		local v = F.target
		if v ~= nil and v.unit ~= nil and not L.Immune(v) and L.Dist(ctx, v) <= r - 40 then
			local dps = Cast.Val(ctx, FURY, "blade_fury_damage")
			local dmg = Cast.Resist(v, dps * furyStick(ctx, v), "magical") + L.Dps(ctx, v) * furyStick(ctx, v) * 0.5
			if L.Kills(ctx, "fury" .. v.pid, dmg, v, 0.5) or (sit == "fight" and F.shouldFight and L.Sloppy(ctx, "furyany", 0.5, 8)) then
				return L.O(FURY, "self", "fury kill", 0.8)
			end
		end
	end

	-- 4. Healing Ward: after the fight, or in one the team holds; behind him (a weak Jugg drops it toward them)
	if Cast.Ready(ctx, WARD) then
		local hurt = me.hpPct < 0.55
		local hurtAllies = 0
		for _, a in ipairs(L.Allies(ctx, 500)) do if (a.hpPct or 1) < 0.6 then hurtAllies = hurtAllies + 1 end end
		local quiet = #L.Foes(ctx, 900) == 0
		if (hurt or hurtAllies >= 2) and ((quiet and sit ~= "retreat") or (sit == "fight" and F.shouldFight and F.odds > 0.55)) then
			local to = ctx.safe or ctx.base
			local spot = me.loc
			if to ~= nil then spot = U.toward(me.loc, to, 200) end
			local near = foes[1]
			if near ~= nil and L.Sloppy(ctx, "wardfront", 0.6, 10) then spot = U.toward(me.loc, near.loc, 250) end
			return L.O(WARD, "point", "healing ward", 0.6, { loc = spot, walk = false })
		end
	end

	-- 5. farm: spin a wave or camp of three or more with nobody around (mana to spare)
	if (sit == "farm" or sit == "push") and Cast.Ready(ctx, FURY) and #foes == 0 and me.manaPct > 0.5 then
		local n = L.CountAt(ctx.creeps.enemy, me.loc, r) + L.CountAt(ctx.creeps.neutral or {}, me.loc, r)
		if n >= 3 and L.Knows(ctx, "furyfarm", 0.3) then return L.O(FURY, "self", "fury farm " .. n, 0.35) end
	end
	return nil
end

function H.Farm(ctx, group)
	if not Cast.Ready(ctx, FURY) or ctx.me.manaPct < 0.5 or #L.Foes(ctx, 1300) > 0 then return nil end
	local n = L.CountAt(group and group.units or {}, ctx.me.loc, furyR(ctx))
	if n >= 3 then return L.O(FURY, "self", "fury farm " .. n, 0.35) end
	return nil
end
-- Dodge: Blade Fury's debuff immunity takes a disable / big nuke that is still in flight
function H.Dodge(ctx, th)
	if th.kind ~= "tracking" or th.eta < 0.05 or not Cast.Ready(ctx, FURY) or not L.ThreatBad(th, 300) then return nil end
	if not L.Knows(ctx, "furydodge", 0.4) then return nil end
	return L.O(FURY, "self", "fury dodge", 0.95)
end

return H
