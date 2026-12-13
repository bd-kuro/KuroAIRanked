-- Mirana (heroes2). Position: 4 (and 1 / 2).
--
-- Starfall (no target, 675 around, 12 s cd): 75-300 to every enemy in range and a second star on the nearest. Strong
--   use: in fights, lane harass on a hero in range, wave clear; weak use: spent with nothing in range.
-- Sacred Arrow (point, 3000 long, 115 wide at 900/s, 16-19 s cd): stuns the first enemy it hits 0.01-5 s by the
--   distance flown (full at 1500), +damage. Strong use: on a held / channeling / standing target with no creep in the
--   line, led; long arrows for the long stun; weak use: through a creep wave, at a juking hero.
-- Leap (no target, charges): jumps 650 where she faces; speed and attack speed after. Strong use: the escape facing
--   away, the catch facing the runner; weak use: leaping into their team.
-- Moonlight Shadow (ultimate, no target): her whole team invisible for 18 s. Strong use: the team's escape when a
--   fight is lost, the save of a team-mate being chased, the approach of a gank; weak use: in a won fight (no hits).
-- Celestial Quiver (innate). Solar Flare (facet ult) stays with the generic rules.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_mirana"

local STAR, ARROW, LEAP, MOON = "mirana_starfall", "mirana_arrow", "mirana_leap", "mirana_invis"
H.spells = { [STAR] = { manual = true }, [ARROW] = { manual = true }, [LEAP] = { manual = true }, [MOON] = { manual = true } }
H.items = { item_force_staff = { mode = "escape" } }

local function arrowSpeed(ctx)
	local s = Cast.Val(ctx, ARROW, "arrow_speed")
	return s > 0 and s or 900
end

-- an arrow at v: the led spot and whether the line to it is clear of creeps (it stops on the first enemy)
function H.ArrowShot(ctx, v)
	local at = Cast.Lead(ctx, v, arrowSpeed(ctx), Cast.CastPoint(ctx, ARROW)) or v.loc
	local w = Cast.Val(ctx, ARROW, "arrow_width")
	if w <= 0 then w = 115 end
	local units = {}
	for _, c in ipairs(L.LineUnits(ctx)) do
		local ok, team = pcall(c.GetTeam, c)
		if ok and team ~= ctx.team then units[#units + 1] = c end
	end
	for _, f in ipairs(L.Foes(ctx, 3000)) do if f.pid ~= v.pid then units[#units + 1] = f end end
	local n = L.Blockers(ctx.me.loc, at, w / 2, units, v)
	return at, n == 0
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1600)
	local go = (sit == "fight" or sit == "gank") and (F.shouldFight or F.targetWhy == "kill")
	local v = F.target
	if v ~= nil and (v.unit == nil or not v.live) then v = nil end

	-- 1. Moonlight Shadow: the team's escape (a lost fight with team-mates around, or one being chased)
	if Cast.Ready(ctx, MOON) and #foes > 0 and (sit == "retreat" or (sit == "fight" and F.shouldLeave)) then
		local mates = #L.Allies(ctx, 1200)
		if mates >= 1 or me.hpPct < 0.4 then return L.O(MOON, "self", "moonlight out", 0.88) end
	end
	if #foes == 0 then return nil end

	-- 2. Sacred Arrow: held / channeling / steady target, clear line (weak Miranas shoot through creeps)
	if Cast.Ready(ctx, ARROW) and (go or sit == "lane" or sit == "gank") then
		local best
		for _, w in ipairs(L.Foes(ctx, 1600)) do
			if not L.Immune(w) and (L.Channeling(w) or L.Disabled(w) or L.Rooted(w) or L.Steady(w) > 0.75 or L.Sloppy(ctx, "arrowjuke", 0.5, 5)) then
				local at, clear = H.ArrowShot(ctx, w)
				if clear or L.Sloppy(ctx, "arrowcreep", 0.7, 5) then
					if L.Channeling(w) then best = { w, at } break end
					if best == nil and (go or (w == v) or L.Dist(ctx, w) > 700) then best = { w, at } end
				end
			end
		end
		if best ~= nil then return L.O(ARROW, "point", "sacred arrow", 0.82, { loc = best[2] }) end
	end

	-- 3. Leap: out facing safety; the catch facing the runner (not into their team)
	if Cast.Ready(ctx, LEAP) then
		if sit == "retreat" and ctx.safe ~= nil and U.angleTo(ctx.bot, ctx.safe) <= 20 and L.Dist(ctx, foes[1]) < 900 then
			return L.O(LEAP, "self", "leap out", 0.86, { instant = true })
		end
		if go and v ~= nil and L.Dist(ctx, v) > me.range + 100 and L.Dist(ctx, v) < 650 + me.range and U.angleTo(ctx.bot, v.loc) <= 15
			and #L.Foes(ctx, 700, v.loc) <= 1 then
			return L.O(LEAP, "self", "leap chase", 0.6)
		end
	end

	-- 4. Starfall: anybody in range in a fight; lane harass with mana
	if Cast.Ready(ctx, STAR) then
		local r = Cast.Val(ctx, STAR, "starfall_radius")
		if r <= 0 then r = 675 end
		local n = #L.Foes(ctx, r - 40)
		if n > 0 and (go or sit == "retreat") then return L.O(STAR, "self", "starfall " .. n, 0.65) end
		if n > 0 and sit == "lane" and me.manaPct > L.Est(ctx, "sfmana", 0.55) and ctx.danger < 0.85 then return L.O(STAR, "self", "starfall harass", 0.45) end
	end
	return nil
end

function H.Farm(ctx, group)
	if not Cast.Ready(ctx, STAR) or ctx.me.manaPct < 0.5 then return nil end
	if L.CountAt(group and group.units or {}, ctx.me.loc, 600) >= 3 then return L.O(STAR, "self", "starfall farm", 0.35) end
	return nil
end
return H
