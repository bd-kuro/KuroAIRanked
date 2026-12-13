-- Pangolier (heroes_d). Positions: 3, 2 (sometimes 4).
--
-- Swashbuckle (vector, dash 575-800, 19-10 s): dashes, then four strikes along a line (attack damage + 25-100,
--   on-hit effects, a 100% slow for 0.6 s). Strong use: dash to the target and slash through it and the hero
--   behind; the escape (dash out); farming a lined-up wave. Weak use: dash into the middle of their team.
--   GUESS: no vector order in the bot API; cast as a point on the target, the slashes are assumed to continue in
--   the dash direction.
-- Shield Crash (no target, 15-6 s): a hop that deals 60-240 to everything within 500 and gives him a shield for each
--   hero hit. Strong use: on 2+ heroes, in Rolling Thunder (bigger), to hop a cliff while running. Weak use: on creeps
--   only in a fight, or with nobody in 500.
-- Lucky Shot (passive): his hits sometimes disarm and take armour.
-- Rolling Thunder (Gyroshell, ult, 1.2 s cast, 10-12 s): he rolls, steered by move orders; hitting a hero stuns
--   1.2 s and bounces him. Strong use: start it out of sight, roll into the clump (2+), hop with Shield Crash; the
--   escape over terrain. Weak use: starting it in their face (1.2 s cast, they see it), rolling into one hero far
--   from his team, steering wide.
-- Roll Up (shard): a short roll that stuns, a save from a disable.
-- Combos: Rolling Thunder -> steer into the pile -> Shield Crash; Swashbuckle -> Shield Crash on the slowed heroes.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_pangolier"

local SWASH, CRASH, GYRO, ROLL, GSTOP = "pangolier_swashbuckle", "pangolier_shield_crash", "pangolier_gyroshell", "pangolier_rollup", "pangolier_gyroshell_stop"
H.spells = { [SWASH] = { manual = true }, [CRASH] = { manual = true }, [GYRO] = { manual = true }, [ROLL] = { manual = true },
	[GSTOP] = { manual = true } }
H.items = { blink = { mode = "both" }, bkb = { minHeroes = 2 }, item_diffusal_blade = { mode = "chase" } }

function H.Rolling(ctx)
	local ok, v = pcall(ctx.bot.HasModifier, ctx.bot, "modifier_pangolier_gyroshell")        -- GUESS: modifier name
	return ok and v == true
end
local function crashR(ctx)
	local r = Cast.Val(ctx, CRASH, "radius")
	return r > 0 and r or 500
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1500)
	local rolling = H.Rolling(ctx)

	-- 1. rolling: Shield Crash when 1+ heroes are about to be hit (bigger in the ball)
	if rolling then
		if Cast.Ready(ctx, CRASH) and #L.Foes(ctx, crashR(ctx) - 100) >= 1 then return L.O(CRASH, "self", "crash in ball", 0.85, { instant = true }) end
		return nil
	end

	-- 2. Roll Up out of a disable in flight / when focused
	if Cast.Ready(ctx, ROLL) and (sit == "retreat" or sit == "fight") and me.hpPct < 0.35 and me.lastHitByHero < 1 then
		return L.O(ROLL, "self", "roll up", 0.85, { instant = true })
	end
	-- 3. escape: Swashbuckle away / Shield Crash hop
	if sit == "retreat" and #L.Foes(ctx, 700) > 0 then
		if Cast.Ready(ctx, SWASH) then
			return L.O(SWASH, "point", "swash out", 0.86, { loc = U.toward(me.loc, ctx.safe or me.loc, Cast.Range(ctx, SWASH) - 20), clamp = true })
		end
		if Cast.Ready(ctx, CRASH) then return L.O(CRASH, "self", "crash hop", 0.8, { instant = true }) end
		return nil
	end
	if #foes == 0 then
		if sit == "farm" or sit == "push" then return H.Farm(ctx, nil) end
		return nil
	end

	if sit == "fight" and (F.shouldFight or F.targetWhy == "kill") then
		-- 4. Rolling Thunder: 2+ heroes in a roll's reach and he is not already in their face (1.2 s cast)
		if Cast.Ready(ctx, GYRO) then
			local loc, n = Cast.BestAoE(ctx, L.Foes(ctx, 1500), 450, 1200)
			local inFace = #L.Foes(ctx, 350) > 0
			local need = L.Knows(ctx, "gyrotwo", 0.4) and 2 or 1
			if loc ~= nil and n >= need and (not inFace or L.Sloppy(ctx, "gyroface", 0.6, 6) or n >= 3) then
				return L.O(GYRO, "self", "rolling thunder " .. n, 0.86)
			end
		end
		-- 5. Shield Crash on 2+, or the focus in reach
		if Cast.Ready(ctx, CRASH) then
			local n = #L.Foes(ctx, crashR(ctx) - 60)
			if n >= 2 or (n >= 1 and F.target ~= nil and L.Dist(ctx, F.target) < crashR(ctx) - 60) then
				return L.O(CRASH, "self", "shield crash " .. n, 0.78, { instant = true })
			end
		end
		-- 6. Swashbuckle onto the focus (not into the middle of their team)
		local v = F.target
		if Cast.Ready(ctx, SWASH) and v ~= nil and v.unit ~= nil and not L.Immune(v) then
			local around = #L.Foes(ctx, 700, v.loc)
			if around <= 2 or L.Sloppy(ctx, "swashdeep", 0.5, 6) then
				return L.O(SWASH, "point", "swashbuckle", 0.74, { loc = v.loc, clamp = true })
			end
		end
		return nil
	end

	-- 7. lane: Swashbuckle through their hero when he is alone near the wave and mana allows
	if sit == "lane" and Cast.Ready(ctx, SWASH) and me.manaPct > L.Est(ctx, "swashlane", 0.6) and ctx.danger < 0.7 then
		local v = L.Weakest(L.Foes(ctx, Cast.Range(ctx, SWASH)))
		if v ~= nil and #L.Foes(ctx, 900, v.loc) <= 1 and (F.odds or 0.5) > 0.5 and L.Knows(ctx, "swashharass", 0.4) then
			return L.O(SWASH, "point", "swash harass", 0.55, { loc = v.loc, walk = false })
		end
	end
	return nil
end

-- Farm: Shield Crash a camp / wave of three, Swashbuckle a line of three (mana spare)
function H.Farm(ctx, group)
	if #L.Foes(ctx, 1400) > 0 or ctx.me.manaPct < 0.4 then return nil end
	local units = (group and group.units) or ctx.creeps.neutral or {}
	if #units == 0 then units = ctx.creeps.enemy end
	if Cast.Ready(ctx, CRASH) and L.CountAt(units, ctx.me.loc, crashR(ctx) - 80) >= 3 then return L.O(CRASH, "self", "crash farm", 0.35) end
	if Cast.Ready(ctx, SWASH) then
		local loc, n = Cast.BestLine(ctx, units, 150, Cast.Range(ctx, SWASH))
		if loc ~= nil and n >= 3 then return L.O(SWASH, "point", "swash farm", 0.33, { loc = loc }) end
	end
	return nil
end

-- While rolling: steer. A custom intent moves the ball through the pile (fight) or home (retreat).
function H.Propose(ctx, out)
	if not H.Rolling(ctx) then return end
	local me, F = ctx.me, ctx.fight
	local to, why
	if ctx.sit == "retreat" or me.hpPct < 0.25 then
		to, why = ctx.safe or ctx.base, "roll home"
	else
		local loc, n = Cast.BestAoE(ctx, L.Foes(ctx, 1600), 300, 1600)
		if loc ~= nil then
			-- a strong Pango aims a bit past them so the bounce carries him through
			if L.Knows(ctx, "rollthrough", 0.45) then loc = U.toward(me.loc, loc, U.dist(me.loc, loc) + 200) end
			to, why = loc, "roll into " .. n
		elseif F.target ~= nil and F.target.live and F.target.loc ~= nil then
			to, why = F.target.loc, "roll at focus"
		end
	end
	if to == nil then return end
	out[#out + 1] = { kind = "custom", score = 0.92, src = "hero", ttl = 0.3, why = why, modeKind = "attack",
		act = function(c) return c.act.move(to, why) end }
end

return H
