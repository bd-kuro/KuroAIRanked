-- Underlord (abyssal_underlord) (heroes_c). Position: 3 (also 4).
--
-- Firestorm (point 675, 425 radius, 13-16 s cd): six waves of 30-105 damage over 6 s plus a burn. Strong use: on the
--   wave (lane control and farm), on camps, on heroes who cannot leave it (rooted in the Pit, stunned, a clump in a
--   choke); weak use: on a single moving hero who walks out after the first wave.
-- Pit of Malice (point 675, 400 radius, 15-30 s cd, 12 s pit): roots every enemy hero entering for 1.5-1.8 s, again
--   every 3.6 s. Strong use: on two or more heroes, on the runner, between a diver and a team-mate (the peel), and on
--   the spot before Firestorm; weak use: on one hero in lane for harass so it is down for the gank.
-- Atrophy Aura (passive): enemies near him deal less damage; he gains damage from what dies near him.
-- Fiend's Gate / Dark Portal (ultimate, point, global, 95-115 s cd): a portal pair for 20 s that his team walks
--   through after a 3-3.25 s channel. Strong use: the team joins a fight far away, or a gank through the map, and
--   the way home; weak use: opened when nobody of his team uses it. Here: only to a team-mate who is fighting far
--   away (GUESS on the right distance: over 5000).
-- Raid Boss (innate passive).
-- Combos: Pit -> Firestorm on the rooted heroes.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_abyssal_underlord"

local STORM, PIT, AURA, PORTAL = "abyssal_underlord_firestorm", "abyssal_underlord_pit_of_malice", "abyssal_underlord_atrophy_aura",
	"abyssal_underlord_dark_portal"
H.spells = { [STORM] = { manual = true }, [PIT] = { manual = true }, [PORTAL] = { manual = true } }
H.items = { blink = { mode = "init" } }

local function radius(ctx, name, key, dflt)
	local r = Cast.Val(ctx, name, key)
	return r > 0 and r or dflt
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local t = GameTime()
	local foes = L.Foes(ctx, 1500)
	local go = (sit == "fight" or sit == "gank" or sit == "defend") and (F.shouldFight or F.targetWhy == "kill" or sit == "defend")
	local v = F.target
	if v ~= nil and (not v.live or v.unit == nil) then v = nil end
	local pr = radius(ctx, PIT, "radius", 400)
	local sr = radius(ctx, STORM, "radius", 425)

	-- 1. Pit: two or more, the runner, the peel; Firestorm on it right after
	if Cast.Ready(ctx, PIT) and #foes > 0 then
		local range = Cast.Range(ctx, PIT)
		local cand = L.Foes(ctx, range + pr)
		local loc, n = Cast.BestAoE(ctx, cand, pr - 50, range)
		local placed
		if (go or sit == "retreat") and loc ~= nil and n >= 2 then placed = loc
		elseif go and v ~= nil and L.Dist(ctx, v) <= range + 50 then
			if n >= 1 and (L.HpPct(v) < 0.5 or #cand == 1) then placed = Cast.Lead(ctx, v, 0, 0.25) or v.loc end
		elseif sit == "retreat" and cand[1] ~= nil and L.Dist(ctx, cand[1]) < 600 then
			placed = cand[1].loc
		end
		if placed == nil and (sit == "fight" or sit == "defend" or sit == "retreat") then
			local a = Fight.Save(ctx)
			if a ~= nil and a.loc ~= nil then
				local on = L.Foes(ctx, 500, a.loc)
				if on[1] ~= nil and L.Dist(ctx, on[1]) <= range + 100 then placed = on[1].loc end
			end
		end
		if placed == nil and sit == "lane" and L.Sloppy(ctx, "pitlane", 0.5, 12) and cand[1] ~= nil and L.Dist(ctx, cand[1]) < range then
			placed = cand[1].loc
		end
		if placed ~= nil then
			hm.pitAt, hm.pitLoc = t, placed
			return L.O(PIT, "point", "pit", 0.82, { loc = placed })
		end
	end

	-- 2. Firestorm: on the pit, on held / clumped heroes, waves and camps
	if Cast.Ready(ctx, STORM) then
		local range = Cast.Range(ctx, STORM)
		if hm.pitAt ~= nil and t - hm.pitAt < 2.5 and hm.pitLoc ~= nil and L.Dist(ctx, hm.pitLoc) <= range + 100 then
			return L.O(STORM, "point", "firestorm on pit", 0.8, { loc = hm.pitLoc, instant = true })
		end
		if go and #foes > 0 then
			local cand = L.Foes(ctx, range + sr)
			local loc, n = Cast.BestAoE(ctx, cand, sr - 60, range)
			if loc ~= nil and n >= 2 then return L.O(STORM, "point", "firestorm " .. n, 0.72, { loc = loc }) end
			for _, w in ipairs(cand) do
				if (L.Disabled(w) or L.Rooted(w)) and L.Dist(ctx, w) <= range + 50 then
					return L.O(STORM, "point", "firestorm held", 0.72, { loc = w.loc })
				end
			end
			if v ~= nil and L.Dist(ctx, v) <= range and L.Sloppy(ctx, "stormlone", 0.6, 6) then
				return L.O(STORM, "point", "firestorm lone", 0.5, { loc = v.loc })
			end
		end
		local farming = (sit == "farm" or sit == "push" or sit == "defend") and #foes == 0 and me.manaPct > 0.35
		local laneCtl = sit == "lane" and me.manaPct > 0.55 and me.level >= 3
		if farming or laneCtl then
			local loc, n = Cast.BestAoE(ctx, L.CreepsAt(ctx, me.loc, range + sr), sr - 50, range)
			if loc ~= nil and n >= (laneCtl and 4 or 3) then return L.O(STORM, "point", "firestorm wave " .. n, 0.35, { loc = loc, walk = false }) end
		end
	end

	-- 3. Portal: to a team-mate fighting far away (the team's shared view of its own heroes)
	if Cast.Ready(ctx, PORTAL) and (sit == "idle" or sit == "farm" or sit == "push" or sit == "travel") and #foes == 0 then
		local allies = ctx.W and ctx.W.allies or {}
		for _, a in pairs(allies) do
			if a.alive and a.loc ~= nil and a.intent ~= nil and a.intent.kind == "fight" and a.pid ~= ctx.pid
				and U.dist(a.loc, me.loc) > 5000 and L.Knows(ctx, "portal", 0.4) then
				return L.O(PORTAL, "point", "portal to fight", 0.7, { loc = U.toward(a.loc, me.loc, 600) })
			end
		end
	end
	return nil
end

function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.3)
	return plan
end
return H
