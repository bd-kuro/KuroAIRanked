-- Spirit Breaker (heroes1). Positions: 4, 5.
--
-- Charge of Darkness (unit, anywhere the team sees it; charges through everything, stuns 1.3-2.2 s on arrival and
--   bashes what it passes): the gank. A strong SB charges a hero that is alone, low or squishy, far from its team
--   and its tower, when the kill is there with the help that can arrive; he does not break the charge (any move
--   order stops it: the custom intent below holds while it runs). A weak SB charges the closest hero or into five.
-- Bulldoze (no target, speed + status resistance): during the charge's last stretch, the chase, the escape.
-- Greater Bash (passive). Planar Pocket (shard, ally 700): pulls targeted spells off a team-mate.
-- Nether Strike (unit 700, 1.0 s cast point, behind the target + a bash): the kill / the follow-up stun after the
--   charge lands; never into a channel-stopping enemy with BKB up (cast point is long).
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_spirit_breaker"

local CHARGE, BULL, STRIKE, POCKET = "spirit_breaker_charge_of_darkness", "spirit_breaker_bulldoze", "spirit_breaker_nether_strike",
	"spirit_breaker_planar_pocket"
H.spells = { [CHARGE] = { manual = true }, [BULL] = { manual = true }, [STRIKE] = { manual = true }, [POCKET] = { manual = true },
	spirit_breaker_empowering_haste = { manual = true } }

-- how good a charge onto v is (nil = not one): alone, far from its friends, low, the team can join
function H.ChargeValue(ctx, v)
	if v.loc == nil or not v.alive then return nil end
	local friends = 0
	for _, w in pairs(ctx.view or {}) do
		if w ~= v and w.alive and w.loc ~= nil and U.dist(w.loc, v.loc) < 1200 and (w.live or w.visible) then friends = friends + 1 end
	end
	local d = L.Dist(ctx, v)
	if d < 700 or d > 6000 then return nil end
	local hpPct = v.maxHp and (v.hp or v.maxHp) / v.maxHp or 1
	local helpers = #L.Allies(ctx, 2000)
	local val = (1 - hpPct) * 2 + (friends == 0 and 1.5 or -friends) + helpers * 0.4 - d / 4000
	if (L.PosOf(v, ctx) or 3) >= 4 then val = val + 0.4 end
	return val
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local t = GameTime()
	local lc = ctx.mem.lastCast
	if lc ~= nil and lc.name == CHARGE and lc.at ~= hm.chargeSeen then
		hm.chargeSeen = lc.at
		local c = ctx.mem.casting
		hm.charging, hm.chargeTill, hm.chargeLost = L.RecOf(ctx, c and c.target), lc.at + 12, nil
	end
	if hm.charging ~= nil then
		-- the charge target, kept from the cast frame: re-read live (point 9). Out of sight is not the end of the
		-- charge (it keeps going in the game), only of what the bot can do with the target's place.
		local v = L.Fresh(ctx, hm.charging)
		local p = v ~= nil and Cast.LocOf(v) or nil
		if v == nil then
			hm.chargeLost = hm.chargeLost or t
		else
			hm.chargeLost = nil
		end
		if t > hm.chargeTill or L.Gone(ctx, hm.charging) or (hm.chargeLost ~= nil and t - hm.chargeLost > 2)
			or (p ~= nil and U.dist(me.loc, p) < 200) then
			hm.charging, hm.chargeLost = nil, nil
		elseif p == nil then
			return nil
		elseif Cast.Ready(ctx, BULL) and U.dist(me.loc, p) < 1500 then
			return L.O(BULL, "self", "bulldoze in", 0.7, { instant = true })
		else
			return nil
		end
	end

	-- the follow-up: Nether Strike on the stunned / bashed target, or the kill
	if Cast.Ready(ctx, STRIKE) and sit == "fight" and (F.shouldFight or F.targetWhy == "kill") then
		local v = F.target
		if v ~= nil and v.unit ~= nil and Cast.InRange(ctx, STRIKE, v, 100) then
			local kill = L.Kills(ctx, "ns" .. v.pid, Cast.Damage(ctx, STRIKE, v) + L.Dps(ctx, v) * 2, v, 1.2)
			if kill or L.Disabled(v) or L.Dist(ctx, v) > me.range + 200 then return L.O(STRIKE, "target", "nether strike", 0.8, { target = v.unit }) end
		end
	end
	-- Bulldoze: the chase, the escape
	if Cast.Ready(ctx, BULL) then
		if sit == "retreat" and #L.Foes(ctx, 900) > 0 then return L.O(BULL, "self", "bulldoze out", 0.85) end
		if sit == "fight" and F.target ~= nil and L.Dist(ctx, F.target) > me.range + 300 and F.shouldFight then return L.O(BULL, "self", "bulldoze chase", 0.6) end
	end
	-- Planar Pocket on the team-mate about to eat a targeted spell
	if Cast.Ready(ctx, POCKET) and sit == "fight" then
		for _, a in ipairs(L.Allies(ctx, Cast.Range(ctx, POCKET))) do
			if a.hpPct < 0.4 and #L.Foes(ctx, 900, a.loc) > 0 then return L.O(POCKET, "target", "planar pocket", 0.8, { target = a.unit }) end
		end
	end
	-- Charge: the gank
	if Cast.Ready(ctx, CHARGE) and (sit == "lane" or sit == "farm" or sit == "travel" or sit == "idle" or sit == "fight" or sit == "push")
		and me.hpPct > 0.55 and #L.Foes(ctx, 700) == 0 then
		local best, bv
		local sloppy = L.Sloppy(ctx, "chargeany", 0.6, 10)
		for _, v in pairs(ctx.view or {}) do
			if v.alive and (v.live or (v.visible and t - (v.at or 0) < 1.5)) and v.loc ~= nil then
				local val = H.ChargeValue(ctx, v)
				if sloppy and L.Dist(ctx, v) >= 700 and L.Dist(ctx, v) < 6000 then val = 5 - L.Dist(ctx, v) / 2000 end
				if val ~= nil and val > L.Est(ctx, "cv", 1.2) and (bv == nil or val > bv) then best, bv = v, val end
			end
		end
		if best ~= nil and best.unit ~= nil then
			return L.O(CHARGE, "target", string.format("charge %.1f", bv), 0.7, { target = best.unit, walk = false })
		end
	end
	return nil
end

-- while charging: no other order (it would stop the charge)
function H.Propose(ctx, out)
	local hm = L.Mem(ctx)
	if hm.charging ~= nil and GameTime() < (hm.chargeTill or 0) then
		out[#out + 1] = { kind = "custom", score = 0.9, src = "hero", ttl = 0.4, why = "sb charging", act = function(c, it) return true end }
	end
end
return H
