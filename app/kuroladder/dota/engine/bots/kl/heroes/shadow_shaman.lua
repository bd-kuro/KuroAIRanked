-- Shadow Shaman (heroes1). Positions: 5, 4.
--
-- Ether Shock (unit 600, cone onto several units, 125-320 magic): lane harass that also hits creeps, the last hit on
--   two creeps, damage in a fight, a wave clear.
-- Hex (unit 550, 2-2.9 s): the catch and the save; the dangerous hero first.
-- Shackles (unit 450, channel 2.4-4.2 s, stun + damage): the long hold after the Hex ends (Hex -> Shackles is the
--   chain; a strong Shaman starts it as the Hex runs out), a channel nobody can break if the others are held.
-- Mass Serpent Ward (point 550, wards for 45 s, magic immune, hit heroes and buildings): around a held hero (the
--   trap), in a teamfight on a clump, on a tower with no hero around it (the push). Weak Shamans drop them in open
--   ground with nobody held.
-- Fowl Play (innate) and the shard Urnaconda: passive / not cast by the bot.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_shadow_shaman"

local SHOCK, HEX, SHACK, WARD = "shadow_shaman_ether_shock", "shadow_shaman_voodoo", "shadow_shaman_shackles", "shadow_shaman_mass_serpent_ward"
H.spells = { [SHOCK] = { manual = true }, [HEX] = { manual = true }, [SHACK] = { manual = true }, [WARD] = { manual = true },
	shadow_shaman_urnaconda = { manual = true }, shadow_shaman_serpentine = { manual = true } }
H.items = { blink = { mode = "init" } }

local function lockTill(ctx, v) local hm = L.Mem(ctx) return hm.lock and hm.lock[v.pid] or nil end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local t = GameTime()
	local lc = ctx.mem.lastCast
	if lc ~= nil and lc.at ~= hm.seen then
		hm.seen = lc.at
		local c = ctx.mem.casting
		local tg = c and c.target
		if lc.name == HEX and U.isRec(tg) then
			hm.lock = hm.lock or {}
			hm.lock[tg.pid] = lc.at + Cast.CastPoint(ctx, HEX) + Cast.Val(ctx, HEX, "duration")
		end
	end
	local foes = L.Foes(ctx, 1300)
	if #foes == 0 then
		-- the push: wards on a tower with no hero around
		local tw = ctx.towers and ctx.towers.enemy
		if Cast.Ready(ctx, WARD) and (sit == "push") and tw ~= nil and U.valid(tw) and L.Knows(ctx, "wardpush", 0.3)
			and U.dist(me.loc, tw:GetLocation()) < Cast.Range(ctx, WARD) + 400 then
			return L.O(WARD, "point", "wards tower", 0.6, { loc = U.toward(tw:GetLocation(), me.loc, 250) })
		end
		if Cast.Ready(ctx, SHOCK) and (sit == "push" or sit == "farm") and me.manaPct > 0.6 and #Cast.Units(ctx, "enemy_creeps", 600) >= 3 then
			local c = Cast.Units(ctx, "enemy_creeps", 600)[1]
			return L.O(SHOCK, "target", "shock wave", 0.35, { target = c, walk = false })
		end
		return nil
	end
	-- channels: Hex first (instant), Shackles next
	for _, v in ipairs(foes) do
		if L.Channeling(v) and not L.Immune(v) then
			if Cast.Ready(ctx, HEX) and Cast.InRange(ctx, HEX, v, 60) then return L.O(HEX, "target", "hex channel", 0.92, { target = v.unit }) end
			if Cast.Ready(ctx, SHACK) and Cast.InRange(ctx, SHACK, v, 60) then return L.O(SHACK, "target", "shackle channel", 0.9, { target = v.unit }) end
		end
	end
	if sit == "fight" or sit == "retreat" then
		local a = Fight.Save(ctx)
		local v = a and L.Foes(ctx, 450, a.loc)[1]
		if v ~= nil and not L.Disabled(v) and not L.Immune(v) and Cast.Ready(ctx, HEX) and Cast.InRange(ctx, HEX, v, 120) then
			return L.O(HEX, "target", "hex peel", 0.9, { target = v.unit })
		end
	end
	if sit == "fight" and (F.shouldFight or F.targetWhy == "kill") then
		local v = F.target
		if v ~= nil and v.unit ~= nil and not L.Immune(v) then
			local till = lockTill(ctx, v)
			-- wards around the held target (the trap)
			if Cast.Ready(ctx, WARD) and (L.Disabled(v) or L.Rooted(v) or #L.Foes(ctx, 500, v.loc) >= 2 or L.Sloppy(ctx, "wardopen", 0.6, 8))
				and L.Dist(ctx, v) < Cast.Range(ctx, WARD) + 200 then
				return L.O(WARD, "point", "wards on target", 0.8, { loc = v.loc })
			end
			if Cast.Ready(ctx, HEX) and not L.Disabled(v) and Cast.InRange(ctx, HEX, v, 150) then
				return L.O(HEX, "target", "hex focus", 0.8, { target = v.unit })
			end
			-- Shackles as the Hex runs out (strong), or at once on top of it (weak: the hold is wasted)
			if Cast.Ready(ctx, SHACK) and Cast.InRange(ctx, SHACK, v, 200) then
				local ok = till == nil or t >= till - 0.35 - Cast.CastPoint(ctx, SHACK) or L.Sloppy(ctx, "shackstack", 0.7, 3)
				if ok and (not L.Disabled(v) or till ~= nil) then return L.O(SHACK, "target", "shackles", 0.78, { target = v.unit }) end
			end
			if Cast.Ready(ctx, SHOCK) and Cast.InRange(ctx, SHOCK, v, 100) then return L.O(SHOCK, "target", "shock focus", 0.6, { target = v.unit }) end
		end
		return nil
	end
	if sit == "retreat" then
		local v = foes[1]
		if v ~= nil and L.Dist(ctx, v) < 600 and not L.Disabled(v) and Cast.Ready(ctx, HEX) and Cast.InRange(ctx, HEX, v, 0) then
			return L.O(HEX, "target", "hex chaser", 0.88, { target = v.unit, walk = false })
		end
		return nil
	end
	if sit == "lane" and Cast.Ready(ctx, SHOCK) and me.manaPct > L.Est(ctx, "sm", 0.55) and ctx.danger < 0.9 then
		for _, v in ipairs(L.Foes(ctx, Cast.Range(ctx, SHOCK))) do
			return L.O(SHOCK, "target", "shock harass", 0.5, { target = v.unit, walk = false })
		end
	end
	return nil
end

function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.4)        -- 400 range, a big base attack
	return plan
end
return H
