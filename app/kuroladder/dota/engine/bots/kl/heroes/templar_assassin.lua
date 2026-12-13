-- Templar Assassin (heroes_b). Positions: 2, 1.
--
-- Refraction (no target): 3-6 instances that block damage and 3-6 hits with bonus damage, 17 s. Strong use: before a
--   trade or fight, the moment damage starts on her, before farming a camp; weak use: kept while she dies.
-- Meld (no target): invisible while standing still; the next hit adds 50-200 damage and -armor; moving breaks it, and
--   casting it dodges projectiles in flight. Strong use: with the target already in her attack range (no walking), and
--   to dodge a stun projectile; weak use: melding out of range and walking (it breaks with nothing done).
-- Psi Blades (passive): hits spill through the target onto units behind it. Strong use: hitting a creep with the enemy
--   hero behind it in lane.
-- Psionic Trap (ult, point 1600-2000, charges): a trap that slows when sprung (Trap, a free sub-spell); strong use: on
--   the runner's path then sprung, at farm spots for vision; weak use: placed and never sprung.
-- Inner Peace (innate). Combos: Refraction -> Meld -> hit (spill) -> trap the runner and spring it.
-- Roles: pos 2 wins the mid with Meld harass and Refraction trades; pos 1 farms with spill and Refraction.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_templar_assassin"

local REFRACT, MELD, PSI, PTRAP, SPRING, PORT = "templar_assassin_refraction", "templar_assassin_meld", "templar_assassin_psi_blades",
	"templar_assassin_psionic_trap", "templar_assassin_trap", "templar_assassin_trap_teleport"
H.spells = { [REFRACT] = { manual = true }, [MELD] = { manual = true }, [PTRAP] = { manual = true }, [SPRING] = { manual = true },
	[PORT] = { manual = true } }
H.items = { bkb = { minHeroes = 2 } }

local function refracted(ctx)
	local ok, has = pcall(ctx.bot.HasModifier, ctx.bot, "modifier_templar_assassin_refraction_absorb")    -- name GUESSED
	if ok and has == true then return true end
	local lc = ctx.mem.lastCast
	return lc ~= nil and lc.name == REFRACT and GameTime() - lc.at < 8
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1600)
	local hm = L.Mem(ctx)
	local t = GameTime()

	-- 0. spring the trap on the hero it sits under
	if hm.trap ~= nil and t - hm.trap.at > 0.6 and t - hm.trap.at < 25 and Cast.Ready(ctx, SPRING) then
		for _, v in ipairs(foes) do
			if U.dist(v.loc, hm.trap.loc) < 380 then
				hm.trap = nil
				return L.O(SPRING, "self", "spring trap", 0.8, { instant = true })
			end
		end
	end

	-- 1. Refraction: as the damage starts or the fight / trade opens
	if Cast.Ready(ctx, REFRACT) and not refracted(ctx) and #foes > 0 then
		local hit = me.lastHitByHero < 1.5
		local opening = (sit == "fight" or sit == "gank") and F.shouldFight and #L.Foes(ctx, me.range + 400) > 0
		if hit or opening or (sit == "retreat" and #L.Foes(ctx, 900) > 0) then return L.O(REFRACT, "self", "refraction", 0.85, { instant = true }) end
	end

	-- 2. Meld: the target already in reach (no walking), a weak TA melds and walks
	if Cast.Ready(ctx, MELD) and (sit == "fight" or sit == "gank" or sit == "lane") then
		local v = (sit == "lane") and foes[1] or F.target
		if v ~= nil and v.live and U.seen(v.unit) and not L.Immune(v) then
			local d = L.Dist(ctx, v)
			local inReach = d <= me.range + 30 or (L.Sloppy(ctx, "meldwalk", 0.85, 6) and d <= me.range + 500)
			local want = (sit ~= "lane" and F.shouldFight) or (sit == "lane" and me.manaPct > L.Est(ctx, "meldlane", 0.45) and ctx.danger < 0.8)
			if inReach and want then return L.O(MELD, "self", "meld", 0.75) end
		end
	end

	-- 3. Psionic Trap on the runner / chaser
	if Cast.Ready(ctx, PTRAP) and (sit == "fight" or sit == "gank" or sit == "retreat") then
		local v = (sit == "retreat") and foes[1] or F.target
		if v ~= nil and v.live and v.loc ~= nil and L.Dist(ctx, v) <= Cast.Range(ctx, PTRAP) and (sit == "retreat" or L.Dist(ctx, v) > me.range) then
			local loc = Cast.Lead(ctx, v, 0, 0.6) or v.loc
			if L.Knows(ctx, "trap", 0.3) then
				hm.trap = { loc = loc, at = t }
				return L.O(PTRAP, "point", "psionic trap", 0.7, { loc = loc })
			end
		end
	end
	return nil
end

-- Dodge: Meld takes a stun / big nuke projectile still in flight (she stands still for it)
function H.Dodge(ctx, th)
	if th.kind ~= "tracking" or th.eta < 0.05 or not Cast.Ready(ctx, MELD) or not L.ThreatBad(th, 250) then return nil end
	if not L.Knows(ctx, "melddodge", 0.5) then return nil end
	return L.O(MELD, "self", "meld dodge", 0.95, { instant = true })
end

-- Lane: Psi Blades spill makes her the harasser: trade when a creep stands between.
function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.5)
	return plan
end
return H
