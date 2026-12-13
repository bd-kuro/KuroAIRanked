-- Lich (heroes2). Position: 5 / 4.
--
-- Frost Blast (unit 650, 7 s cd): 40-160 to the target and 80-200 in 200 around, slows. Strong use: lane harass when it
--   also hits the hero's creeps or a second hero, the finish, fight spam on clumps; weak use: on creeps with no mana left.
-- Frost Shield (ally unit 800, 15-30 s cd): 45-60% less damage from attacks for 4-7 s and slowing pulses around the
--   target. Strong use: on the team-mate being hit (a right-clicker / tower on them), on himself; weak use: on whoever
--   is nearest before anybody is hit.
-- Sinister Gaze (unit 600, channel 1.1-2 s): the target is stunned and walks toward Lich. Strong use: a channel's
--   interrupt, pulling the fight target into his team / out of position; weak use: pulling a hero onto himself alone.
-- Chain Frost (ultimate, unit 750): bounces 10 times between enemies within 550, 250-500 each. Strong use: on two or
--   more heroes standing together with few creeps around (the bounces stay on heroes), the kill; weak use: into a
--   creep wave (the bounces go to creeps), on one full-hp hero.
-- Death Charge (innate): eats one of his own creeps for mana (the lane's deny on a low creep).
-- Ice Spire (shard) stays with the generic rules.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_lich"

local BLAST, SHIELD, GAZE, CHAIN, CHARGE = "lich_frost_nova", "lich_frost_shield", "lich_sinister_gaze", "lich_chain_frost", "lich_death_charge"
H.spells = { [BLAST] = { manual = true }, [SHIELD] = { manual = true }, [GAZE] = { manual = true }, [CHAIN] = { manual = true },
	[CHARGE] = { manual = true } }
H.items = { item_glimmer_cape = { mode = "save" }, item_force_staff = { mode = "save" } }

-- bounces that stay on heroes: heroes near v against creeps near v (inside the jump range)
function H.ChainValue(ctx, v)
	local jr = Cast.Val(ctx, CHAIN, "jump_range")
	if jr <= 0 then jr = 550 end
	local heroes = #L.Foes(ctx, jr, v.loc)
	local creeps = L.CountAt(ctx.creeps.enemy, v.loc, jr) + L.CountAt(ctx.creeps.neutral or {}, v.loc, jr)
	if L.Sloppy(ctx, "chaincreeps", 0.7, 8) then creeps = 0 end          -- a weak Lich does not count the wave
	local jumps = Cast.Val(ctx, CHAIN, "jumps")
	if jumps <= 0 then jumps = 10 end
	-- with two or more heroes it ping-pongs; creeps share the bounces
	local onHeroes = heroes >= 2 and jumps * heroes / (heroes + creeps) or 1
	return heroes, onHeroes
end

local function spells(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1400)
	local go = (sit == "fight" or sit == "gank") and (F.shouldFight or F.targetWhy == "kill")
	local v = F.target
	if v ~= nil and (v.unit == nil or not v.live) then v = nil end

	-- 1. Gaze on a channel
	if Cast.Ready(ctx, GAZE) then
		for _, w in ipairs(L.Foes(ctx, Cast.Range(ctx, GAZE) + 100)) do
			if L.Channeling(w) and not L.Immune(w) then return L.O(GAZE, "target", "gaze channel", 0.9, { target = w.unit }) end
		end
	end

	-- 2. Frost Shield: the team-mate being hit (or himself)
	if Cast.Ready(ctx, SHIELD) and #foes > 0 then
		local a = Fight.Save(ctx)
		local range = Cast.Range(ctx, SHIELD) + 100
		if a ~= nil and a.unit ~= nil and L.Dist(ctx, a) < range then return L.O(SHIELD, "target", "shield save", 0.88, { target = a.unit }) end
		local best, bh
		for _, al in ipairs(L.Allies(ctx, range)) do
			local ok, ago = pcall(al.unit.TimeSinceDamagedByAnyHero, al.unit)
			if ok and type(ago) == "number" and ago < 1 and #L.Foes(ctx, 500, al.loc) > 0 and (bh == nil or (al.hpPct or 1) < bh) then best, bh = al, al.hpPct or 1 end
		end
		if best == nil and go and L.Sloppy(ctx, "shieldnear", 0.6, 6) then best = L.Allies(ctx, range)[1] end
		if best ~= nil then return L.O(SHIELD, "target", "shield ally", 0.8, { target = best.unit }) end
		if me.lastHitByHero < 1 and #L.Foes(ctx, 500) > 0 then return L.O(SHIELD, "target", "shield self", 0.75, { target = ctx.bot }) end
	end

	-- 3. Chain Frost: heroes together, few creeps; or the kill
	if Cast.Ready(ctx, CHAIN) and (go or sit == "lane") and #foes > 0 then
		local range = Cast.Range(ctx, CHAIN) + 150
		local dmg = Cast.Val(ctx, CHAIN, "damage")
		local best, bv
		for _, w in ipairs(L.Foes(ctx, range)) do
			if not L.Immune(w) then
				local heroes, hits = H.ChainValue(ctx, w)
				local kill = L.Kills(ctx, "chain" .. w.pid, Cast.Resist(w, dmg, "magical") * math.max(1, math.min(3, hits / math.max(1, heroes))), w, 1)
				local val = (heroes >= 2 and hits >= 4) and hits or (kill and 3 or 0)
				if val > 0 and (bv == nil or val > bv) then best, bv = w, val end
			end
		end
		if best ~= nil then return L.O(CHAIN, "target", "chain frost", 0.86, { target = best.unit }) end
	end

	-- 4. Gaze: pull the fight target into his team (team-mates near him); a weak Lich gazes alone
	if Cast.Ready(ctx, GAZE) and go and v ~= nil and not L.Immune(v) and L.Dist(ctx, v) < Cast.Range(ctx, GAZE) + 100 then
		if #L.Allies(ctx, 700) >= 1 or L.Sloppy(ctx, "gazealone", 0.6, 8) then
			return L.O(GAZE, "target", "gaze", 0.75, { target = v.unit })
		end
	end

	-- 5. Frost Blast: kill, fight, lane harass when the splash also hits
	if Cast.Ready(ctx, BLAST) and #foes > 0 then
		local range = Cast.Range(ctx, BLAST) + 100
		for _, w in ipairs(L.Foes(ctx, range)) do
			if not L.Immune(w) and L.Kills(ctx, "fb" .. w.pid, Cast.Resist(w, Cast.Val(ctx, BLAST, "damage") + Cast.Val(ctx, BLAST, "aoe_damage"), "magical"), w, 0.3) then
				return L.O(BLAST, "target", "blast kill", 0.85, { target = w.unit })
			end
		end
		if v ~= nil and not L.Immune(v) and L.Dist(ctx, v) < range then
			if go then return L.O(BLAST, "target", "frost blast", 0.65, { target = v.unit }) end
			if sit == "lane" and me.manaPct > L.Est(ctx, "fbmana", 0.55) and ctx.danger < 0.85 then
				return L.O(BLAST, "target", "blast harass", 0.5, { target = v.unit, walk = false })
			end
		end
	end
	return nil
end

-- Death Charge: in lane with mana down, a low own creep he would deny anyway
function H.Think(ctx, sit)
	local o = spells(ctx, sit)
	if o ~= nil then return o end
	if sit == "lane" and Cast.Ready(ctx, CHARGE) and ctx.me.manaPct < 0.5 then
		local range = Cast.Range(ctx, CHARGE)
		for _, c in ipairs(ctx.creeps.ally) do
			if U.valid(c) and c:GetHealth() < c:GetMaxHealth() * 0.5 and U.dist(ctx.me.loc, c:GetLocation()) < range + 50 then
				return L.O(CHARGE, "target", "death charge", 0.4, { target = c, walk = false })
			end
		end
	end
	return nil
end
return H
