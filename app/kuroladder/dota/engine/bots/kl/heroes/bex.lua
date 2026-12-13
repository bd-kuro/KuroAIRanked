-- Bex (& Bogg Shuggoth) (heroes1). New in 7.42: every line here is read from the 7.42a ability files and the game's
-- own tooltips (abilities_english), not from play. Guesses are marked GUESS and listed in heroes1-report.md.
-- Positions: 4, 5, 2 (ranked replays; no pro games yet).
--
-- Innate Mouth of Madness: attacks and spells add Madness; at 100 a hero goes Mad and attacks its nearest ally.
-- The bot cannot read Madness stacks (no modifier name is known to us): it simply keeps its spells on one hero.
-- Cosmic Horrors (Q, point 900, 275 radius, 0.75 s glob): root 1.0-2.5 s, damage, Madness, one Cosmic Horror per
--   enemy hit that chases it. Uses: the catch in a fight / gank, lane harass (the horror keeps hitting), finishing.
-- Eldritch Grasp (W, target ALLY unit or building, 700): tentacles grab every enemy within 425-575 of that ally,
--   slow and burn them, and after 3 s pull them onto the ally (broken by walking 650-800 away). Uses: a gank on
--   the ally that is on the enemy, the tower when they dive it (they get pulled under it), the core they jump.
-- Shriek of Shuggoth (E, point cone 1100, 4 s "channel": Bex disarmed, turns slowly; Stop Shriek ends it):
--   damage and Madness per second. Uses: on rooted / grasped enemies that cannot walk out, a wave or a stack.
--   GUESS: the API does not report it as a channel (no CHANNELLED flag); the bot holds still with a custom intent
--   while a target stays in the cone and stops it otherwise.
-- The Howling Mass (R, no target, 1.0 s cast point): barrier 600/1200/1800, free pathing, slow resistance, chews
--   250 around. Engorge (inside the Mass, 350): swallows enemies 2 s, then spits them out in the direction the Mass
--   rolls. Uses: initiation (roll in, Engorge, roll back to the team so they land in it), escape (barrier + free
--   pathing). Shriek inside the Mass is a no-target ring (550).
-- Tendril from Beyond (scepter, point 900): a summoned tentacle that hits the most Mad enemy in 800; put in fights.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_bex"

local Q, W, E, STOP, R, ENG, TEN = "bex_cosmic_horrors", "bex_eldritch_grasp", "bex_shriek", "bex_shriek_stop",
	"bex_howling_mass", "bex_engorge", "bex_tendril"
H.spells = {
	[Q] = { manual = true }, [W] = { manual = true }, [E] = { manual = true, aim = "cone" }, [STOP] = { manual = true },
	[R] = { manual = true }, [ENG] = { manual = true }, [TEN] = { manual = true },
}
H.items = { blink = { mode = "both" } }

-- inside The Howling Mass? (Engorge is shown only then)
local function inMass(ctx)
	local ab = Cast.Handle(ctx, ENG)
	if ab ~= nil and ab:GetLevel() > 0 and not ab:IsHidden() then return true end
	local hm = L.Mem(ctx)
	return hm.massTill ~= nil and GameTime() < hm.massTill
end
H.InMass = inMass

local function shrieking(ctx)
	local hm = L.Mem(ctx)
	return hm.shriekTill ~= nil and GameTime() < hm.shriekTill
end

-- enemy heroes inside the Shriek cone toward loc
local function coneCount(ctx, loc, list)
	local len = Cast.Range(ctx, E)
	if len <= 0 then len = 1100 end
	local n = 0
	for _, v in ipairs(list) do
		if L.InCone(ctx.me.loc, loc, v.loc, 14, len) then n = n + 1 end
	end
	return n
end

-- the ally (hero, creep or tower) to Grasp on: the one with the most enemy heroes within tentacle range
local function graspAnchor(ctx, wantN)
	local reach = Cast.Val(ctx, W, "tentacle_range")
	if reach <= 0 then reach = 425 end
	local range = Cast.Range(ctx, W) + 50
	local best, bestN, bestKind
	local function try(u, kind)
		local p = Cast.LocOf(u)
		if p == nil or U.dist(ctx.me.loc, p) > range then return end
		local n = 0
		for _, v in ipairs(ctx.foes) do
			if v.live and v.loc and not L.Immune(v) and U.dist(v.loc, p) <= reach - 30 then n = n + 1 end
		end
		if n >= wantN and (bestN == nil or n > bestN) then best, bestN, bestKind = u, n, kind end
	end
	for _, a in ipairs(L.Allies(ctx, range)) do try(a.unit, "hero") end
	local tw = ctx.towers and ctx.towers.ally
	if tw ~= nil and U.valid(tw) then try(tw, "tower") end
	for _, c in ipairs(ctx.creeps.ally or {}) do if U.valid(c) then try(c, "creep") end end
	try(ctx.bot, "self")
	return best, bestN, bestKind
end
H.GraspAnchor = graspAnchor

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local t = GameTime()
	local lc = ctx.mem.lastCast
	if lc ~= nil and lc.at ~= hm.seenCast then
		hm.seenCast = lc.at
		if lc.name == R then hm.massTill = lc.at + 1.0 + Cast.Val(ctx, R, "duration") end
		if lc.name == E then hm.shriekTill = lc.at + 0.3 + 4.0 end
		if lc.name == STOP then hm.shriekTill = nil end
		if lc.name == ENG then hm.engorgedAt = lc.at end
		if lc.name == W then
			hm.graspAt = lc.at
			local c = ctx.mem.casting
			hm.graspOn = L.RecOf(ctx, c and c.target or nil)
		end
	end
	local mass = inMass(ctx)
	local foes = L.Foes(ctx, 1300)

	-- Shriek running: Stop Shriek when nobody is left in the cone (the custom intent holds still otherwise)
	if shrieking(ctx) and not mass then
		local aim = hm.shriekLoc
		if aim ~= nil and coneCount(ctx, aim, foes) == 0 and Cast.Ready(ctx, STOP) and (hm.shriekFarm == nil) then
			return L.O(STOP, "self", "stop shriek", 0.7, { instant = true })
		end
		return nil
	end

	-- 1. inside the Mass: Engorge whoever is in reach, then the ring Shriek
	if mass then
		local er = Cast.Radius(ctx, ENG)
		if er <= 0 then er = 350 end
		local inR = L.Foes(ctx, er - 25)
		if Cast.Ready(ctx, ENG) and #inR >= 1 and (sit == "fight" or #inR >= 2 or L.HpPct(inR[1]) < 0.5) then
			return L.O(ENG, "self", "engorge " .. #inR, 0.85)
		end
		if Cast.Ready(ctx, E) and #L.Foes(ctx, 520) >= 1 then
			return L.O(E, "self", "mass shriek", 0.7)
		end
		return nil
	end

	-- 2. The Howling Mass: initiation into two or more, or a barrier to live through a chase
	if Cast.Ready(ctx, R) then
		local close = L.Foes(ctx, 650)
		local them = (F.them and F.them.n) or #foes
		if sit == "fight" and F.shouldFight and (#close >= 2 or (#close >= 1 and F.odds > 0.65 and them <= 1.5)) then
			return L.O(R, "self", "mass init " .. #close, 0.8)
		end
		-- low-rated: the ultimate on whoever is there, fight or not
		if sit == "fight" and #close >= 1 and L.Sloppy(ctx, "massone", 0.5, 8) then
			return L.O(R, "self", "mass (one)", 0.7)
		end
		if sit == "retreat" and me.hpPct < 0.45 and me.lastHitByHero < 1.5 and #close >= 1 and L.Knows(ctx, "massescape", 0.35) then
			return L.O(R, "self", "mass escape", 0.9)
		end
	end

	-- 3. Eldritch Grasp: pull them onto a team-mate in a fight / gank, under our tower when they dive
	if Cast.Ready(ctx, W) and (sit == "fight" or sit == "lane" or sit == "defend" or sit == "retreat") then
		local anchor, n, kind = graspAnchor(ctx, 1)
		if anchor ~= nil then
			local good = false
			if kind == "tower" then good = true
			elseif sit == "fight" and (F.shouldFight or F.targetWhy == "kill") then good = true
			elseif sit == "lane" and kind ~= "self" and L.Knows(ctx, "lanegrasp", 0.5) and (F.killChance or 0) > 0.5 then good = true end
			-- a self-Grasp pulls them onto Bex: only when Bex wants them there
			if kind == "self" and not (sit == "fight" and F.odds > 0.6) then good = false end
			if good then return L.O(W, "target", "grasp " .. kind .. " " .. n, 0.75, { target = anchor }) end
		end
	end

	-- 4. Cosmic Horrors: root the fight target / a chaser / lane harass
	if Cast.Ready(ctx, Q) then
		local r = Cast.Val(ctx, Q, "impact_radius")
		if r <= 0 then r = 275 end
		local range = Cast.Range(ctx, Q)
		local inRange = L.Foes(ctx, range + r - 50)
		if #inRange > 0 then
			if sit == "fight" and (F.shouldFight or F.targetWhy == "kill") then
				local v = F.target
				local loc, cnt
				if not L.Sloppy(ctx, "qaoe", 0.5, 5) then loc, cnt = Cast.BestAoE(ctx, inRange, r - 40, range) end
				if (loc == nil or cnt < 2) and v ~= nil and v.unit ~= nil and L.Dist(ctx, v) <= range + r - 50 then
					return L.O(Q, "point", "horrors focus", 0.75, { target = v, aim = "lead" })
				end
				if loc ~= nil then return L.O(Q, "point", "horrors " .. cnt, 0.75, { loc = loc, aim = "aoe" }) end
			elseif sit == "retreat" then
				local c = inRange[1]
				if L.Dist(ctx, c) < 500 and not L.Disabled(c) then return L.O(Q, "point", "root chaser", 0.85, { target = c, aim = "lead", walk = false }) end
			elseif sit == "lane" and me.manaPct > L.Est(ctx, "qmana", 0.55) and ctx.danger < 0.8 then
				local v = L.Weakest(inRange)
				if v ~= nil and L.Dist(ctx, v) <= range + 50 then
					return L.O(Q, "point", "horrors harass", 0.5, { target = v, aim = "lead", walk = false })
				end
			end
		end
	end

	-- 5. Shriek: on enemies that cannot walk out (rooted, grasped, disabled), or a wave
	if Cast.Ready(ctx, E) then
		local range = Cast.Range(ctx, E)
		local held = {}
		for _, v in ipairs(L.Foes(ctx, range - 100)) do
			local anchor = (hm.graspAt and t - hm.graspAt < 3) and L.Fresh(ctx, hm.graspOn) or nil   -- re-read live (point 9)
			if L.Rooted(v) or L.Disabled(v) or (anchor ~= nil and Cast.LocOf(anchor) ~= nil
				and U.dist(Cast.LocOf(anchor), v.loc) <= Cast.Val(ctx, W, "tentacle_range") + 50) then held[#held + 1] = v end
		end
		if (sit == "fight" or sit == "lane") and #held > 0 and F.shouldFight ~= false then
			local v = held[1]
			hm.shriekLoc, hm.shriekFarm = v.loc, nil
			return L.O(E, "point", "shriek held " .. #held, 0.7, { loc = v.loc })
		end
		if (sit == "farm" or sit == "push") and #ctx.foes == 0 and me.manaPct > 0.6 and (ctx.pos or 4) <= 2 then
			local loc, cnt = Cast.BestAoE(ctx, Cast.Units(ctx, "enemy_creeps", range), 250, range - 300)
			if loc ~= nil and cnt >= 4 then
				hm.shriekLoc, hm.shriekFarm = loc, true
				return L.O(E, "point", "shriek wave " .. cnt, 0.4, { loc = loc })
			end
		end
	end

	-- 6. Tendril (Aghanim's): in a fight, where the enemies stand
	if Cast.Ready(ctx, TEN) and sit == "fight" and #foes > 0 then
		local loc = Cast.BestAoE(ctx, L.Foes(ctx, 1500), 700, Cast.Range(ctx, TEN))
		if loc ~= nil then return L.O(TEN, "point", "tendril", 0.6, { loc = loc }) end
	end
	return nil
end

-- Custom intents: hold still while the Shriek has targets in its cone; after an Engorge, roll back toward the team
-- (or home) so the swallowed enemies are spat out among Bex's team-mates.
function H.Propose(ctx, out)
	local hm = L.Mem(ctx)
	local t = GameTime()
	if hm.engorgedAt ~= nil and t - hm.engorgedAt < 2.0 and inMass(ctx) then
		local to = ctx.base
		local allies = L.Allies(ctx, 1600)
		if #allies > 0 then
			local x, y = 0, 0
			for _, a in ipairs(allies) do x, y = x + a.loc.x, y + a.loc.y end
			to = Vector(x / #allies, y / #allies, 0)
		end
		if to ~= nil then
			out[#out + 1] = { kind = "custom", score = 0.93, src = "hero", ttl = 0.5, why = "bex carry engorged", loc = to,
				act = function(c, it) return c.act.move(it.loc, "carry") end }
		end
	end
	if shrieking(ctx) and not inMass(ctx) and hm.shriekLoc ~= nil then
		local n = coneCount(ctx, hm.shriekLoc, L.Foes(ctx, 1300))
		if n > 0 or hm.shriekFarm then
			out[#out + 1] = { kind = "custom", score = 0.78, src = "hero", ttl = 0.4, why = "bex shriek " .. n,
				act = function(c, it) return true end }
		end
	end
end

-- Lane: ranged (600) with an attack that adds Madness: trades readily as a support, stands with the partner.
function H.Lane(ctx, plan)
	if (ctx.pos or 4) >= 4 then plan.harass = math.max(plan.harass or 0, 0.45) end
	return plan
end

return H
