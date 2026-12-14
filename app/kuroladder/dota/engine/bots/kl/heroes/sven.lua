-- Sven (heroes2; was core's reference module: the God's Strength -> Warcry -> Storm Bolt combo is kept). Position: 1.
--
-- Storm Bolt (unit 600, projectile 1000/s, 12-21 s cd): 80-320 damage and a 1-1.75 s stun on the target and every
--   enemy within 250-310 of it. Strong use: the start of the kill (with God's Strength and Warcry up), the target whose
--   neighbours the splash also stuns, a channel, the chaser on the way out; in lane only for a kill. Weak use: lane
--   harass that leaves him without the stun for the gank, bolting a hero who is already stunned.
-- Great Cleave (passive): farm. Wrath of God (innate passive).
-- Warcry (no target, 700 around, 24-36 s cd): +5-14 armor and speed for his team for 8 s. Strong use: when the team is
--   being hit (the armor saves a team-mate), to run or to catch; weak use: with nobody hitting anybody.
-- God's Strength (ultimate, no target): +110-190% base damage and slow resistance. Strong use: as he commits to a
--   fight he wins, before the bolt lands; also to push / take Roshan; weak use: out of reach of anything.
-- Combo: God's Strength -> Warcry -> Storm Bolt (the engine's combo runner, below).
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_sven"

local BOLT, WARCRY, GODS = "sven_storm_bolt", "sven_warcry", "sven_gods_strength"
H.spells = {
	[BOLT] = { use = { fight = true, harass = false, chaser = true } },       -- kept for kills and escapes in lane
	[WARCRY] = { use = { buff = true, escape = true } },
	[GODS] = { use = { buff = true } },
}
H.items = { bkb = { minHeroes = 2 }, blink = { mode = "init" } }
H.combos = {
	{ name = "strength_bolt", range = 700, minRating = 0.25,
	  steps = { { GODS, on = "self", optional = true }, { WARCRY, on = "self", optional = true }, { BOLT, on = "target" } },
	  when = function(ctx, v) return ctx.me.level >= 6 end },
}

local function boltR(ctx)
	local r = Cast.Val(ctx, BOLT, "bolt_aoe")
	return r > 0 and r or 250
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1300)
	if #foes == 0 then return nil end

	if Cast.Ready(ctx, BOLT) then
		local range = Cast.Range(ctx, BOLT)
		-- a channel in reach
		for _, v in ipairs(L.Foes(ctx, range + 150)) do
			if L.Channeling(v) and not L.Immune(v) then return L.O(BOLT, "target", "bolt channel", 0.92, { target = v.unit }) end
		end
		if sit == "retreat" then
			local near = foes[1]
			if near ~= nil and not L.Immune(near) and L.Dist(ctx, near) < 450 and Cast.InRange(ctx, BOLT, near, 0) then
				return L.O(BOLT, "target", "bolt chaser", 0.85, { target = near.unit, walk = false })
			end
		elseif sit == "fight" and (F.shouldFight or F.targetWhy == "kill") then
			-- the target whose splash stuns two or more (a strong Sven reads the clump)
			if L.Knows(ctx, "boltsplash", 0.4) then
				local best, bn
				for _, v in ipairs(L.Foes(ctx, range + 200)) do
					if not L.Immune(v) then
						local n = L.CountAt(foes, v.loc, boltR(ctx) - 30)
						if n >= 2 and (bn == nil or n > bn) then best, bn = v, n end
					end
				end
				if best ~= nil then return L.O(BOLT, "target", "bolt splash " .. bn, 0.85, { target = best.unit }) end
			end
		elseif sit == "lane" then
			for _, v in ipairs(L.Foes(ctx, range + 50)) do
				if not L.Immune(v) and L.Kills(ctx, "sbl" .. v.pid, Cast.Damage(ctx, BOLT, v) + L.Dps(ctx, v) * 2.5, v, 1) then
					return L.O(BOLT, "target", "bolt lane kill", 0.8, { target = v.unit, walk = false })
				end
				if L.Sloppy(ctx, "boltharass", 0.5, 8) then return L.O(BOLT, "target", "bolt harass", 0.45, { target = v.unit, walk = false }) end
			end
		end
	end

	-- Warcry: a team-mate about to die near him (the armor), or running from them
	if Cast.Ready(ctx, WARCRY) then
		local r = Cast.Radius(ctx, WARCRY)
		if r <= 0 then r = 700 end
		local a = Fight.Save(ctx)
		if a ~= nil and a.loc ~= nil and L.Dist(ctx, a) < r - 50 then return L.O(WARCRY, "self", "warcry save", 0.85, { instant = true }) end
		if sit == "retreat" and me.lastHitByHero < 2 and L.Dist(ctx, foes[1]) < 700 then return L.O(WARCRY, "self", "warcry out", 0.8, { instant = true }) end
	end
	return nil
end
return H
