-- Queen of Pain (heroes_mid). Position: 2 (also 1 in 7.42 pubs). 7.42a values.
--
-- Shadow Strike (unit 450-600, 900 speed, cd 11/9/7/5, 100-115 mana): 50-140 at once, then 25-100 every 3 s for 13 s
--   (magic) and a slow that decays. The lane's poke: a strong QoP throws it when their mid walks up for a last hit
--   and does not refresh it while the poison still has long to run (unless it kills); the slow catches runners.
--   Weak: throws it at a creep, or with the mana Scream needed.
-- Blink (point 1075-1300, cd 12-6, 65 mana, 0.33 s cast point): the reason she is a tempo mid. Strong: out the moment
--   a disable is coming (it disjoints projectiles), in onto a target for Scream range, to the spot where Sonic Wave
--   catches the most, to runes and lanes when mana is plentiful. Weak: blinks out late (at low health), or into a
--   fight she cannot win.
-- Scream of Pain (600 around her, 90-345 magic, cd 7.5-6, 120 mana; 25% of the damage dealt to heroes comes back to
--   her, which Succubus' spell lifesteal makes up): wave clear and farm, the harass that also takes last hits, the
--   damage once she is in. Weak: screams at nothing or into a wave with no last hits at low mana.
-- Sonic Wave (point, 700 cast range, a 900-long wave widening 100 -> 450, 325-585 PURE, knockback 350): for two or
--   more heroes, or the kill. Strong: blinks to the side so the wave runs down the line of heroes, then casts.
--   Weak: fires it at one full-health hero.
-- Succubus (innate): spell lifesteal, more when close. Passive.
-- Combos: Blink -> Scream -> Shadow Strike (the gank); Blink to the line -> Sonic Wave -> Scream (the team fight).
-- Rune control and ganks: the role (pos2) sends her; she blinks there when mana allows.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_queenofpain"

local SS, BLINK, SCREAM, WAVE = "queenofpain_shadow_strike", "queenofpain_blink", "queenofpain_scream_of_pain", "queenofpain_sonic_wave"
H.SS, H.BLINK, H.SCREAM, H.WAVE = SS, BLINK, SCREAM, WAVE
H.spells = { [SS] = { manual = true }, [BLINK] = { manual = true }, [SCREAM] = { manual = true }, [WAVE] = { manual = true } }
H.items = { bkb = { minHeroes = 2 } }
local max, min = math.max, math.min
local SS_MOD = "modifier_queenofpain_shadow_strike"

-- ------------------------------------------------------------------------------------------- numbers
local function screamR(ctx)
	local r = Cast.Val(ctx, SCREAM, "area_of_effect")
	if r <= 0 then r = Cast.Radius(ctx, SCREAM) end
	return r > 0 and r or 475
end
local function blinkRange(ctx)
	local r = Cast.Range(ctx, BLINK)
	return r > 0 and r or 1075
end
local function manaOf(ctx, name)
	local ab = Cast.Handle(ctx, name)
	if ab == nil or ab:GetLevel() < 1 then return 0 end
	return ab:GetManaCost()
end
local function screamDmg(ctx, u) return Cast.Resist(u, Cast.Val(ctx, SCREAM, "damage"), "magical") end
-- the creeps a scream from `at` would finish, and the heroes it hits
function H.ScreamPlan(ctx, at)
	at = at or ctx.me.loc
	local r = screamR(ctx) - 20
	local p = { kills = 0, units = 0, heroes = 0 }
	for _, c in ipairs(L.CreepsAt(ctx, at, r)) do
		p.units = p.units + 1
		if screamDmg(ctx, c) >= c:GetHealth() then p.kills = p.kills + 1 end
	end
	p.heroes = #L.Foes(ctx, r, at)
	return p
end
-- Sonic Wave from `from` aimed at `toward`: the heroes it catches
local function waveDims(ctx)
	local len = Cast.Val(ctx, WAVE, "distance")
	local w0, w1 = Cast.Val(ctx, WAVE, "starting_aoe"), Cast.Val(ctx, WAVE, "final_aoe")
	return (len > 0 and len or 900), (w0 > 0 and w0 or 100), (w1 > 0 and w1 or 450)
end
function H.WaveHits(ctx, from, toward, list)
	local len, w0, w1 = waveDims(ctx)
	local dx, dy, l = U.dir(from, toward)
	if l < 1 then return 0 end
	local n = 0
	for _, v in ipairs(list) do
		local p = v.loc
		if p ~= nil then
			local ax, ay = p.x - from.x, p.y - from.y
			local along = ax * dx + ay * dy
			local off = math.abs(ax * dy - ay * dx)
			if along >= 0 and along <= len and off <= w0 + (w1 - w0) * along / len + 20 then n = n + 1 end
		end
	end
	return n
end
-- the best aim from where she stands: { loc, n }
function H.WaveAim(ctx, from, foes)
	from = from or ctx.me.loc
	local best, bn
	for _, v in ipairs(foes) do
		local n = H.WaveHits(ctx, from, v.loc, foes)
		if bn == nil or n > bn then best, bn = v.loc, n end
	end
	return best, bn or 0
end
-- a blink spot (within range) from which the wave catches more: candidates around the heroes' middle
function H.WaveSpot(ctx, foes)
	if #foes < 2 then return nil end
	local cx, cy = 0, 0
	for _, v in ipairs(foes) do cx, cy = cx + v.loc.x, cy + v.loc.y end
	local c = Vector(cx / #foes, cy / #foes, 0)
	local me = ctx.me.loc
	local best, bn, bd
	for k = 0, 11 do
		local a = k * 3.14159265 / 6
		local spot = Vector(c.x + math.cos(a) * 450, c.y + math.sin(a) * 450, 0)
		local d = U.dist(me, spot)
		if d <= blinkRange(ctx) - 20 and d >= 250 then
			local n = H.WaveHits(ctx, spot, c, foes)
			if n > (bn or 0) or (n == bn and d < bd) then best, bn, bd = spot, n, d end
		end
	end
	return best, bn or 0
end
local function poisoned(v)
	local u = v and v.unit
	if u == nil or not U.seen(u) then return false end
	local ok, has = pcall(u.HasModifier, u, SS_MOD)
	return ok and has == true
end

-- ------------------------------------------------------------------------------------------- sequences
local function seqStep(ctx)
	local hm = L.Mem(ctx)
	local q = hm.seq
	if q == nil then return nil end
	local t = GameTime()
	if t > hm.seqTill then hm.seq = nil return nil end
	if t < (hm.seqNext or 0) then return nil end
	local v = L.Fresh(ctx, hm.seqTarget)          -- re-read by pid (rule 9); nil when it died or left sight
	while q[1] ~= nil do
		local name = q[1]
		table.remove(q, 1)
		if Cast.Ready(ctx, name) then
			hm.seqNext = t + ctx.P.comboGap
			if name == SCREAM and #L.Foes(ctx, screamR(ctx) - 20) > 0 then return L.O(SCREAM, "self", "seq scream", 0.85, { instant = true }) end
			if name == WAVE then
				local aim, n = H.WaveAim(ctx, nil, L.Foes(ctx, 1100))
				if aim ~= nil and n >= 1 then return L.O(WAVE, "point", "seq sonic wave " .. n, 0.88, { loc = aim, clamp = true, instant = true }) end
			end
			if name == SS and v ~= nil and v.alive and v.live and v.unit ~= nil and v.loc ~= nil and Cast.InRange(ctx, SS, v, 0) then return L.O(SS, "target", "seq shadow strike", 0.8, { target = v.unit, instant = true }) end
		end
	end
	hm.seq = nil
	return nil
end
local function startSeq(ctx, v, list, wait)
	local hm = L.Mem(ctx)
	hm.seq, hm.seqTarget, hm.seqTill, hm.seqNext = list, v, GameTime() + 3, GameTime() + (wait or 0.4) + ctx.P.comboGap
end

-- ------------------------------------------------------------------------------------------- situations
local function fight(ctx)
	local me, F = ctx.me, ctx.fight
	local v = F.target
	if v == nil or v.unit == nil then return nil end
	if not (F.shouldFight or F.targetWhy == "kill") then return nil end
	local d = L.Dist(ctx, v)
	local foes = L.Foes(ctx, 1600)
	-- Sonic Wave: two or more where she stands, or blink to the spot that catches more, or the kill
	if Cast.Ready(ctx, WAVE) then
		local aim, n = H.WaveAim(ctx, nil, L.Foes(ctx, 1000))
		local spot, sn = nil, 0
		if Cast.Ready(ctx, BLINK) and L.Knows(ctx, "waveblink", 0.5) then spot, sn = H.WaveSpot(ctx, foes) end
		if spot ~= nil and sn >= 2 and sn > n and me.mana >= manaOf(ctx, BLINK) + manaOf(ctx, WAVE) then
			startSeq(ctx, v, { WAVE, SCREAM }, 0.35)
			return L.O(BLINK, "point", "blink to the wave line " .. sn, 0.86, { loc = spot, instant = true })
		end
		local kill = L.Kills(ctx, "sw" .. v.pid, Cast.Val(ctx, WAVE, "damage"), v, 0.6) and H.WaveHits(ctx, me.loc, v.loc, { v }) == 1
		if aim ~= nil and (n >= 2 or kill or (n >= 1 and L.Sloppy(ctx, "waveone", 0.55, 8))) then
			return L.O(WAVE, "point", "sonic wave " .. n .. (kill and " kill" or ""), 0.82, { loc = kill and v.loc or aim, clamp = true })
		end
	end
	-- Blink in onto the target for Scream (not into the middle of their team)
	if Cast.Ready(ctx, BLINK) and d > me.range + 100 and d < blinkRange(ctx) + 250 and (F.odds > 0.55 or F.targetWhy == "kill") then
		local spot = U.toward(v.loc, me.loc, 300)
		if #L.Foes(ctx, 700, spot) <= 2 or F.odds > 0.7 then
			startSeq(ctx, v, { SCREAM, SS }, 0.35)
			return L.O(BLINK, "point", "blink in", 0.8, { loc = spot, clamp = true })
		end
	end
	if Cast.Ready(ctx, SCREAM) and #L.Foes(ctx, screamR(ctx) - 30) >= 1 then return L.O(SCREAM, "self", "scream", 0.72) end
	if Cast.Ready(ctx, SS) and Cast.InRange(ctx, SS, v, 0) and not L.Immune(v) then
		local kill = L.Kills(ctx, "ssk" .. v.pid, Cast.Damage(ctx, SS, v), v, 0.5)
		if not poisoned(v) or kill or d > me.range then return L.O(SS, "target", "shadow strike", 0.68, { target = v.unit }) end
	end
	return nil
end

local function escape(ctx)
	local me = ctx.me
	local near = L.Foes(ctx, 1100)[1]
	if near == nil then return nil end
	-- Blink out: a strong QoP goes as soon as it turns bad; a weak one waits for low health
	if Cast.Ready(ctx, BLINK) and ctx.safe ~= nil then
		local early = L.Knows(ctx, "blinkearly", 0.4)
		local go = (early and (me.lastHitByHero < 1.5 or L.Dist(ctx, near) < 700)) or me.hpPct < L.Est(ctx, "blo", 0.35)
		if go then return L.O(BLINK, "point", "blink out", 0.9, { loc = U.toward(me.loc, ctx.safe, blinkRange(ctx) - 20), walk = false }) end
	end
	-- the slow on the chaser
	if Cast.Ready(ctx, SS) and Cast.InRange(ctx, SS, near, 0) and not L.Immune(near) and not poisoned(near) then
		return L.O(SS, "target", "shadow strike chaser", 0.8, { target = near.unit, walk = false })
	end
	return nil
end

local function lane(ctx)
	local me, F = ctx.me, ctx.fight
	local v = L.Foes(ctx, 1200)[1]
	local plan = H.ScreamPlan(ctx)
	local reflectOk = me.hpPct > 0.3                  -- the scream's reflection on her (Succubus makes it back)
	-- Scream: their mid in it and last hits with it, or a scream that takes three
	if Cast.Ready(ctx, SCREAM) and me.level >= 2 then
		local reserve = v ~= nil and L.Knows(ctx, "ssmana", 0.35) and manaOf(ctx, SS) or 0
		if me.mana - manaOf(ctx, SCREAM) >= reserve then
			if plan.heroes >= 1 and plan.kills >= 1 and reflectOk and L.Knows(ctx, "screamboth", 0.35) then
				return L.O(SCREAM, "self", "scream last hit + hero", 0.62)
			end
			if plan.kills >= 3 and me.manaPct > 0.45 then return L.O(SCREAM, "self", "scream " .. plan.kills .. " last hits", 0.55) end
			if plan.heroes >= 1 and me.manaPct > L.Est(ctx, "scrh", 0.8) and reflectOk and L.Knows(ctx, "screampoke", 0.5) then
				return L.O(SCREAM, "self", "scream harass", 0.5)
			end
		end
		if plan.heroes == 0 and plan.kills == 0 and plan.units <= 2 and L.Sloppy(ctx, "screamnothing", 0.35, 8) then
			return L.O(SCREAM, "self", "scream (nothing)", 0.4)
		end
	end
	-- Shadow Strike: the poke when their mid steps up (not refreshed while the poison has long to run)
	if Cast.Ready(ctx, SS) and v ~= nil and Cast.InRange(ctx, SS, v, 0) and not L.Immune(v) then
		local kill = L.Kills(ctx, "ssl" .. v.pid, Cast.Damage(ctx, SS, v), v, 0.5)
		if kill then return L.O(SS, "target", "shadow strike kill", 0.75, { target = v.unit, walk = false }) end
		if not poisoned(v) and me.manaPct > L.Est(ctx, "ssm", U.knob("qop_ss_mana", 0.5)) and ctx.danger < 0.9 and L.Knows(ctx, "sspoke", 0.3) then
			return L.O(SS, "target", "shadow strike poke", 0.55, { target = v.unit, walk = false })
		end
	end
	if Cast.Ready(ctx, SS) and L.Sloppy(ctx, "sscreep", 0.4, 8) then
		local c = ctx.creeps.enemy[1]
		if c ~= nil and U.valid(c) and Cast.InRange(ctx, SS, c, 0) then return L.O(SS, "target", "shadow strike creep", 0.4, { target = c, walk = false }) end
	end
	return nil
end

-- Blink toward where she is going (a far farm spot, a lane, a rune, a gank) when mana allows the fight after it.
local function travelBlink(ctx, goal)
	local me = ctx.me
	if goal == nil or not Cast.Ready(ctx, BLINK) then return nil end
	local d = U.dist(me.loc, goal)
	if d < U.knob("qop_blink_travel", 1400) then return nil end
	if not L.Knows(ctx, "blinktravel", 0.45) then return nil end
	if me.mana < manaOf(ctx, BLINK) + manaOf(ctx, SCREAM) + manaOf(ctx, SS) + U.knob("qop_blink_spare", 60) then return nil end
	if #L.Foes(ctx, 1300) > 0 then return nil end
	local to = U.toward(me.loc, goal, min(d - 200, blinkRange(ctx) - 20))
	if L.DangerAt(ctx, to) > U.knob("qop_blink_danger", 0.6) then return nil end
	return L.O(BLINK, "point", "blink travel", 0.4, { loc = to, walk = false })
end
H.TravelBlink = travelBlink

function H.Think(ctx, sit)
	local o = seqStep(ctx)
	if o ~= nil then return o end
	if sit == "fight" then return fight(ctx) end
	if sit == "retreat" then return escape(ctx) end
	if sit == "lane" then return lane(ctx) end
	if sit == "farm" or sit == "push" or sit == "defend" or sit == "travel" or sit == "idle" then return travelBlink(ctx, (L.Goal(ctx))) end
	return nil
end

-- ------------------------------------------------------------------------------------------- hooks for the core
function H.Farm(ctx, group)
	local me = ctx.me
	if not Cast.Ready(ctx, SCREAM) or #L.Foes(ctx, 1300) > 0 then return nil end
	local p = H.ScreamPlan(ctx)
	-- the fight's mana stays when their heroes are unaccounted for
	local reserve = manaOf(ctx, BLINK)
	if me.mana - manaOf(ctx, SCREAM) < reserve then return nil end
	if p.units >= U.knob("qop_scream_units", 3) or p.kills >= 2 then
		if me.manaPct >= L.Est(ctx, "scf", U.knob("qop_scream_farm_mana", 0.35)) then return L.O(SCREAM, "self", "scream clear " .. p.units, 0.45) end
	end
	return nil
end

function H.LastHit(ctx, creep, hpAtHit)
	if not U.seen(creep) then return nil end                -- rev 4: every unit checked with U.seen
	if not Cast.Ready(ctx, SCREAM) then return nil end
	local p = H.ScreamPlan(ctx)
	if U.dist(ctx.me.loc, creep:GetLocation()) > screamR(ctx) - 20 or screamDmg(ctx, creep) < hpAtHit then return nil end
	if (p.kills >= 2 or (p.kills >= 1 and p.heroes >= 1)) and ctx.me.manaPct > 0.45 then
		return L.O(SCREAM, "self", "scream secures last hit", 0.55)
	end
	return nil
end

-- A stun projectile on its way: Blink disjoints it.
function H.Dodge(ctx, threat)
	if threat == nil or threat.kind ~= "tracking" or not Cast.Ready(ctx, BLINK) then return nil end
	if (threat.eta or 1) > 1.0 or not L.Knows(ctx, "blinkdodge", 0.5) then return nil end
	local to = ctx.safe or ctx.base
	if to == nil then return nil end
	return L.O(BLINK, "point", "blink dodge", 0.92, { loc = U.toward(ctx.me.loc, to, min(700, blinkRange(ctx) - 20)), walk = false })
end

-- Blink in front of a rune run or a gank walk.
function H.Propose(ctx, out)
	L.WrapTravel(ctx, out, function(c, goal, it)
		local g = goal
		if it.kind == "gank" then g = U.toward(goal, c.me.loc, 900) end     -- land short, out of their sight
		return travelBlink(c, g)
	end, "qop blink")
end
return H
