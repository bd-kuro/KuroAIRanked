-- Storm Spirit (heroes_mid). Position: 2. 7.42a values.
--
-- Overload (passive): every spell he casts charges his next attack: 25-100 magic in 300 around the target and a
--   -80% move / -90 attack speed slow for 0.8 s. Storm's damage IS the weave: spell, hit, spell, hit. Strong: never
--   two spells in a row while a charged hit is in reach; a short Ball Lightning between hits just to charge the next
--   one when mana is rich (the "zip"). Weak: casts everything at once, or spends the charge on a creep in lane.
-- Static Remnant (point 800, spawns on Storm and walks to the point at 300; after 0.75 s it bursts when an enemy is
--   within 235: 100-280 magic in 300; 12 s; cd 3.5; 70-100 mana): the lane harass (on himself when their mid steps
--   in, then the charged hit), the wave and camp clear, the cheap spell between hits in a fight (dropped on top of a
--   held target). Weak: drops it where nobody walks.
-- Electric Vortex (unit 300, pulls the target 180-300 toward him over 1.1-2.0 s, a disable; Storm is slowed): the
--   pick-off after the Ball lands, the channel stop, the chaser stopped when the Ball is too dear.
-- Ball Lightning (point; 0.3 s cast point; 25 + 7.5% of max mana to start, then 10 + 0.65% of max mana per 100
--   units; 1400-2300 speed; he cannot be hit while travelling): gap close, escape, dodge, travel, runes, the zip.
--   Strong: always keeps the mana for the ball out; balls onto the target to vortex and remnant it; uses it to move
--   around the map once the mana pool is big. Weak: balls in with nothing left to leave, or chases across the map
--   until empty.
-- Electric Rave (Aghanim's Shard): Overload charges and attack speed for him and the allies in 750 for a fight.
-- Galvanized (innate): mana regen from kills and levels. Passive.
-- Combos: Ball onto the target -> hit -> Vortex -> hit -> Remnant -> hit (the pick-off); Remnant -> hit (lane).
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_storm_spirit"

local REMNANT, VORTEX, OVERLOAD, BALL, RAVE = "storm_spirit_static_remnant", "storm_spirit_electric_vortex", "storm_spirit_overload",
	"storm_spirit_ball_lightning", "storm_spirit_electric_rave"
H.REMNANT, H.VORTEX, H.BALL, H.RAVE = REMNANT, VORTEX, BALL, RAVE
H.spells = { [REMNANT] = { manual = true }, [VORTEX] = { manual = true }, [BALL] = { manual = true }, [RAVE] = { manual = true } }
H.items = { bkb = { minHeroes = 2 } }
local max, min = math.max, math.min
local OVERLOAD_MOD = "modifier_storm_spirit_overload"

-- ------------------------------------------------------------------------------------------- numbers
local function manaOf(ctx, name)
	local ab = Cast.Handle(ctx, name)
	if ab == nil or ab:GetLevel() < 1 then return 0 end
	return ab:GetManaCost()
end
-- mana a Ball Lightning of `dist` costs (start + per 100 units)
function H.BallCost(ctx, dist)
	local mx = ctx.me.maxMana or 0
	local b0 = Cast.Val(ctx, BALL, "ball_lightning_initial_mana_base")
	local p0 = Cast.Val(ctx, BALL, "ball_lightning_initial_mana_percentage")
	local b1 = Cast.Val(ctx, BALL, "ball_lightning_travel_cost_base")
	local p1 = Cast.Val(ctx, BALL, "ball_lightning_travel_cost_percent")
	if b0 <= 0 then b0 = 25 end
	if p0 <= 0 then p0 = 7.5 end
	if b1 <= 0 then b1 = 10 end
	if p1 <= 0 then p1 = 0.65 end
	return b0 + p0 / 100 * mx + (b1 + p1 / 100 * mx) * max(0, dist) / 100
end
-- how far the mana above `keep` carries him
function H.BallReach(ctx, keep)
	local mx = ctx.me.maxMana or 0
	local spare = ctx.me.mana - (keep or 0) - H.BallCost(ctx, 0)
	local per = H.BallCost(ctx, 100) - H.BallCost(ctx, 0)
	if spare <= 0 or per <= 0 then return 0 end
	return spare / per * 100
end
-- mana kept back for getting out (a ball of storm_escape_dist); a strong Storm always keeps it
function H.EscapeMana(ctx)
	if not L.Knows(ctx, "ballreserve", 0.4) then return 0 end
	return H.BallCost(ctx, U.knob("storm_escape_dist", 1100))
end
local function remR(ctx)
	local r = Cast.Val(ctx, REMNANT, "static_remnant_radius")
	return r > 0 and r or 235
end
-- Is the next attack charged? The modifier when the API shows it; otherwise a spell cast after the last attack.
function H.Charged(ctx)
	local ok, has = pcall(ctx.bot.HasModifier, ctx.bot, OVERLOAD_MOD)
	if ok and has then return true end
	if Cast.Level(ctx, OVERLOAD) < 1 then return false end
	local lc = ctx.mem.lastCast
	if lc == nil or GameTime() - lc.at > 10 then return false end
	local okA, last = pcall(ctx.bot.GetLastAttackTime, ctx.bot)
	last = (okA and type(last) == "number") and last or -99
	return lc.at > last + 0.05
end
-- the static remnant order: on himself when the target is close, else walking toward it (the point form; GUESS:
-- 7.42 made the old Static Slide facet the default, so the spell takes a point)
local function remnantAt(ctx, loc, why, prio)
	local pointed = Cast.Val(ctx, REMNANT, "is_point_targeted") > 0
	if not pointed then return L.O(REMNANT, "self", why, prio) end
	return L.O(REMNANT, "point", why, prio, { loc = loc or ctx.me.loc, walk = false, clamp = true })
end
H.RemnantAt = remnantAt
-- where a remnant reaches `v` in time: on himself when v is inside the trigger radius, a short walk toward a held one
local function remnantFor(ctx, v)
	local d = L.Dist(ctx, v)
	local r = remR(ctx)
	if d <= r - 30 then return ctx.me.loc end
	if d <= 650 and (L.Disabled(v) or L.Rooted(v)) then return U.toward(ctx.me.loc, v.loc, d - 60) end
	return nil
end

-- ------------------------------------------------------------------------------------------- situations
local function ballTo(ctx, loc, why, prio, keep)
	local d = U.dist(ctx.me.loc, loc)
	if ctx.me.mana < H.BallCost(ctx, d) + (keep or 0) then return nil end
	return L.O(BALL, "point", why, prio, { loc = loc, walk = false })
end

local function fight(ctx)
	local me, F = ctx.me, ctx.fight
	local v = F.target
	-- a channel is stopped whatever else is going on
	for _, e in ipairs(L.Foes(ctx, 700)) do
		if L.Channeling(e) and not L.Immune(e) then
			if Cast.Ready(ctx, VORTEX) and Cast.InRange(ctx, VORTEX, e, 20) then return L.O(VORTEX, "target", "vortex the channel", 0.92, { target = e.unit }) end
		end
	end
	if v == nil or v.unit == nil then return nil end
	if not (F.shouldFight or F.targetWhy == "kill") then return nil end
	local d = L.Dist(ctx, v)
	local reach = me.range + 60
	local keep = H.EscapeMana(ctx)
	if L.Sloppy(ctx, "ballallin", 0.6, 10) then keep = 0 end
	-- the weave: a charged hit in reach goes first (the right-click does it), no second spell before it
	if H.Charged(ctx) and d <= reach and L.Knows(ctx, "weave", 0.35) then return nil end
	-- Electric Rave (shard) for him and the cores around him
	if Cast.Ready(ctx, RAVE) and d < 800 and #L.Allies(ctx, 750) >= 1 then return L.O(RAVE, "self", "electric rave", 0.6) end
	-- Ball onto the target when it is out of reach (and the way back is paid for)
	if Cast.Ready(ctx, BALL) and d > reach and d < U.knob("storm_ball_chase", 2200) then
		local land = U.toward(v.loc, me.loc, 120)
		local o = ballTo(ctx, land, "ball in", 0.82, keep)
		if o ~= nil then return o end
	end
	-- Vortex: the disable on a free target
	if Cast.Ready(ctx, VORTEX) and not L.Disabled(v) and not L.Immune(v) and Cast.InRange(ctx, VORTEX, v, 20) then
		return L.O(VORTEX, "target", "vortex", 0.8, { target = v.unit })
	end
	-- Static Remnant where it reaches the target in time
	if Cast.Ready(ctx, REMNANT) then
		local at = remnantFor(ctx, v)
		if at ~= nil then return remnantAt(ctx, at, "remnant on target", 0.72) end
	end
	-- the zip: a short ball for a charge when nothing else is up and the mana is rich
	if Cast.Ready(ctx, BALL) and not H.Charged(ctx) and d <= reach and L.Knows(ctx, "zip", 0.6) then
		local side = U.toward(me.loc, ctx.safe or me.loc, 200)
		if me.mana - H.BallCost(ctx, 200) > keep + manaOf(ctx, REMNANT) + 0.25 * (me.maxMana or 0) then
			return L.O(BALL, "point", "zip for overload", 0.6, { loc = side, walk = false })
		end
	end
	return nil
end

local function escape(ctx)
	local me = ctx.me
	local near = L.Foes(ctx, 1200)[1]
	if near == nil or ctx.safe == nil then return nil end
	-- Ball out as far as the mana goes (capped), a strong Storm the moment it turns, a weak one at low health
	if Cast.Ready(ctx, BALL) then
		local go = (L.Knows(ctx, "ballearly", 0.4) and (me.lastHitByHero < 1.5 or L.Dist(ctx, near) < 600)) or me.hpPct < L.Est(ctx, "bo", 0.3)
		local far = min(U.knob("storm_escape_far", 2000), H.BallReach(ctx, 0) - 50)
		if go and far >= 600 then return L.O(BALL, "point", "ball out", 0.92, { loc = U.toward(me.loc, ctx.safe, far), walk = false }) end
	end
	if Cast.Ready(ctx, VORTEX) and Cast.InRange(ctx, VORTEX, near, 20) and not L.Disabled(near) and not L.Immune(near) then
		return L.O(VORTEX, "target", "vortex the chaser", 0.86, { target = near.unit, walk = false })
	end
	if Cast.Ready(ctx, REMNANT) and L.Dist(ctx, near) < 500 then return remnantAt(ctx, me.loc, "remnant behind", 0.8) end
	return nil
end

local function lane(ctx)
	local me, F = ctx.me, ctx.fight
	local v = L.Foes(ctx, 1200)[1]
	if not Cast.Ready(ctx, REMNANT) then return nil end
	if H.Charged(ctx) and L.Knows(ctx, "weave", 0.35) then return nil end     -- the charge is for the next hit
	if v ~= nil and not L.Immune(v) then
		local d = L.Dist(ctx, v)
		-- on himself as their mid steps into the creep line (it bursts as soon as they are within 235), then the hit
		if d <= remR(ctx) + 120 and me.manaPct > L.Est(ctx, "rh", U.knob("storm_remnant_mana", 0.4)) and L.Knows(ctx, "remharass", 0.3) then
			return remnantAt(ctx, d <= remR(ctx) - 30 and me.loc or U.toward(me.loc, v.loc, d - 100), "remnant harass", 0.6)
		end
	end
	-- the wave: a remnant into three or more creeps when the mana is high (and the charged hit clears with it)
	local cl = L.CreepsAt(ctx, me.loc, 700)
	if #cl >= 3 and me.manaPct > 0.7 and ctx.pos ~= 1 then
		local loc, n = Cast.BestAoE(ctx, cl, 280, 500)
		if loc ~= nil and n >= 3 then return remnantAt(ctx, loc, "remnant the wave " .. n, 0.45) end
	end
	-- the weak habit: a remnant on nothing
	if L.Sloppy(ctx, "remnothing", 0.35, 8) and (v == nil or L.Dist(ctx, v) > 800) and #cl <= 1 then
		return remnantAt(ctx, me.loc, "remnant (nothing)", 0.4)
	end
	return nil
end

-- Ball toward where he is going, when the pool pays for it and still keeps the fight and the way out.
local function travelBall(ctx, goal)
	local me = ctx.me
	if goal == nil or not Cast.Ready(ctx, BALL) then return nil end
	local d = U.dist(me.loc, goal)
	if d < U.knob("storm_ball_travel", 2200) or #L.Foes(ctx, 1300) > 0 then return nil end
	if not L.Knows(ctx, "balltravel", 0.5) then return nil end
	local keep = H.EscapeMana(ctx) + manaOf(ctx, VORTEX) + manaOf(ctx, REMNANT)
	local hop = min(d - 300, H.BallReach(ctx, keep))
	if hop < 1200 then return nil end
	local to = U.toward(me.loc, goal, hop)
	if L.DangerAt(ctx, to) > U.knob("storm_ball_danger", 0.6) then return nil end
	return L.O(BALL, "point", "ball travel", 0.42, { loc = to, walk = false })
end
H.TravelBall = travelBall

function H.Think(ctx, sit)
	if sit == "fight" then return fight(ctx) end
	if sit == "retreat" then return escape(ctx) end
	if sit == "lane" then return lane(ctx) end
	if sit == "farm" or sit == "push" or sit == "defend" or sit == "travel" or sit == "idle" then return travelBall(ctx, (L.Goal(ctx))) end
	return nil
end

-- Lane: a charged hit goes on their hero when it is in reach (the lane executor's harass), not on a creep.
function H.Lane(ctx, plan)
	if H.Charged(ctx) and L.Knows(ctx, "weave", 0.35) then
		local v = L.Foes(ctx, ctx.me.range + 150)[1]
		if v ~= nil then plan.harass = max(plan.harass or 0, 0.65) end
	end
	return plan
end

-- ------------------------------------------------------------------------------------------- hooks for the core
function H.Farm(ctx, group)
	local me = ctx.me
	if not Cast.Ready(ctx, REMNANT) or #L.Foes(ctx, 1300) > 0 then return nil end
	if H.Charged(ctx) and L.Knows(ctx, "weave", 0.35) then return nil end
	local units = group.units or {}
	local loc, n = Cast.BestAoE(ctx, units, 280, 500)
	if loc ~= nil and n >= U.knob("storm_remnant_units", 3) and me.manaPct >= L.Est(ctx, "rf", U.knob("storm_remnant_farm_mana", 0.45)) then
		return remnantAt(ctx, loc, "remnant clear " .. n, 0.42)
	end
	return nil
end

-- A stun on its way: a short Ball (he cannot be hit while travelling).
function H.Dodge(ctx, threat)
	if threat == nil or threat.kind ~= "tracking" or not Cast.Ready(ctx, BALL) then return nil end
	if (threat.eta or 1) > 0.8 or not L.Knows(ctx, "balldodge", 0.5) then return nil end
	local to = U.toward(ctx.me.loc, ctx.safe or ctx.base or ctx.me.loc, 350)
	if ctx.me.mana < H.BallCost(ctx, 350) then return nil end
	return L.O(BALL, "point", "ball dodge", 0.92, { loc = to, walk = false })
end

-- Ball in front of a rune run or a gank walk.
function H.Propose(ctx, out)
	L.WrapTravel(ctx, out, function(c, goal, it)
		local g = goal
		if it.kind == "gank" then g = U.toward(goal, c.me.loc, 700) end
		return travelBall(c, g)
	end, "storm ball")
end
return H
