-- Lion (heroes1). Positions: 4, 5.
--
-- Earth Spike (point or unit, 650 + 275 line length, 140 wide, 2800/s, stun 1.3-2.2 s, magic damage): the catch,
--   the second half of a disable chain, a stun on two heroes when they stand in a line (point cast), a stop on a
--   chaser, lane kills with the partner.
-- Hex (unit 575-650, instant, 2-3.2 s, no damage): the most dangerous enemy first (their core, a channel, the hero
--   on our core); chained after the Spike lands rather than on top of it (a strong Lion casts the second disable as
--   the first ends; a weak one stacks them or forgets one).
-- Mana Drain (unit 850, channel 5 s, slow; on an ally it gives mana): lane sustain from the enemy support when it is
--   safe, slows a target that runs, stops invisibility. Broken by distance 1100.
-- Finger of Death (unit 900, 0.25 s delay, 570/685/800 magic): the kill. A strong Lion fingers a hero his team will
--   finish (low enough that the hits around him end it) and never wastes it on a full-hp hero; a weak one fingers
--   too early, or holds it while the target walks away.
-- Combos: Spike -> Hex as the stun ends -> Finger; blink -> Spike -> Hex for blink Lions (kuro/builds_data).
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_lion"

local SPIKE, HEX, DRAIN, FINGER = "lion_impale", "lion_voodoo", "lion_mana_drain", "lion_finger_of_death"
H.spells = {
	[SPIKE] = { manual = true }, [HEX] = { manual = true }, [DRAIN] = { manual = true }, [FINGER] = { manual = true },
}
H.items = { blink = { mode = "init" } }
H.combos = {
	{ name = "blink_spike_hex",
	  steps = { { "item_blink", on = "near_target", dist = 450 }, { SPIKE, on = "target" }, { HEX, on = "target", optional = true, wait = 0.9 } },
	  when = function(ctx, v) return L.Dist(ctx, v) > 750 and not L.Disabled(v) end,
	  range = 1200 + 450, minRating = 0.35 },
}

-- our own disables on each enemy: pid -> time it ends (others' disables are only seen, not timed)
local function lockedTill(ctx, v)
	local hm = L.Mem(ctx)
	return hm.lock and hm.lock[v.pid] or nil
end
-- can a new disable go on v now? (not on top of one that still has more than the lead time to run)
local function free(ctx, v, lead)
	if L.Immune(v) then return false end
	local till = lockedTill(ctx, v)
	local t = GameTime()
	if till ~= nil and till > t + lead then return false end
	if L.Disabled(v) and (till == nil or till < t) then
		-- someone else's stun: a weak Lion stacks his on it
		return L.Sloppy(ctx, "stack" .. v.pid, 0.6, 3)
	end
	return true
end
H.Free = free

local function fingerDmg(ctx, v)
	return Cast.Damage(ctx, FINGER, v)
end

local function spikeOrder(ctx, v, why, prio, walk)
	local heroes = L.Foes(ctx, Cast.Range(ctx, SPIKE) + 300)
	if #heroes >= 2 and L.Knows(ctx, "spikeline", 0.45) then
		local w = Cast.Val(ctx, SPIKE, "width")
		local loc, n = Cast.BestLine(ctx, heroes, (w > 0 and w or 140) / 2 + 20, Cast.Range(ctx, SPIKE) + 200)
		if loc ~= nil and n >= 2 then return L.O(SPIKE, "point", "spike line " .. n, prio + 0.05, { loc = loc, walk = walk }) end
	end
	return L.O(SPIKE, "target", why, prio, { target = v.unit, walk = walk })
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local t = GameTime()
	-- note our own disables as they go out
	local lc = ctx.mem.lastCast
	if lc ~= nil and lc.at ~= hm.seen then
		hm.seen = lc.at
		local c = ctx.mem.casting
		local tg = c and c.target
		local pid = type(tg) == "table" and tg.pid or (tg ~= nil and tg.GetPlayerID and tg:GetPlayerID()) or nil
		if pid ~= nil and (lc.name == SPIKE or lc.name == HEX) then
			hm.lock = hm.lock or {}
			local dur = Cast.Val(ctx, lc.name, "duration")
			hm.lock[pid] = lc.at + Cast.CastPoint(ctx, lc.name) + dur + (lc.name == SPIKE and 0.3 or 0)
		end
	end
	if sit == "farm" or sit == "push" or sit == "travel" or sit == "idle" then
		return H.Sustain(ctx, sit)
	end
	local foes = L.Foes(ctx, 1000)
	if #foes == 0 then return nil end
	local spikeR, hexR = Cast.Range(ctx, SPIKE), Cast.Range(ctx, HEX)

	-- 1. a channel in reach: Hex (instant) else Spike
	for _, v in ipairs(foes) do
		if L.Channeling(v) and not L.Immune(v) then
			if Cast.Ready(ctx, HEX) and Cast.InRange(ctx, HEX, v, 50) then return L.O(HEX, "target", "hex channel", 0.92, { target = v.unit }) end
			if Cast.Ready(ctx, SPIKE) and Cast.InRange(ctx, SPIKE, v, 50) then return L.O(SPIKE, "target", "spike channel", 0.9, { target = v.unit }) end
		end
	end

	-- 2. a team-mate about to die: disable whoever is on him
	if sit == "fight" or sit == "retreat" or sit == "lane" then
		local a = Fight.Save(ctx)
		if a ~= nil and L.Knows(ctx, "peel", 0.3) then
			local on = L.Foes(ctx, 450, a.loc)
			local v = on[1]
			if v ~= nil and free(ctx, v, 0.3) then
				if Cast.Ready(ctx, HEX) and Cast.InRange(ctx, HEX, v, 100) then return L.O(HEX, "target", "hex peel", 0.9, { target = v.unit }) end
				if Cast.Ready(ctx, SPIKE) and Cast.InRange(ctx, SPIKE, v, 100) then return spikeOrder(ctx, v, "spike peel", 0.88) end
			end
		end
	end

	-- 3. Finger of Death: the kill
	if Cast.Ready(ctx, FINGER) and sit ~= "retreat" then
		local range = Cast.Range(ctx, FINGER)
		local best
		for _, v in ipairs(foes) do
			if not L.Immune(v) and Cast.InRange(ctx, FINGER, v, 80) then
				local d = fingerDmg(ctx, v)
				-- a strong Lion counts the hits that land in the next second (team-mates on the target)
				local team = 0
				if L.Knows(ctx, "fingerteam", 0.5) then
					for _, a in ipairs(L.Allies(ctx, 700, v.loc)) do team = team + 60 * math.max(1, (a.level or 1) / 4) end
				end
				if L.Kills(ctx, "fg" .. v.pid, d + team, v, 0.6) then
					if best == nil or L.Hp(v) > L.Hp(best) then best = v end
				end
			end
		end
		if best ~= nil then return L.O(FINGER, "target", "finger kill", 0.9, { target = best.unit, walk = sit == "fight" }) end
		-- a weak Lion fingers whoever he is fighting
		if sit == "fight" and F.target ~= nil and F.target.unit ~= nil and L.Sloppy(ctx, "fingerwaste", 0.5, 6)
			and Cast.InRange(ctx, FINGER, F.target, 0) then
			return L.O(FINGER, "target", "finger early", 0.7, { target = F.target.unit })
		end
	end

	-- 4. fight: lock the focus, the dangerous one first with Hex, the chain with Spike
	if sit == "fight" and (F.shouldFight or F.targetWhy == "kill") then
		local v = F.target
		if v ~= nil and v.unit ~= nil and U.seen(v.unit) then
			-- Spike + Finger kills? Spike first (it lands, then the finger)
			if Cast.Ready(ctx, SPIKE) and Cast.Ready(ctx, FINGER) and Cast.InRange(ctx, SPIKE, v, 0)
				and L.Kills(ctx, "sf" .. v.pid, Cast.Damage(ctx, SPIKE, v) + fingerDmg(ctx, v), v, 1.0) and free(ctx, v, 0.4) then
				return spikeOrder(ctx, v, "spike for finger", 0.85)
			end
			local dangerous = ((L.PosOf(v, ctx) or 5) <= 3) or (v.dmg or 0) > me.dmg * 1.3 or L.Knows(ctx, "hexfirst", 0.6) == false
			if Cast.Ready(ctx, HEX) and free(ctx, v, 0.35) and Cast.InRange(ctx, HEX, v, 150) and (dangerous or not Cast.Ready(ctx, SPIKE)) then
				return L.O(HEX, "target", "hex focus", 0.8, { target = v.unit })
			end
			if Cast.Ready(ctx, SPIKE) and free(ctx, v, 0.4) and L.Dist(ctx, v) <= spikeR + 250 then
				return spikeOrder(ctx, v, "spike focus", 0.78)
			end
			-- the other hero: Hex a second enemy while the focus is spiked
			if Cast.Ready(ctx, HEX) then
				for _, w in ipairs(foes) do
					if w ~= v and free(ctx, w, 0.35) and Cast.InRange(ctx, HEX, w, 50) and ((L.PosOf(w, ctx) or 5) <= 3 or (w.dmg or 0) > 80) then
						return L.O(HEX, "target", "hex second", 0.7, { target = w.unit })
					end
				end
			end
		end
		return nil
	end

	-- 5. running: stop the nearest chaser
	if sit == "retreat" then
		local v = foes[1]
		if v ~= nil and L.Dist(ctx, v) < 650 and free(ctx, v, 0.3) then
			if Cast.Ready(ctx, HEX) and Cast.InRange(ctx, HEX, v, 0) then return L.O(HEX, "target", "hex chaser", 0.88, { target = v.unit, walk = false }) end
			if Cast.Ready(ctx, SPIKE) and Cast.InRange(ctx, SPIKE, v, 0) then return L.O(SPIKE, "target", "spike chaser", 0.86, { target = v.unit, walk = false }) end
		end
		return nil
	end

	-- 6. lane: a spike for a kill with the partner, two in a line, or harass when mana is plenty; Mana Drain sustain
	if sit == "lane" then
		if Cast.Ready(ctx, SPIKE) and ctx.danger < 0.9 then
			local kc = F.killChance or 0
			local v = L.Weakest(L.Foes(ctx, spikeR + 100))
			if v ~= nil and free(ctx, v, 0.4) then
				local partner = #L.Allies(ctx, 900) > 0
				if (kc > 0.5 and partner) or (me.manaPct > L.Est(ctx, "spkm", 0.8) and L.Knows(ctx, "spikeharass", 0.2)) then
					return spikeOrder(ctx, v, "spike lane", 0.6, false)
				end
			end
		end
		return H.Sustain(ctx, sit)
	end
	return nil
end

-- Mana Drain for mana: an enemy hero (or a team-mate who needs mana more) when nothing threatens the channel.
function H.Sustain(ctx, sit)
	if not Cast.Ready(ctx, DRAIN) then return nil end
	local me = ctx.me
	if me.manaPct > 0.75 or ctx.danger > 0.5 or me.lastHitByHero < 3 then return nil end
	if not L.Knows(ctx, "drain", 0.25) then return nil end
	local range = Cast.Range(ctx, DRAIN)
	local foes = L.Foes(ctx, range)
	for _, v in ipairs(foes) do
		-- only one hero near, not a melee one in reach of the bot, and it has mana to take
		if #L.Foes(ctx, 700) <= 1 and L.Dist(ctx, v) > 450 and (v.mana or 0) > 60 and not L.Immune(v) then
			return L.O(DRAIN, "target", "drain", 0.45, { target = v.unit, walk = false })
		end
	end
	return nil
end

-- Lane: a support that stays behind the partner, trades when the spike is up.
function H.Lane(ctx, plan)
	plan.standOff = (plan.standOff or 0) + 60
	return plan
end

return H
