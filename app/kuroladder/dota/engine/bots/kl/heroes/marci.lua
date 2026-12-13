-- Marci (heroes_b). Positions: 4, 3, 2, 1.
--
-- Dispose (unit 175, ally or enemy, cast point 0.2): she throws the unit over her shoulder, 250 behind her; landing
--   damage in 300 and a slow. Strong use: an enemy thrown into her team / under her tower (she stands between him and
--   her team), the enemy on her team-mate thrown off, a team-mate thrown out of a bad spot; weak use: throwing the
--   enemy back toward his own team (she stands on the wrong side).
-- Rebound (vector, ally unit, range 450-750): jumps off a unit of her side and lands ahead, damage + slow in 300.
--   GUESS: cast as a plain unit order, so the jump continues the direction she came from (the order API has no vector).
--   Strong use: the gap closer off an ally creep / hero toward the target, the escape off a unit toward safety.
-- Sidekick (ally hero 600): she and the ally get damage and lifesteal for 7 s, plus a barrier. Strong use: on the core
--   who is hitting (or on herself when alone) as the fight starts; weak use: on a support who is not hitting.
-- Unleash (ult, 16 s): flurries of very fast hits with a pulse that slows. Strong use: once she is on the target she
--   kills, with Dispose / Rebound to stay on; weak use: popped before reaching anybody.
-- Special Delivery (innate): the courier.
-- Combos: Rebound in -> Dispose into the team -> Unleash; Sidekick the carry -> Dispose the diver off him.
-- Roles: pos 4 roams with Dispose / Rebound; pos 3 / 2 / 1 fight with Unleash.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_marci"

local DISPOSE, REBOUND, SIDEKICK, UNLEASH = "marci_grapple", "marci_companion_run", "marci_bodyguard", "marci_unleash"
H.spells = { [DISPOSE] = { manual = true }, [REBOUND] = { manual = true }, [SIDEKICK] = { manual = true }, [UNLEASH] = { manual = true } }
H.items = { bkb = { minHeroes = 2 }, blink = { mode = "init" } }

-- where Dispose lands v: behind Marci, on the far side from v
function H.DisposeLanding(ctx, v)
	local d = Cast.Val(ctx, DISPOSE, "throw_distance_behind")
	if d <= 0 then d = 250 end
	return U.toward(ctx.me.loc, L.Loc(v), -d)
end
-- is that landing on her side? Closer to her team-mates / safety than v is now, and not among v's team-mates
local function goodLanding(ctx, v)
	local land = H.DisposeLanding(ctx, v)
	local home = (L.Allies(ctx, 1500)[1] and L.Allies(ctx, 1500)[1].loc) or ctx.safe or ctx.base
	if home == nil then return true end
	return U.dist(land, home) < U.dist(v.loc, home) - 150
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1500)
	local dr = Cast.Range(ctx, DISPOSE)

	-- 1. Dispose: the diver off a team-mate, channels, the fight target into her team
	if Cast.Ready(ctx, DISPOSE) and #foes > 0 then
		local a = Fight.Save(ctx)
		if a ~= nil then
			for _, v in ipairs(L.Foes(ctx, dr + 150)) do
				if U.dist(v.loc, a.loc) < 400 and U.dist(H.DisposeLanding(ctx, v), a.loc) > U.dist(v.loc, a.loc) + 150 then return L.O(DISPOSE, "target", "dispose diver", 0.9, { target = v }) end
			end
		end
		for _, v in ipairs(L.Foes(ctx, dr + 100)) do
			if L.Channeling(v) then return L.O(DISPOSE, "target", "dispose channel", 0.9, { target = v }) end
		end
		if (sit == "fight" or sit == "gank" or (sit == "lane" and F.shouldFight)) and F.shouldFight then
			local v = F.target
			if v ~= nil and v.live and U.seen(v.unit) and L.Dist(ctx, v) <= dr + 150 then
				if goodLanding(ctx, v) or L.Sloppy(ctx, "disposeback", 0.8, 6) then
					return L.O(DISPOSE, "target", "dispose", 0.82, { target = v })
				end
			end
		end
		if sit == "retreat" and me.lastHitByHero < 2 then
			local v = foes[1]
			if v ~= nil and L.Dist(ctx, v) <= dr + 50 then return L.O(DISPOSE, "target", "dispose chaser", 0.85, { target = v }) end
		end
	end

	if sit == "fight" or sit == "gank" then
		local v = F.target
		if v ~= nil and v.live and U.seen(v.unit) and v.loc ~= nil and F.shouldFight then
			local d = L.Dist(ctx, v)
			-- 2. Rebound in: off a unit of her side that stands toward the target
			if Cast.Ready(ctx, REBOUND) and d > 350 and d < 1300 then
				local range = Cast.Range(ctx, REBOUND)
				local best, bd
				local units = {}
				for _, a in ipairs(L.Allies(ctx, range)) do units[#units + 1] = a.unit end
				for _, c in ipairs(ctx.creeps.ally) do if U.valid(c) then units[#units + 1] = c end end
				for _, u in ipairs(units) do
					local p = u:GetLocation()
					local dd = U.dist(me.loc, p)
					if dd <= range and dd > 100 then
						local off, f = L.SegDist(me.loc, v.loc, p)
						if off < 200 and f > 0.2 and f < 1.1 and (bd == nil or off < bd) then best, bd = u, off end
					end
				end
				if best ~= nil then return L.O(REBOUND, "target", "rebound in", 0.78, { target = best }) end
			end
			-- 3. Sidekick on the hitter (her core in the fight, else herself)
			if Cast.Ready(ctx, SIDEKICK) then
				local who, wv
				for _, a in ipairs(L.Allies(ctx, Cast.Range(ctx, SIDEKICK))) do
					local val = (a.pos or 3) <= 2 and 2 or ((a.pos or 3) == 3 and 1 or 0)
					if U.dist(a.loc, v.loc) < 700 and (wv == nil or val > wv) then who, wv = a.unit, val end
				end
				if who == nil and d <= me.range + 200 then who = ctx.bot end
				if who ~= nil then return L.O(SIDEKICK, "target", "sidekick", 0.7, { target = who }) end
			end
			-- 4. Unleash once she is on the target
			if Cast.Ready(ctx, UNLEASH) and (d <= me.range + 150 or L.Sloppy(ctx, "unleashfar", 0.7, 8)) then
				return L.O(UNLEASH, "self", "unleash", 0.85, { instant = true })
			end
		end
	end
	return nil
end

-- Lane: a melee hero who trades when Dispose is up.
function H.Lane(ctx, plan)
	if Cast.Ready(ctx, DISPOSE) then plan.harass = math.max(plan.harass or 0, 0.4) end
	return plan
end
return H
