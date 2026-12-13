-- Tusk (heroes_b). Positions: 4, 3.
--
-- Ice Shards (point 1400, cast point 0.1): a projectile that stops on the first hero or at the point and raises a
--   half-ring of shards there for 4-7 s, blocking movement, 75-300 magic. Strong use: ahead of a runner (the shards close
--   his way out), behind himself to block chasers; weak use: on a running hero's current spot (it lands behind him and
--   blocks nothing, or blocks his own team).
-- Snowball (unit 1150, cast point 0.1): he rolls to the target picking up team-mates within 325 on the way, stun and
--   damage on arrival; he can launch it at once (Launch Snowball) or let it gather for up to 3 s. Strong use: the gank
--   onto a target his team-mates can follow, launched right away unless a team-mate is about to join; weak use: rolling
--   alone into their team.
-- Tag Team (no target, 350): his team's hits on slowed enemies around him deal more and slow hard. Strong use: as the
--   fight opens with heroes around him.
-- Walrus Punch (ult, attack modifier): a big crit that launches the target (stun). Strong use: the first hit on the
--   target after Snowball, the finish; weak use: on a creep.
-- Drinking Buddies (shard), Walrus Kick (scepter, vector): not handled (manual, never cast).
-- Bitter Chill (innate). Combos: Snowball (with team-mates) -> Tag Team -> Walrus Punch -> Ice Shards ahead of the runner.
-- Roles: pos 4 roams with Snowball ganks; pos 3 fights with Tag Team and Punch.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_tusk"

local SHARDS, BALL, TAG, PUNCH, LAUNCH = "tusk_ice_shards", "tusk_snowball", "tusk_tag_team", "tusk_walrus_punch", "tusk_launch_snowball"
H.spells = { [SHARDS] = { manual = true }, [BALL] = { manual = true }, [TAG] = { manual = true }, [PUNCH] = { manual = true },
	[LAUNCH] = { manual = true }, tusk_drinking_buddies = { manual = true }, tusk_walrus_kick = { manual = true } }
H.items = { blink = { mode = "init" } }

-- where to put shards for v: ahead of him on his way (a strong Tusk leads past him), else nil
function H.ShardSpot(ctx, v)
	if L.Disabled(v) or L.Rooted(v) then return v.loc end
	local ahead = Cast.Lead(ctx, v, 1200, 0.1 + 0.6)
	if ahead == nil then return nil end
	local moved = U.dist(ahead, v.loc)
	if moved < 50 then return v.loc end
	if not L.Knows(ctx, "shardlead", 0.4) then return v.loc end
	return U.toward(v.loc, ahead, moved + 150)
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1600)

	-- 0. the snowball is rolling up: launch it unless a team-mate is about to join
	if Cast.Ready(ctx, LAUNCH) then
		local lc = ctx.mem.lastCast
		local since = (lc ~= nil and lc.name == BALL) and (GameTime() - lc.at) or 9
		local joining = false
		for _, a in ipairs(L.Allies(ctx, 700)) do if U.dist(a.loc, me.loc) > 325 then joining = true end end
		if not joining or since > 1.5 or not L.Knows(ctx, "ballwait", 0.5) then
			return L.O(LAUNCH, "self", "launch snowball", 0.9, { instant = true })
		end
	end

	-- 1. out: shards between him and the chaser
	if sit == "retreat" and Cast.Ready(ctx, SHARDS) and me.lastHitByHero < 2 then
		local v = foes[1]
		if v ~= nil and L.Dist(ctx, v) < 700 then
			return L.O(SHARDS, "point", "shards block", 0.86, { loc = U.toward(me.loc, v.loc, math.max(150, L.Dist(ctx, v) * 0.5)) })
		end
	end

	if sit == "fight" or sit == "gank" then
		local v = F.target
		if v ~= nil and v.live and U.seen(v.unit) and v.loc ~= nil then
			local d = L.Dist(ctx, v)
			-- 2. Snowball: onto a target his team can follow (not alone into their team)
			if Cast.Ready(ctx, BALL) and d > 300 and d <= Cast.Range(ctx, BALL) + 100 and not L.Immune(v) then
				local theirs = #L.Foes(ctx, 900, v.loc)
				local ours = #L.Allies(ctx, 1200)
				local ok = F.shouldFight and (theirs <= 1 or ours >= theirs - 1)
				if ok or (F.odds > 0.3 and L.Sloppy(ctx, "ballalone", 0.8, 8)) then
					return L.O(BALL, "target", "snowball", 0.85, { target = v })
				end
			end
			if F.shouldFight then
				-- 3. Tag Team with heroes around him
				if Cast.Ready(ctx, TAG) and #L.Foes(ctx, 320) >= 1 then return L.O(TAG, "self", "tag team", 0.75, { instant = true }) end
				-- 4. Walrus Punch on the hero
				if Cast.Ready(ctx, PUNCH) and d <= me.range + 100 and not L.Immune(v) then
					return L.O(PUNCH, "target", "walrus punch", 0.85, { target = v, attack = true })
				end
				-- 5. Ice Shards ahead of the runner
				if Cast.Ready(ctx, SHARDS) and d > me.range + 100 and d <= Cast.Range(ctx, SHARDS) then
					local spot = H.ShardSpot(ctx, v)
					if spot ~= nil then return L.O(SHARDS, "point", "shards ahead", 0.75, { loc = spot }) end
				end
			end
		end
	end

	-- 6. lane: Tag Team trades, Punch the hero when it is up
	if sit == "lane" and F.shouldFight then
		local v = L.Foes(ctx, me.range + 100)[1]
		if v ~= nil and Cast.Ready(ctx, PUNCH) then return L.O(PUNCH, "target", "punch lane", 0.7, { target = v, attack = true }) end
	end
	return nil
end

-- Lane: a melee trader.
function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.4)
	return plan
end
return H
