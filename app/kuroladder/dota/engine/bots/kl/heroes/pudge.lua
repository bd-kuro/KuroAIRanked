-- Pudge (heroes1). Positions: 4 (roaming hooker), 3 (offlane, Rot farmer), 5, 2.
--
-- Meat Hook (point, line 100 wide, 1600/s, 1300 range, pure, pierces BKB, pulls the first unit hit; Note: hits
-- invisible units, interrupts channels, passes trees and cliffs). The spell the hero is about. A strong player
-- hooks when the line is clear of creeps and heroes, the target is predictable (standing, channeling, disabled,
-- rooted, walking a straight line) and what comes after the pull is a kill or a won fight. He leads the target and
-- does not throw at max range at someone walking away. He also hooks a fleeing team-mate out of a chase.
-- Low-rated Pudges throw at anything in range, through creep waves and at juking targets.
-- Rot (toggle, 250 radius, slow, self damage that cannot kill): on when an enemy is in the cloud (after a hook,
-- in a fight, on a chaser while running), on for camps and waves for an offlane Pudge with hp to spare; off when
-- nothing is in it.
-- Meat Shield (pudge_flesh_heap, no target, immediate, blocks damage of every kind): when he is being hit in a
-- fight, before a Dismember channel when enemies are on him, when he runs and is hit.
-- Dismember (target 200, channel 2.75 s, stun, pierces BKB, magic damage per second + strength x factor, heals):
-- the hooked target first, else the best target in reach (low hp / their core).
-- Combos: Hook -> (pull) -> Rot on -> Shield (if hit) -> Dismember. Blink -> Rot -> Dismember for blink Pudges.
-- Builds (kuro/builds_data): blink and Aghanim's on most positions; the blink combo is offered when he has one.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_pudge"

local HOOK, ROT, SHIELD, DIS = "pudge_meat_hook", "pudge_rot", "pudge_flesh_heap", "pudge_dismember"
H.spells = {
	[HOOK] = { manual = true },
	[ROT] = { manual = true },
	[SHIELD] = { manual = true },
	[DIS] = { manual = true },
}
H.items = { blink = { mode = "init" }, bkb = { minHeroes = 2 } }

H.combos = {
	{ name = "blink_rot_dismember",
	  steps = { { "item_blink", on = "near_target", dist = 100 }, { ROT, on = "toggle", optional = true }, { DIS, on = "target" } },
	  when = function(ctx, v) return not L.ToggleOn(ctx, ROT) and L.Dist(ctx, v) > 450 end,
	  range = 1200 + 150, minRating = 0.3 },
}

-- Dismember's whole damage on v (per second x channel, strength part included)
local function dismemberDmg(ctx, v)
	if Cast.Level(ctx, DIS) < 1 then return 0 end
	local per = Cast.Val(ctx, DIS, "dismember_damage")
	local ok, str = pcall(ctx.bot.GetAttributeValue, ctx.bot, ATTRIBUTE_STRENGTH)
	str = (ok and type(str) == "number") and str or 25
	per = per + str * Cast.Val(ctx, DIS, "strength_damage")
	local ch = Cast.Val(ctx, DIS, "channel")
	if ch <= 0 then ch = 2.75 end
	return Cast.Resist(v, per * ch, "magical")
end
H.DismemberDmg = dismemberDmg

-- burst that follows a hook on v: the hook, Rot for 2 s, Dismember, the bot's hits, team-mates near the landing
local function followUp(ctx, v, withHook)
	local d = 0
	if withHook then d = d + Cast.Damage(ctx, HOOK, v) end
	if Cast.Level(ctx, ROT) > 0 then d = d + Cast.Resist(v, Cast.Val(ctx, ROT, "rot_damage") * 2, "magical") end
	if Cast.Ready(ctx, DIS) then d = d + dismemberDmg(ctx, v) end
	d = d + L.Dps(ctx, v) * 2.5
	for _, a in ipairs(L.Allies(ctx, 900)) do d = d + 70 * (a.level or 1) ^ 0.6 * 2 end
	return d
end
H.FollowUp = followUp

-- Is the hook to v worth it now? returns why or nil
local function hookValue(ctx, v, sit)
	local F = ctx.fight
	if L.Channeling(v) then return "channel" end
	local kill = L.Kills(ctx, "hk" .. v.pid, followUp(ctx, v, true), v, 3.0)
	if kill then return "kill" end
	if sit == "fight" and F.shouldFight and F.odds > 0.5 then return "fight" end
	-- an isolated target: nobody of theirs near where it stands, ours near the bot
	local theirs = L.Foes(ctx, 900, v.loc)
	if #theirs <= 1 and (#L.Allies(ctx, 1000) >= 1 or L.HpPct(v) < 0.55) and ctx.me.hpPct > 0.4 then return "pick" end
	return nil
end

-- the hook order on v, or nil (line blocked, out of reach, unpredictable)
function H.HookAt(ctx, v, why)
	local range = Cast.Range(ctx, HOOK)
	local speed = Cast.Val(ctx, HOOK, "hook_speed")
	if speed <= 0 then speed = 1600 end
	local p = Cast.Lead(ctx, v, speed, Cast.CastPoint(ctx, HOOK))
	if p == nil then return nil end
	local d = U.dist(ctx.me.loc, p)
	local fixed = L.Disabled(v) or L.Rooted(v) or L.Channeling(v)
	local margin = fixed and 0 or L.Est(ctx, "hkr", 90)
	if d > range - margin then return nil end
	local sloppy = L.Sloppy(ctx, "hookline", 0.55, 6)
	if not sloppy then
		local w = Cast.Val(ctx, HOOK, "hook_width")
		if w <= 0 then w = 100 end
		local blockers = L.LineUnits(ctx)
		local n = L.Blockers(ctx.me.loc, p, w / 2, blockers)
		if n > 0 then return nil end
		-- other heroes in the line (both sides) take the hook first
		local others = {}
		for _, e in ipairs(ctx.foes) do if e ~= v and e.live and e.loc then others[#others + 1] = e end end
		for _, a in ipairs(ctx.allies) do if a.alive and a.loc then others[#others + 1] = a end end
		if L.Blockers(ctx.me.loc, p, w / 2, others) > 0 then return nil end
		-- a target that jukes is not thrown at unless it is close (short flight) or held
		if not fixed and d > 550 and L.Steady(v) < L.Est(ctx, "hks", 0.55) then return nil end
	end
	return L.O(HOOK, "point", "hook " .. why, why == "channel" and 0.9 or 0.75, { target = v, aim = "lead", walk = false })
end

local function rotOrder(ctx, on, why)
	if L.ToggleOn(ctx, ROT) == on then return nil end
	if Cast.Ready(ctx, ROT) == nil then return nil end
	return L.O(ROT, "toggle", why, on and 0.6 or 0.35, { instant = not on })
end

-- the best target for Dismember in reach: the hooked one, then one Pudge can kill, then their most valuable
local function dismemberTarget(ctx)
	local hm = L.Mem(ctx)
	local reach = Cast.Range(ctx, DIS) + 60
	local list = L.Foes(ctx, reach + 48)
	if #list == 0 then return nil end
	if hm.hookPid ~= nil and GameTime() - (hm.hookAt or 0) < 3 then
		for _, v in ipairs(list) do if v.pid == hm.hookPid then return v, "hooked" end end
	end
	if L.Sloppy(ctx, "distarget", 0.6, 8) then return list[1], "nearest" end
	for _, v in ipairs(list) do
		if L.Kills(ctx, "dk" .. v.pid, dismemberDmg(ctx, v) + L.Dps(ctx, v) * 1.5, v, 2.75) then return v, "kill" end
	end
	return L.MostValuable(list, ctx), "core"
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local t = GameTime()

	-- 1. remember a hook that was just thrown (the core casts it; the bot sees what it hit by who lands next to it)
	local lc = ctx.mem.lastCast
	if lc ~= nil and lc.name == HOOK and lc.at ~= hm.hookCastAt then
		hm.hookCastAt = lc.at
		local c = ctx.mem.casting
		local tg = c and c.target
		hm.hookPid = type(tg) == "table" and tg.pid or nil
		hm.hookAt = lc.at
	end

	local near = L.Foes(ctx, Cast.Radius(ctx, ROT) + 60)
	local hit = me.lastHitByHero < 1.2

	-- 2. Meat Shield: when enemies are hitting him, before a channel, while running
	if Cast.Ready(ctx, SHIELD) and hit and (sit == "fight" or sit == "retreat" or sit == "lane") then
		local threat = F.threatToMe or 0
		if sit ~= "lane" or me.hpPct < 0.6 or threat > 80 then
			if not L.Sloppy(ctx, "shield", 0.5, 5) then return L.O(SHIELD, "self", "shield", 0.8, { instant = true }) end
		end
	end

	-- 3. Dismember
	if (sit == "fight" or sit == "lane" or sit == "retreat") and Cast.Ready(ctx, DIS) then
		local v, why = dismemberTarget(ctx)
		if v ~= nil and (sit ~= "retreat" or why == "hooked" or why == "kill") then
			local go = sit == "fight" or why == "hooked" or why == "kill" or (F.odds or 0) > 0.6
			if go and not v.unit:IsInvulnerable() then
				-- Rot first when the target is pulled in and Rot is off (strong players open with it)
				local ro = rotOrder(ctx, true, "rot before dismember")
				if ro ~= nil and not L.Sloppy(ctx, "rotfirst", 0.6, 6) then return ro end
				return L.O(DIS, "target", "dismember " .. why, 0.85, { target = v.unit, walk = sit == "fight" })
			end
		end
	end

	-- 4. Rot
	if Cast.Level(ctx, ROT) > 0 then
		local on = L.ToggleOn(ctx, ROT)
		local want = false
		local why = nil
		if #near > 0 and (sit == "fight" or sit == "retreat" or (sit == "lane" and (hm.hookAt or -9) > t - 3)) then
			want, why = true, sit == "retreat" and "rot chaser" or "rot fight"
		elseif (sit == "farm" or sit == "push") and #ctx.foes == 0 then
			-- an offlane / mid Pudge clears with Rot while his hp allows it
			local r = Cast.Radius(ctx, ROT) + 40
			local n = L.CountAt(ctx.creeps.enemy, me.loc, r) + L.CountAt(ctx.creeps.neutral, me.loc, r)
			if n >= 2 and me.hpPct > L.Est(ctx, "rotfarm", 0.45) and (ctx.pos or 4) <= 3 then want, why = true, "rot farm " .. n end
		end
		if want and not on then
			local o = rotOrder(ctx, true, why)
			if o then return o end
		elseif on and not want then
			-- turning it off: a low-rated Pudge forgets and burns his own hp walking around
			if not L.Sloppy(ctx, "rotoff", 0.7, 10) then
				local o = rotOrder(ctx, false, "rot off")
				if o then return o end
			end
		end
	end

	-- 5. Meat Hook
	if Cast.Ready(ctx, HOOK) and sit ~= "farm" then
		-- a team-mate running for his life with enemies on him: hook him home
		if (sit == "fight" or sit == "retreat") and L.Knows(ctx, "allyhook", 0.5) then
			for _, a in ipairs(L.Allies(ctx, Cast.Range(ctx, HOOK) - 50)) do
				if a.hpPct < 0.3 and U.dist(a.loc, me.loc) > 500 and #L.Foes(ctx, 500, a.loc) >= 1
					and L.Blockers(me.loc, a.loc, 60, L.LineUnits(ctx)) == 0 then
					return L.O(HOOK, "point", "hook save ally", 0.9, { target = a, aim = "lead", walk = false })
				end
			end
		end
		if sit ~= "retreat" then
			local spam = L.Sloppy(ctx, "hookspam", 0.5, 8)
			local best, bestWhy, bestScore
			for _, v in ipairs(L.Foes(ctx, Cast.Range(ctx, HOOK) + 50)) do
				if not v.unit:IsInvulnerable() then
					local why = hookValue(ctx, v, sit) or (spam and "spam") or nil
					if why ~= nil then
						local o = H.HookAt(ctx, v, why)
						if o ~= nil then
							local sc = (why == "channel" and 4) or (why == "kill" and 3) or (why == "fight" and 2) or 1
							sc = sc - L.HpPct(v)
							if bestScore == nil or sc > bestScore then best, bestWhy, bestScore = o, why, sc end
						end
					end
				end
			end
			if best ~= nil then
				L.Note(ctx, "hook " .. bestWhy)
				return best
			end
		end
	end
	return nil
end

-- Lane: Pudge stands back in the lane (out of harass, where his hook line is open) and trades little.
function H.Lane(ctx, plan)
	plan.harass = math.min(plan.harass or 0.3, 0.25)
	plan.standOff = (plan.standOff or 0) + 120
	if (ctx.pos or 4) == 3 then plan.equilibrium = plan.equilibrium or "hold" end
	return plan
end

return H
