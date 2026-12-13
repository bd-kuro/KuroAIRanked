-- Zeus (heroes2). Position: 2 (and 4 / 5).
--
-- Arc Lightning (unit 800, 1.6 s cd): 105-180 magic damage bouncing to 5-11 units within 450. Strong use: lane last
--   hits and harass when the bounce also reaches the hero, wave clear, fight spam; weak use: spammed until no mana is
--   left for the Bolt / the Wrath.
-- Lightning Bolt (unit 700-850, 6 s cd): 140-380 damage, 0.35 s ministun, 5 s of true sight around the target. Strong
--   use: channels, the finish, an invisible hero's reveal, in fights; weak use: on creeps.
-- Heavenly Jump (no target, 14-26 s cd): hops forward (where he faces) 375-600 and slows the nearest enemy hero within
--   700-1000 by 80% for 1.4 s. Strong use: the escape facing away, the catch on a runner (the slow); weak use: hopping
--   toward them.
-- Nimbus (scepter, point anywhere): a cloud that bolts enemies under it for 30 s; on a fight anywhere on the map.
-- Static Field (innate passive): % current hp on each spell.
-- Thundergod's Wrath (ultimate, no target, global): 275-575 to every enemy hero. Strong use: when it kills a seen hero
--   anywhere (a team-mate's fight across the map, a runner at low hp), or when two or more fighting heroes are low;
--   weak use: at the start of a fight on full-hp heroes.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local World = require(GetScriptDirectory() .. "/kl/world")
local H = {}
H.name = "npc_dota_hero_zuus"

local ARC, BOLT, JUMP, CLOUD, WRATH = "zuus_arc_lightning", "zuus_lightning_bolt", "zuus_heavenly_jump", "zuus_cloud", "zuus_thundergods_wrath"
H.spells = { [ARC] = { manual = true }, [BOLT] = { manual = true }, [JUMP] = { manual = true }, [CLOUD] = { manual = true },
	[WRATH] = { manual = true } }
H.items = { item_blink = { mode = "escape" }, item_force_staff = { mode = "save" } }

-- Static Field's share of current hp on a hit (innate)
local function static(ctx, v)
	local pct = Cast.Val(ctx, "zuus_static_field", "damage_health_pct")
	return Cast.Resist(v, L.Hp(v) * pct / 100, "magical")
end
local function dmg(ctx, name, v) return Cast.Damage(ctx, name, v) + static(ctx, v) end
H.Dmg = dmg

-- mana the Wrath needs kept (a weak Zeus spends it)
local function keep(ctx)
	local ab = Cast.Handle(ctx, WRATH)
	if ab == nil or ab:GetLevel() < 1 or ab:GetCooldownTimeRemaining() > 15 then return 0 end
	if L.Sloppy(ctx, "zeuskeep", 0.6, 10) then return 0 end
	return ab:GetManaCost()
end
local function afford(ctx, name)
	local ab = Cast.Handle(ctx, name)
	return ab ~= nil and ctx.me.mana - ab:GetManaCost() >= keep(ctx)
end

-- enemy heroes Wrath would hit that this bot knows well enough to count: seen now, or a few seconds ago
local function wrathTargets(ctx)
	local out = {}
	local t = GameTime()
	for _, v in ipairs(World.Enemies(ctx)) do
		if v.live or (v.seenAt ~= nil and t - v.seenAt < 3) then out[#out + 1] = v end
	end
	return out
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1400)
	local go = (sit == "fight" or sit == "gank") and (F.shouldFight or F.targetWhy == "kill")

	-- 1. Thundergod's Wrath: a kill anywhere the team sees, or two low fighting heroes
	if Cast.Ready(ctx, WRATH) then
		local kills, low = 0, 0
		for _, v in ipairs(wrathTargets(ctx)) do
			if not L.Immune(v) then
				local d = dmg(ctx, WRATH, v)
				if L.Kills(ctx, "tw" .. v.pid, d, v, 0.5) then kills = kills + 1 end
				if L.HpPct(v) < 0.45 then low = low + 1 end
			end
		end
		if kills >= 1 or (low >= 2 and sit == "fight") or (sit == "fight" and #foes >= 2 and L.Sloppy(ctx, "wrathearly", 0.6, 10)) then
			return L.O(WRATH, "self", "wrath " .. kills, 0.9)
		end
	end

	-- 2. Lightning Bolt: channel, finish, invisible reveal (true sight), fight focus
	if Cast.Ready(ctx, BOLT) and #foes > 0 then
		local range = Cast.Range(ctx, BOLT)
		for _, v in ipairs(L.Foes(ctx, range + 100)) do
			if not L.Immune(v) then
				if L.Channeling(v) then return L.O(BOLT, "target", "bolt channel", 0.92, { target = v.unit }) end
				if L.Kills(ctx, "zb" .. v.pid, dmg(ctx, BOLT, v), v, 0.3) then return L.O(BOLT, "target", "bolt kill", 0.88, { target = v.unit }) end
			end
		end
		local v = F.target
		if go and v ~= nil and v.unit ~= nil and not L.Immune(v) and L.Dist(ctx, v) < range + 200 and afford(ctx, BOLT) then
			return L.O(BOLT, "target", "bolt", 0.7, { target = v.unit })
		end
	end

	-- 3. Heavenly Jump: out facing safety, or the slow on a runner who is the nearest hero
	if Cast.Ready(ctx, JUMP) and #foes > 0 then
		if sit == "retreat" and ctx.safe ~= nil and U.angleTo(ctx.bot, ctx.safe) <= 20 and L.Dist(ctx, foes[1]) < 900 then
			return L.O(JUMP, "self", "jump out", 0.86, { instant = true })
		end
		local r = Cast.Val(ctx, JUMP, "range")
		if r <= 0 then r = 700 end
		local v = F.target
		if go and v ~= nil and foes[1] == v and L.Dist(ctx, v) < r - 50 and L.Dist(ctx, v) > me.range and afford(ctx, JUMP) then
			-- toward them only in a fight clearly won (the hop lands him closer); else facing away or sideways
			if (F.odds or 0.5) > 0.65 or U.angleTo(ctx.bot, v.loc) > 60 or L.Sloppy(ctx, "jumpin", 0.6, 6) then return L.O(JUMP, "self", "jump slow", 0.6) end
		end
	end

	-- 4. Nimbus (scepter): on a fight anywhere a team-mate is in
	if Cast.Ready(ctx, CLOUD) then
		local v = F.target
		if go and v ~= nil and v.loc ~= nil then return L.O(CLOUD, "point", "nimbus", 0.6, { loc = v.loc, walk = false }) end
	end

	-- 5. Arc Lightning: fight spam with the Wrath's mana kept, lane harass when it reaches the hero, last hits
	if Cast.Ready(ctx, ARC) then
		local range = Cast.Range(ctx, ARC)
		local v = F.target
		if v ~= nil and v.unit ~= nil and not L.Immune(v) and L.Dist(ctx, v) <= range + 100 then
			if go and afford(ctx, ARC) then return L.O(ARC, "target", "arc", 0.6, { target = v.unit }) end
			if sit == "lane" and afford(ctx, ARC) and (me.manaPct > L.Est(ctx, "arcmana", 0.5) or L.Sloppy(ctx, "arcspam", 0.5, 6)) then
				return L.O(ARC, "target", "arc harass", 0.5, { target = v.unit, walk = false })
			end
		end
	end
	if (sit == "farm" or sit == "push") and #foes == 0 then
		local o = H.Farm(ctx, { units = (#(ctx.creeps.neutral or {}) > 0) and ctx.creeps.neutral or ctx.creeps.enemy })
		if o ~= nil then return o end
	end
	return nil
end

-- a wave / camp: Arc into the middle when three or more are inside its bounce radius
function H.Farm(ctx, group)
	if not Cast.Ready(ctx, ARC) or ctx.me.manaPct < 0.4 or not afford(ctx, ARC) then return nil end
	local units = group and group.units or {}
	if #units < 3 then return nil end
	local c = units[1]
	if not U.valid(c) or not Cast.InRange(ctx, ARC, c, 0) then return nil end
	return L.O(ARC, "target", "arc farm", 0.35, { target = c, walk = false })
end

-- a creep his hit cannot take in time: the Arc's last hit (it also bounces to the hero beside it)
function H.LastHit(ctx, creep, hpAtHit)
	if not U.seen(creep) then return nil end                -- rev 4: every unit checked with U.seen
	if not Cast.Ready(ctx, ARC) or ctx.me.manaPct < 0.45 or not afford(ctx, ARC) then return nil end
	if not Cast.InRange(ctx, ARC, creep, 0) then return nil end
	if Cast.Damage(ctx, ARC, creep) >= (hpAtHit or creep:GetHealth()) and U.dist(ctx.me.loc, creep:GetLocation()) > ctx.me.range + 100 then
		return L.O(ARC, "target", "arc last hit", 0.55, { target = creep, walk = false })
	end
	return nil
end

function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.4)
	return plan
end
return H
