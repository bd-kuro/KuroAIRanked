-- Axe (heroes1). Position: 3.
--
-- Berserker's Call (no target, 315 around Axe, taunt 2.1-3 s, +armor; pierces BKB): the initiation. With a blink: onto
--   the spot that taunts the most heroes (two at least for a strong Axe, a weak one blinks onto one), Blade Mail
--   right after if he has it. Without: when he is already on them. Also the channel interrupt and the save of a
--   team-mate (taunt the heroes on him). Counter Helix (passive) spins while they hit him.
-- Battle Hunger (unit 600-900, pure damage over time, slow when facing away; ends when the target kills something):
--   lane harass on a hero who cannot farm it off, the slow on a runner.
-- Culling Blade (unit 175, pure 275/375/475, a kill resets it and speeds his team): the finish. A strong Axe counts
--   regen and the hits about to land and culls right at the line; a weak one is early (wasted) or late.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_axe"

local CALL, HUNGER, HELIX, CULL = "axe_berserkers_call", "axe_battle_hunger", "axe_counter_helix", "axe_culling_blade"
H.spells = { [CALL] = { manual = true }, [HUNGER] = { manual = true }, [CULL] = { manual = true } }
H.items = { blink = { mode = "init" }, item_blade_mail = { mode = "after_call" } }

local function callR(ctx)
	local r = Cast.Val(ctx, CALL, "radius")
	return r > 0 and r or 315
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local foes = L.Foes(ctx, 1500)
	local r = callR(ctx)
	local t = GameTime()

	-- 0. a queued follow-up: Call right after the blink, Blade Mail right after the Call
	if hm.next ~= nil and t < hm.nextTill and t >= (hm.nextAt or 0) then
		local n = hm.next
		hm.next = nil
		if n == CALL and Cast.Ready(ctx, CALL) and #L.Foes(ctx, r - 10) > 0 then
			if Cast.Ready(ctx, "item_blade_mail") then hm.next, hm.nextTill, hm.nextAt = "item_blade_mail", t + 1.5, t + ctx.P.comboGap end
			return L.O(CALL, "self", "call after blink", 0.92, { instant = true })
		end
		if n == "item_blade_mail" and Cast.Ready(ctx, n) then return L.O(n, "self", "blade mail", 0.85, { instant = true }) end
	end

	-- 1. Culling Blade: the finish
	if Cast.Ready(ctx, CULL) and sit ~= "retreat" then
		local thr = Cast.Val(ctx, CULL, "damage")
		for _, v in ipairs(L.Foes(ctx, Cast.Range(ctx, CULL) + 400)) do
			local hp = L.Hp(v) + (v.hpRegen or 3) * 0.4
			local line = L.Est(ctx, "cull" .. v.pid, thr)
			if L.Sloppy(ctx, "cullearly", 0.5, 4) then line = line * 1.3 end
			if hp <= line then return L.O(CULL, "target", "cull", 0.95, { target = v.unit, walk = true }) end
		end
	end

	-- 2. Call: channels, the save, already on them
	if Cast.Ready(ctx, CALL) then
		local inR = L.Foes(ctx, r - 15)
		for _, v in ipairs(inR) do if L.Channeling(v) then return L.O(CALL, "self", "call channel", 0.9) end end
		if sit == "fight" or sit == "retreat" or sit == "defend" then
			local a = Fight.Save(ctx)
			if a ~= nil and #L.Foes(ctx, r - 15) > 0 and U.dist(a.loc, me.loc) < 600 then return L.O(CALL, "self", "call save", 0.88) end
		end
		if sit == "fight" and (F.shouldFight or F.targetWhy == "kill") and #inR >= 1 then
			if Cast.Ready(ctx, "item_blade_mail") then hm.next, hm.nextTill, hm.nextAt = "item_blade_mail", t + 1.5, t + 0.35 + ctx.P.comboGap end
			return L.O(CALL, "self", "call " .. #inR, 0.85)
		end
		-- 3. blink + Call onto the clump
		local blink = L.Blink(ctx)
		if blink ~= nil and sit == "fight" and (F.shouldFight or F.odds > 0.5) then
			local heroes = L.Foes(ctx, 1200 + r)
			local loc, n = Cast.BestAoE(ctx, heroes, r - 40, 1150)
			local want = (#heroes >= 2 and L.Knows(ctx, "call2", 0.45)) and 2 or 1
			if loc ~= nil and n >= want and U.dist(me.loc, loc) > r then
				hm.next, hm.nextTill, hm.nextAt = CALL, t + 1.0, t + 0.05 + ctx.P.comboGap
				return L.O(blink, "point", "blink call " .. n, 0.9, { loc = loc, instant = true })
			end
		end
	end

	-- 4. Battle Hunger: lane harass, the runner
	if Cast.Ready(ctx, HUNGER) then
		if sit == "lane" and me.manaPct > L.Est(ctx, "bh", 0.45) and ctx.danger < 0.9 then
			for _, v in ipairs(L.Foes(ctx, Cast.Range(ctx, HUNGER))) do
				-- a hero who has no creep of ours to kill near him cannot end it
				if L.CountAt(ctx.creeps.ally, v.loc, 400) <= 1 or not L.Knows(ctx, "bhfarm", 0.4) then
					return L.O(HUNGER, "target", "hunger lane", 0.5, { target = v.unit, walk = false })
				end
			end
		elseif sit == "fight" and F.target ~= nil and F.target.unit ~= nil and L.Dist(ctx, F.target) > me.range + 150 then
			return L.O(HUNGER, "target", "hunger runner", 0.6, { target = F.target.unit })
		end
	end
	return nil
end

-- Lane: a tanky offlaner whose helix spins under creep hits: stands in the wave and trades.
function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.45)
	return plan
end
return H
