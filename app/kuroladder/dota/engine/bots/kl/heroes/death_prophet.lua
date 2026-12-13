-- Death Prophet (heroes_b). Positions: 2, 3.
--
-- Crypt Swarm (unit 900 along a widening line, 110 -> 300, cast point 0.2): 100-325 magic to everything on it.
--   Strong use: through the hero and his creeps in lane (harass + last hits), the wave, the finish; weak use: on one
--   creep with the mana for Silence gone.
-- Silence (point 900, 450, cast point 0.2): 3.5-5 s silence. Strong use: on the casters before they cast (the fight
--   opener against magic heroes), the channel stop, the escape hero who needs his spell to leave; weak use: on a
--   lone right-clicker who never needed a spell.
-- Spirit Siphon (unit 500, charges): drains a hero for 6 s while she stays in reach (breaks 250 past it), heals her.
--   Strong use: lane sustain on a hero who cannot punish her, the fight target; weak use: on a hero who simply walks out.
-- Exorcism (ult, 40 s): spirits that hit heroes and buildings around her and heal her back. Strong use: as a fight
--   starts with heroes in 700, or on a tower push with her team; weak use: popped with nothing to hit.
-- Witchcraft (innate): a spirit on her hits.
-- Combos: Silence the casters -> Exorcism -> Siphon the target; Crypt Swarm through hero + wave in lane.
-- Roles: pos 2 pushes towers with Exorcism and wins trades with Siphon; pos 3 the same from the offlane.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_death_prophet"

local SWARM, SILENCE, SIPHON, EXORCISM = "death_prophet_carrion_swarm", "death_prophet_silence", "death_prophet_spirit_siphon",
	"death_prophet_exorcism"
H.spells = { [SWARM] = { manual = true }, [SILENCE] = { manual = true }, [SIPHON] = { manual = true }, [EXORCISM] = { manual = true } }
H.items = { bkb = { minHeroes = 2 } }

local function caster(v)
	local hd = L.HeroData[v.name or ""]
	return L.Channeling(v) or (hd ~= nil and (hd.attr == "int" or hd.attr == "all"))
end
local function silR(ctx)
	local r = Cast.Val(ctx, SILENCE, "radius")
	return r > 0 and r or 450
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1500)

	-- 1. Silence: channels, then the casters as the fight opens (two in the circle, or one caster)
	if Cast.Ready(ctx, SILENCE) and #foes > 0 then
		local range = Cast.Range(ctx, SILENCE)
		for _, v in ipairs(L.Foes(ctx, range + 200)) do
			if L.Channeling(v) and not L.Immune(v) then return L.O(SILENCE, "point", "silence channel", 0.92, { loc = v.loc }) end
		end
		if (sit == "fight" or sit == "gank") and F.shouldFight then
			local cands = {}
			for _, v in ipairs(L.Foes(ctx, range + silR(ctx))) do
				if not L.Immune(v) and (caster(v) or L.Sloppy(ctx, "silanyone", 0.7, 8)) then cands[#cands + 1] = v end
			end
			local loc, n = Cast.BestAoE(ctx, cands, silR(ctx) - 60, range)
			if loc ~= nil and n >= 1 then return L.O(SILENCE, "point", "silence " .. n, 0.82, { loc = loc }) end
		end
		if sit == "retreat" and me.lastHitByHero < 2 then
			local v = foes[1]
			if v ~= nil and caster(v) and L.Dist(ctx, v) <= range then return L.O(SILENCE, "point", "silence chaser", 0.85, { loc = v.loc }) end
		end
	end

	-- 2. Exorcism as the fight starts, or on a tower push
	if Cast.Ready(ctx, EXORCISM) then
		local fighting = (sit == "fight" or sit == "gank") and F.shouldFight and #L.Foes(ctx, 700) >= 1
		local tw = ctx.towers and ctx.towers.enemy
		local pushing = sit == "push" and tw ~= nil and U.valid(tw) and U.dist(me.loc, tw:GetLocation()) < 700 and #L.Allies(ctx, 1200) >= 1
		if fighting or pushing or (sit == "fight" and L.Sloppy(ctx, "exonothing", 0.7, 10)) then
			return L.O(EXORCISM, "self", pushing and "exorcism push" or "exorcism", 0.85)
		end
	end

	-- 3. Spirit Siphon on the target (charges)
	if Cast.Ready(ctx, SIPHON) and (sit == "fight" or sit == "gank" or sit == "lane") then
		local v = (sit == "lane") and foes[1] or F.target
		if v ~= nil and v.live and U.seen(v.unit) and L.Dist(ctx, v) <= Cast.Range(ctx, SIPHON) then
			local hm = L.Mem(ctx)
			hm.siphon = hm.siphon or {}
			local c = ctx.mem.casting
			if c ~= nil and c.name == SIPHON and U.isRec(c.target) and c.target.pid ~= nil then hm.siphon[c.target.pid] = c.at end
			local recent = hm.siphon[v.pid] ~= nil and GameTime() - hm.siphon[v.pid] < 5.5      -- a siphon already on it
			local laneOk = sit ~= "lane" or (me.hpPct < 0.85 and ctx.danger < 0.7 and L.Knows(ctx, "siphonlane", 0.35))
			if not recent and laneOk and (sit == "lane" or F.shouldFight) then
				return L.O(SIPHON, "target", "siphon", 0.65, { target = v, walk = sit ~= "lane" })
			end
		end
	end

	-- 4. Crypt Swarm: the fight / finish; lane through hero + creeps
	if Cast.Ready(ctx, SWARM) and #foes > 0 then
		local v = (sit == "lane" or sit == "retreat") and foes[1] or F.target
		if v ~= nil and v.live and U.seen(v.unit) and not L.Immune(v) and L.Dist(ctx, v) <= Cast.Range(ctx, SWARM) then
			local kill = L.Kills(ctx, "swarm" .. v.pid, Cast.Damage(ctx, SWARM, v), v, 0.6)
			if ((sit == "fight" or sit == "gank") and F.shouldFight) or kill then
				return L.O(SWARM, "target", "crypt swarm", 0.75, { target = v })
			end
			if sit == "lane" and me.manaPct > L.Est(ctx, "swarmlane", 0.55) then
				local units = {}
				for _, c in ipairs(ctx.creeps.enemy) do if U.valid(c) then units[#units + 1] = c end end
				units[#units + 1] = v
				local _, n = Cast.BestLine(ctx, units, 150, Cast.Range(ctx, SWARM))
				if n >= 3 then return L.O(SWARM, "target", "swarm harass", 0.5, { target = v, walk = false }) end
			end
		end
	end

	if (sit == "farm" or sit == "push") and #foes == 0 then return H.Farm(ctx, nil) end
	return nil
end

function H.Farm(ctx, group)
	if not Cast.Ready(ctx, SWARM) or ctx.me.manaPct < 0.45 or #L.Foes(ctx, 1300) > 0 then return nil end
	local units = {}
	for _, c in ipairs(ctx.creeps.enemy) do if U.valid(c) then units[#units + 1] = c end end
	for _, c in ipairs(ctx.creeps.neutral or {}) do if U.valid(c) then units[#units + 1] = c end end
	local _, n = Cast.BestLine(ctx, units, 150, Cast.Range(ctx, SWARM))
	if n >= 3 and L.Knows(ctx, "swarmfarm", 0.3) then
		-- Crypt Swarm is unit-targeted: aim it at the nearest creep of the line
		return L.O(SWARM, "target", "swarm farm " .. n, 0.35, { target = units[1] })
	end
	return nil
end

-- Lane: a ranged laner who trades with Siphon up.
function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.4)
	return plan
end
return H
