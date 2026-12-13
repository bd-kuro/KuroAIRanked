-- Broodmother (heroes_c). Position: 2 / 3 (also 1).
--
-- Insatiable Hunger (no target, 30-45 s cd): +40-70 damage and 40-100% lifesteal for 8-14 s. Strong use: when she
--   commits on a hero in reach, and on a big camp when she needs the health back; weak use: walking up to a fight
--   (it runs out before she hits) or on a small creep.
-- Spin Web (point 1200, charges 3-9): a web she moves fast and through trees on (and is unseen-ish on); a new one past
--   the cap removes the oldest. Strong use: webs laid ahead of where she lanes and farms (the lane, the jungle, the
--   way out), one on the escape path; weak use: webs dropped where she already stands, or none at all.
-- Incapacitating Bite (passive): her hits make the target miss and slow it.
-- Sticky Snare (scepter, vector cast): not cast (the order API has no vector order).
-- Spawn Spiderlings (ultimate, unit 900, tracking 1200/s, 7-9 s cd): 220-420 damage and a slow; a unit it kills
--   bursts into 4-6 spiderlings. Strong use: as the last hit on a creep (lane and farm: the spiders are her push and
--   farm), the nuke on a hero in a fight / the finish; weak use: on a full-hp creep (no spiders), or saved forever.
-- Spider's Milk (innate passive).
-- The spiderlings are summoned units: the engine casts the spell; they follow whatever unit control the game gives
-- them (not this module).
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_broodmother"

local HUNGER, WEB, BITE, SNARE, SPAWN = "broodmother_insatiable_hunger", "broodmother_spin_web", "broodmother_incapacitating_bite",
	"broodmother_sticky_snare", "broodmother_spawn_spiderlings"
H.spells = { [HUNGER] = { manual = true }, [WEB] = { manual = true }, [SNARE] = { manual = true }, [SPAWN] = { manual = true } }
H.items = { bkb = { minHeroes = 2 } }

local function webR(ctx)
	local r = Cast.Val(ctx, WEB, "radius")
	return r > 0 and r or 900
end
-- webs she laid (as she remembers them); the oldest drops off past the cap
local function webs(ctx)
	local m = L.Mem(ctx)
	m.webs = m.webs or {}
	return m.webs
end
local function onWeb(ctx, loc)
	local r = webR(ctx) * 0.75
	for _, w in ipairs(webs(ctx)) do if U.dist(w, loc) <= r then return true end end
	return false
end
local function laid(ctx, loc)
	local list = webs(ctx)
	list[#list + 1] = loc
	local cap = Cast.Val(ctx, WEB, "count")
	if cap <= 0 then cap = 3 end
	while #list > cap do table.remove(list, 1) end
end

-- the place ahead of her where a web helps: toward where she is going (the intent), else along the way she faces
local function webSpot(ctx, sit)
	local me = ctx.me.loc
	local r = webR(ctx)
	local goal = L.Goal(ctx)
	if sit == "retreat" and ctx.safe ~= nil then goal = ctx.safe end
	if goal == nil and ctx.creeps.enemy[1] ~= nil and U.valid(ctx.creeps.enemy[1]) then goal = ctx.creeps.enemy[1]:GetLocation() end
	if goal == nil then return nil end
	local d = U.dist(me, goal)
	return U.toward(me, goal, math.min(d, math.min(Cast.Range(ctx, WEB), r * 0.6)))
end

local function spawnDmg(ctx, u)
	local d = Cast.Val(ctx, SPAWN, "damage")
	return Cast.Resist(u, d > 0 and d or 220, "magical")
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1500)
	local go = (sit == "fight" or sit == "gank" or sit == "defend") and (F.shouldFight or F.targetWhy == "kill" or sit == "defend")
	local v = F.target
	if v ~= nil and (not v.live or v.unit == nil) then v = nil end
	local hm = L.Mem(ctx)
	local cast, at = L.CastSince(ctx, WEB, (hm.webCounted or -1) + 0.001)
	if cast and hm.webPlan ~= nil then laid(ctx, hm.webPlan) hm.webCounted, hm.webPlan = at, nil end

	-- 1. Spawn Spiderlings: the finish, the fight nuke
	if Cast.Ready(ctx, SPAWN) and #foes > 0 then
		local range = Cast.Range(ctx, SPAWN)
		for _, w in ipairs(L.Foes(ctx, range + 50)) do
			if not L.Immune(w) and L.Kills(ctx, "spawnkill" .. w.pid, spawnDmg(ctx, w), w, 0.5) then
				return L.O(SPAWN, "target", "spiderlings kill", 0.9, { target = w.unit })
			end
		end
		if go and v ~= nil and not L.Immune(v) and L.Dist(ctx, v) <= range then
			return L.O(SPAWN, "target", "spiderlings", 0.7, { target = v.unit })
		end
	end

	-- 2. Insatiable Hunger: committed on a hero in reach
	if Cast.Ready(ctx, HUNGER) and go and v ~= nil then
		local reach = me.range + me.hull + 60
		if L.Dist(ctx, v) <= reach or (L.Sloppy(ctx, "hungerearly", 0.6, 6) and L.Dist(ctx, v) < 900) then
			return L.O(HUNGER, "self", "hunger", 0.72)
		end
	end
	if Cast.Ready(ctx, HUNGER) and sit == "farm" and #foes == 0 and me.hpPct < 0.5 and #L.CreepsAt(ctx, me.loc, 300) >= 2 then
		return L.O(HUNGER, "self", "hunger farm", 0.4)
	end

	-- 3. Spin Web: ahead of where she lanes, farms, runs
	if Cast.Ready(ctx, WEB) and (sit == "lane" or sit == "farm" or sit == "push" or sit == "retreat" or sit == "travel") then
		local here = onWeb(ctx, me.loc)
		local spot = webSpot(ctx, sit)
		if L.Sloppy(ctx, "webhere", 0.6, 15) then spot = me.loc end
		if spot ~= nil and not onWeb(ctx, spot) and (not here or sit == "retreat") then
			hm.webPlan = spot
			return L.O(WEB, "point", "web " .. sit, sit == "retreat" and 0.7 or 0.35, { loc = spot, walk = false })
		end
	end

	-- 4. Spiderlings on a creep that dies to it (lane and farm)
	if Cast.Ready(ctx, SPAWN) and (sit == "lane" or sit == "farm" or sit == "push") and me.manaPct > 0.3 then
		local o = H.SpawnCreep(ctx)
		if o ~= nil then return o end
	end
	return nil
end

-- the creep in range that the spell kills (the biggest such one: more bounty); a weak Brood throws it at any creep
function H.SpawnCreep(ctx)
	local range = Cast.Range(ctx, SPAWN)
	local best, bh
	for _, c in ipairs(L.CreepsAt(ctx, ctx.me.loc, range)) do
		local hp = c:GetHealth()
		if spawnDmg(ctx, c) >= hp + 5 or L.Sloppy(ctx, "spawnfull", 0.5, 8) then
			if bh == nil or hp > bh then best, bh = c, hp end
		end
	end
	if best == nil then return nil end
	return L.O(SPAWN, "target", "spiderlings creep", 0.45, { target = best, walk = false })
end

function H.LastHit(ctx, creep, hp)
	if not Cast.Ready(ctx, SPAWN) or ctx.me.manaPct < 0.3 then return nil end
	if spawnDmg(ctx, creep) < hp + 5 then return nil end
	return L.O(SPAWN, "target", "spiderlings last hit", 0.5, { target = creep, walk = false })
end

function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.35)
	return plan
end
return H
