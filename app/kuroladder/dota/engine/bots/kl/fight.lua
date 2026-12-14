-- KuroLadder engine: reading a fight. Each side's power is its effective health times the damage it can bring
-- (right-clicks, spells off cooldown as far as known, disables as time the other side does nothing), with towers,
-- heroes on their way, and enemies who are unseen but may be near. The true read then goes through the bot's
-- judgment: an error that lasts for a while (bigger at low rating) and a lean from its persona. From the read
-- come the commit / disengage decision (with hysteresis, so a bot does not flicker), the focus target and saves.
local U = require(GetScriptDirectory() .. "/kl/util")
local Rating = require(GetScriptDirectory() .. "/kl/rating")
local World = require(GetScriptDirectory() .. "/kl/world")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local M = {}
local max, min, log = math.max, math.min, math.log

local function opt(path)
	local ok, d = pcall(require, GetScriptDirectory() .. path)
	return (ok and type(d) == "table") and d or {}
end
local HeroData = opt("/kl/data/heroes")
local Data = Cast.Data

local function armorMult(a) return 1 - 0.06 * a / (1 + 0.06 * math.abs(a)) end

-- Spell damage and disable a hero is assumed to have, from the data tables at the levels its hero level allows;
-- without tables, from its level alone. `cds` (ability -> ready time) removes what is known to be cooling down.
-- Passives the read has to count (review 5: Sniper answered Viper three times and Sven took Axe at full health;
-- Counter Helix alone did 420). Damage a passive deals per second to a hero that stands and fights its owner, as
-- a share of its `damage` row; other passives with a damage row count a quarter. And passives that make their
-- owner harder to kill.
local PASSIVE_DPS = { axe_counter_helix = 0.6, viper_corrosive_skin = 1.0, bristleback_quill_spray = 0.33 }
local PASSIVE_EHP = { bristleback_bristleback = 1.25, spectre_dispersion = 1.15, huskar_berserkers_blood = 1.15 }
local function kitOf(name, level, cds, manaPct)
	local burst, lock = 0, 0
	local pdps, ehpMul, lockRange = 0, 1, 0
	local hd = HeroData[name]
	local t = GameTime()
	if hd ~= nil and hd.abilities ~= nil then
		for _, ab in ipairs(hd.abilities) do
			local row = Data[ab]
			if row ~= nil and row.behavior == "passive" and not row.ult then
				local pts = level - ((level >= 18 and 3) or (level >= 12 and 2) or (level >= 6 and 1) or 0)
				local each = pts / 3
				local al, share = min(4, max(1, math.floor(each + 0.5))), min(1, each)
				local d = Cast.AtLevel(row.damage, al)
				if type(d) == "number" and d > 0 then pdps = pdps + d * (PASSIVE_DPS[ab] or 0.25) * share end
				if PASSIVE_EHP[ab] then ehpMul = ehpMul * (1 + (PASSIVE_EHP[ab] - 1) * share) end
			end
			if row ~= nil and row.behavior ~= "passive" and not (cds and cds[ab] and t < cds[ab]) then
				-- the skill points a hero of this level has, spread over its three basic spells (review 1: every
				-- basic spell at level 1 from hero level 1 made a level-1 lane read as lost). Below one point per
				-- spell the spell counts by the chance it is the one that was skilled.
				local al, share = 0, 1
				if row.ult then al = (level >= 18 and 3) or (level >= 12 and 2) or (level >= 6 and 1) or 0
				else
					local pts = level - ((level >= 18 and 3) or (level >= 12 and 2) or (level >= 6 and 1) or 0)
					local each = pts / 3
					if each < 1 then al, share = 1, each else al = min(4, math.floor(each + 0.5)) end
				end
				if al > 0 then
					local dmg = Cast.AtLevel(row.damage, al) or 0
					local dps = Cast.AtLevel(row.dps, al)
					if dps then dmg = dmg + dps * min(3, Cast.AtLevel(row.duration, al) or 3) end
					burst = burst + dmg * share
					local e = row.effect
					if e then
						local l = Cast.AtLevel(e.stun, al) or Cast.AtLevel(e.hex, al) or Cast.AtLevel(e.root, al) or Cast.AtLevel(e.taunt, al)
							or Cast.AtLevel(e.sleep, al) or Cast.AtLevel(e.fear, al)
						if l then
							lock = lock + l * share
							local cr = Cast.AtLevel(row.castRange, al)
							if type(cr) == "number" and cr > lockRange then lockRange = cr end
						end
					end
				end
			end
		end
	else
		burst = 120 + 55 * level
		lock = 1.2 + 0.05 * level
		if cds then
			local down = 0
			for _, ready in pairs(cds) do if t < ready then down = down + 1 end end
			burst = burst * max(0.25, 1 - 0.3 * down)
			lock = lock * max(0.2, 1 - 0.4 * down)
		end
	end
	if manaPct ~= nil and manaPct < 0.25 then burst, lock = burst * manaPct / 0.25, lock * manaPct / 0.25 end
	return burst * 0.75, lock, pdps, ehpMul, lockRange      -- (0.75: magic resistance of an average target)
end

-- One hero's part in a fight. rec: an A record (ally), a view record (enemy), or ctx itself for the bot (rec.me).
function M.Power(ctx, rec)
	if ctx.hero and ctx.hero.Power then
		local ok, p = pcall(ctx.hero.Power, ctx, rec)
		if ok and type(p) == "table" then return p end
	end
	local p = {}
	if rec.enemy then
		local hp = rec.hp or (500 + 90 * (rec.level or 1))
		if not rec.live and rec.hpRegen and rec.at then hp = min(rec.maxHp or hp, hp + rec.hpRegen * (GameTime() - rec.at)) end
		local armor = rec.armor or 3
		p.ehp = hp * (0.55 / armorMult(armor) + 0.45 / (1 - min(0.9, rec.magicRes or 0.25)))
		p.dps = (rec.dmg or (45 + 4 * (rec.level or 1))) / max(0.3, rec.aps or 1.5)
		local manaPct = (rec.maxMana and rec.maxMana > 0) and (rec.mana or 0) / rec.maxMana or nil
		local pd, em, lr
		p.burst, p.lock, pd, em, lr = kitOf(rec.name, rec.level or 1, rec.cds, manaPct)
		p.dps, p.ehp, p.lockRange = p.dps + (pd or 0), p.ehp * (em or 1), lr or 0
		if rec.stunned then p.dps, p.burst, p.lock = p.dps * 0.3, p.burst * 0.3, p.lock * 0.3 end
		return p
	end
	local u = rec.unit or ctx.bot
	local hp = u:GetHealth()
	p.ehp = hp * (0.55 / armorMult(u:GetArmor()) + 0.45 / (1 - min(0.9, u:GetMagicResist())))
	p.dps = u:GetAttackDamage() / max(0.3, u:GetSecondsPerAttack())
	if u == ctx.bot then
		-- the bot knows its own spells exactly
		local burst, lock = 0, 0
		for slot = 0, 5 do
			local ab = u:GetAbilityInSlot(slot)
			if ab ~= nil and ab:GetLevel() > 0 and not ab:IsPassive() and not ab:IsHidden() and ab:IsFullyCastable() then
				local name = ab:GetName()
				burst = burst + Cast.Damage(ctx, name, nil)
				local e = Cast.Spec(ctx, name).effect
				local l = Cast.AtLevel(e.stun, ab:GetLevel()) or Cast.AtLevel(e.hex, ab:GetLevel()) or Cast.AtLevel(e.root, ab:GetLevel())
				if l then lock = lock + l end
			end
		end
		p.burst, p.lock = burst * 0.75, lock
		for slot = 0, 5 do
			local ab = u:GetAbilityInSlot(slot)
			if ab ~= nil and ab:GetLevel() > 0 and ab:IsPassive() then
				local name = ab:GetName()
				local row = Data[name]
				local d = row and Cast.AtLevel(row.damage, ab:GetLevel())
				if type(d) == "number" and d > 0 then p.dps = p.dps + d * (PASSIVE_DPS[name] or 0.25) end
				if PASSIVE_EHP[name] then p.ehp = p.ehp * PASSIVE_EHP[name] end
			end
		end
	else
		local manaPct = u:GetMaxMana() > 0 and u:GetMana() / u:GetMaxMana() or 1
		local pd, em, lr
		p.burst, p.lock, pd, em, lr = kitOf(u:GetUnitName(), u:GetLevel(), nil, manaPct)
		p.dps, p.ehp, p.lockRange = p.dps + (pd or 0), p.ehp * (em or 1), lr or 0
	end
	if u:IsStunned() or u:IsHexed() then p.dps, p.burst = p.dps * 0.3, p.burst * 0.3 end
	return p
end

-- What the enemy heroes the bot has seen in the last five seconds can do to it at once: their spells, and their
-- attacks for as long as their disables hold it plus a second. Counted: those within their disable's cast range
-- (or attack reach) + 400. Read with the bot's own reading error. Also: the longest disable range among them, and
-- whether any of them is coming closer. Once a frame.
function M.BurstNear(ctx)
	local m = ctx.mem
	local t = GameTime()
	local B = m.burstNear
	if B ~= nil and B.at == t then return B end
	B = { at = t, burst = 0, far = 0, n = 0, approaching = false }
	local spells, dps, lock = 0, 0, 0
	local prev = m.burstD or {}
	local nowD = {}
	local me = ctx.me
	for _, v in ipairs(ctx.foes or {}) do
		local fresh = v.live or (v.at ~= nil and t - v.at < U.knob("kl_burst_mem", 5) and t >= v.at)
		if fresh and v.loc ~= nil and v.alive ~= false then
			local okP, p = pcall(M.Power, ctx, v)
			if okP and type(p) == "table" then
				local d = U.dist(v.loc, me.loc)
				local r = max((v.range or 150) + 60, p.lockRange or 0)
				if d <= r + U.knob("kl_burst_reach", 300) then
					spells, dps, lock = spells + (p.burst or 0), dps + (p.dps or 0), lock + (p.lock or 0)
					B.n = B.n + 1
					if (p.lock or 0) > 0.3 then B.far = max(B.far, r) end
					if v.pid ~= nil then
						-- approaching = the distance shrank over the last half second (review 6: "within range
						-- + 150" was true all lane long)
						local was = prev[v.pid]
						if was == nil or t - was[2] > 0.5 or t < was[2] then
							if was ~= nil and v.live and d < was[1] - U.knob("kl_approach", 60) then B.approaching = true end
							nowD[v.pid] = { d, t, B.approaching }
						else
							nowD[v.pid] = was
							if was[3] and v.live then B.approaching = true end
						end
					end
				end
			end
		end
	end
	m.burstD = nowD
	-- (L9: this read 616 for a level-1 Lich, Shadow Shaman and Axe and 1200 to 1600 later, about twice what they
	-- do: every hero's attacks for the sum of all disables plus a second. Sven was "exposed" at any health and
	-- left his creeps 34 times.) Attacks count for the disables' chained length, 2.5 s at most. The reading error
	-- is small and slow (a quarter of the fight-read error, held 8 s) so the line does not flicker.
	local burst = spells + dps * min(U.knob("kl_burst_lock_max", 2.5), lock)
	B.raw = burst
	if not ctx.P.perfect then burst = burst * U.clamp(1 + 0.25 * (ctx.P.readSd or 0) * Rating.Noise(ctx.bot, "burst", 8) - 0.2 * (ctx.P.bias or 0), 0.7, 1.3) end
	B.burst = burst
	m.burstNear = B
	return B
end

local function addSide(side, p, w)
	side.n = side.n + w
	side.hp = side.hp + p.ehp * w
	side.dps = side.dps + p.dps * w
	side.burst = side.burst + p.burst * w
	side.lock = side.lock + p.lock * w
end

local HORIZON = 5        -- seconds a fight's spells are spread over

function M.Odds(us, them)
	local dUs = us.dps + us.burst / HORIZON
	local dThem = them.dps + them.burst / HORIZON
	-- a disabled hero deals nothing: each side loses the share of its damage the other can lock down
	if us.n > 0 then dUs = dUs * (1 - min(0.6, them.lock / (us.n * HORIZON))) end
	if them.n > 0 then dThem = dThem * (1 - min(0.6, us.lock / (them.n * HORIZON))) end
	dUs = dUs + us.tower
	dThem = dThem + them.tower
	if them.hp <= 0 or dThem <= 0 then return 0.97, 5 end
	if us.hp <= 0 or dUs <= 0 then return 0.03, -5 end
	local lo = U.knob("kl_fight_k", 1.5) * log((us.hp * dUs) / (them.hp * dThem))
	return U.sigmoid(lo), lo
end

-- Buildings that shoot at a place: the towers of a side within reach of it and that side's fountain. Every player
-- knows where the buildings are. enemy = theirs (true) or ours. Returns damage a second.
local FOUNT = nil
local TOWER_IDS = nil
function M.Fountain(team)
	if FOUNT == nil then FOUNT = { [TEAM_RADIANT] = Vector(-7456, -6938, 0), [TEAM_DIRE] = Vector(7152, 6592, 0) } end
	return FOUNT[team]
end
local function baseDps(loc, enemy)
	local team = enemy and GetOpposingTeam() or GetTeam()
	if TOWER_IDS == nil then
		TOWER_IDS = { TOWER_TOP_1, TOWER_TOP_2, TOWER_TOP_3, TOWER_MID_1, TOWER_MID_2, TOWER_MID_3, TOWER_BOT_1, TOWER_BOT_2, TOWER_BOT_3,
			TOWER_BASE_1, TOWER_BASE_2 }
	end
	local dps, seen = 0, {}
	for _, id in ipairs(TOWER_IDS) do
		local tw = GetTower(team, id)
		if tw ~= nil then seen[tw] = true end
		-- (a building is known where it stands whether or not it is in sight; GetTower gives only standing ones)
		if tw ~= nil and not tw:IsNull() and tw:IsAlive() and U.dist(tw:GetLocation(), loc) < U.knob("kl_tower_fight_r", 850) then
			dps = dps + tw:GetAttackDamage() / max(0.3, tw:GetSecondsPerAttack()) * 0.8
		end
	end
	local f = M.Fountain(team)
	if f ~= nil and U.dist(f, loc) < U.knob("kl_fountain_r", 1500) then dps = dps + U.knob("kl_fountain_dps", 1000) end
	return dps, seen
end
function M.BaseDps(ctx, loc, enemy)
	local ok, v, seen = pcall(baseDps, loc, enemy)
	if ok and type(v) == "number" then
		-- (and the nearest tower the bot sees, if the building list did not have it)
		local tw = enemy and ctx.towers.enemy or ctx.towers.ally
		if tw ~= nil and not (seen and seen[tw]) and U.valid(tw) and U.dist(tw:GetLocation(), loc) < U.knob("kl_tower_fight_r", 850) then
			v = v + tw:GetAttackDamage() / max(0.3, tw:GetSecondsPerAttack()) * 0.8
		end
		return v
	end
	-- (a world without the building list: the nearest tower the bot sees, as before)
	local tw = enemy and ctx.towers.enemy or ctx.towers.ally
	if tw ~= nil and U.valid(tw) and U.dist(tw:GetLocation(), loc) < 850 then return tw:GetAttackDamage() / max(0.3, tw:GetSecondsPerAttack()) * 0.8 end
	return 0
end

-- The fight around `center` (default: the bot) as this bot reads it. Cached for 0.25 s.
function M.Read(ctx, center, radius)
	local bot, P = ctx.bot, ctx.P
	local t = GameTime()
	local m = ctx.mem
	local own = center == nil
	if own and m.fight ~= nil and t - m.fight.at < U.knob("kl_fight_tick", 0.25) and t >= m.fight.at then
		-- the records inside a kept read move on: a focus that died, vanished or respawned ends it early
		local tg = m.fight.target
		if tg == nil or (tg.live and tg.loc ~= nil and tg.alive) then return m.fight end
	end
	center = center or ctx.me.loc
	radius = radius or 1600
	local us = { n = 0, hp = 0, dps = 0, burst = 0, lock = 0, tower = 0, heroes = {} }
	local them = { n = 0, hp = 0, dps = 0, burst = 0, lock = 0, tower = 0, heroes = {} }
	local F = { at = t, us = us, them = them, center = center, ttk = {} }
	-- us: the bot, and allies by how soon they are there
	addSide(us, M.Power(ctx, ctx), 1)
	for _, a in pairs(ctx.W.allies) do
		if a.alive and a.unit ~= bot then
			local d = U.dist(a.loc, center)
			if d <= radius + 1200 then
				local w = U.clamp(1 - (d - 900) / 1600, 0, 1)
				if w > 0.05 then
					addSide(us, M.Power(ctx, a), w)
					us.heroes[#us.heroes + 1] = a
				end
			end
		end
	end
	-- them: seen, and unseen ones who may be here
	local near = World.MaybeNear(ctx, center, radius)
	local seenN = 0
	for i = 1, #near do
		local v, pr = near[i][1], near[i][2]
		local w = pr
		if v.live and v.loc then
			w = U.clamp(1 - (U.dist(v.loc, center) - 900) / 1600, 0.3, 1)
			seenN = seenN + 1
		else
			w = pr * U.knob("kl_fog_weight", 0.6)
		end
		local p = M.Power(ctx, v)
		v.power = p
		addSide(them, p, w)
		them.heroes[#them.heroes + 1] = v
	end
	F.seen = seenN
	-- towers shoot whoever fights under them: every tower in reach of the fight (two tier 4s stand together), and
	-- the fountain (review 15: F19a's Radiant chased into the tier 4s and the fountain twice and lost five each time)
	them.tower = M.BaseDps(ctx, center, true)
	us.tower = M.BaseDps(ctx, center, false)
	local odds, lo = M.Odds(us, them)
	F.oddsTrue = odds
	-- (review 6: Jugg's read went 0.19 -> 0.80 in nine seconds and he walked back in.) The bot's own read moves
	-- toward the sum with a time constant of kl_read_tau seconds (a cooldown ticking over is not a new fight);
	-- a hero arriving or leaving moves it half way at once.
	if own and them.n > 0 then
		local sm = m.readS
		local tau = U.knob("kl_read_tau", 2.5)
		if sm == nil or t - sm.at > 4 or t < sm.at or tau <= 0 then
			sm = { lo = lo, at = t, n = seenN }
		else
			local a = 1 - math.exp(-(t - sm.at) / tau)
			if sm.n ~= seenN then a = max(a, 0.5) end
			sm.lo, sm.at, sm.n = sm.lo + (lo - sm.lo) * a, t, seenN
		end
		m.readS = sm
		lo = sm.lo
	end
	-- the bot's own reading: a held error and its lean
	local hold = 6 + 9 * ((ctx.pid * 7 + math.floor(t / 15)) % 10) / 10
	local read = lo + Rating.Noise(bot, "read", hold) * P.readSd + (P.bias or 0) * U.knob("kl_bias_gain", 3)
	F.odds = them.n <= 0 and 1 or U.sigmoid(read)
	if them.n <= 0 then F.oddsTrue = 1 end
	-- commit / disengage with hysteresis
	local go, leave = U.knob("kl_commit", 0.55), U.knob("kl_leave", 0.38)
	-- (and in time: a commitment or a disengage stands for kl_fight_hold seconds unless the read is far past the line,
	-- so a cooldown ticking over or a tower coming into the sum does not flip the bot back and forth. E1: Sven left
	-- 66 "fights" in five minutes of lane.)
	local hold = U.knob("kl_fight_hold", 2.5)
	local held = m.fightFlip ~= nil and t - m.fightFlip < hold and t >= m.fightFlip
	if m.fightOn then
		if F.odds < leave and (not held or F.odds < leave - 0.15) then
			m.fightOn, m.fightFlip = false, t
			ctx.stats.left = ctx.stats.left + 1
		end
	else
		if F.odds > go and seenN > 0 and (not held or F.odds > go + 0.2) then m.fightOn, m.fightFlip = true, t end
	end
	if seenN == 0 then m.fightOn = false end
	F.shouldFight = m.fightOn == true
	-- "leave" with the same hold in time as the commitment: once it says leave it says so for kl_fight_hold seconds
	local wantLeave = seenN > 0 and F.odds < leave
	if wantLeave then m.leaveAt = t end
	F.shouldLeave = wantLeave or (seenN > 0 and m.leaveAt ~= nil and t - m.leaveAt < hold and t >= m.leaveAt and F.odds < go)
	-- damage aimed at the bot if it stays: enemies who reach it
	local threat = 0
	for i = 1, #them.heroes do
		local v = them.heroes[i]
		if v.live and v.loc and v.power then
			local d = U.dist(v.loc, ctx.me.loc)
			local reach = (v.range or 150) + 250
			if d <= reach + 350 then threat = threat + (v.power.dps + v.power.burst / HORIZON) * (d <= reach and 1 or 0.5) end
		end
	end
	F.threatToMe = threat + them.tower
	F.target, F.targetWhy = M.Target(ctx, F)
	if own then m.fight = F end
	return F
end

-- Who to hit: a kill that is there first, then the most dangerous hero per point of health, preferring what the
-- bot reaches now and what its team is already on; not someone standing behind his whole team.
function M.Target(ctx, F)
	local me = ctx.me
	local best, bestScore, why
	local dUs = F.us.dps + F.us.burst / HORIZON
	local cx, cy, n = 0, 0, 0
	for _, v in ipairs(F.them.heroes) do if v.live and v.loc then cx, cy, n = cx + v.loc.x, cy + v.loc.y, n + 1 end end
	local centroid = n > 0 and Vector(cx / n, cy / n, 0) or nil
	for _, v in ipairs(F.them.heroes) do
		if v.live and v.loc and v.unit ~= nil and U.seen(v.unit) and not v.unit:IsInvulnerable() then
			local p = v.power or M.Power(ctx, v)
			local d = U.dist(me.loc, v.loc)
			local ttk = p.ehp / max(1, dUs)
			F.ttk[v.pid] = ttk
			local score = (p.dps + p.burst / HORIZON) / max(1, p.ehp) * 400
			local w = "threat"
			if ttk < U.knob("kl_kill_ttk", 2.5) then score = score + 1.2 w = "kill" end
			if v.stunned then score = score + 0.2 end
			score = score - max(0, d - me.range - 150) / 700
			if centroid ~= nil and n >= 3 and U.dist(me.loc, v.loc) > U.dist(me.loc, centroid) + 400 then score = score - 0.5 end
			for _, a in ipairs(F.us.heroes) do
				local it = a.intent
				if it ~= nil and it.target == v.pid then score = score + 0.25 end
			end
			if v.unit:IsAttackImmune() and me.melee then score = score - 1 end
			if bestScore == nil or score > bestScore then best, bestScore, why = v, score, w end
		end
	end
	return best, why
end

-- Our win chance in fight F if this hero (an ally record, or ctx for the bot itself) were there in full: its power is
-- added at weight 1 in place of whatever part of it F already counted. For "is it worth going?" decisions.
function M.WinIfJoin(ctx, F, rec)
	if F == nil or rec == nil then return nil end
	local p = M.Power(ctx, rec)
	local loc = rec.loc or ctx.me.loc
	local had = U.clamp(1 - (U.dist(loc, F.center) - 900) / 1600, 0, 1)
	if had < 0.05 then had = 0 end
	local us = { n = F.us.n, hp = F.us.hp, dps = F.us.dps, burst = F.us.burst, lock = F.us.lock, tower = F.us.tower }
	addSide(us, p, 1 - had)
	local odds = M.Odds(us, F.them)
	return odds
end

-- An ally about to die without help: A, "save". Only allies in sight of the bot count.
function M.Save(ctx)
	local worst, worstHp
	for _, a in ipairs(ctx.allies) do
		if a.alive and a.hpPct < U.knob("kl_save_hp", 0.35) and a.unit:WasRecentlyDamagedByAnyHero(1.5) then
			if worstHp == nil or a.hpPct < worstHp then worst, worstHp = a, a.hpPct end
		end
	end
	return worst
end

-- Chance that the bot (with allies in reach) kills this enemy now: burst and the right-clicks its disables buy
-- against the enemy's health, less when an escape is believed up or its tower is over it.
function M.KillChance(ctx, v)
	if v == nil or not v.alive or v.loc == nil then return 0 end
	local mine = M.Power(ctx, ctx)
	local dmg = mine.burst + mine.dps * (1.5 + mine.lock)
	for _, a in ipairs(ctx.allies) do
		if a.alive and U.dist(a.loc, v.loc) < 900 then
			local p = M.Power(ctx, a)
			dmg = dmg + p.burst * 0.8 + p.dps * (1 + p.lock)
		end
	end
	local p = v.power or M.Power(ctx, v)
	local x = (dmg - p.ehp) / max(1, 0.3 * p.ehp)
	local c = U.sigmoid(x * 2)
	if v.items and (v.items.item_blink or v.items.item_force_staff) and mine.lock < 1 then c = c * 0.7 end
	local tw = ctx.towers.enemy
	if tw ~= nil and U.valid(tw) and U.dist(tw:GetLocation(), v.loc) < 800 then c = c * 0.6 end
	local err = Rating.Noise(ctx.bot, "kc" .. v.pid, 8) * ctx.P.readSd * 0.15
	return U.clamp(c + err, 0, 1)
end

return M
