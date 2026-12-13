-- Riki (heroes2). Position: 4 (and 1 / 3).
--
-- Smoke Screen (point 550, 400 radius, 13-16 s cd): silence 4.5-6 s and a 55-70% miss chance inside. Strong use: on the
--   target as the gank starts (no escape spell), on two or more in a fight (casters and right-clickers alike), on the
--   chasers on his way out; weak use: in empty ground, on a target who is already silenced.
-- Blink Strike (unit 600-900, 4-13 s cd): blinks behind the target (backstab angle), bonus damage and a short slow.
--   Strong use: the gap close onto the gank target, the chase, the escape onto a creep / ally away from them; weak use:
--   blinking into their whole team.
-- Tricks of the Trade (point 400 around, channel 2 s): Riki hides (cannot be hit) and attacks units around. Strong use:
--   inside the Smoke on two or more heroes, to dodge a big spell / a stun coming; weak use: on one hero who walks out.
-- Cloak and Dagger (ultimate, passive: invisible after 2-4 s without attacking; backstab damage from behind).
-- Poison Dart (shard): sleep the channel / the runner.
-- Combo: (invisible) Blink Strike -> Smoke Screen on the target -> hits from behind -> Tricks when two are in the smoke.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_riki"

local SMOKE, STRIKE, TRICKS, DART = "riki_smoke_screen", "riki_blink_strike", "riki_tricks_of_the_trade", "riki_poison_dart"
H.spells = { [SMOKE] = { manual = true }, [STRIKE] = { manual = true }, [TRICKS] = { manual = true }, [DART] = { manual = true } }
H.items = { bkb = { minHeroes = 2 }, item_diffusal_blade = { mode = "chase" } }

local function smokeR(ctx)
	local r = Cast.Radius(ctx, SMOKE)
	return r > 0 and r or 400
end
local function silenced(v)
	local u = v and v.unit
	if u == nil or not U.seen(u) then return false end
	local ok, s = pcall(u.IsSilenced, u)
	return ok and s == true
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1400)
	if #foes == 0 then return nil end
	local go = (sit == "fight" or sit == "gank") and (F.shouldFight or F.targetWhy == "kill")
	local v = F.target
	if v ~= nil and (v.unit == nil or not v.live) then v = nil end

	-- 1. Poison Dart (shard) on a channel
	if Cast.Ready(ctx, DART) then
		for _, w in ipairs(L.Foes(ctx, Cast.Range(ctx, DART) + 100)) do
			if L.Channeling(w) and not L.Immune(w) then return L.O(DART, "target", "dart channel", 0.9, { target = w.unit }) end
		end
	end

	if sit == "retreat" then
		local near = foes[1]
		-- Smoke on the chasers who are on him (they miss and cannot cast)
		if Cast.Ready(ctx, SMOKE) and L.Dist(ctx, near) < 500 then
			return L.O(SMOKE, "point", "smoke out", 0.85, { loc = U.toward(me.loc, near.loc, math.min(L.Dist(ctx, near), 250)), walk = false })
		end
		-- Blink Strike onto a creep / ally further from them
		if Cast.Ready(ctx, STRIKE) and L.Dist(ctx, near) < 700 then
			local best, bg
			local cands = {}
			for _, a in ipairs(L.Allies(ctx, Cast.Range(ctx, STRIKE))) do cands[#cands + 1] = a.unit end
			for _, c in ipairs(ctx.creeps.ally) do cands[#cands + 1] = c end
			for _, c in ipairs(ctx.creeps.enemy) do cands[#cands + 1] = c end
			for _, u in ipairs(cands) do
				if U.valid(u) and Cast.InRange(ctx, STRIKE, u, 0) then
					local gain = U.dist(u:GetLocation(), near.loc) - L.Dist(ctx, near)
					if gain > 400 and (bg == nil or gain > bg) then best, bg = u, gain end
				end
			end
			if best ~= nil then return L.O(STRIKE, "target", "strike away", 0.84, { target = best, walk = false }) end
		end
		-- Tricks to dodge the hits that would kill him
		if Cast.Ready(ctx, TRICKS) and me.lastHitByHero < 1 and me.hpPct < 0.3 then
			return L.O(TRICKS, "point", "tricks dodge", 0.8, { loc = me.loc, walk = false })
		end
		return nil
	end

	if not go and sit ~= "lane" then return nil end

	-- 2. Blink Strike onto the target (not into their team: a strong Riki counts who stands by it)
	if go and v ~= nil and Cast.Ready(ctx, STRIKE) then
		local d = L.Dist(ctx, v)
		local around = #L.Foes(ctx, 700, v.loc)
		local safe = around <= 2 or (F.odds or 0.5) > 0.6 or L.Sloppy(ctx, "strikeinto", 0.6, 6)
		if d > me.range + 150 and Cast.InRange(ctx, STRIKE, v, 0) and safe then
			return L.O(STRIKE, "target", "blink strike", 0.82, { target = v.unit })
		end
	end

	-- 3. Smoke Screen: the target (not already silenced), or the clump
	if Cast.Ready(ctx, SMOKE) and go then
		local r = smokeR(ctx)
		local range = Cast.Range(ctx, SMOKE)
		local loc, n = Cast.BestAoE(ctx, L.Foes(ctx, range + r), r - 60, range)
		if loc ~= nil and n >= 2 then return L.O(SMOKE, "point", "smoke " .. n, 0.78, { loc = loc }) end
		if v ~= nil and L.Dist(ctx, v) < range + 100 and (not silenced(v) or L.Sloppy(ctx, "smokesil", 0.5, 6)) then
			return L.O(SMOKE, "point", "smoke target", 0.75, { loc = Cast.Lead(ctx, v, 0, 0.4) or v.loc })
		end
	end

	-- 4. Tricks of the Trade: two heroes around him (in the smoke), or a weak Riki on one
	if Cast.Ready(ctx, TRICKS) and go then
		local r = Cast.Radius(ctx, TRICKS)
		if r <= 0 then r = 425 end
		local n = #L.Foes(ctx, r - 60)
		local held = v ~= nil and (L.Disabled(v) or silenced(v)) and L.Dist(ctx, v) < r - 60
		if n >= 2 or (held and L.HpPct(v) < 0.5) or (n == 1 and L.Sloppy(ctx, "tricksone", 0.5, 8)) then
			return L.O(TRICKS, "point", "tricks " .. n, 0.7, { loc = me.loc })
		end
	end

	-- 5. lane: Blink Strike for a kill
	if sit == "lane" and Cast.Ready(ctx, STRIKE) then
		for _, w in ipairs(L.Foes(ctx, Cast.Range(ctx, STRIKE) + 50)) do
			local dmg = Cast.Resist(w, Cast.Val(ctx, STRIKE, "bonus_damage") + me.dmg, "physical") + L.Dps(ctx, w) * 2
			if L.Kills(ctx, "rbs" .. w.pid, dmg, w, 0.5) then return L.O(STRIKE, "target", "strike kill", 0.8, { target = w.unit, walk = false }) end
		end
	end
	return nil
end
-- Dodge: Tricks of the Trade hides him from a disable in flight
function H.Dodge(ctx, th)
	if th.kind ~= "tracking" or th.eta < 0.35 or not Cast.Ready(ctx, TRICKS) or not L.ThreatBad(th, 300) then return nil end
	if not L.Knows(ctx, "tricksdodge", 0.5) then return nil end
	return L.O(TRICKS, "point", "tricks dodge", 0.95, { loc = ctx.me.loc, walk = false })
end

return H
