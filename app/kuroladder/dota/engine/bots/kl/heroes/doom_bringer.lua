-- Doom (heroes_c). Position: 3 (also 1, 4).
--
-- Devour (unit 300, 66 s cd): eats a creep (up to level 4-6) for 35-140 bonus gold; 7.42 Doom keeps the neutral's
--   abilities for a while (the generic layer casts those). Strong use: on cooldown, every time, on the creep worth
--   most (a big neutral, the ranged / siege creep in lane); weak use: forgotten for minutes, or on a small creep when a
--   big one stands next to it.
-- Scorched Earth (no target, 666 around, 36-45 s cd): 20-50 dps around him for 10-16 s, move speed and regen.
--   Strong use: the fight / chase (the speed sticks him to a runner), farming a camp, the escape speed. Weak use: in
--   the lane with nothing in it, so it is down for the gank.
-- Infernal Blade (attack modifier, 4-13 s cd): a 0.66 s ministun and a burn of max hp. Strong use: every hit at a
--   hero when it is up (lane trades, fights, the ministun interrupts channels); on big neutrals when farming with
--   mana to spare. Weak use: never on (no autocast) or spent on lane creeps.
-- Doom (ultimate, unit 400, pierces BKB): silence, mute and 22-66 pure dps for 12-16 s. Strong use: on the hero who
--   decides the fight (the caster whose ultimate is up, the core with the save item), at the very start; on a lone
--   hero it kills on its own. Weak use: on the first hero in reach (the support), or on a hero who is already almost
--   dead.
-- Lvl ? Pain (innate passive).
-- Combos: Scorched Earth -> walk in -> Doom -> Infernal Blade hits. Blink -> Doom on the core.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_doom_bringer"

local DEVOUR, SCORCH, BLADE, DOOM = "doom_bringer_devour", "doom_bringer_scorched_earth", "doom_bringer_infernal_blade", "doom_bringer_doom"
H.spells = { [DEVOUR] = { manual = true }, [SCORCH] = { manual = true }, [BLADE] = { manual = true }, [DOOM] = { manual = true } }
H.items = { bkb = { minHeroes = 2 }, blink = { mode = "init" } }

local function creepHp(c)
	local ok, hp = pcall(c.GetMaxHealth, c)
	return (ok and type(hp) == "number") and hp or 0
end
local function ancient(c)
	local ok, a = pcall(c.IsAncientCreep, c)
	return ok and a == true
end
-- the creep worth eating within reach: the biggest that Devour can take
function H.DevourTarget(ctx, r)
	local best, bh
	for _, list in ipairs({ ctx.creeps.neutral, ctx.creeps.enemy }) do
		for i = 1, #list do
			local c = list[i]
			if U.valid(c) and not ancient(c) and U.dist(c:GetLocation(), ctx.me.loc) <= r then
				local h = creepHp(c)
				if bh == nil or h > bh then best, bh = c, h end
			end
		end
	end
	return best
end

-- how much a hero decides the fight, as the bot reads it: damage, level, its kit's big spell not seen used
local function doomValue(ctx, v)
	local val = (v.dmg or 50) / math.max(0.3, v.aps or 1.6) + (v.level or 1) * 4
	local p = L.PosOf(v, ctx)
	if p ~= nil and p <= 2 then val = val * 1.3 end
	if L.DisableUp(v) then val = val * 1.25 end
	if L.HpPct(v) < 0.25 then val = val * 0.3 end            -- almost dead: a right-click does it
	return val
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1500)
	local go = (sit == "fight" or sit == "gank") and (F.shouldFight or F.targetWhy == "kill")

	-- 1. Doom: the hero who decides the fight (a strong Doom picks; a weak one dooms what is in front of him)
	if Cast.Ready(ctx, DOOM) and go and #foes > 0 then
		local range = Cast.Range(ctx, DOOM)
		local cands = L.Foes(ctx, range + 450)
		local pick
		if L.Knows(ctx, "doompick", 0.4) then
			local bv
			for _, v in ipairs(cands) do
				local val = doomValue(ctx, v)
				if bv == nil or val > bv then pick, bv = v, val end
			end
		else
			pick = cands[1]
		end
		if pick ~= nil then
			-- a lone hero: only if Doom (plus his hits) kills it, or the fight is on anyway
			local dur = Cast.Val(ctx, DOOM, "duration")
			local dps = Cast.Val(ctx, DOOM, "damage")
			local alone = #foes == 1
			local kills = L.Kills(ctx, "doomkill", dps * math.max(dur, 1) * 0.6 + L.Dps(ctx, pick) * 4, pick, 2)
			if not alone or kills or F.shouldFight then
				return L.O(DOOM, "target", "doom", 0.9, { target = pick.unit })
			end
		end
	end

	-- 2. Scorched Earth: the fight, the chase, the escape speed, a camp
	if Cast.Ready(ctx, SCORCH) then
		local r = Cast.Val(ctx, SCORCH, "radius")
		if r <= 0 then r = 666 end
		if go and #L.Foes(ctx, r + 300) > 0 then return L.O(SCORCH, "self", "scorch fight", 0.7) end
		if sit == "retreat" and #foes > 0 and me.hpPct < 0.7 then return L.O(SCORCH, "self", "scorch out", 0.7) end
		if sit == "farm" and #foes == 0 and #L.CreepsAt(ctx, me.loc, r - 200) >= 3 and me.manaPct > 0.4 then
			return L.O(SCORCH, "self", "scorch farm", 0.4)
		end
		if sit == "lane" and L.Sloppy(ctx, "scorchlane", 0.4, 12) and #ctx.creeps.enemy >= 3 then
			return L.O(SCORCH, "self", "scorch lane", 0.3)
		end
	end

	-- 3. Devour: on cooldown, on the biggest creep in reach
	if Cast.Ready(ctx, DEVOUR) and (sit == "lane" or sit == "farm" or sit == "push" or sit == "idle" or sit == "travel")
		and not L.Sloppy(ctx, "devourforget", 0.6, 30) then
		local c = H.DevourTarget(ctx, Cast.Range(ctx, DEVOUR) + 300)
		if c ~= nil and (sit ~= "lane" or ctx.danger < 0.8) then
			return L.O(DEVOUR, "target", "devour", 0.45, { target = c, walk = sit ~= "lane" })
		end
	end
	-- 4. Infernal Blade: on heroes (channels first), on big neutrals with spare mana
	if Cast.Ready(ctx, BLADE) then
		for _, v in ipairs(L.Foes(ctx, me.range + 200)) do
			if L.Channeling(v) and not L.Immune(v) then return L.O(BLADE, "target", "blade channel", 0.9, { target = v.unit, attack = true }) end
		end
		local v = F.target
		if v ~= nil and v.live and v.unit ~= nil and not L.Immune(v) then
			if go then return L.O(BLADE, "target", "blade", 0.6, { target = v.unit, attack = true }) end
			if sit == "lane" and L.Dist(ctx, v) <= me.range + 100 and me.manaPct > 0.4 and ctx.danger < 0.9 then
				return L.O(BLADE, "target", "blade harass", 0.45, { target = v.unit, attack = true, walk = false })
			end
		end
		if sit == "farm" and #foes == 0 and me.manaPct > 0.6 then
			local c = H.DevourTarget(ctx, me.range + 150)
			if c ~= nil and creepHp(c) >= 700 then return L.O(BLADE, "target", "blade farm", 0.3, { target = c, attack = true }) end
		end
	end

	return nil
end

function H.Farm(ctx, group)
	if not Cast.Ready(ctx, DEVOUR) then return nil end
	local c = H.DevourTarget(ctx, Cast.Range(ctx, DEVOUR) + 300)
	if c == nil then return nil end
	return L.O(DEVOUR, "target", "devour farm", 0.45, { target = c })
end

-- Lane: a tanky offlaner who trades with Infernal Blade.
function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.4)
	return plan
end
return H
