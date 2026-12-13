-- Bounty Hunter (heroes_b). Positions: 4, 3.
--
-- Shuriken Toss (unit 375-525, cast point 0.3): 100-310 magic and a 100% slow for 0.35 s; it bounces on to every
--   Tracked enemy within 1200. Strong use: the finish, the slow on a runner, several Tracked heroes at once; lane
--   harass with mana to spare. Weak use: thrown at full hp heroes with the mana for the kill gone.
-- Jinada (attack modifier, autocast): +70-175 damage and gold stolen. Strong use: on a hero every time it is up
--   (lane harass, the first hit out of Shadow Walk); weak use: wasted on creeps while a hero is in reach.
-- Shadow Walk (no target, cast point 0): invisible after a short fade, the hit out of it stuns 0.9-1.5 s. Strong use:
--   the walk to a gank, the opener (break it with a hit), the escape when nobody has detection; weak use: walking out
--   of it with a spell far away, or going invisible while still being hit (the fade).
-- Track (ult, unit 1000, 5-6 s cd, cheap): vision for 25 s, more damage taken, gold on the kill for him and his team.
--   Strong use: every enemy hero he sees in a fight, the runner, the hero with an escape / invisibility; weak use:
--   forgotten until after the kill.
-- Friendly Shadow (shard, unit 650): makes an ally invisible: the save.
-- Big Game Hunter (innate): more gold on kills with Track.
-- Combos: Shadow Walk -> Track -> hit (stun + Jinada) -> Shuriken bounce; Track everyone, Shuriken bounces to all.
-- Roles: pos 4 roams invisible and Tracks; pos 3 lanes with Jinada harass.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_bounty_hunter"

local SHURIKEN, JINADA, WALK, TRACK, FRIEND = "bounty_hunter_shuriken_toss", "bounty_hunter_jinada", "bounty_hunter_wind_walk",
	"bounty_hunter_track", "bounty_hunter_wind_walk_ally"
H.spells = { [SHURIKEN] = { manual = true }, [JINADA] = { manual = true }, [WALK] = { manual = true }, [TRACK] = { manual = true },
	[FRIEND] = { manual = true } }
H.items = { item_force_staff = { mode = "save" } }

-- Tracked: the debuff shows on the enemy (modifier name GUESSED) or the bot's own record of its last Track (duration)
function H.Tracked(ctx, v)
	local u = v.unit
	if u ~= nil then
		local ok, has = pcall(u.HasModifier, u, "modifier_bounty_hunter_track")
		if ok and has == true then return true end
	end
	local hm = L.Mem(ctx)
	local c = ctx.mem.casting
	if c ~= nil and c.name == TRACK and U.isRec(c.target) and c.target.pid ~= nil then
		hm.track = hm.track or {}
		hm.track[c.target.pid] = c.at + Cast.Val(ctx, TRACK, "duration")
	end
	local till = hm.track and hm.track[v.pid]
	return till ~= nil and GameTime() < till - 1
end

local function invis(ctx) return ctx.me.invis end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1500)

	-- 1. out: Shadow Walk when chased
	if sit == "retreat" and Cast.Ready(ctx, WALK) and not invis(ctx) and #L.Foes(ctx, 1000) > 0 and (me.lastHitByHero < 3 or ctx.danger > 0.6) then
		return L.O(WALK, "self", "walk out", 0.9, { instant = true })
	end
	-- the save: Friendly Shadow on a dying team-mate
	if Cast.Ready(ctx, FRIEND) then
		local a = Fight.Save(ctx)
		if a ~= nil and U.dist(a.loc, me.loc) <= Cast.Range(ctx, FRIEND) + 100 then
			return L.O(FRIEND, "target", "friendly shadow", 0.88, { target = a.unit })
		end
	end

	-- 2. Track every enemy hero in reach in a fight / gank (the runner first)
	if Cast.Ready(ctx, TRACK) and (sit == "fight" or sit == "gank" or sit == "lane" or sit == "retreat") and L.Knows(ctx, "track", 0.4) then
		local range = Cast.Range(ctx, TRACK)
		local best, bv
		for _, v in ipairs(L.Foes(ctx, range)) do
			if not H.Tracked(ctx, v) then
				local val = 1 + (1 - L.HpPct(v)) + ((v == F.target) and 1 or 0)
				if bv == nil or val > bv then best, bv = v, val end
			end
		end
		if best ~= nil and not (invis(ctx) and sit == "gank") then return L.O(TRACK, "target", "track", 0.72, { target = best }) end
	end

	if sit == "fight" or sit == "gank" or (sit == "lane" and F.shouldFight) then
		local v = F.target
		if v ~= nil and v.live and v.unit ~= nil and v.loc ~= nil then
			local d = L.Dist(ctx, v)
			-- 3. Shadow Walk in from out of sight range: the stun hit
			if Cast.Ready(ctx, WALK) and not invis(ctx) and d > 700 and d < 2500 and F.shouldFight and L.Knows(ctx, "walkin", 0.3) then
				return L.O(WALK, "self", "walk in", 0.7)
			end
			-- 4. Shuriken: the finish, a slow on the runner, bounces over Tracked heroes
			if Cast.Ready(ctx, SHURIKEN) and not L.Immune(v) and d <= Cast.Range(ctx, SHURIKEN) + 150 then
				local tracked = 0
				for _, w in ipairs(L.Foes(ctx, 1200, v.loc)) do if H.Tracked(ctx, w) then tracked = tracked + 1 end end
				local kill = L.Kills(ctx, "shuri" .. v.pid, Cast.Damage(ctx, SHURIKEN, v), v, 0.6)
				local runner = d > me.range + 150 and (v.ms or 300) >= (me.ms or 300) - 10
				if kill or runner or tracked >= 2 or F.shouldFight then return L.O(SHURIKEN, "target", "shuriken", 0.8, { target = v }) end
			end
			-- 5. Jinada on the hero
			if Cast.Ready(ctx, JINADA) and d <= me.range + 100 then
				return L.O(JINADA, "target", "jinada", 0.6, { target = v, attack = true })
			end
		end
	end

	-- 6. lane: Jinada harass on a hero in reach, Shuriken with spare mana
	if sit == "lane" and #foes > 0 then
		local v = foes[1]
		if Cast.Ready(ctx, JINADA) and L.Dist(ctx, v) <= me.range + 60 and ctx.danger < 0.8 then
			return L.O(JINADA, "target", "jinada harass", 0.5, { target = v, attack = true, walk = false })
		end
		if Cast.Ready(ctx, SHURIKEN) and me.manaPct > L.Est(ctx, "shurilane", 0.7) and L.Dist(ctx, v) <= Cast.Range(ctx, SHURIKEN) then
			return L.O(SHURIKEN, "target", "shuriken harass", 0.45, { target = v, walk = false })
		end
	end
	return nil
end

-- Lane: a melee harasser with Jinada.
function H.Lane(ctx, plan)
	if Cast.Ready(ctx, JINADA) then plan.harass = math.max(plan.harass or 0, 0.5) end
	return plan
end
return H
