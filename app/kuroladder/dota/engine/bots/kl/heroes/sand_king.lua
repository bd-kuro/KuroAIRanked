-- Sand King (heroes_mid). Positions: 2 (the 7.42 mid build), 3, 4. 7.42a values.
--
-- Burrowstrike (point 550-775, +425 with Aghanim's; SK tunnels there, stunning 1.2-1.8 s and hurting 80-290 everything
--   on the line, which gets Caustic Finale; cd 14-11, 100-130 mana): the initiation (a line through two heroes,
--   the stun on the focus), the lane kill with a partner, and his escape (through the chasers toward home, over
--   cliffs). Strong: lines it up through heroes and goes in when the fight is there; burrows OUT before the stun lands
--   on him. Weak: burrows into their tower or onto one hero with nobody to follow.
-- Sand Storm (around SK, 475-700, 30-90 dps for 16-28 s, cd 40-22; SK is invisible while inside, the storm stays
--   where it was cast): his farm (camps and waves burn while he hits), the shove before a rune or a gank, and a place
--   to hide that only detection breaks. Weak: storms a lone hero in lane.
-- Stinger (point 200, a 230-290 circle: an attack on everything in it +50-140, +40% in the middle, applies Caustic
--   and a slow; cd 15-6, 35-50 mana): the lane's harass that also takes the wave's last hits, the farm, the slow.
--   Weak: stings empty ground or a lone creep.
-- Caustic Finale (innate): attacked enemies explode on death for 17 + 2.5% of their max health in 400; Stinger and
--   Burrowstrike apply it to everything, so a stung wave goes off in a chain.
-- Epicenter (2.0 s cast point, then 12/16/20 pulses of 60-80 in 450 growing by 13 a pulse, slow 30-50%; cd
--   120-100): the team-fight ultimate. Strong: casts it out of their sight, THEN blinks into the middle of them
--   (blinking first and standing 2 s in their faces gets him stunned), Burrowstrike through the line, Sand Storm.
--   Without blink: Burrowstrike in, then Epicenter while they are stunned. Weak: blinks first, or pulses one hero.
-- Combos: Epicenter (in the fog) -> blink -> Burrowstrike -> Sand Storm; Burrowstrike -> Stinger -> hits (lane).
-- Mid: farms the wave with Stinger and Sand Storm, runes (the role), ganks with Burrowstrike from level 6 / blink.
-- Off lane: Stinger harass, Burrowstrike escapes, the storm to survive the pulls and farm the small camp.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_sand_king"

local BURROW, STORM, STING, EPI = "sandking_burrowstrike", "sandking_sand_storm", "sandking_scorpion_strike", "sandking_epicenter"
H.BURROW, H.STORM, H.STING, H.EPI = BURROW, STORM, STING, EPI
H.spells = { [BURROW] = { manual = true }, [STORM] = { manual = true }, [STING] = { manual = true }, [EPI] = { manual = true } }
H.items = { blink = { mode = "init" }, bkb = { minHeroes = 2 } }
local max, min = math.max, math.min
local EPI_MOD = "modifier_sand_king_epicenter"

-- ------------------------------------------------------------------------------------------- numbers
local function burrowRange(ctx)
	local r = Cast.Range(ctx, BURROW)
	return r > 0 and r or 550
end
-- half-width of the burrow's line (burrow_width; GUESS that it is the line's radius, as for most linear spells)
local function burrowW(ctx)
	local w = Cast.Val(ctx, BURROW, "burrow_width")
	return w > 0 and w or 150
end
local function stormR(ctx)
	local r = Cast.Val(ctx, STORM, "sand_storm_radius")
	return r > 0 and r or 475
end
local function stingR(ctx)
	local r = Cast.Val(ctx, STING, "radius")
	return r > 0 and r or 230
end
local function epiR(ctx)
	local r = Cast.Val(ctx, EPI, "epicenter_radius_base")
	return r > 0 and r or 450
end
local function manaOf(ctx, name)
	local ab = Cast.Handle(ctx, name)
	if ab == nil or ab:GetLevel() < 1 then return 0 end
	return ab:GetManaCost()
end
function H.EpiActive(ctx)
	local ok, has = pcall(ctx.bot.HasModifier, ctx.bot, EPI_MOD)
	if ok and has then return true end
	local hm = L.Mem(ctx)
	return hm.epiAt ~= nil and GameTime() - hm.epiAt < 6
end
-- one Stinger hit on a unit: his attack plus the bonus (the inner circle +40% is not counted: a sure kill only)
local function stingHit(ctx, u)
	return L.HitDmg(ctx, u) + Cast.Resist(u, Cast.Val(ctx, STING, "attack_damage"), "physical")
end
-- the best Stinger circle (centre within 200 + its radius): kills, heroes, units
function H.StingPlan(ctx)
	local me = ctx.me
	local range, r = Cast.Range(ctx, STING), stingR(ctx)
	if range <= 0 then range = 200 end
	local pts = {}
	for _, c in ipairs(L.CreepsAt(ctx, me.loc, range + r + 50)) do
		pts[#pts + 1] = { loc = c:GetLocation(), kill = stingHit(ctx, c) >= c:GetHealth(), hero = false }
	end
	for _, v in ipairs(L.Foes(ctx, range + r + 50)) do pts[#pts + 1] = { loc = v.loc, hero = true, rec = v } end
	if #pts == 0 then return nil end
	local best
	for i = 1, #pts do
		local c = pts[i].loc
		if U.dist(me.loc, c) > range then c = U.toward(me.loc, c, range) end
		local p = { loc = c, kills = 0, heroes = 0, units = 0 }
		for j = 1, #pts do
			if U.dist(pts[j].loc, c) <= r - 10 then
				p.units = p.units + 1
				if pts[j].hero then p.heroes = p.heroes + 1 elseif pts[j].kill then p.kills = p.kills + 1 end
			end
		end
		p.score = p.kills + p.heroes * 1.2 + p.units * 0.1
		if best == nil or p.score > best.score then best = p end
	end
	return best
end
-- heroes on a burrow line from SK to `to`
function H.BurrowHits(ctx, to, list)
	local n = 0
	for _, v in ipairs(list) do
		local d, f = L.SegDist(ctx.me.loc, to, v.loc)
		if f >= -0.05 and f <= 1.05 and d <= burrowW(ctx) + 24 then n = n + 1 end
	end
	return n
end
-- the best burrow end point through heroes (each hero's spot, pushed a little past it): loc, count
function H.BurrowLine(ctx, list)
	local range = burrowRange(ctx)
	local best, bn
	for _, v in ipairs(list) do
		local d = L.Dist(ctx, v)
		if d <= range + 60 then
			local to = U.toward(ctx.me.loc, v.loc, min(range, d + 120))
			local n = H.BurrowHits(ctx, to, list)
			if bn == nil or n > bn then best, bn = to, n end
		end
	end
	return best, bn or 0
end

-- ------------------------------------------------------------------------------------------- sequences
local function seqStep(ctx)
	local hm = L.Mem(ctx)
	local q = hm.seq
	if q == nil then return nil end
	local t = GameTime()
	if t > hm.seqTill then hm.seq = nil return nil end
	if t < (hm.seqNext or 0) or Cast.Busy(ctx) then return nil end
	while q[1] ~= nil do
		local name = q[1]
		table.remove(q, 1)
		local ready = Cast.Ready(ctx, name) or (name == "blink" and L.Blink(ctx) ~= nil)
		if ready then
			hm.seqNext = t + ctx.P.comboGap
			local foes = L.Foes(ctx, 1400)
			if name == "blink" then
				local loc, n = Cast.BestAoE(ctx, foes, epiR(ctx) - 120, 1150)
				if loc ~= nil and n >= 1 then return L.O(L.Blink(ctx), "point", "seq blink in " .. n, 0.9, { loc = loc, instant = true }) end
			elseif name == BURROW then
				local to, n = H.BurrowLine(ctx, foes)
				if to ~= nil and n >= 1 then return L.O(BURROW, "point", "seq burrow " .. n, 0.88, { loc = to, instant = true, clamp = true }) end
			elseif name == STORM then
				if #L.Foes(ctx, stormR(ctx) - 50) >= 1 then return L.O(STORM, "self", "seq storm", 0.8, { instant = true }) end
			elseif name == EPI then
				if #L.Foes(ctx, epiR(ctx)) >= 1 then
					hm.epiAt = t + 2
					return L.O(EPI, "self", "seq epicenter", 0.88, { instant = true })
				end
			end
		end
	end
	hm.seq = nil
	return nil
end
local function startSeq(ctx, list, wait, till)
	local hm = L.Mem(ctx)
	hm.seq, hm.seqTill, hm.seqNext = list, GameTime() + (till or 4), GameTime() + (wait or 0.05) + ctx.P.comboGap
end

-- ------------------------------------------------------------------------------------------- situations
local function fight(ctx)
	local me, F = ctx.me, ctx.fight
	local v = F.target
	local hm = L.Mem(ctx)
	local foes = L.Foes(ctx, 1800)
	if v == nil or v.unit == nil then return nil end
	if not (F.shouldFight or F.targetWhy == "kill") then return nil end
	local d = L.Dist(ctx, v)
	local blink = L.Blink(ctx)
	-- Epicenter in the fog, then blink in: two or more heroes the blink lands among, and none of them close enough
	-- to see the 2 s cast (the bot reads "close" as 1100)
	if Cast.Ready(ctx, EPI) and blink ~= nil and not H.EpiActive(ctx) then
		local loc, n = Cast.BestAoE(ctx, foes, epiR(ctx) - 120, 1150 + epiR(ctx) - 150)
		local nearest = foes[1] and L.Dist(ctx, foes[1]) or 9999
		if loc ~= nil and n >= U.knob("sk_epi_heroes", 2) and U.dist(me.loc, loc) <= 1150 + 200 then
			if nearest > U.knob("sk_epi_hidden", 1100) and L.Knows(ctx, "epifog", 0.45) then
				hm.epiAt = GameTime() + 2
				startSeq(ctx, { "blink", BURROW, STORM }, 2.05, 6)
				return L.O(EPI, "self", "epicenter in the fog (" .. n .. ")", 0.86)
			end
			-- the weak order: blink first and stand 2 s in their faces
			if L.Sloppy(ctx, "blinkfirst", 0.6, 8) then
				startSeq(ctx, { EPI, BURROW }, 0.05, 4)
				return L.O(blink, "point", "blink then epicenter", 0.85, { loc = loc })
			end
		end
	end
	-- pulses are going: blink into them if not done yet
	if H.EpiActive(ctx) and blink ~= nil and hm.seq == nil then
		local loc, n = Cast.BestAoE(ctx, foes, epiR(ctx) - 120, 1150)
		if loc ~= nil and n >= 1 and U.dist(me.loc, loc) > 300 then return L.O(blink, "point", "blink into the pulses", 0.86, { loc = loc }) end
	end
	-- Burrowstrike: a line through two, or the stun on a free target
	if Cast.Ready(ctx, BURROW) then
		local to, n = H.BurrowLine(ctx, foes)
		-- one hero: only to start a kill or a fight that is clearly on (not to answer a lane trade)
		local single = not L.Disabled(v) and not L.Immune(v) and H.BurrowHits(ctx, to or v.loc, { v }) == 1
			and (F.targetWhy == "kill" or (F.killChance or 0) >= 0.45 or F.odds >= 0.65 or L.Sloppy(ctx, "burrowone", 0.5, 8))
		if to ~= nil and (n >= 2 or single) then
			-- without a blink, Epicenter follows while they are stunned
			if Cast.Ready(ctx, EPI) and n >= 2 and blink == nil and L.Knows(ctx, "burrowepi", 0.4) then startSeq(ctx, { EPI, STING }, 0.15, 3) end
			return L.O(BURROW, "point", "burrow " .. n, 0.82, { loc = to, clamp = true })
		end
	end
	-- Epicenter where he stands: two or more inside and held, or the kill
	if Cast.Ready(ctx, EPI) and not H.EpiActive(ctx) then
		local inR = L.Foes(ctx, epiR(ctx) - 50)
		local held = 0
		for _, e in ipairs(inR) do if L.Disabled(e) then held = held + 1 end end
		if #inR >= 2 and (held >= 1 or F.us.lock >= 2 or F.odds > 0.7) then
			hm.epiAt = GameTime() + 2
			return L.O(EPI, "self", "epicenter " .. #inR, 0.84)
		end
		if #inR == 1 and L.Sloppy(ctx, "epione", 0.5, 8) then
			hm.epiAt = GameTime() + 2
			return L.O(EPI, "self", "epicenter one", 0.6)
		end
	end
	if Cast.Ready(ctx, STING) then
		local p = H.StingPlan(ctx)
		if p ~= nil and p.heroes >= 1 then return L.O(STING, "point", "stinger " .. p.heroes .. "h", 0.7, { loc = p.loc }) end
	end
	if Cast.Ready(ctx, STORM) and #L.Foes(ctx, stormR(ctx) - 80) >= 2 then return L.O(STORM, "self", "storm on them", 0.6) end
	return nil
end

local function escape(ctx)
	local me = ctx.me
	local near = L.Foes(ctx, 1100)[1]
	if near == nil or ctx.safe == nil then return nil end
	if Cast.Ready(ctx, BURROW) and (me.lastHitByHero < 2 or L.Dist(ctx, near) < 600) then
		local to = U.toward(me.loc, ctx.safe, burrowRange(ctx) - 20)
		-- through the chaser when it stands between him and home (the stun lands on it)
		local n = H.BurrowHits(ctx, to, L.Foes(ctx, burrowRange(ctx)))
		return L.O(BURROW, "point", "burrow out" .. (n > 0 and " through " .. n or ""), 0.9, { loc = to, walk = false })
	end
	if Cast.Ready(ctx, STING) and L.Dist(ctx, near) < Cast.Range(ctx, STING) + stingR(ctx) and not L.Immune(near) then
		return L.O(STING, "point", "stinger slow", 0.8, { loc = near.loc, walk = false, clamp = true })
	end
	return nil
end

local function lane(ctx)
	local me, F = ctx.me, ctx.fight
	local v = L.Foes(ctx, 1300)[1]
	local tw = ctx.towers.enemy
	-- Burrowstrike for the lane kill (a partner close, or his own damage enough)
	if v ~= nil and Cast.Ready(ctx, BURROW) and not L.Disabled(v) and not L.Immune(v) and L.Dist(ctx, v) <= burrowRange(ctx) then
		local under = tw ~= nil and U.valid(tw) and U.dist(tw:GetLocation(), v.loc) < 850
		local kc = F.killChance or 0
		-- his own read of the kill: burrow + stinger + three hits (and a partner's help counted by the core's chance)
		local dmg = Cast.Damage(ctx, BURROW, v) + (Cast.Ready(ctx, STING) and stingHit(ctx, v.unit) or 0) + 3 * L.HitDmg(ctx, v.unit)
		local mine = L.Kills(ctx, "bk" .. v.pid, dmg, v, 2) or (kc >= 0.75 and #L.Allies(ctx, 900) > 0)
		if (kc >= U.knob("sk_lane_burrow_kc", 0.5) and mine and not under) or (under and L.Sloppy(ctx, "burrowdive", 0.35, 8)) then
			startSeq(ctx, { STING }, 0.1, 3)
			return L.O(BURROW, "point", under and "burrow under their tower" or "burrow lane kill", 0.75, { loc = U.toward(me.loc, v.loc, L.Dist(ctx, v) + 100), clamp = true, walk = false })
		end
	end
	if Cast.Ready(ctx, STING) then
		local p = H.StingPlan(ctx)
		if p ~= nil then
			local harass = ctx.pos == 3 and 0.5 or 0.65
			if p.kills >= 2 and L.Knows(ctx, "sting2", 0.3) then return L.O(STING, "point", "stinger " .. p.kills .. " last hits", 0.6, { loc = p.loc, walk = false }) end
			if p.heroes >= 1 and p.kills >= 1 and L.Knows(ctx, "stingboth", 0.35) then return L.O(STING, "point", "stinger last hit + hero", 0.6, { loc = p.loc, walk = false }) end
			if p.heroes >= 1 and me.manaPct > L.Est(ctx, "sth", harass) and L.Knows(ctx, "stingpoke", 0.45) then return L.O(STING, "point", "stinger harass", 0.5, { loc = p.loc, walk = false }) end
			if p.kills == 0 and p.heroes == 0 and L.Sloppy(ctx, "stingnothing", 0.35, 8) then return L.O(STING, "point", "stinger (nothing)", 0.4, { loc = p.loc, walk = false }) end
		end
	end
	-- Sand Storm on the wave: the mid's farm (and the shove before he leaves); a weak SK storms their hero alone
	if Cast.Ready(ctx, STORM) and me.level >= 3 then
		local n = #L.CreepsAt(ctx, me.loc, stormR(ctx) - 60)
		if n >= U.knob("sk_storm_lane_units", 4) and me.manaPct > L.Est(ctx, "stl", 0.55) and ctx.pos == 2 and L.Knows(ctx, "stormfarm", 0.4) then
			return L.O(STORM, "self", "storm the wave " .. n, 0.5)
		end
		if v ~= nil and n <= 1 and L.Dist(ctx, v) < stormR(ctx) - 60 and L.Sloppy(ctx, "stormhero", 0.4, 8) then
			return L.O(STORM, "self", "storm a lone hero", 0.45)
		end
	end
	return nil
end

function H.Think(ctx, sit)
	local o = seqStep(ctx)
	if o ~= nil then return o end
	if sit == "fight" then return fight(ctx) end
	if sit == "retreat" then return escape(ctx) end
	if sit == "lane" then return lane(ctx) end
	return nil
end

-- ------------------------------------------------------------------------------------------- hooks for the core
function H.Farm(ctx, group)
	local me = ctx.me
	if #L.Foes(ctx, 1300) > 0 then return nil end
	local units = group.units or {}
	if Cast.Ready(ctx, STORM) and L.Knows(ctx, "stormfarm", 0.35) then
		local n, hp = 0, 0
		for _, u in ipairs(units) do
			if U.valid(u) and U.dist(u:GetLocation(), me.loc) <= stormR(ctx) - 60 then n = n + 1 hp = hp + u:GetHealth() end
		end
		local burn = Cast.Val(ctx, STORM, "sand_storm_damage") * 8          -- the part of the storm a clear takes
		if n >= U.knob("sk_storm_units", 3) and hp >= burn and me.mana - manaOf(ctx, STORM) >= manaOf(ctx, BURROW) then
			return L.O(STORM, "self", "storm farm " .. n, 0.45)
		end
	end
	if Cast.Ready(ctx, STING) and me.mana - manaOf(ctx, STING) >= manaOf(ctx, BURROW) then
		local p = H.StingPlan(ctx)
		if p ~= nil and (p.units >= 3 or p.kills >= 2) then return L.O(STING, "point", "stinger clear " .. p.units, 0.42, { loc = p.loc }) end
	end
	return nil
end

function H.LastHit(ctx, creep, hpAtHit)
	if not U.seen(creep) then return nil end                -- rev 4: every unit checked with U.seen
	if not Cast.Ready(ctx, STING) or ctx.me.manaPct < 0.4 then return nil end
	local p = H.StingPlan(ctx)
	if p == nil or p.kills < 1 or U.dist(p.loc, creep:GetLocation()) > stingR(ctx) then return nil end
	if p.kills >= 2 or p.heroes >= 1 then return L.O(STING, "point", "stinger secures last hit", 0.55, { loc = p.loc, walk = false }) end
	return nil
end

-- A stun on its way: Burrowstrike out (GUESS: SK cannot be hit while he tunnels; he is at least gone from the spot).
function H.Dodge(ctx, threat)
	if threat == nil or threat.kind ~= "tracking" or not Cast.Ready(ctx, BURROW) then return nil end
	if (threat.eta or 1) > 0.8 or not L.Knows(ctx, "burrowdodge", 0.6) or ctx.safe == nil then return nil end
	return L.O(BURROW, "point", "burrow dodge", 0.9, { loc = U.toward(ctx.me.loc, ctx.safe, burrowRange(ctx) - 20), walk = false })
end
return H
