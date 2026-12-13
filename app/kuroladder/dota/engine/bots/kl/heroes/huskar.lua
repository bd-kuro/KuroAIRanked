-- Huskar (heroes_c). Position: 2 (also 1 and 3).
--
-- Blood Magic (innate): his spells cost health, not mana. Every cast is paid from the bar Berserker's Blood feeds on.
-- Inner Fire (no target, 500 around him, 11-17 s cd, costs 75-150 hp): 110-320 magic damage, knocks enemies 400 away
--   and disarms them 1.5-3 s. Strong use: when right-clickers are on him (the disarm wins the trade), to peel a diver
--   off a team-mate, to push chasers away on the way out, and the finish on a low hero. Weak use: as a farming spell
--   at low hp, or at the start of a fight when nobody is hitting him (it pushes the target out of his reach).
-- Burning Spear (attack modifier, 450, autocast; each hit costs 2% max hp): stacking burn for 9 s. Strong use: on
--   every hit at a hero (lane trades and fights), never on creeps where the burn buys nothing. Weak use: left on in
--   the lane on creeps (bleeds himself), or forgotten so his hits do no burn.
-- Berserker's Blood (passive): attack speed, regen and magic resist the lower his hp. A strong Huskar plays at low hp
--   on purpose; a weak one runs home at half hp or dies standing at 10%.
-- Life Break (ultimate, unit 550, pierces BKB; costs 32-44% of HIS current hp, deals 32-44% of the TARGET's current
--   hp, 60% slow 3-5 s): the jump. Strong use: onto the hero with the most current hp (a full-hp core), when he is
--   low himself (cheap), as the gap-close on a runner, with his team near. Weak use: onto a hero who is already low
--   (a right-click would kill), into three of them alone, or at full hp himself (pays a lot).
-- Combos: Life Break -> Inner Fire as he lands (disarm the target and the heroes next to it) -> spears.
-- Items: armlet toggled in fights (the hp it costs is Berserker's Blood fuel), blink -> Life Break, BKB vs magic.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_huskar"

local FIRE, SPEAR, BLOOD, BREAK = "huskar_inner_fire", "huskar_burning_spear", "huskar_berserkers_blood", "huskar_life_break"
H.spells = { [FIRE] = { manual = true }, [SPEAR] = { manual = true }, [BREAK] = { manual = true } }
H.items = { bkb = { minHeroes = 2 }, blink = { mode = "init" } }

local function fireR(ctx)
	local r = Cast.Val(ctx, FIRE, "radius")
	return r > 0 and r or 500
end
-- Life Break damage on v: a share of v's current hp (magic)
function H.BreakDmg(ctx, v)
	local pct = Cast.Val(ctx, BREAK, "health_damage")
	if pct <= 0 then pct = 0.32 end
	if pct > 1 then pct = pct / 100 end
	return Cast.Resist(v, L.Hp(v) * pct, "magical")
end
-- right-clickers hitting him now: melee / ranged attackers within their reach + a little
local function hitters(ctx)
	local n = 0
	for _, v in ipairs(L.Foes(ctx, 800)) do
		if not L.Disabled(v) and L.Dist(ctx, v) <= (v.range or 150) + 120 then n = n + 1 end
	end
	return n
end

-- the armlet: on in a fight or a trade, off when nothing is near (a strong Huskar never walks around with it on)
local function armlet(ctx, sit, foes)
	local ab = Cast.Handle(ctx, "item_armlet")
	if ab == nil or ctx.me.stunned or ctx.me.hexed then return nil end
	local on = L.ToggleOn(ctx, "item_armlet")
	local hm = L.Mem(ctx)
	local want = (sit == "fight" or sit == "gank") and #foes > 0
	if not on and want and Cast.Ready(ctx, "item_armlet") then
		if L.Sloppy(ctx, "armletforget", 0.6, 20) then return nil end
		hm.armletAt = GameTime()
		return L.O("item_armlet", "toggle", "armlet on", 0.7, { instant = true })
	end
	if on and #L.Foes(ctx, 1600) == 0 and sit ~= "retreat" and GameTime() - (hm.armletAt or -99) > 4 then
		if L.Knows(ctx, "armletoff", 0.35) then return L.O("item_armlet", "toggle", "armlet off", 0.4, { instant = true }) end
	end
	return nil
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1500)
	local t = GameTime()
	local hm = L.Mem(ctx)
	local r = fireR(ctx)

	local a = armlet(ctx, sit, foes)
	if a ~= nil then return a end

	-- 0. the follow-up to a Life Break: Inner Fire as he lands on the target
	if hm.fireAfter ~= nil and t < hm.fireAfter and Cast.Ready(ctx, FIRE) then
		local inR = L.Foes(ctx, r - 40)
		if #inR > 0 and not L.Channeling(inR[1]) then
			hm.fireAfter = nil
			return L.O(FIRE, "self", "fire after break " .. #inR, 0.9, { instant = true })
		end
	end

	-- 1. Inner Fire: the finish, the peel, the disarm when they hit him, the push on the way out
	if Cast.Ready(ctx, FIRE) and #foes > 0 then
		local inR = L.Foes(ctx, r - 30)
		for _, v in ipairs(inR) do
			if not L.Immune(v) and L.Kills(ctx, "firekill" .. v.pid, Cast.Damage(ctx, FIRE, v), v, 0.4) then
				return L.O(FIRE, "self", "fire kill", 0.93)
			end
		end
		if #inR > 0 and me.hp > 220 then
			if sit == "retreat" and L.Dist(ctx, inR[1]) < 350 then return L.O(FIRE, "self", "fire chaser", 0.85) end
			local n = hitters(ctx)
			if (sit == "fight" or sit == "lane" or sit == "gank") and n >= (#inR >= 2 and 2 or 1) and me.lastHitByHero < 1.5 then
				-- a lone ranged target he is chasing would be pushed out of reach: a strong Huskar waits for it to commit
				local lone = #inR == 1 and not (inR[1].melee) and F.target == inR[1]
				if not lone or L.Sloppy(ctx, "firepush", 0.5, 5) then return L.O(FIRE, "self", "fire disarm " .. n, 0.8) end
			end
			local save = Fight.Save(ctx)
			if save ~= nil and save.loc ~= nil and L.CountAt(inR, save.loc, 300) > 0 then return L.O(FIRE, "self", "fire peel", 0.86) end
		end
	elseif Cast.Ready(ctx, FIRE) and sit == "farm" and #foes == 0 and L.Sloppy(ctx, "firefarm", 0.5, 8)
		and L.CountAt(L.CreepsAt(ctx, me.loc, r), me.loc, r) >= 3 then
		return L.O(FIRE, "self", "fire farm", 0.3)
	end

	-- 2. Life Break: onto the hero whose current hp makes it worth it
	if Cast.Ready(ctx, BREAK) and (sit == "fight" or sit == "gank") and (F.shouldFight or F.targetWhy == "kill") then
		local best, bv
		for _, v in ipairs(L.Foes(ctx, Cast.Range(ctx, BREAK) + 200)) do
			do
				local dmg = H.BreakDmg(ctx, v)
				-- value: damage it does now, weighted against what it costs him; a low target is a right-click
				local val = dmg
				if L.Hp(v) < me.dmg * 3 and L.Knows(ctx, "breaklow", 0.4) then val = val * 0.2 end
				local around = #L.Foes(ctx, 700, v.loc)
				if around >= 3 and #L.Allies(ctx, 1200) == 0 and not L.Sloppy(ctx, "breakinto", 0.6, 6) then val = 0 end
				if bv == nil or val > bv then best, bv = v, val end
			end
		end
		if best ~= nil and bv > 0 then
			local cp = Cast.Val(ctx, BREAK, "health_cost_percent")
			if cp <= 0 then cp = 0.32 elseif cp > 1 then cp = cp / 100 end
			local cost = me.hp * cp
			-- a strong Huskar wants the trade to be worth it: it does more than it costs him (or he is low anyway)
			if bv >= cost * 0.7 or me.hpPct < 0.5 or not L.Knows(ctx, "breakcost", 0.5) then
				if Cast.Ready(ctx, FIRE) and L.Knows(ctx, "breakfire", 0.3) then hm.fireAfter = t + 1.5 end
				return L.O(BREAK, "target", "life break", 0.88, { target = best.unit })
			end
		end
	end
	-- Life Break on a runner in a chase
	if Cast.Ready(ctx, BREAK) and sit == "fight" and F.target ~= nil and F.target.live and F.target.unit ~= nil then
		local v = F.target
		if L.HpPct(v) < 0.35 and L.Dist(ctx, v) > me.range + 150 and L.Dist(ctx, v) < Cast.Range(ctx, BREAK) + 50 then
			return L.O(BREAK, "target", "break runner", 0.8, { target = v.unit })
		end
	end

	-- 3. Burning Spear: every hit on a hero (lane trade, fight); never creeps
	if Cast.Ready(ctx, SPEAR) and (sit == "fight" or sit == "lane" or sit == "gank") then
		local v = F.target
		if v ~= nil and v.live and v.unit ~= nil and not L.Immune(v) then
			local inReach = L.Dist(ctx, v) <= me.range + me.hull + 40
			if sit ~= "lane" and (F.shouldFight or F.targetWhy == "kill") then
				if L.Sloppy(ctx, "spearforget", 0.5, 6) then return nil end
				return L.O(SPEAR, "target", "spear", 0.55, { target = v.unit, attack = true })
			end
			if sit == "lane" and inReach and me.hpPct > 0.35 and ctx.danger < 0.9 then
				return L.O(SPEAR, "target", "spear harass", 0.5, { target = v.unit, attack = true, walk = false })
			end
		end
	end
	return nil
end

-- Lane: a ranged harasser who wins trades with spears and Berserker's Blood. He trades hard.
function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.6)
	if plan.posture == "farm" then plan.posture = "trade" end
	return plan
end
return H
