-- Clockwerk (rattletrap, heroes_d). Positions: 4, 3.
--
-- Battery Assault (no target, 24-18 s): 10.5 s of a shrapnel every 0.7 s on a random enemy within 275, each a
--   20-95 magic hit and a 0.1 s ministun. Strong use: as soon as he is on a hero (it interrupts channels and TPs
--   over and over), the lane trade. Weak use: with nobody in 275 (it hits creeps), or after the hero walked off.
-- Power Cogs (no target, 21-15 s): a ring of cogs (215 radius) around him for 5-8 s; an enemy who touches one from
--   inside is pushed back and loses mana. Strong use: when the target stands right next to him (inside the ring:
--   trapped with Clock and Battery), cogging the target AWAY from his team. Weak use: casting with the target at the
--   ring's edge (pushed outside, free to leave) or cogging his own team out.
-- Rocket Flare (point anywhere, 600 radius): 80-200 magic and vision. Strong use: the kill anywhere on the map, the
--   lane harass on the support, scouting Roshan / a smoke. Weak use: into fog for nothing every cooldown.
-- Hookshot (point 2000-3000, ult): the hook latches onto the FIRST unit in the line (any team): Clock flies to it and
--   stuns 1.2-1.6 s everything around. Strong use: an isolated target with a clear line, his team following; the
--   escape onto a far ally or creep. Weak use: hooking through a wave (it latches a creep), or alone into five.
-- Jetpack / Overclocking (shard, facet): Jetpack to run over trees; Overclocking with Cogs + Battery.
-- Combos: Hookshot -> Cogs -> Battery Assault -> Flare.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_rattletrap"

local BATT, COGS, FLARE, HOOK, JET, OVER = "rattletrap_battery_assault", "rattletrap_power_cogs", "rattletrap_rocket_flare", "rattletrap_hookshot",
	"rattletrap_jetpack", "rattletrap_overclocking"
H.spells = { [BATT] = { manual = true }, [COGS] = { manual = true }, [FLARE] = { manual = true }, [HOOK] = { manual = true },
	[JET] = { manual = true }, [OVER] = { manual = true } }
H.items = { blink = { mode = "init" } }

local function cogR(ctx)
	local r = Cast.Val(ctx, COGS, "cogs_radius")
	return r > 0 and r or 215
end

-- first unit on the hook's line to `to` (heroes and creeps of both teams), or nil
local function hookFirst(ctx, to, skip)
	local w = Cast.Val(ctx, HOOK, "latch_radius")
	if w <= 0 then w = 125 end
	local units = {}
	for _, c in ipairs(L.LineUnits(ctx)) do units[#units + 1] = c end
	for _, a in ipairs(L.Allies(ctx, 3200)) do units[#units + 1] = a.unit end
	for _, v in ipairs(L.Foes(ctx, 3200)) do if v ~= skip then units[#units + 1] = v.unit end end
	local n, first = L.Blockers(ctx.me.loc, to, w, units, skip and skip.unit)
	return n, first
end

-- Is the enemy right next to him (inside the cog ring)?
local function inside(ctx, v) return L.Dist(ctx, v) <= cogR(ctx) - 70 end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 3000)

	-- 1. escape: hook onto a far ally / creep with nothing in between
	if sit == "retreat" and Cast.Ready(ctx, HOOK) and #L.Foes(ctx, 700) > 0 then
		local range = Cast.Range(ctx, HOOK)
		for _, a in ipairs(L.Allies(ctx, range)) do
			if L.Dist(ctx, a) > 1000 and #L.Foes(ctx, 900, a.loc) == 0 then
				local n, first = hookFirst(ctx, a.loc)
				if n == 0 or first == a.unit then return L.O(HOOK, "point", "hook out", 0.9, { loc = a.loc }) end
			end
		end
		if Cast.Ready(ctx, JET) then return L.O(JET, "self", "jetpack out", 0.85, { instant = true }) end
	end
	if #foes == 0 then return nil end
	local close = L.Foes(ctx, Cast.Val(ctx, BATT, "radius") > 0 and Cast.Val(ctx, BATT, "radius") or 275)

	-- 2. channels / TPs next to him: Battery
	if Cast.Ready(ctx, BATT) then
		for _, v in ipairs(close) do if L.Channeling(v) and not L.Immune(v) then return L.O(BATT, "self", "battery channel", 0.9, { instant = true }) end end
	end

	-- 3. Flare kills anywhere in sight
	if Cast.Ready(ctx, FLARE) then
		for _, v in ipairs(foes) do
			if not L.Immune(v) and L.Kills(ctx, "flare" .. v.pid, Cast.Damage(ctx, FLARE, v), v, 0.3 + L.Dist(ctx, v) / 2250) then
				return L.O(FLARE, "point", "flare kill", 0.86, { loc = v.loc, target = v, aim = "lead" })
			end
		end
	end

	if sit == "fight" or sit == "gank" then
		-- 4. on him: Cogs when he is inside the ring, Battery when in 275
		local v = F.target
		if v ~= nil and v.unit ~= nil and not L.Immune(v) then
			if Cast.Ready(ctx, COGS) and inside(ctx, v) and #L.Foes(ctx, cogR(ctx) + 300) <= 2 then
				return L.O(COGS, "self", "cogs trap", 0.86)
			end
			-- the weak Clock cogs with the target on the ring's edge (pushes him out)
			if Cast.Ready(ctx, COGS) and L.Dist(ctx, v) <= cogR(ctx) + 60 and not inside(ctx, v) and L.Sloppy(ctx, "cogsedge", 0.6, 6) then
				return L.O(COGS, "self", "cogs edge", 0.8)
			end
			if Cast.Ready(ctx, BATT) and #close > 0 then
				if Cast.Ready(ctx, OVER) and L.Knows(ctx, "overclock", 0.5) then return L.O(OVER, "self", "overclock", 0.84, { instant = true }) end
				return L.O(BATT, "self", "battery", 0.82, { instant = true })
			end
		end
		-- 5. Hookshot: a clear line to the target, who is not deep in his team (or the team follows)
		if Cast.Ready(ctx, HOOK) and (F.shouldFight or F.targetWhy == "kill") then
			local range = Cast.Range(ctx, HOOK)
			local best
			for _, w in ipairs(foes) do
				if not L.Immune(w) and L.Dist(ctx, w) > 500 and L.Dist(ctx, w) <= range - 100 then
					local friends = #L.Foes(ctx, 900, w.loc)
					local mates = #L.Allies(ctx, 1500, w.loc) + 1
					local n, first = hookFirst(ctx, w.loc, w)
					local clear = n == 0 or L.Sloppy(ctx, "hookthrough", 0.6, 6)
					if clear and friends <= mates and (best == nil or L.HpPct(w) < L.HpPct(best)) then best = w end
				end
			end
			if best ~= nil then
				local to = (L.Steady(best) > 0.6 and L.Knows(ctx, "hooklead", 0.4)) and Cast.Lead(ctx, best, Cast.Val(ctx, HOOK, "speed"), Cast.CastPoint(ctx, HOOK)) or best.loc
				return L.O(HOOK, "point", "hookshot", 0.84, { loc = to or best.loc })
			end
		end
		-- 6. Flare on the fight
		if Cast.Ready(ctx, FLARE) and v ~= nil and v.loc ~= nil then return L.O(FLARE, "point", "flare fight", 0.55, { loc = v.loc }) end
		return nil
	end

	-- 7. running: Cogs between him and the chaser (he is outside), Battery on the chaser
	if sit == "retreat" then
		local v = L.Foes(ctx, 400)[1]
		if v ~= nil and Cast.Ready(ctx, COGS) and L.Dist(ctx, v) > cogR(ctx) - 20 then return L.O(COGS, "self", "cogs wall", 0.84) end
		if v ~= nil and Cast.Ready(ctx, BATT) and L.Dist(ctx, v) <= 275 then return L.O(BATT, "self", "battery chaser", 0.8, { instant = true }) end
		return nil
	end

	-- 8. lane: Battery trades on a melee contest, Flare harass on the support with mana spare
	if sit == "lane" and ctx.danger < 0.8 then
		if Cast.Ready(ctx, BATT) and #close > 0 and me.hpPct > 0.5 and (F.odds or 0.5) > 0.45 then
			return L.O(BATT, "self", "battery trade", 0.6, { instant = true })
		end
		if Cast.Ready(ctx, FLARE) and me.manaPct > L.Est(ctx, "flarelane", 0.75) and L.Knows(ctx, "flareharass", 0.3) then
			local v = L.Weakest(L.Foes(ctx, 1500))
			if v ~= nil then return L.O(FLARE, "point", "flare harass", 0.45, { loc = v.loc, target = v, aim = "lead" }) end
		end
	end
	return nil
end

return H
