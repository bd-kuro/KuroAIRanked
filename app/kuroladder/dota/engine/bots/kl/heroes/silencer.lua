-- Silencer (heroes2). Position: 4 / 5 (and 2).
--
-- Arcane Curse (point 850, 350 radius, 16-22 s cd): 16-40 magic damage a second for 6 s and a slow; the curse is
--   paused / extended while the target is silenced. Strong use: on two or more heroes in a fight, on the hero about
--   to be silenced (Last Word / Global Silence make it tick longer), lane harass with mana to spare; weak use: on a
--   lone hero walking out of it, on creeps.
-- Glaives of Wisdom (attack modifier, autocast in the game; the API casts it each hit): extra magic damage from his
--   intelligence and a stolen-intelligence debuff. Strong use: every hit on a hero (lane harass, fights), never on
--   creeps (mana); weak bots forget it.
-- Last Word (unit 900, 10-22 s cd): a 4 s mark; when it ends, or as soon as the target casts, it deals 120-240 (+ an
--   intelligence multiplier) and silences 3-6 s. Strong use: the enemy's key caster as the fight starts (it cannot
--   cast to escape it), the kill in lane; weak use: on the hero that is already silenced, or a right-clicker.
-- Global Silence (ultimate, no target, 120 s cd): every enemy hero is silenced 4.5-6 s. Strong use: at the moment the
--   big fight starts (three or more of them committed near his team, before they cast), or to stop their initiation
--   on a team-mate; weak use: on one hero, or after they have cast everything.
-- Brain Drain (innate passive).
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local World = require(GetScriptDirectory() .. "/kl/world")
local H = {}
H.name = "npc_dota_hero_silencer"

local CURSE, GLAIVES, WORD, GLOBAL = "silencer_curse_of_the_silent", "silencer_glaives_of_wisdom", "silencer_last_word", "silencer_global_silence"
H.spells = { [CURSE] = { manual = true }, [GLAIVES] = { manual = true }, [WORD] = { manual = true }, [GLOBAL] = { manual = true } }
H.items = { item_force_staff = { mode = "save" }, item_glimmer_cape = { mode = "save" } }

local function silenced(v)
	local u = v and v.unit
	if u == nil or not U.seen(u) then return false end
	local ok, s = pcall(u.IsSilenced, u)
	return ok and s == true
end
-- how much this hero's spells matter: casters (more mana, a stun kit seen) over right-clickers
local function casterValue(v, ctx)
	local val = (v.maxMana or 400) / 100
	if v.stunsUp then val = val + 3 end
	if v.blinkUp then val = val + 2 end
	if (L.PosOf(v, ctx) or 3) >= 4 then val = val + 1 end
	return val
end

-- enemies committed to a fight near his team (live, within 1200 of him or a team-mate who is in the fight)
function H.Committed(ctx)
	local seen, n = {}, 0
	local spots = { ctx.me.loc }
	for _, a in ipairs(ctx.allies) do if a.alive and a.loc then spots[#spots + 1] = a.loc end end
	for _, a in pairs(ctx.W.allies or {}) do if a.alive and a.loc then spots[#spots + 1] = a.loc end end
	for _, v in ipairs(World.Enemies(ctx)) do
		if v.live and v.loc and not seen[v.pid] and not silenced(v) then
			for _, p in ipairs(spots) do
				if U.dist(p, v.loc) <= 1200 then seen[v.pid] = true n = n + 1 break end
			end
		end
	end
	return n
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1400)

	-- 1. Global Silence: the fight starts (three committed, or two with the read on our side); a save on a team-mate
	if Cast.Ready(ctx, GLOBAL) and (sit == "fight" or sit == "defend" or sit == "retreat" or sit == "gank" or sit == "farm" or sit == "lane") then
		local n = H.Committed(ctx)
		local need = (F.odds or 0.5) > 0.5 and 2 or 3
		if n >= need and (F.shouldFight or sit == "defend" or sit == "retreat" or n >= 3) and not L.Sloppy(ctx, "gslate", 0.4, 6) then
			return L.O(GLOBAL, "self", "global silence " .. n, 0.9, { instant = n >= 3 })
		end
		if n == 1 and sit == "fight" and L.Sloppy(ctx, "gsone", 0.5, 10) then return L.O(GLOBAL, "self", "global silence 1", 0.6) end
	end

	-- 2. Last Word: the caster as the fight starts, the lane kill
	if Cast.Ready(ctx, WORD) and #foes > 0 then
		local range = Cast.Range(ctx, WORD) + 100
		if sit == "fight" and (F.shouldFight or F.targetWhy == "kill") then
			local best, bv
			for _, v in ipairs(L.Foes(ctx, range)) do
				if not L.Immune(v) and (not silenced(v) or L.Sloppy(ctx, "wordsil", 0.6, 6)) then
					local val = casterValue(v, ctx)
					if L.Sloppy(ctx, "wordnear", 0.5, 6) then val = -L.Dist(ctx, v) end
					if bv == nil or val > bv then best, bv = v, val end
				end
			end
			if best ~= nil then return L.O(WORD, "target", "last word", 0.8, { target = best.unit }) end
		elseif sit == "lane" or sit == "gank" then
			for _, v in ipairs(L.Foes(ctx, range)) do
				if not L.Immune(v) and L.Kills(ctx, "lw" .. v.pid, Cast.Damage(ctx, WORD, v) + Cast.Damage(ctx, CURSE, v) * 0.5, v, 4) then
					return L.O(WORD, "target", "last word kill", 0.75, { target = v.unit, walk = false })
				end
			end
		end
	end

	-- 3. Arcane Curse: clumps and silenced heroes in a fight, harass in lane
	if Cast.Ready(ctx, CURSE) and #foes > 0 then
		local radius = Cast.Radius(ctx, CURSE)
		if radius <= 0 then radius = 350 end
		local range = Cast.Range(ctx, CURSE) + 100
		local heroes = L.Foes(ctx, range + radius)
		local loc, n = Cast.BestAoE(ctx, heroes, radius - 40, range)
		if loc ~= nil then
			if sit == "fight" and (n >= 2 or (F.shouldFight and n >= 1)) then return L.O(CURSE, "point", "curse " .. n, 0.7, { loc = loc }) end
			if sit == "lane" and me.manaPct > L.Est(ctx, "cursemana", 0.55) and ctx.danger < 0.8 then
				return L.O(CURSE, "point", "curse harass", 0.5, { loc = loc, walk = false })
			end
		end
	end

	-- 4. Glaives on the hero he hits (never creeps)
	if Cast.Ready(ctx, GLAIVES) then
		local v = F.target
		if v ~= nil and v.unit ~= nil and not L.Immune(v) and L.Dist(ctx, v) <= me.range + me.hull + 40 then
			local fight = sit == "fight" and (F.shouldFight or F.targetWhy == "kill")
			local lane = sit == "lane" and me.manaPct > 0.3 and ctx.danger < 0.85
			if (fight or lane) and not L.Sloppy(ctx, "glaiveforget", 0.6, 6) then
				return L.O(GLAIVES, "target", "glaive", 0.55, { target = v.unit, attack = true, walk = false })
			end
		end
	end
	return nil
end

-- Lane: a ranged support who trades with Glaives (posture trade; the core keeps the creep line)
function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.5)
	return plan
end
return H
