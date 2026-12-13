-- Earth Spirit (heroes_d). Positions: 4, 3 (sometimes 2).
--
-- Stone Remnant (innate, point 1100, charges): a stone the other spells use. Every spell is better through a stone.
-- Boulder Smash (kick; unit 150 or a stone near him, 20-11 s): kicks the unit 500-800 (a stone 2000) in the direction
--   from Earth Spirit through it; 110-320 magic and a 40% slow to whatever it runs over. Strong use: kick the enemy
--   next to him INTO his team / tower; stone + kick from range as a long slow and a nuke. Weak use: kicking the enemy
--   back to his own team (standing on the wrong side), kicking an ally by mistake.
-- Rolling Boulder (point 3000, 16-4 s): after 0.6 s he rolls 800 (1600 through a stone, longer stun), stopping at
--   the first enemy hero: 0.3-0.9 s stun and damage. Strong use: stone in front, roll, the gapclose and the escape.
--   Weak use: rolling without a stone into a target 1000 away (stops short), rolling into five.
-- Geomagnetic Grip (unit 1000-1300 on a stone, 550-700 on an ally): pulls the stone / ally toward him; enemies the
--   stone passes are silenced 2.3-3.5 s and take 75-300. Strong use: a stone behind the enemy, grip it through him;
--   pull an ally out of danger. Weak use: grip a stone whose path misses everybody.
-- Petrify (scepter; unit 175, ally 500, 45 s): turns a hero into a stone for 2.4 s (an ally is saved, an enemy is
--   disabled and explodes for 450 around). Strong use: the ally about to die; an enemy in melee, then kick him.
-- Magnetize (no target, 350, ult): 6 s of damage and a 5 s silence on everyone near; stones near a magnetized hero
--   refresh it. Strong use: in a clump of 2+ after the roll / kick, stones on them to keep it. Weak use: on one hero
--   in the open, or casting it outside 350.
-- Combos: stone -> Rolling Boulder (gapclose) -> kick him to the team -> Magnetize; stone behind -> Grip (silence).
-- GUESSES: the bot API cannot place a stone and point the kick in one order; the module places the stone, then casts
--   the next spell (Boulder Smash is cast as a point next to him toward the target; the game picks the nearest unit
--   within rock_search_aoe there, which is the stone). Stones are found by unit name "npc_dota_earth_spirit_stone".
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local D = require(GetScriptDirectory() .. "/kl/heroes/lib/hlib_heroes_d")
local H = {}
H.name = "npc_dota_hero_earth_spirit"

local KICK, ROLL, GRIP, PETRIFY, MAG, STONE = "earth_spirit_boulder_smash", "earth_spirit_rolling_boulder", "earth_spirit_geomagnetic_grip",
	"earth_spirit_petrify", "earth_spirit_magnetize", "earth_spirit_stone_caller"
H.spells = { [KICK] = { manual = true }, [ROLL] = { manual = true }, [GRIP] = { manual = true }, [PETRIFY] = { manual = true },
	[MAG] = { manual = true }, [STONE] = { manual = true } }
H.items = { blink = { mode = "init" } }
local STONE_UNIT = "npc_dota_earth_spirit_stone"

-- a stone of ours near a place (handle), from the allied unit list
local function stoneNear(ctx, loc, r)
	local best, bd
	local ok, list = pcall(GetUnitList, UNIT_LIST_ALLIES)
	if not ok or type(list) ~= "table" then return nil end
	for _, u in ipairs(list) do
		if U.valid(u) and D.NameOf(u) == STONE_UNIT then
			local d = U.dist(u:GetLocation(), loc)
			if d <= r and (bd == nil or d < bd) then best, bd = u, d end
		end
	end
	return best
end
H.StoneNear = stoneNear

-- the place our allies (or tower) are, as one point; nil when nobody
local function friendsAt(ctx)
	local list = L.Allies(ctx, 1600)
	if #list == 0 then return ctx.towers.ally ~= nil and U.valid(ctx.towers.ally) and ctx.towers.ally:GetLocation() or nil end
	local x, y = 0, 0
	for _, a in ipairs(list) do x, y = x + a.loc.x, y + a.loc.y end
	return Vector(x / #list, y / #list, 0)
end

-- the second half of a stone combo (set when the stone goes out): { spell, loc, at }
local function pending(ctx)
	local hm = L.Mem(ctx)
	local p = hm.next
	if p == nil then return nil end
	if GameTime() - p.at > 1.0 or not Cast.Ready(ctx, p.spell) then hm.next = nil return nil end
	return p
end
local function stoneThen(ctx, at, spell, loc, why, prio)
	local hm = L.Mem(ctx)
	hm.next = { spell = spell, loc = loc, at = GameTime(), why = why }
	return L.O(STONE, "point", "stone for " .. why, prio, { loc = at, clamp = true, instant = true })
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local stoneUp = Cast.Ready(ctx, STONE) ~= nil

	-- 0. a stone just went out: the follow-up (no reaction delay: it is one motion)
	local p = pending(ctx)
	if p ~= nil and L.CastSince(ctx, STONE, p.at - 0.05) then
		hm.next = nil
		if p.spell == GRIP then
			local s = stoneNear(ctx, p.loc, 250)
			if s ~= nil then return L.O(GRIP, "target", p.why, 0.9, { target = s, instant = true }) end
		else
			return L.O(p.spell, "point", p.why, 0.9, { loc = p.loc, instant = true, clamp = true })
		end
	end

	-- 1. save: Petrify the ally about to die, else Grip him to us
	if sit == "fight" or sit == "retreat" or sit == "lane" then
		local a = Fight.Save(ctx)
		if a ~= nil and a.unit ~= nil and L.Knows(ctx, "essave", 0.45) then
			local d = L.Dist(ctx, a)
			if Cast.Ready(ctx, PETRIFY) and d <= Cast.Val(ctx, PETRIFY, "ally_cast_range") + 50 then return L.O(PETRIFY, "target", "petrify save", 0.9, { target = a.unit }) end
			if Cast.Ready(ctx, GRIP) and d <= Cast.Val(ctx, GRIP, "cast_range_heroes") and d > 300 then return L.O(GRIP, "target", "grip save", 0.88, { target = a.unit }) end
		end
	end

	local foes = L.Foes(ctx, 1600)
	-- 2. escape: stone + roll toward safety
	if sit == "retreat" and #L.Foes(ctx, 900) > 0 and Cast.Ready(ctx, ROLL) then
		local to = U.toward(me.loc, ctx.safe or me.loc, 1500)
		if stoneUp then return stoneThen(ctx, U.toward(me.loc, to, 150), ROLL, to, "roll out", 0.88) end
		return L.O(ROLL, "point", "roll out", 0.86, { loc = to, clamp = true })
	end
	if #foes == 0 then return nil end

	if sit == "fight" or sit == "gank" or (sit == "lane" and (F.killChance or 0) > 0.55) then
		local v = F.target
		if v == nil or v.unit == nil or L.Immune(v) then v = nil end
		-- 3. Magnetize: 2+ in 350 (or the kill on one)
		if Cast.Ready(ctx, MAG) then
			local r = Cast.Val(ctx, MAG, "cast_radius")
			if r <= 0 then r = 350 end
			local n = #L.Foes(ctx, r - 30)
			if n >= 2 or (n == 1 and v ~= nil and L.HpPct(v) < 0.4) or (n == 1 and L.Sloppy(ctx, "magone", 0.5, 8)) then
				return L.O(MAG, "self", "magnetize " .. n, 0.86)
			end
		end
		if v ~= nil then
			local d = L.Dist(ctx, v)
			-- 4. kick the hero next to him toward our team (he must be between us and them: angle check)
			if Cast.Ready(ctx, KICK) and d <= 200 then
				local fr = friendsAt(ctx)
				local good = fr ~= nil and L.InCone(me.loc, v.loc, fr, 55, 3000)
				if good or L.Sloppy(ctx, "kickwrong", 0.5, 6) then return L.O(KICK, "target", good and "kick to team" or "kick", 0.85, { target = v.unit }) end
			end
			-- 5. Petrify in melee (disable, then the kick)
			if Cast.Ready(ctx, PETRIFY) and d <= Cast.Range(ctx, PETRIFY) + 50 and Cast.Ready(ctx, KICK) and L.Knows(ctx, "petkick", 0.55) then
				return L.O(PETRIFY, "target", "petrify", 0.8, { target = v.unit })
			end
			-- 6. roll in: with a stone in front (strong), plain roll when close enough
			if Cast.Ready(ctx, ROLL) and d > 300 and d <= 1500 and #L.Foes(ctx, 900, v.loc) <= #L.Allies(ctx, 1600, v.loc) + 1 then
				if stoneUp and d > 700 and L.Knows(ctx, "stoneroll", 0.35) then return stoneThen(ctx, U.toward(me.loc, v.loc, 150), ROLL, v.loc, "roll in", 0.84) end
				if d <= 800 or L.Sloppy(ctx, "rollshort", 0.6, 6) then return L.O(ROLL, "point", "roll in", 0.8, { loc = v.loc, clamp = true }) end
			end
			-- 7. stone behind him -> Grip through him (silence)
			if Cast.Ready(ctx, GRIP) and stoneUp and d > 250 and d <= Cast.Range(ctx, GRIP) - 200 and L.Knows(ctx, "gripstone", 0.5) then
				return stoneThen(ctx, U.toward(me.loc, v.loc, d + 200), GRIP, U.toward(me.loc, v.loc, d + 200), "grip silence", 0.8)
			end
			-- 8. stone + kick from range (2000 slow and nuke)
			if Cast.Ready(ctx, KICK) and stoneUp and d > 300 and d <= 1600 then
				return stoneThen(ctx, U.toward(me.loc, v.loc, 120), KICK, U.toward(me.loc, v.loc, 120), "stone kick", 0.74)
			end
		end
		return nil
	end

	-- 9. lane harass: stone kick at their hero with mana spare (a strong ES), roll trades are left to fights
	if sit == "lane" and Cast.Ready(ctx, KICK) and stoneUp and me.manaPct > L.Est(ctx, "kicklane", 0.6) and ctx.danger < 0.7 then
		local v = L.Weakest(L.Foes(ctx, 1400))
		if v ~= nil and not L.Immune(v) and L.Knows(ctx, "stonekicklane", 0.4) then
			return stoneThen(ctx, U.toward(me.loc, v.loc, 120), KICK, U.toward(me.loc, v.loc, 120), "kick harass", 0.5)
		end
	end
	return nil
end

return H
