-- Dragon Knight (heroes_mid). Positions: 1 and 2 (both common in 7.42), 3. 7.42a values.
--
-- Breathe Fire (unit-targeted cone, 150 wide at DK growing to 250 over 750, 80-320 magic, cd 14-11, 90-105 mana):
--   burns and cuts the damage of every enemy it hits by 20-32% for 8-11 s. Strong: in lane a cone that takes a last
--   hit (or two) AND catches their hero, so the following trade is his; a wave clear when he wants the wave gone;
--   in fights the cone through the most heroes; on a stunned target so it cannot miss. Weak: on the hero alone at
--   low mana, so Dragon Tail is not castable when the kill comes.
-- Dragon Tail (unit 150 melee / 500 in Elder Dragon Form, stun 1.8-2.4 s, 60-150): the lane kill and the trade (Tail,
--   then Breathe Fire on the stunned hero, then hits), interrupts channels, peels, stops a chaser. Never onto a
--   target that is already stunned. Weak: Tails into their tower, or onto a stunned target.
-- Wyrm's Wrath (passive: magic damage on attacks, bigger AoEs) and Dragon Blood (innate: regen and armour, x1.5 in
--   the form) make him the tank of the lane: he can take trades a squishy mid cannot.
-- Fireball (Aghanim's Shard, ground 275 radius, 85 dps for 6 s, longer range in the form): on clumps, rooted or
--   stunned heroes, and on waves and camps while farming.
-- Elder Dragon Form (60 s, 100 s cd, 50 mana; level 1 Green corrosive attacks, 2 Red splash 75% in 275, 3 Blue frost
--   slow; Aghanim's adds a level and Black at 4): ranged attacks +350, +350 cast range, more speed. Strong: before
--   every fight (Tail from 500 then), for pushing towers (corrosive), and for farming from level 2 (the splash) when
--   the ult will be back for the next fight. Weak: only in fights, or at level 1 on a camp.
-- Combos: Dragon Tail -> Breathe Fire -> hits (lane); Elder Dragon Form -> Tail from range -> Breathe Fire; blink ->
--   Tail -> Breathe Fire (blink builds); Fireball on the stunned target.
-- Builds (kuro/builds_data.lua): carry Treads / Soul Ring / Radiance / Blink / BKB; mid Treads / Soul Ring / Blink /
--   BKB / Aghanim's. Mid trades and runes (the role), safe lane farms with Breathe Fire and the form.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_dragon_knight"

local BREATHE, TAIL, FIREBALL, FORM = "dragon_knight_breathe_fire", "dragon_knight_dragon_tail", "dragon_knight_fireball",
	"dragon_knight_elder_dragon_form"
H.BREATHE, H.TAIL, H.FIREBALL, H.FORM = BREATHE, TAIL, FIREBALL, FORM
H.spells = { [BREATHE] = { manual = true }, [TAIL] = { manual = true }, [FIREBALL] = { manual = true }, [FORM] = { manual = true } }
H.items = { blink = { mode = "init" }, bkb = { minHeroes = 2 } }
local max, min = math.max, math.min
local FORM_MOD = "modifier_dragon_knight_dragon_form"

-- ------------------------------------------------------------------------------------------- numbers
function H.InForm(ctx)
	local ok, has = pcall(ctx.bot.HasModifier, ctx.bot, FORM_MOD)
	if ok and has then return true end
	return (ctx.me.range or 150) >= 400               -- the form's attack is ranged; DK's own is melee
end
function H.FormLevel(ctx)
	local n = Cast.Level(ctx, FORM)
	if n > 0 and L.Scepter(ctx) then n = n + 1 end
	return n
end
local function manaOf(ctx, name)
	local ab = Cast.Handle(ctx, name)
	if ab == nil or ab:GetLevel() < 1 then return 0 end
	return ab:GetManaCost()
end
local function cone(ctx)
	local len = Cast.Val(ctx, BREATHE, "range")
	local w0, w1 = Cast.Val(ctx, BREATHE, "start_radius"), Cast.Val(ctx, BREATHE, "end_radius")
	return (len > 0 and len or 750), (w0 > 0 and w0 or 150), (w1 > 0 and w1 or 250)
end
-- Units (handles or records) inside the cone from DK toward `toward`
function H.ConeHits(ctx, toward, units)
	local me = ctx.me.loc
	local len, w0, w1 = cone(ctx)
	local dx, dy, l = U.dir(me, toward)
	if l < 1 then return {} end
	local out = {}
	for _, u in ipairs(units) do
		local p = L.Loc(u)
		if p ~= nil then
			local ax, ay = p.x - me.x, p.y - me.y
			local along = ax * dx + ay * dy
			local off = math.abs(ax * dy - ay * dx)
			if along >= -50 and along <= len + 40 and off <= w0 + (w1 - w0) * U.clamp(along / len, 0, 1) + 24 then out[#out + 1] = u end
		end
	end
	return out
end
-- The best Breathe Fire: aimed at one of the units in reach; heroes, creep kills, units hit
function H.BreathePlan(ctx, wantHero)
	local me = ctx.me
	local range = Cast.Range(ctx, BREATHE)
	if range <= 0 then range = 600 end
	local heroes = L.Foes(ctx, range + 750)
	local creeps = L.CreepsAt(ctx, me.loc, range + 750)
	local dmg = Cast.Val(ctx, BREATHE, "damage")
	local cands = {}
	for _, v in ipairs(heroes) do if L.Dist(ctx, v) <= range + 40 then cands[#cands + 1] = v.unit end end
	for _, c in ipairs(creeps) do if U.dist(me.loc, c:GetLocation()) <= range + 40 then cands[#cands + 1] = c end end
	local best
	for _, tgt in ipairs(cands) do
		local tl = tgt:GetLocation()
		local hh = H.ConeHits(ctx, tl, heroes)
		local cc = H.ConeHits(ctx, tl, creeps)
		local kills = 0
		for _, c in ipairs(cc) do if Cast.Resist(c, dmg, "magical") >= c:GetHealth() then kills = kills + 1 end end
		local p = { target = tgt, heroes = #hh, kills = kills, units = #hh + #cc, heroList = hh }
		p.score = p.heroes * 2 + p.kills + p.units * 0.1
		if (not wantHero or p.heroes > 0) and (best == nil or p.score > best.score) then best = p end
	end
	return best
end

-- ------------------------------------------------------------------------------------------- sequences (blink / tail / breathe)
local function seqStep(ctx)
	local hm = L.Mem(ctx)
	local q = hm.seq
	if q == nil then return nil end
	local t = GameTime()
	if t > hm.seqTill then hm.seq = nil return nil end
	if t < (hm.seqNext or 0) then return nil end
	local v = L.Fresh(ctx, hm.seqTarget)          -- re-read by pid (rule 9): live, alive, in sight, with a place
	if v == nil or not v.alive or not v.live or v.unit == nil or v.loc == nil then hm.seq = nil return nil end
	hm.seqTarget = v
	while q[1] ~= nil do
		local name = q[1]
		table.remove(q, 1)
		if Cast.Ready(ctx, name) then
			hm.seqNext = t + ctx.P.comboGap
			if name == TAIL and Cast.InRange(ctx, TAIL, v, 60) and not L.Immune(v) then return L.O(TAIL, "target", "seq tail", 0.88, { target = v.unit, instant = true }) end
			if name == BREATHE and Cast.InRange(ctx, BREATHE, v, 40) then return L.O(BREATHE, "target", "seq breathe", 0.85, { target = v.unit, instant = true }) end
			if name == FIREBALL then return L.O(FIREBALL, "point", "seq fireball", 0.8, { loc = v.loc, instant = true, clamp = true }) end
		end
	end
	hm.seq = nil
	return nil
end
local function startSeq(ctx, v, list)
	local hm = L.Mem(ctx)
	hm.seq, hm.seqTarget, hm.seqTill, hm.seqNext = list, v, GameTime() + 3.5, GameTime() + 0.05 + ctx.P.comboGap
end

-- ------------------------------------------------------------------------------------------- situations
local function fight(ctx)
	local me, F = ctx.me, ctx.fight
	local v = F.target
	if v == nil or v.unit == nil then return nil end
	local commit = F.shouldFight or F.targetWhy == "kill"
	-- a channel in reach is stopped first, whatever else is going on
	for _, e in ipairs(L.Foes(ctx, 800)) do
		if L.Channeling(e) and Cast.Ready(ctx, TAIL) and Cast.InRange(ctx, TAIL, e, 30) and not L.Immune(e) then
			return L.O(TAIL, "target", "tail the channel", 0.92, { target = e.unit })
		end
	end
	if not commit then return nil end
	local d = L.Dist(ctx, v)
	local inForm = H.InForm(ctx)
	-- the form before the fight (and before the Tail: +350 cast range)
	-- (a 100 s ultimate: for a real fight or a kill that is there, not for every lane scuffle)
	local worth = F.them.n >= 2 or F.odds >= 0.6 or (F.killChance or 0) >= 0.6 or F.targetWhy == "kill"
	if not inForm and Cast.Ready(ctx, FORM) and d < 1000 and worth and L.Knows(ctx, "formfirst", 0.25) then
		return L.O(FORM, "self", "dragon form for the fight", 0.8)
	end
	-- blink -> Tail -> Breathe Fire
	local blink = L.Blink(ctx)
	if blink ~= nil and Cast.Ready(ctx, TAIL) and not L.Disabled(v) and not L.Immune(v) and d > Cast.Range(ctx, TAIL) + 250 and d < 1150 then
		startSeq(ctx, v, { TAIL, BREATHE, FIREBALL })
		return L.O(blink, "point", "blink tail", 0.88, { loc = U.toward(v.loc, me.loc, 80), instant = true })
	end
	-- Dragon Tail on the target (not on a stunned one)
	if Cast.Ready(ctx, TAIL) and not L.Disabled(v) and not L.Immune(v) and Cast.InRange(ctx, TAIL, v, 30) then
		startSeq(ctx, v, { BREATHE, FIREBALL })
		return L.O(TAIL, "target", "tail", 0.82, { target = v.unit })
	end
	-- Breathe Fire through the most heroes
	if Cast.Ready(ctx, BREATHE) then
		local p = H.BreathePlan(ctx, true)
		if p ~= nil and p.heroes >= 1 then
			return L.O(BREATHE, "target", "breathe " .. p.heroes .. "h", 0.7, { target = p.target })
		end
	end
	-- Fireball (shard) on a clump or a held target
	if Cast.Ready(ctx, FIREBALL) then
		local r = Cast.Radius(ctx, FIREBALL)
		local loc, n = Cast.BestAoE(ctx, L.Foes(ctx, Cast.Range(ctx, FIREBALL) + r), max(150, r), Cast.Range(ctx, FIREBALL))
		if loc ~= nil and (n >= 2 or L.Disabled(v) or L.Rooted(v)) then return L.O(FIREBALL, "point", "fireball " .. n, 0.65, { loc = loc }) end
	end
	return nil
end

local function escape(ctx)
	local near = L.Foes(ctx, 900)[1]
	if near == nil then return nil end
	if Cast.Ready(ctx, TAIL) and Cast.InRange(ctx, TAIL, near, 20) and not L.Disabled(near) and not L.Immune(near) then
		return L.O(TAIL, "target", "tail the chaser", 0.87, { target = near.unit, walk = false })
	end
	-- Breathe Fire on whoever chases: a third of their hits gone
	if Cast.Ready(ctx, BREATHE) and Cast.InRange(ctx, BREATHE, near, 0) and ctx.me.lastHitByHero < 1.5 then
		return L.O(BREATHE, "target", "breathe the chaser", 0.8, { target = near.unit, walk = false })
	end
	return nil
end

local function lane(ctx)
	local me, F = ctx.me, ctx.fight
	local tw = ctx.towers.enemy
	local function underTheirTower(loc)
		return tw ~= nil and U.valid(tw) and U.dist(tw:GetLocation(), loc) < 850
	end
	local v = L.Foes(ctx, 1200)[1]
	-- the trade: Tail, then Breathe Fire onto the stunned hero (mana for both; not under their tower)
	if v ~= nil and Cast.Ready(ctx, TAIL) and Cast.Ready(ctx, BREATHE) and not L.Disabled(v) and not L.Immune(v)
		and Cast.InRange(ctx, TAIL, v, 40) and me.mana >= manaOf(ctx, TAIL) + manaOf(ctx, BREATHE) then
		local good = (F.killChance or 0) > 0.35 or (F.odds > 0.55 and me.hpPct > 0.55)
		if (good and not underTheirTower(v.loc) and L.Knows(ctx, "dktrade", 0.35)) or (underTheirTower(v.loc) and L.Sloppy(ctx, "taildive", 0.4, 8)) then
			startSeq(ctx, v, { BREATHE })
			return L.O(TAIL, "target", "tail trade", 0.7, { target = v.unit, walk = false })
		end
	end
	if Cast.Ready(ctx, BREATHE) then
		local p = H.BreathePlan(ctx, false)
		local reserve = (v ~= nil and L.Knows(ctx, "tailmana", 0.4)) and manaOf(ctx, TAIL) or 0
		local spare = me.mana - manaOf(ctx, BREATHE) >= reserve
		if p ~= nil and spare then
			-- the lane's Breathe Fire: last hits AND their hero, so the next trade is his
			if p.heroes >= 1 and p.kills >= 1 and me.manaPct > L.Est(ctx, "bfm", 0.4) and L.Knows(ctx, "bfboth", 0.4) then
				return L.O(BREATHE, "target", "breathe last hit + hero", 0.6, { target = p.target, walk = false })
			end
			if p.kills >= 3 and me.manaPct > 0.5 then
				return L.O(BREATHE, "target", "breathe " .. p.kills .. " last hits", 0.55, { target = p.target, walk = false })
			end
			if p.heroes >= 1 and ctx.pos ~= 1 and me.manaPct > L.Est(ctx, "bfh", 0.75) and L.Knows(ctx, "bfpoke", 0.5) then
				return L.O(BREATHE, "target", "breathe harass", 0.5, { target = p.target, walk = false })
			end
		end
		-- the weak habit: Breathe Fire at the hero with Tail's mana gone
		if v ~= nil and Cast.InRange(ctx, BREATHE, v, 0) and me.mana < manaOf(ctx, BREATHE) + manaOf(ctx, TAIL) and L.Sloppy(ctx, "bfwaste", 0.45, 8) then
			return L.O(BREATHE, "target", "breathe (no mana left)", 0.45, { target = v.unit, walk = false })
		end
	end
	return nil
end

-- the form for pushing: a tower to take with creeps tanking (Green's corrosion), or a wave to clear (Red's splash)
local function pushForm(ctx, sit)
	if H.InForm(ctx) or not Cast.Ready(ctx, FORM) or #L.Foes(ctx, 1400) > 0 then return nil end
	local tw = ctx.towers.enemy
	if sit == "push" and tw ~= nil and U.valid(tw) and U.dist(tw:GetLocation(), ctx.me.loc) < 1000 and #ctx.creeps.ally >= 2
		and L.Knows(ctx, "formpush", 0.4) then
		return L.O(FORM, "self", "dragon form push", 0.55)
	end
	return nil
end

function H.Think(ctx, sit)
	local o = seqStep(ctx)
	if o ~= nil then return o end
	if sit == "fight" then return fight(ctx) end
	if sit == "retreat" then return escape(ctx) end
	if sit == "lane" then return lane(ctx) end
	if sit == "push" or sit == "defend" then return pushForm(ctx, sit) end
	return nil
end

-- Lane: Dragon Blood makes him the tank of the lane; with health he trades harder (standOff is left alone).
function H.Lane(ctx, plan)
	if ctx.me.hpPct > 0.65 and L.Knows(ctx, "dktank", 0.35) then plan.harass = min(0.75, (plan.harass or 0.3) * 1.3) end
	return plan
end

-- ------------------------------------------------------------------------------------------- hooks for the core
-- Farming: the form from level 2 (Red's splash) on a big group when the ult is back for the next fight; Breathe
-- Fire on a line of creeps; Fireball on a stack.
function H.Farm(ctx, group)
	local me = ctx.me
	local units = group.units or {}
	if #L.Foes(ctx, 1400) > 0 then return nil end
	if not H.InForm(ctx) and Cast.Ready(ctx, FORM) and H.FormLevel(ctx) >= 2 and #units >= U.knob("dk_edf_farm_units", 4)
		and (group.hp or 0) >= U.knob("dk_edf_farm_hp", 1600) and L.Knows(ctx, "formfarm", U.knob("dk_edf_farm_from", 0.55)) then
		if #L.Foes(ctx, 3000) == 0 then return L.O(FORM, "self", "dragon form farm", 0.45) end
	end
	if Cast.Ready(ctx, BREATHE) and me.manaPct > L.Est(ctx, "bffarm", 0.45) then
		local best, bn
		for _, u in ipairs(units) do
			if U.valid(u) and Cast.InRange(ctx, BREATHE, u, 0) then
				local n = #H.ConeHits(ctx, u:GetLocation(), units)
				if bn == nil or n > bn then best, bn = u, n end
			end
		end
		if best ~= nil and bn >= 3 then return L.O(BREATHE, "target", "breathe clear " .. bn, 0.42, { target = best }) end
	end
	if Cast.Ready(ctx, FIREBALL) and me.manaPct > 0.4 then
		local loc, n = Cast.BestAoE(ctx, units, Cast.Radius(ctx, FIREBALL), Cast.Range(ctx, FIREBALL))
		if loc ~= nil and n >= 4 then return L.O(FIREBALL, "point", "fireball clear " .. n, 0.4, { loc = loc }) end
	end
	return nil
end

-- A last hit out of reach: Breathe Fire takes it when the cone also takes another or catches their hero.
function H.LastHit(ctx, creep, hpAtHit)
	if not U.seen(creep) then return nil end                -- rev 4: every unit checked with U.seen
	if not Cast.Ready(ctx, BREATHE) or ctx.me.manaPct < U.knob("dk_bf_lh_mana", 0.6) then return nil end
	if not Cast.InRange(ctx, BREATHE, creep, 0) then return nil end
	local p = H.BreathePlan(ctx, false)
	if p == nil or p.kills < 1 then return nil end
	if #H.ConeHits(ctx, L.Loc(p.target), { creep }) == 0 then return nil end
	if p.kills >= 2 or p.heroes >= 1 then return L.O(BREATHE, "target", "breathe secures last hit", 0.55, { target = p.target, walk = false }) end
	return nil
end
return H
