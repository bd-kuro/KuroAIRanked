-- Elder Titan (heroes_d). Positions: 5, 4 (sometimes 3).
--
-- Echo Stomp (no target, 0.4 + 1.7 s cast, 475 radius, 14-11 s): Titan and his Astral Spirit both stomp: 65-200
--   damage and a 2-4.4 s sleep (damage over a limit wakes). Strong use: with the Spirit sent into the other half of
--   their team (two stomps, two areas), on 2+ heroes, as the start of the Splitter. Weak use: on one hero who walks
--   out during the 1.7 s cast, stomping while a team-mate is hitting them (wakes them at once).
-- Astral Spirit (point 1200, 23-17 s): the Spirit flies out, damages, collects a buff from each hero / creep it
--   passes, and returns. Strong use: into the enemies, then Echo Stomp while it stands there; lane harass and
--   scouting. Weak use: into empty fog, forgetting it is there for the stomp.
-- Natural Order (passive): armour and magic resistance off enemies near him and the Spirit.
-- Earth Splitter (point 2400, crack lands after 2.7 s, ult): 34-50% of max hp as damage in a line, a 40-50% slow.
--   Strong use: on sleeping / held heroes (the stomp's sleep covers the 2.7 s), on a line of heroes in a long fight.
--   Weak use: on free, moving heroes (they walk out of the line), as a "nuke" on one support.
-- Combos: Astral Spirit into them -> Echo Stomp (two sleeps) -> Earth Splitter through the sleepers.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_elder_titan"

local STOMP, SPIRIT, SPLIT, RETURN, MOVE = "elder_titan_echo_stomp", "elder_titan_ancestral_spirit", "elder_titan_earth_splitter",
	"elder_titan_return_spirit", "elder_titan_move_spirit"
H.spells = { [STOMP] = { manual = true }, [SPIRIT] = { manual = true }, [SPLIT] = { manual = true }, [RETURN] = { manual = true },
	[MOVE] = { manual = true } }
H.items = { blink = { mode = "init" } }

local HOLD = 1.75                -- the stomp's 1.7 s cast_time after the cast point: nothing else may be ordered
local function stompR(ctx)
	local r = Cast.Val(ctx, STOMP, "radius")
	return r > 0 and r or 475
end
-- where our Spirit stands (it flies at 900/s to where it was sent and waits there up to 10 s), or nil
function H.SpiritLoc(ctx)
	local s = L.Mem(ctx).spirit
	if s == nil then return nil end
	local age = GameTime() - s.at
	local dur = Cast.Val(ctx, SPIRIT, "spirit_duration")
	if age > (dur > 0 and dur or 10) then L.Mem(ctx).spirit = nil return nil end
	local d = U.dist(s.from, s.to)
	return U.toward(s.from, s.to, math.min(d, age * 900)), age * 900 >= d
end

-- heroes the stomp would hit (around Titan and around his Spirit)
local function stompHits(ctx)
	local r = stompR(ctx) - 40
	local seen, n = {}, 0
	for _, v in ipairs(L.Foes(ctx, r)) do if not L.Immune(v) then seen[v.pid] = true n = n + 1 end end
	local sl, arrived = H.SpiritLoc(ctx)
	if sl ~= nil and arrived then
		for _, v in ipairs(L.Foes(ctx, r, sl)) do if not seen[v.pid] and not L.Immune(v) then seen[v.pid] = true n = n + 1 end end
	end
	return n
end
H.StompHits = stompHits

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local t = GameTime()
	local lc = ctx.mem.lastCast
	if lc ~= nil and lc.name == SPIRIT and lc.at ~= hm.spiritSeen then
		hm.spiritSeen = lc.at
		hm.spirit = { from = me.loc, to = hm.spiritAim or me.loc, at = lc.at + Cast.CastPoint(ctx, SPIRIT) }
	end
	if lc ~= nil and lc.name == STOMP and lc.at ~= hm.stompSeen then
		hm.stompSeen = lc.at
		hm.sleepTill = lc.at + 2.1 + Cast.Val(ctx, STOMP, "sleep_duration")
	end
	local foes = L.Foes(ctx, 2400)
	if #foes == 0 then return nil end

	-- 1. Earth Splitter on sleepers / held heroes (2+ in the line, or a kill line on one held)
	if Cast.Ready(ctx, SPLIT) and (sit == "fight" or sit == "gank") then
		local sleeping = hm.sleepTill ~= nil and hm.sleepTill > t + 2.0
		local held = {}
		for _, v in ipairs(L.Foes(ctx, Cast.Range(ctx, SPLIT))) do
			if not L.Immune(v) and (L.Disabled(v) or L.Rooted(v) or (sleeping and L.Dist(ctx, v) < 1200)) then held[#held + 1] = v end
		end
		local w = Cast.Val(ctx, SPLIT, "crack_width")
		local loc, n = Cast.BestLine(ctx, #held > 0 and held or (L.Sloppy(ctx, "splitfree", 0.6, 8) and L.Foes(ctx, 2000) or {}), (w > 0 and w or 315) / 2, Cast.Range(ctx, SPLIT))
		if loc ~= nil and n >= 1 and (n >= 2 or #held >= 1) then return L.O(SPLIT, "point", "earth splitter " .. n, 0.86, { loc = loc }) end
	end

	-- 2. channels: stomp (a long cast: only when the channeler is in range now)
	if Cast.Ready(ctx, STOMP) then
		for _, v in ipairs(L.Foes(ctx, stompR(ctx) - 60)) do
			if L.Channeling(v) and not L.Immune(v) then return L.O(STOMP, "self", "stomp channel", 0.88, { hold = HOLD }) end
		end
	end

	if sit == "fight" or sit == "gank" then
		-- 3. Spirit first into the enemies (a strong Titan sends it before the stomp)
		if Cast.Ready(ctx, SPIRIT) and Cast.Ready(ctx, STOMP) and L.Knows(ctx, "spiritfirst", 0.35) then
			local loc, n = Cast.BestAoE(ctx, L.Foes(ctx, Cast.Range(ctx, SPIRIT) + 300), stompR(ctx) - 60, Cast.Range(ctx, SPIRIT))
			if loc ~= nil and n >= 1 and U.dist(loc, me.loc) > stompR(ctx) * 0.6 then
				hm.spiritAim = loc
				return L.O(SPIRIT, "point", "spirit in " .. n, 0.84, { loc = loc })
			end
		end
		-- 4. Echo Stomp: 2+ in the two areas (or one held / the fight's focus in a 1v1 kill)
		if Cast.Ready(ctx, STOMP) then
			local n = stompHits(ctx)
			local v = F.target
			local one = n >= 1 and v ~= nil and (L.Disabled(v) or (F.targetWhy == "kill") or L.Sloppy(ctx, "stompone", 0.5, 6))
			if n >= 2 or one then return L.O(STOMP, "self", "echo stomp " .. n, 0.84, { hold = HOLD }) end
		end
		return nil
	end

	-- 5. running: stomp the chasers (if two are on him), else nothing (the cast is long)
	if sit == "retreat" and Cast.Ready(ctx, STOMP) and #L.Foes(ctx, stompR(ctx) - 80) >= 2 then return L.O(STOMP, "self", "stomp chasers", 0.8, { hold = HOLD }) end

	-- 6. lane: Astral Spirit through their hero (damage and the buff for his hits) with mana spare
	if sit == "lane" and Cast.Ready(ctx, SPIRIT) and me.manaPct > L.Est(ctx, "spiritlane", 0.65) and ctx.danger < 0.8 and L.Knows(ctx, "spiritharass", 0.3) then
		local v = L.Weakest(L.Foes(ctx, Cast.Range(ctx, SPIRIT)))
		if v ~= nil then
			hm.spiritAim = v.loc
			return L.O(SPIRIT, "point", "spirit harass", 0.5, { loc = v.loc, walk = false })
		end
	end
	return nil
end

return H
