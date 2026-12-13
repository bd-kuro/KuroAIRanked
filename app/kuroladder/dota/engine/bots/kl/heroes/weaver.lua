-- Weaver (heroes2). Position: 1 / 4 (and 2).
--
-- The Swarm (point 3000, 20-44 s cd): 12 beetles fly out in a line and latch onto the units they meet, biting and taking
--   armor for 16 s. Strong use: through the enemy heroes at the start of a fight (armor off for his hits), for vision;
--   weak use: into a creep wave.
-- Shukuchi (no target, 6-15 s cd): invisible and fast (phases) for 4 s, 100-190 damage to each enemy he passes. Strong
--   use: the escape, the approach / chase, farming a wave by walking through it; weak use: pressed while revealed
--   (dust / sentry) or with nothing to do.
-- Geminate Attack (attack modifier, autocast in the game): a second attack. Strong use: on heroes, always.
-- Time Lapse (ultimate, no target; ally version with scepter): back to where he was 5 s ago with that hp and mana, all
--   debuffs removed. Strong use: when he has lost a lot of hp in the last seconds and is about to die (the hp comes back);
--   weak use: at a moment when 5 s ago he was no better off, or late (dead).
-- Threads of Fate (innate).
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_weaver"

local SWARM, SHUKUCHI, GEMINATE, LAPSE, LAPSE_ALLY = "weaver_the_swarm", "weaver_shukuchi", "weaver_geminate_attack", "weaver_time_lapse",
	"weaver_time_lapse_ally"
H.spells = { [SWARM] = { manual = true }, [SHUKUCHI] = { manual = true }, [GEMINATE] = { manual = true }, [LAPSE] = { manual = true },
	[LAPSE_ALLY] = { manual = true } }
H.items = { bkb = { minHeroes = 2 } }

-- his own hp over the last 5 s (numbers only, kept per bot): what Time Lapse would give back
local function hpHistory(ctx)
	local hm = L.Mem(ctx)
	local t = GameTime()
	hm.hpHist = hm.hpHist or {}
	local h = hm.hpHist
	if #h == 0 or t - h[#h][1] >= 0.25 then h[#h + 1] = { t, ctx.me.hp } end
	while #h > 0 and t - h[1][1] > 6 do table.remove(h, 1) end
	-- the hp about 5 s ago
	local back
	for i = 1, #h do if t - h[i][1] <= 5.2 then back = h[i][2] break end end
	return back
end
H.HpBack = hpHistory

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local back = hpHistory(ctx)

	-- 1. Time Lapse: about to die and 5 s ago he had much more
	if Cast.Ready(ctx, LAPSE) and back ~= nil then
		local gain = back - me.hp
		local dying = me.hpPct < L.Est(ctx, "lapsehp", 0.25) and me.lastHitByHero < 1.5
		if dying and (gain > me.maxHp * 0.25 or L.Sloppy(ctx, "lapsewaste", 0.6, 6)) then
			return L.O(LAPSE, "self", "time lapse", 0.95, { instant = true })
		end
	end
	if Cast.Ready(ctx, LAPSE_ALLY) then
		local a = Fight.Save(ctx)
		if a ~= nil and a.unit ~= nil and a.unit ~= ctx.bot and Cast.InRange(ctx, LAPSE_ALLY, a.unit, 50) then
			return L.O(LAPSE_ALLY, "target", "time lapse ally", 0.9, { target = a.unit })
		end
	end

	local foes = L.Foes(ctx, 1600)
	local go = (sit == "fight" or sit == "gank") and (F.shouldFight or F.targetWhy == "kill")
	local v = F.target
	if v ~= nil and (v.unit == nil or not v.live) then v = nil end

	-- 2. Shukuchi out
	if Cast.Ready(ctx, SHUKUCHI) and sit == "retreat" and #foes > 0 then return L.O(SHUKUCHI, "self", "shukuchi out", 0.86, { instant = true }) end

	if #foes > 0 then
		-- 3. The Swarm through their heroes as the fight starts (not into a wave at the top)
		if Cast.Ready(ctx, SWARM) and go then
			local endp, n = Cast.BestLine(ctx, L.Foes(ctx, 1500), 250, 1500)
			if endp ~= nil and n >= 1 then
				local creeps = L.CountAt(ctx.creeps.enemy, U.toward(me.loc, endp, 500), 400)
				if n >= 2 or creeps <= 2 or L.Sloppy(ctx, "swarmwave", 0.6, 8) then return L.O(SWARM, "point", "swarm " .. n, 0.7, { loc = endp }) end
			end
		end
		-- 4. Shukuchi onto a runner out of reach
		if Cast.Ready(ctx, SHUKUCHI) and go and v ~= nil and L.Dist(ctx, v) > me.range + 250 then
			return L.O(SHUKUCHI, "self", "shukuchi chase", 0.65, { instant = true })
		end
		-- 5. Geminate on the hero he hits
		if Cast.Ready(ctx, GEMINATE) and v ~= nil and not L.Immune(v) and L.Dist(ctx, v) <= me.range + me.hull + 40 then
			if (go or (sit == "lane" and ctx.danger < 0.85)) and not L.Sloppy(ctx, "gemforget", 0.6, 6) then
				return L.O(GEMINATE, "target", "geminate", 0.55, { target = v.unit, attack = true, walk = false })
			end
		end
	end
	if (sit == "farm" or sit == "push") and #foes == 0 then
		local o = H.Farm(ctx, { units = (#(ctx.creeps.neutral or {}) > 0) and ctx.creeps.neutral or ctx.creeps.enemy })
		if o ~= nil then return o end
	end
	return nil
end

-- Shukuchi through a wave / camp of three or more (it damages each once)
function H.Farm(ctx, group)
	if not Cast.Ready(ctx, SHUKUCHI) or ctx.me.manaPct < 0.4 then return nil end
	if L.CountAt(group and group.units or {}, ctx.me.loc, 500) >= 3 and L.Knows(ctx, "shukufarm", 0.35) then
		return L.O(SHUKUCHI, "self", "shukuchi farm", 0.3)
	end
	return nil
end
return H
