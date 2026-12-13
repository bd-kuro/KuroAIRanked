-- Oracle (heroes_c). Position: 5 (also 4).
--
-- Fortune's End (unit 850, channel up to 2.5 s, 6-18 s cd): a bolt that roots for 0.75-2.75 s (longer the longer the
--   channel) and dispels the target's buffs, 100-280 damage in 350; on a team-mate it dispels his debuffs. Strong use:
--   full channel on the runner / the fight target from a safe spot, early release when someone comes for him, on a
--   rooted or silenced team-mate; weak use: released at once (the root is 0.75 s), or channelled with a hero on him.
-- Fate's Edict (unit 700, 8-14 s cd): the target is disarmed and takes no magic damage for 3.5-5 s. Strong use: on the
--   enemy right-clicker who is killing a team-mate, or on a team-mate under magic burst (and then Flames heals him
--   with no damage); weak use: on our own carry in a physical fight (he stops hitting, still dies).
-- Purifying Flames (unit 850, 2.5 s cd): 90-360 magic damage now, then a 150-450 heal over 10 s. Strong use: on a
--   team-mate under False Promise or Fate's Edict (pure heal), on a healthy team-mate nobody is hitting, the nuke on
--   enemies and in lane; weak use: on a low team-mate under fire (it kills him).
-- Rain of Destiny (shard, point 650): an area that heals allies and burns enemies. In fights.
-- Diviner's Deck (passive), Prognosticate (innate passive).
-- False Promise (ultimate, ally 800-900, 60-110 s cd): for 7-10 s the target's damage and heals are delayed and summed
--   at the end, heals doubled. Strong use: the team-mate who dies in the next second, then Flames on him; weak use:
--   late (he died in the cast point) or on a team-mate who was not in danger.
-- Combos: Promise -> Flames x3 on the promised ally; Edict (ally) -> Flames; Fortune's End -> Flames on the enemy.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_oracle"

local FE, EDICT, FLAMES, RAIN, PROMISE = "oracle_fortunes_end", "oracle_fates_edict", "oracle_purifying_flames", "oracle_rain_of_destiny",
	"oracle_false_promise"
H.spells = { [FE] = { manual = true }, [EDICT] = { manual = true }, [FLAMES] = { manual = true }, [RAIN] = { manual = true },
	[PROMISE] = { manual = true } }
H.items = { item_glimmer_cape = { mode = "save" }, item_force_staff = { mode = "save" } }

-- is this enemy a right-clicker (mostly physical damage) as a player reads the hero: agi / str core with damage
local function rightClicker(v)
	local hd = L.HeroData[v.name or ""]
	local attr = hd and hd.attr or "str"
	local dps = (v.dmg or 50) / math.max(0.3, v.aps or 1.6)
	return attr ~= "int" and dps >= 60
end
-- the heroes hitting an ally right now (near him, in their reach)
local function onAlly(ctx, a)
	local out = {}
	for _, v in ipairs(L.Foes(ctx, 1600)) do
		if U.dist(v.loc, a.loc) <= math.max(v.range or 150, 300) + 150 then out[#out + 1] = v end
	end
	return out
end
local function unitHeld(u, fn)
	local ok, r = pcall(u[fn], u)
	return ok and r == true
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local t = GameTime()
	local foes = L.Foes(ctx, 1500)
	local go = (sit == "fight" or sit == "gank" or sit == "defend") and (F.shouldFight or F.targetWhy == "kill" or sit == "defend")
	local v = F.target
	if v ~= nil and (not v.live or v.unit == nil) then v = nil end
	local fighting = sit == "fight" or sit == "retreat" or sit == "defend" or sit == "gank" or sit == "lane"

	-- 1. False Promise: the team-mate (or himself) about to die
	if Cast.Ready(ctx, PROMISE) and fighting then
		local a = Fight.Save(ctx)
		if a ~= nil and a.unit ~= nil and L.Dist(ctx, a) <= Cast.Range(ctx, PROMISE) + 100 then
			hm.promise, hm.promiseTill = a.unit, t + 7
			return L.O(PROMISE, "target", "promise " .. (a.name or "?"), 0.95, { target = a.unit })
		end
		if me.hpPct < 0.25 and me.lastHitByHero < 1.0 then
			hm.promise, hm.promiseTill = ctx.bot, t + 7
			return L.O(PROMISE, "target", "promise self", 0.93, { target = ctx.bot })
		end
	end

	-- 2. Flames on a promised / edicted team-mate (pure heal)
	if Cast.Ready(ctx, FLAMES) then
		local safeT
		-- only once the cast really went off (the core records it)
		if hm.promise ~= nil and t < (hm.promiseTill or 0) and U.valid(hm.promise) and L.CastSince(ctx, PROMISE, hm.promiseTill - 7.5) then
			safeT = hm.promise
		end
		if safeT == nil and hm.edictAlly ~= nil and t < (hm.edictTill or 0) and U.valid(hm.edictAlly)
			and L.CastSince(ctx, EDICT, hm.edictTill - 4) then
			safeT = hm.edictAlly
		end
		if safeT ~= nil and U.dist(safeT:GetLocation(), me.loc) <= Cast.Range(ctx, FLAMES) + 200 then
			return L.O(FLAMES, "target", "flames heal", 0.9, { target = safeT, instant = true })
		end
	end

	-- 3. Fate's Edict: the right-clicker killing a team-mate (disarm), or the team-mate under magic burst
	if Cast.Ready(ctx, EDICT) and fighting then
		local a = Fight.Save(ctx)
		if a ~= nil and a.unit ~= nil and L.Dist(ctx, a) <= Cast.Range(ctx, EDICT) + 200 then
			local hitters = onAlly(ctx, a)
			local physical, magic = nil, 0
			for _, h in ipairs(hitters) do
				if rightClicker(h) then if physical == nil then physical = h end else magic = magic + 1 end
			end
			local smart = L.Knows(ctx, "edictread", 0.4)
			if smart and physical ~= nil and L.Dist(ctx, physical) <= Cast.Range(ctx, EDICT) + 100 and not L.Immune(physical) then
				return L.O(EDICT, "target", "edict disarm", 0.9, { target = physical.unit })
			end
			if (smart and magic > 0 and physical == nil) or not smart then
				hm.edictAlly, hm.edictTill = a.unit, t + 3.5
				return L.O(EDICT, "target", "edict ally", 0.88, { target = a.unit })
			end
		end
	end

	-- 4. Fortune's End: a held / silenced team-mate (dispel), the runner / fight target (root), a channel
	if Cast.Ready(ctx, FE) then
		local range = Cast.Range(ctx, FE)
		for _, a in ipairs(L.Allies(ctx, range)) do
			if unitHeld(a.unit, "IsRooted") or unitHeld(a.unit, "IsSilenced") then
				return L.O(FE, "target", "fortune ally", 0.8, { target = a.unit, hold = 0.1 })
			end
		end
		local tgt
		if go and v ~= nil and L.Dist(ctx, v) <= range + 50 and not L.Immune(v) then tgt = v end
		if tgt == nil and sit == "lane" and v ~= nil and me.manaPct > 0.5 and L.Dist(ctx, v) <= range and F.targetWhy == "kill" then tgt = v end
		if tgt ~= nil then
			-- channel as long as nobody comes for him: a strong Oracle holds the full root
			local hold = 2.5
			local near = L.Foes(ctx, 550)
			if #near > 0 and near[1] ~= tgt then hold = 0.4 end
			if L.Sloppy(ctx, "ferelease", 0.7, 6) then hold = 0.05 end
			return L.O(FE, "target", "fortune " .. hold, 0.75, { target = tgt.unit, hold = hold })
		end
	end

	-- 5. Rain of Destiny (shard): where his team and theirs fight
	if Cast.Ready(ctx, RAIN) and go and #foes > 0 then
		local r = Cast.Val(ctx, RAIN, "radius")
		if r <= 0 then r = 650 end
		local loc, n = Cast.BestAoE(ctx, foes, r - 100, Cast.Range(ctx, RAIN))
		if loc ~= nil and n >= 1 and #L.Allies(ctx, r, loc) >= 1 then return L.O(RAIN, "point", "rain", 0.65, { loc = loc }) end
	end

	-- 6. Flames: the nuke on enemies (kill, fight, lane); on a healthy team-mate nobody hits
	if Cast.Ready(ctx, FLAMES) then
		local range = Cast.Range(ctx, FLAMES)
		for _, w in ipairs(L.Foes(ctx, range + 50)) do
			if not L.Immune(w) and L.Kills(ctx, "flameskill" .. w.pid, Cast.Damage(ctx, FLAMES, w), w, 0.2) then
				return L.O(FLAMES, "target", "flames kill", 0.88, { target = w.unit })
			end
		end
		-- weak: flames on the team-mate who is low and under fire (it is damage first)
		local a = Fight.Save(ctx)
		if a ~= nil and a.unit ~= nil and L.Sloppy(ctx, "flameslow", 0.6, 6) and L.Dist(ctx, a) <= range then
			return L.O(FLAMES, "target", "flames low ally", 0.7, { target = a.unit })
		end
		if go and v ~= nil and L.Dist(ctx, v) <= range and not L.Immune(v) then
			return L.O(FLAMES, "target", "flames", 0.6, { target = v.unit })
		end
		if sit == "lane" and v ~= nil and me.manaPct > 0.5 and L.Dist(ctx, v) <= range and ctx.danger < 0.8 then
			return L.O(FLAMES, "target", "flames harass", 0.45, { target = v.unit, walk = false })
		end
		for _, al in ipairs(L.Allies(ctx, range)) do
			local u = al.unit
			local hurt = al.hpPct < 0.7 and al.hpPct > 0.45
			local okD, hit = pcall(u.WasRecentlyDamagedByAnyHero, u, 3)
			if hurt and not (okD and hit) and #L.Foes(ctx, 900, al.loc) == 0 then
				return L.O(FLAMES, "target", "flames ally", 0.4, { target = u })
			end
		end
	end
	return nil
end
return H
