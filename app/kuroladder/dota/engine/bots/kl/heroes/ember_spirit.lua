-- Ember Spirit (heroes_mid). Positions: 2 (most played), 1 (Kaya / Mage Slayer spell carry), 3 rarely. 7.42a values.
--
-- Sleight of Fist (point 650, radius 250-550, cd 13/11/9/7, 60 mana): Ember dashes to every enemy in the circle (one
--   every 0.25 s), hits each with a full attack (+40-160 to heroes; creeps take full damage in 7.42a), is invulnerable
--   and returns to where he started. It is his last-hit, harass, wave-clear and farming spell all at once.
--   Strong: in lane he sleights when one sleight takes two last hits, or a last hit AND the enemy mid (the lane's
--   standard trade), or the ranged creep he cannot reach; farms camps and waves with it; keeps the 60 mana (and the
--   Chains' mana) for the kill. Dodges a stun projectile with it (he is invulnerable and gone). Weak: sleights a lone
--   hero with no creep to kill, sleights at empty space, or never uses it on creeps.
-- Searing Chains (no target, 400 around Ember, roots 2 random enemies 1.25-2.75 s, 100 dps): Ember's lockdown.
--   Strong: cast DURING Sleight of Fist, the moment the dash puts him beside the hero with few other units around,
--   so the two chains cannot go to creeps; outside the sleight only when the hero is (nearly) alone in the radius;
--   on a chaser when running. Weak: thrown into a creep wave before the sleight (the chains root two creeps).
-- Flame Guard (no target, 32 s cd): a barrier that takes 70% of each magic hit up to 60-300 and burns everything in
--   radius for 20-50 dps for 9-18 s while it holds. Strong: on stacked camps and big waves (the dps is the farm), in
--   fights against magic damage, before jumping into nukers. The burn stops when the barrier breaks, so it is not
--   wasted into a nuker's face for farm. Weak: cast for nothing in lane, or never on camps.
-- Fire Remnant (point 1400, 3 charges, one per 35 s, 45 s): a remnant runs to the point at 250% of Ember's speed.
--   Activate Fire Remnant (100-150 mana) dashes him through every remnant (100-270 magic in 450 at each) and ends at
--   the one nearest the chosen point; all remnants are used. Strong: travel between lanes and camps (send, let it
--   arrive, jump), escape (send toward safety, jump once it is well ahead), gap close onto a fight target, two or
--   three remnants on a rooted target for the burst, always ONE charge kept back for getting out. Weak: jumps in with
--   every charge, follows a remnant into fog, or never uses it to move.
-- Immolation (innate): burns around him. Passive.
-- Combos: Sleight -> Chains during the sleight (-> hits) is the classic pick-off; remnant in -> activate -> Sleight
--   -> Chains when the target is far; Sleight -> Chains -> remnants on the rooted target -> activate for the kill.
-- Builds (kuro/builds_data.lua): mid Bottle / Phase / Spirit Vessel / BKB / Kaya-Sange; core Pers / Mage Slayer /
--   Kaya. Both use Sleight for farm; the core build farms longer before fighting (the role decides that).
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_ember_spirit"

local CHAINS, SOF, FG = "ember_spirit_searing_chains", "ember_spirit_sleight_of_fist", "ember_spirit_flame_guard"
local ACT, REM = "ember_spirit_activate_fire_remnant", "ember_spirit_fire_remnant"
H.CHAINS, H.SOF, H.FG, H.ACT, H.REM = CHAINS, SOF, FG, ACT, REM
H.spells = { [CHAINS] = { manual = true }, [SOF] = { manual = true }, [FG] = { manual = true }, [ACT] = { manual = true },
	[REM] = { manual = true } }
H.items = { bkb = { minHeroes = 2 } }
local max, min, floor, ceil = math.max, math.min, math.floor, math.ceil
local REMNANT_UNIT = "npc_dota_ember_spirit_remnant"
local SOF_MOD = "modifier_ember_spirit_sleight_of_fist_caster"
local FG_MOD = "modifier_ember_spirit_flame_guard"

-- ------------------------------------------------------------------------------------------- numbers
local function sofRadius(ctx)
	local r = Cast.Val(ctx, SOF, "radius")
	if r <= 0 then r = Cast.Radius(ctx, SOF) end
	return r > 0 and r or 250
end
local function chainsRadius(ctx)
	local r = Cast.Val(ctx, CHAINS, "radius")
	return r > 0 and r or 400
end
local function chainsCount(ctx)
	local n = Cast.Val(ctx, CHAINS, "unit_count")
	return n > 0 and n or 2
end
local function fgRadius(ctx)
	local r = Cast.Val(ctx, FG, "radius")
	return r > 0 and r or 400
end
local function manaOf(ctx, name)
	local ab = Cast.Handle(ctx, name)
	if ab == nil or ab:GetLevel() < 1 then return 0 end
	return ab:GetManaCost()
end
-- one sleight hit on a unit (the attack; creeps lose creep_damage_penalty %, heroes get the bonus)
function H.SofHit(ctx, u, isHero)
	local pen = Cast.Val(ctx, SOF, "creep_damage_penalty")
	local mult = 1
	if not isHero and pen > 0 then mult = 1 - pen / 100 end
	local d = L.HitDmg(ctx, u, mult)
	if isHero then d = d + Cast.Resist(u, Cast.Val(ctx, SOF, "bonus_hero_damage"), "physical") end
	return d
end
local function remDamage(ctx)
	local d = Cast.Val(ctx, ACT, "damage")
	if d <= 0 then d = Cast.Val(ctx, REM, "damage") end
	return d > 0 and d or 100
end
local function remSpeed(ctx)
	local mult = Cast.Val(ctx, REM, "speed_multiplier")
	if mult <= 0 then mult = 250 end
	local s = (ctx.me.ms or 300) * mult / 100
	if L.Scepter(ctx) then s = s * max(1, Cast.Val(ctx, REM, "scepter_speed_multiplier")) end
	return s
end
local function remRange(ctx)
	local r = Cast.Range(ctx, REM)
	if r <= 0 then r = 1400 end
	return min(r, 3000)
end

-- ------------------------------------------------------------------------------------------- remnant charges and remnants
-- Charges: the live count when the API gives one for abilities, else the bot's own count (a player sees the number).
local function maxCharges(ctx)
	local n = Cast.Val(ctx, ACT, "max_charges")
	if n <= 0 then n = 3 end
	if L.Scepter(ctx) then n = max(n, Cast.Val(ctx, REM, "scepter_max_charges")) end
	return n
end
local function restore(ctx)
	local r = Cast.Val(ctx, ACT, "charge_restore_time")
	return r > 0 and r or 35
end
local function tickCharges(ctx, hm, t)
	local c = hm.chg
	if c == nil then c = { n = maxCharges(ctx) } hm.chg = c end
	while c.nextAt ~= nil and t >= c.nextAt do
		c.n = min(maxCharges(ctx), c.n + 1)
		if c.n < maxCharges(ctx) then c.nextAt = c.nextAt + restore(ctx) else c.nextAt = nil end
	end
	return c
end
function H.Charges(ctx)
	local ab = Cast.Handle(ctx, REM)
	if ab == nil or ab:GetLevel() < 1 then return 0 end
	local hm = L.Mem(ctx)
	local c = tickCharges(ctx, hm, GameTime())
	local ok, live = pcall(ab.GetCurrentCharges, ab)
	if ok and type(live) == "number" and live > 0 then return live end
	if not ab:IsFullyCastable() then return 0 end
	return max(1, c.n)
end
local function spent(ctx, hm, t)
	local c = tickCharges(ctx, hm, t)
	c.n = max(0, c.n - 1)
	if c.nextAt == nil then c.nextAt = t + restore(ctx) end
end
-- Remnants out on the map: real units when the unit list shows them, else the ones this bot sent (45 s).
function H.Remnants(ctx)
	local hm = L.Mem(ctx)
	local t = GameTime()
	local out = {}
	local ok, list = pcall(GetUnitList, UNIT_LIST_ALLIES)
	if ok and type(list) == "table" then
		for _, u in ipairs(list) do
			if U.valid(u) and u:GetUnitName() == REMNANT_UNIT then out[#out + 1] = { loc = u:GetLocation(), unit = u, at = t } end
		end
	end
	if #out > 0 then return out end
	local keep = {}
	for _, r in ipairs(hm.rems or {}) do
		if t - r.at < 45 then
			keep[#keep + 1] = r
			-- where it is now: it runs from where it was sent toward its point
			local f = U.clamp((t - r.at) / max(0.1, r.eta), 0, 1)
			out[#out + 1] = { loc = Vector(r.from.x + (r.loc.x - r.from.x) * f, r.from.y + (r.loc.y - r.from.y) * f, 0), at = r.at, sent = r }
		end
	end
	hm.rems = keep
	return out
end

-- confirm what the core actually cast since the last frame (a remnant sent, a sleight begun, an activation)
local function bookkeeping(ctx, hm)
	local lc = ctx.mem.lastCast
	if lc == nil or lc.at == hm.seenCast then return end
	hm.seenCast = lc.at
	if lc.name == REM and hm.pendingRem ~= nil then
		local p = hm.pendingRem
		hm.rems = hm.rems or {}
		hm.rems[#hm.rems + 1] = { loc = p.loc, from = p.from, at = lc.at, eta = p.eta }
		spent(ctx, hm, lc.at)
		if p.jump ~= nil then
			p.jump.readyAt = lc.at + p.jump.wait
			p.jump.till = lc.at + p.jump.wait + 6
			hm.jump = p.jump
		end
		hm.pendingRem = nil
	elseif lc.name == SOF then
		hm.sofAt = lc.at
		hm.sofLen = 0.25 * max(1, hm.sofUnits or 1) + 0.35
	elseif lc.name == ACT then
		hm.rems, hm.jump = {}, nil
	end
end

function H.InSleight(ctx)
	local ok, has = pcall(ctx.bot.HasModifier, ctx.bot, SOF_MOD)
	if ok and has then return true end
	local hm = L.Mem(ctx)
	return hm.sofAt ~= nil and GameTime() - hm.sofAt < (hm.sofLen or 0.6)
end

-- ------------------------------------------------------------------------------------------- the sleight plan
-- The best circle within cast range: kills (creeps its hit finishes), heroes inside, units inside, a ranged/siege
-- creep among the kills. `units` defaults to the visible enemy creeps and neutrals.
function H.SofPlan(ctx, units, heroesToo)
	local me = ctx.me
	local range, r = Cast.Range(ctx, SOF), sofRadius(ctx)
	if range <= 0 then range = 650 end
	local pts = {}
	local list = units
	if list == nil then
		list = {}
		for _, c in ipairs(ctx.creeps.enemy) do list[#list + 1] = c end
		for _, c in ipairs(ctx.creeps.neutral or {}) do list[#list + 1] = c end
	end
	for _, c in ipairs(list) do
		if U.valid(c) and U.dist(me.loc, c:GetLocation()) <= range + r then
			local hp = c:GetHealth()
			local kill = H.SofHit(ctx, c, false) >= hp
			local ranged = c:GetAttackRange() > 300
			pts[#pts + 1] = { loc = c:GetLocation(), kill = kill, ranged = ranged, hero = false }
		end
	end
	local heroes = {}
	if heroesToo ~= false then
		for _, v in ipairs(L.Foes(ctx, range + r)) do
			heroes[#heroes + 1] = v                 -- the dash attacks spell-immune heroes too (physical hits)
			pts[#pts + 1] = { loc = v.loc, hero = true, rec = v }
		end
	end
	if #pts == 0 then return nil end
	local best
	local r2 = (r - 10) * (r - 10)
	local function try(c)
		if U.dist(me.loc, c) > range then c = U.toward(me.loc, c, range) end
		local p = { loc = c, kills = 0, heroes = 0, units = 0, ranged = false }
		for i = 1, #pts do
			local q = pts[i]
			if U.dist2(q.loc, c) <= r2 then
				p.units = p.units + 1
				if q.hero then p.heroes = p.heroes + 1 p.hero = p.hero or q.rec
				elseif q.kill then p.kills = p.kills + 1 if q.ranged then p.ranged = true end end
			end
		end
		p.score = p.kills * 1.0 + p.heroes * 0.9 + (p.ranged and 0.3 or 0) + p.units * 0.05
		if best == nil or p.score > best.score then best = p end
	end
	for i = 1, min(#pts, 16) do
		try(pts[i].loc)
		for j = i + 1, min(#pts, 16) do
			if U.dist2(pts[i].loc, pts[j].loc) <= 4 * r2 then try(Vector((pts[i].loc.x + pts[j].loc.x) / 2, (pts[i].loc.y + pts[j].loc.y) / 2, 0)) end
		end
	end
	return best
end

local function sofOrder(ctx, plan, why, prio, extra)
	local hm = L.Mem(ctx)
	hm.sofUnits = plan.units
	local o = L.O(SOF, "point", why, prio, { loc = plan.loc, walk = false })
	if extra then for k, v in pairs(extra) do o[k] = v end end
	return o
end

-- ------------------------------------------------------------------------------------------- remnant orders
-- send a remnant to loc; `jump` (optional) = { kind, loc, wait } becomes the activation plan once the cast is seen
local function sendRemnant(ctx, loc, why, prio, jump)
	local hm = L.Mem(ctx)
	local me = ctx.me
	local range = remRange(ctx)
	if U.dist(me.loc, loc) > range then loc = U.toward(me.loc, loc, range - 20) end
	local eta = U.dist(me.loc, loc) / max(300, remSpeed(ctx))
	if jump ~= nil and jump.wait == nil then jump.wait = eta end
	if jump ~= nil and jump.loc == nil then jump.loc = loc end
	hm.pendingRem = { loc = loc, from = me.loc, eta = eta, jump = jump, at = GameTime() }
	return L.O(REM, "point", why, prio, { loc = loc, walk = false, instant = jump ~= nil and jump.kind ~= "travel" })
end
local function activate(ctx, loc, why, prio)
	return L.O(ACT, "point", why, prio, { loc = loc, walk = false, instant = true })
end
-- enough mana to jump and still have a sleight after it
local function jumpMana(ctx, extra)
	return manaOf(ctx, ACT) + manaOf(ctx, SOF) + (extra or 0)
end

-- A jump in progress: activate when the remnant has got where it is useful; drop it when the plan went stale.
local function pendingJump(ctx, sit)
	local hm = L.Mem(ctx)
	local j = hm.jump
	if j == nil then return nil end
	local t = GameTime()
	if t > (j.till or t + 1) or not Cast.Ready(ctx, ACT) then hm.jump = nil return nil end
	if t < (j.readyAt or t) then return nil end
	if j.kind == "travel" then
		-- the way is still clear: nobody of theirs at the remnant, and the bot was not pulled into a fight meanwhile
		if sit == "fight" or sit == "retreat" or #L.Foes(ctx, 1200, j.loc) > 0 or L.DangerAt(ctx, j.loc) > U.knob("ember_trip_danger", 0.6) then
			hm.jump = nil
			return nil
		end
		hm.jump = nil
		return activate(ctx, j.loc, "remnant travel", 0.55)
	elseif j.kind == "escape" then
		hm.jump = nil
		return activate(ctx, j.loc, "remnant out", 0.9)
	elseif j.kind == "engage" or j.kind == "burst" then
		local v = j.target
		-- a record kept across frames: re-checked (seen now, alive, a place) before its place is used
		if v == nil or not v.alive or not v.live or v.loc == nil then hm.jump = nil return nil end
		hm.jump = nil
		return activate(ctx, v.loc, j.kind == "burst" and "remnant burst" or "remnant in", 0.82)
	end
	hm.jump = nil
	return nil
end

local function fgUp(ctx)
	local ok, has = pcall(ctx.bot.HasModifier, ctx.bot, FG_MOD)
	return ok and has == true
end

-- ------------------------------------------------------------------------------------------- during the sleight
-- Searing Chains while Ember stands beside the hero inside the dash: the chains cannot go to creeps that are not
-- there. A strong Ember waits for the moment with the fewest other units; a weak one fires at once or never.
local function duringSleight(ctx, sit)
	local hm = L.Mem(ctx)
	if Cast.Ready(ctx, CHAINS) and (sit == "fight" or sit == "lane" or sit == "retreat") then
		local r = chainsRadius(ctx)
		local heroes = L.Foes(ctx, r - 20)
		local free = 0
		for _, v in ipairs(heroes) do if not L.Immune(v) and not L.Rooted(v) then free = free + 1 end end
		if free > 0 and L.Knows(ctx, "sofchains", 0.3) then
			local units = free + #L.CreepsAt(ctx, ctx.me.loc, r)
			local endsSoon = GameTime() > (hm.sofAt or 0) + (hm.sofLen or 0.6) - 0.3
			local sure = units <= chainsCount(ctx)
			local okLane = sit ~= "lane" or ctx.me.manaPct > L.Est(ctx, "lchm", 0.35) or (ctx.fight.killChance or 0) > 0.4
			if okLane and (sure or endsSoon or L.Sloppy(ctx, "chainsrush", 0.7, 2)) then
				return L.O(CHAINS, "self", string.format("chains in sleight %d/%d", free, units), 0.9, { instant = true })
			end
		end
	end
	if Cast.Ready(ctx, FG) and sit == "fight" and not Cast.Ready(ctx, CHAINS) and not fgUp(ctx) and H.MagicFoes(ctx, 900) > ctx.me.hp * 0.25 then
		return L.O(FG, "self", "flame guard in sleight", 0.7, { instant = true })
	end
	return nil
end

function H.MagicFoes(ctx, r)
	local d = 0
	for _, v in ipairs(L.Foes(ctx, r)) do d = d + L.MagicThreat(v) end
	return d
end

-- ------------------------------------------------------------------------------------------- situations
local function escape(ctx)
	local me = ctx.me
	local foes = L.Foes(ctx, 1300)
	local near = foes[1]
	if near == nil then return nil end
	local hm = L.Mem(ctx)
	-- a remnant already out that is further from them and nearer home: go now
	if Cast.Ready(ctx, ACT) then
		local best, bg
		for _, r in ipairs(H.Remnants(ctx)) do
			local gain = U.dist(r.loc, near.loc) - L.Dist(ctx, near)
			local home = ctx.fountain and (U.dist(me.loc, ctx.fountain) - U.dist(r.loc, ctx.fountain)) or 0
			if gain > 500 and home > -300 and #L.Foes(ctx, 700, r.loc) == 0 and (bg == nil or gain > bg) then best, bg = r, gain end
		end
		if best ~= nil then return activate(ctx, best.loc, "remnant out (placed)", 0.9) end
	end
	-- root the closest chaser when it is (nearly) alone
	if Cast.Ready(ctx, CHAINS) and L.Dist(ctx, near) < chainsRadius(ctx) - 30 and not L.Immune(near) then
		local units = #L.Foes(ctx, chainsRadius(ctx)) + #L.CreepsAt(ctx, me.loc, chainsRadius(ctx))
		if units <= chainsCount(ctx) + 1 then return L.O(CHAINS, "self", "chains chaser", 0.87) end
	end
	-- send a remnant toward safety and jump once it is well ahead
	if Cast.Ready(ctx, REM) and Cast.Ready(ctx, ACT) and hm.jump == nil and H.Charges(ctx) >= 1 and me.mana >= manaOf(ctx, ACT)
		and L.Dist(ctx, near) < 900 and L.Knows(ctx, "remescape", 0.3) and ctx.safe ~= nil then
		local to = U.toward(me.loc, ctx.safe, remRange(ctx) - 50)
		local wait = L.Est(ctx, "remwait", 0.75)
		if L.Sloppy(ctx, "remlate", 0.6, 6) then wait = wait + 1.2 end
		return sendRemnant(ctx, to, "remnant toward safety", 0.88, { kind = "escape", loc = to, wait = wait })
	end
	if Cast.Ready(ctx, FG) and not fgUp(ctx) and me.hpPct < 0.6 and H.MagicFoes(ctx, 900) > 0 and me.lastHitByHero < 2 then
		return L.O(FG, "self", "flame guard out", 0.8)
	end
	return nil
end

local function fight(ctx)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local v = F.target
	if v == nil or v.unit == nil then return nil end
	local commit = F.shouldFight or F.targetWhy == "kill"
	if not commit then return nil end
	local d = L.Dist(ctx, v)
	local range, r = Cast.Range(ctx, SOF), sofRadius(ctx)
	-- the burst: remnants onto a rooted / stunned target for the kill
	local held = L.Rooted(v) or L.Disabled(v)
	local charges = H.Charges(ctx)
	if Cast.Ready(ctx, REM) and Cast.Ready(ctx, ACT) and held and d <= remRange(ctx) and d > 200 and charges >= 1 then
		local dmg = Cast.Resist(v, remDamage(ctx), "magical")
		local hp = L.Hp(v)
		local need = ceil(max(0, hp - L.Dps(ctx, v) * 1.0) / max(1, dmg))
		local keep = L.Knows(ctx, "keepcharge", 0.45) and 1 or 0
		local sent = (hm.burst ~= nil and hm.burst.pid == v.pid and GameTime() - (hm.burst.at or 0) < 3) and hm.burst.sent or 0
		if need >= 1 and need + 0 <= charges + sent - keep and me.mana >= manaOf(ctx, ACT) and L.Kills(ctx, "rb" .. v.pid, need * dmg + L.Dps(ctx, v), v, 0.6) then
			hm.burst = { pid = v.pid, sent = sent + 1, need = need, at = GameTime() }
			local jump = nil
			if sent + 1 >= need then jump = { kind = "burst", target = v, loc = v.loc } hm.burst = nil end
			return sendRemnant(ctx, v.loc, string.format("remnant burst %d/%d", sent + 1, need), 0.85, jump)
		end
	end
	-- Sleight onto the target (and anyone with it); Chains follow inside the sleight
	if Cast.Ready(ctx, SOF) and d <= range + r - 40 then
		local plan = H.SofPlan(ctx, {}, true)
		if plan ~= nil and plan.heroes >= 1 then
			return sofOrder(ctx, plan, "sleight " .. plan.heroes .. "h", 0.8, { instant = true })
		end
	end
	-- Flame Guard against magic damage (it soaks 70% of each nuke) once the sleight is not the opener
	if Cast.Ready(ctx, FG) and not fgUp(ctx) and d < 900 and H.MagicFoes(ctx, 1000) > me.hp * 0.2 and L.Knows(ctx, "fgfight", 0.35) then
		return L.O(FG, "self", "flame guard vs magic", 0.62)
	end
	-- Chains outside the sleight: only when the target is (nearly) alone in the radius
	if Cast.Ready(ctx, CHAINS) and d < chainsRadius(ctx) - 30 and not L.Immune(v) and not held then
		local units = #L.Foes(ctx, chainsRadius(ctx)) + #L.CreepsAt(ctx, me.loc, chainsRadius(ctx))
		if units <= chainsCount(ctx) or L.Sloppy(ctx, "chainscrowd", 0.6, 4) then return L.O(CHAINS, "self", "chains " .. units, 0.75) end
	end
	-- too far for the sleight: a remnant in (one charge kept unless the kill is sure), the jump when it is there
	if Cast.Ready(ctx, REM) and Cast.Ready(ctx, ACT) and hm.jump == nil and d > range + r * 0.5 and d <= remRange(ctx) then
		local keep = 1
		if not L.Knows(ctx, "keepcharge", 0.45) or F.targetWhy == "kill" or F.odds > 0.75 then keep = 0 end
		if charges >= 1 + keep and me.mana >= jumpMana(ctx) then
			local lead = Cast.Lead(ctx, v, remSpeed(ctx), 0) or v.loc
			return sendRemnant(ctx, lead, "remnant gap close", 0.78, { kind = "engage", target = v, wait = U.dist(me.loc, lead) / max(300, remSpeed(ctx)) * L.Est(ctx, "rew", 0.85) })
		end
	end
	return nil
end

local function lane(ctx)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1400)
	-- mana kept for Sleight + Chains while their mid is on the screen
	local reserve = 0
	if #foes > 0 and L.Knows(ctx, "comboMana", 0.4) then reserve = manaOf(ctx, CHAINS) end
	if Cast.Ready(ctx, SOF) then
		local plan = H.SofPlan(ctx)
		if plan ~= nil and L.Knows(ctx, "soflh", 0.3) then
			local spare = me.mana - manaOf(ctx, SOF) >= reserve
			local towerOk = ctx.towers.enemy == nil or not U.valid(ctx.towers.enemy) or U.dist(ctx.towers.enemy:GetLocation(), me.loc) > 850
			local lvlOk = me.level >= U.knob("ember_sof_harass_lvl", 3)
			if spare and towerOk then
				if plan.kills >= 2 and L.Knows(ctx, "sof2", 0.3) then return sofOrder(ctx, plan, "sleight " .. plan.kills .. " last hits", 0.6) end
				if plan.kills >= 1 and plan.heroes >= 1 and lvlOk and me.manaPct >= L.Est(ctx, "sofhm", U.knob("ember_sof_harass_mana", 0.45)) and L.Knows(ctx, "sofharass", 0.5) then
					return sofOrder(ctx, plan, "sleight last hit + harass", 0.6)
				end
				if plan.kills >= 3 then return sofOrder(ctx, plan, "sleight " .. plan.kills .. " last hits", 0.6) end
			end
		end
		if plan ~= nil then
			-- the weak habit: a sleight at the enemy hero with nothing to kill
			if plan.heroes >= 1 and plan.kills == 0 and me.manaPct > 0.3 and L.Sloppy(ctx, "sofhero", 0.35, 8) then
				return sofOrder(ctx, plan, "sleight hero (no creep)", 0.5)
			end
		end
	end
	-- Chains on a hero standing alone (a strong mid's punish of a bad step)
	if Cast.Ready(ctx, CHAINS) and me.level >= 3 then
		local v = L.Foes(ctx, chainsRadius(ctx) - 40)[1]
		if v ~= nil and not L.Immune(v) then
			local units = #L.Foes(ctx, chainsRadius(ctx)) + #L.CreepsAt(ctx, me.loc, chainsRadius(ctx))
			if units <= 1 and me.manaPct > 0.55 and L.Knows(ctx, "chainsalone", 0.55) then return L.O(CHAINS, "self", "chains alone", 0.6) end
			if units > chainsCount(ctx) + 1 and L.Sloppy(ctx, "chainswave", 0.45, 6) then return L.O(CHAINS, "self", "chains into wave", 0.5) end
		end
	end
	-- Flame Guard: a barrier when a nuker is chipping him, or the shove before he leaves the lane
	if Cast.Ready(ctx, FG) and not fgUp(ctx) then
		if me.hpPct < 0.6 and me.lastHitByHero < 2 and H.MagicFoes(ctx, 900) > 0 then return L.O(FG, "self", "flame guard barrier", 0.6) end
		local plan = ctx.lanePlan
		if plan ~= nil and plan.equilibrium == "push" and #L.CreepsAt(ctx, me.loc, fgRadius(ctx)) >= 4 and me.manaPct > 0.7 and #foes == 0 then
			return L.O(FG, "self", "flame guard shove", 0.45)
		end
		if L.Sloppy(ctx, "fglane", 0.3, 10) and #foes > 0 then return L.O(FG, "self", "flame guard (nothing)", 0.4) end
	end
	return nil
end

-- getting round the map: send a remnant toward the place the bot is walking to, jump when it is there
local function tripOrder(ctx, goal)
	local me = ctx.me
	if goal == nil then return nil end
	local hm = L.Mem(ctx)
	local d = U.dist(me.loc, goal)
	if d < U.knob("ember_trip_min", 2000) or hm.jump ~= nil or hm.pendingRem ~= nil then return nil end
	if not (Cast.Ready(ctx, REM) and Cast.Ready(ctx, ACT)) then return nil end
	if not L.Knows(ctx, "remtravel", U.knob("ember_trip_from", 0.5)) then return nil end
	if H.Charges(ctx) < 2 then return nil end                      -- one is always kept for getting out
	if me.mana < jumpMana(ctx, U.knob("ember_trip_mana", 60)) then return nil end
	if #L.Foes(ctx, 1300) > 0 then return nil end
	local hop = U.toward(me.loc, goal, min(d, remRange(ctx) - 50))
	if L.DangerAt(ctx, hop) > U.knob("ember_trip_danger", 0.6) then return nil end
	return sendRemnant(ctx, hop, "remnant trip", 0.45, { kind = "travel", loc = hop })
end
H.TripOrder = tripOrder

function H.Think(ctx, sit)
	local hm = L.Mem(ctx)
	bookkeeping(ctx, hm)
	if H.InSleight(ctx) then return duringSleight(ctx, sit) end
	local o = pendingJump(ctx, sit)
	if o ~= nil then return o end
	if sit == "retreat" then return escape(ctx) end
	if sit == "fight" then return fight(ctx) end
	if sit == "lane" then return lane(ctx) end
	if sit == "farm" or sit == "push" or sit == "defend" or sit == "travel" or sit == "idle" then
		return tripOrder(ctx, (L.Goal(ctx)))
	end
	return nil
end

-- ------------------------------------------------------------------------------------------- hooks for the core
-- Clearing a wave or camp: Flame Guard where its burn earns (several sturdy units), Sleight where it kills or hits many.
function H.Farm(ctx, group)
	local me = ctx.me
	local hm = L.Mem(ctx)
	bookkeeping(ctx, hm)
	if H.InSleight(ctx) or #L.Foes(ctx, 1300) > 0 then return nil end
	local units = group.units or {}
	if Cast.Ready(ctx, FG) and not fgUp(ctx) and L.Knows(ctx, "fgfarm", 0.35) then
		local near = 0
		local hp = 0
		for _, u in ipairs(units) do
			if U.valid(u) and U.dist(u:GetLocation(), me.loc) <= fgRadius(ctx) - 50 then near = near + 1 hp = hp + u:GetHealth() end
		end
		local burn = Cast.Val(ctx, FG, "damage_per_second") * Cast.Val(ctx, FG, "duration")
		if near >= U.knob("ember_fg_units", 3) and hp >= burn * U.knob("ember_fg_hp", 0.8) and me.mana - manaOf(ctx, FG) >= manaOf(ctx, SOF) then
			return L.O(FG, "self", string.format("flame guard farm %d", near), 0.45)
		end
	end
	if Cast.Ready(ctx, SOF) then
		local plan = H.SofPlan(ctx, units, false)
		local need = L.Knows(ctx, "sofclear", 0.5) and 3 or 4
		if plan ~= nil and (plan.units >= need or plan.kills >= 2) and me.manaPct >= L.Est(ctx, "sfm", U.knob("ember_sof_farm_mana", 0.35)) then
			return sofOrder(ctx, plan, string.format("sleight clear %d (%d kills)", plan.units, plan.kills), 0.42)
		end
	end
	return nil
end

-- A last hit the right-click will not get in time (out of reach, or the attack still cooling): Sleight takes it
-- (with any other kill and the enemy hero in the circle).
function H.LastHit(ctx, creep, hpAtHit)
	if not U.seen(creep) then return nil end                -- rev 4: every unit checked with U.seen
	local me = ctx.me
	if not Cast.Ready(ctx, SOF) or not L.Knows(ctx, "soflh", 0.3) then return nil end
	if me.manaPct < U.knob("ember_sof_lh_mana", 0.5) then return nil end
	local plan = H.SofPlan(ctx)
	if plan == nil or plan.kills < 1 then return nil end
	if U.dist(plan.loc, creep:GetLocation()) > sofRadius(ctx) then return nil end
	local worth = plan.kills >= 2 or plan.ranged or plan.heroes >= 1 or creep:GetAttackRange() > 300
	if not worth then return nil end
	return sofOrder(ctx, plan, "sleight secures last hit", 0.6)
end

-- A stun or nuke projectile on its way: Sleight of Fist (invulnerable, gone) onto anything in range, or the jump to
-- a remnant already out.
function H.Dodge(ctx, threat)
	if threat == nil or threat.kind ~= "tracking" then return nil end
	if (threat.eta or 1) > 0.9 or not L.Knows(ctx, "sofdodge", 0.6) then return nil end
	if Cast.Ready(ctx, SOF) then
		local plan = H.SofPlan(ctx)
		if plan ~= nil and plan.units >= 1 then return sofOrder(ctx, plan, "sleight dodge", 0.92) end
	end
	if Cast.Ready(ctx, ACT) then
		local r = H.Remnants(ctx)[1]
		if r ~= nil and U.dist(r.loc, ctx.me.loc) > 300 then return activate(ctx, r.loc, "remnant dodge", 0.92) end
	end
	return nil
end

-- Remnant travel in front of a gank walk or a rune run (their executors walk without casting).
function H.Propose(ctx, out)
	local hm = L.Mem(ctx)
	bookkeeping(ctx, hm)
	L.WrapTravel(ctx, out, function(c, goal, it)
		local j = L.Mem(c).jump
		if j ~= nil and j.kind == "travel" then return pendingJump(c, "travel") end
		local g = goal
		if it.kind == "gank" then g = U.toward(goal, c.me.loc, 600) end       -- land short of the target, not on it
		return tripOrder(c, g)
	end, "ember remnant")
end
return H
