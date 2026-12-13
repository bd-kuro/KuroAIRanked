-- Anti-Mage (heroes1). Position: 1.
--
-- Mana Break / Persecutor / Mana Thirst: passive.
-- Blink (point 875-1100, 0.4 s cast point): the farm route between camps and lanes (a strong AM blinks every time it
--   is up on a long walk; a weak one walks), the escape (away from them, toward safety), the chase onto a runner.
-- Counterspell (no target, 1.3 s: reflects targeted spells): when an enemy in range is in the middle of a cast
--   (a player sees the animation) and AM is the likely target; a weak AM is late or does not press it.
-- Mana Void (unit 600, damage = the target's missing mana x 1.0 to it and everyone 400-500 around, mini-stun): the
--   kill, on the target whose missing mana kills it (or the most heroes around it).
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_antimage"

local BLINK, COUNTER, VOID = "antimage_blink", "antimage_counterspell", "antimage_mana_void"
H.spells = { [BLINK] = { manual = true }, [COUNTER] = { manual = true }, [VOID] = { manual = true },
	antimage_counterspell_ally = { manual = true }, antimage_mana_overload = { manual = true } }
H.items = { bkb = { minHeroes = 2 }, item_manta = { mode = "dodge" } }

-- Mana Void damage on `w` when cast on v (missing mana of v)
function H.VoidDmg(ctx, v, w)
	local per = Cast.Val(ctx, VOID, "mana_void_damage_per_mana")
	if per <= 0 then per = 1 end
	local missing = math.max(0, (v.maxMana or 0) - (v.mana or 0))
	return Cast.Resist(w or v, missing * per, "magical")
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1300)

	-- Counterspell: an enemy close by is casting (seen), AM is in its reach
	if Cast.Ready(ctx, COUNTER) and #foes > 0 and L.Knows(ctx, "counter", 0.35) then
		for _, v in ipairs(L.Foes(ctx, 800)) do
			local ok, ab = pcall(v.unit.GetCurrentActiveAbility, v.unit)
			if ok and ab ~= nil and L.Dist(ctx, v) < 750 then return L.O(COUNTER, "self", "counterspell", 0.92, { instant = true }) end
		end
	end

	-- Mana Void: the kill
	if Cast.Ready(ctx, VOID) and sit ~= "retreat" then
		local radius = Cast.Val(ctx, VOID, "mana_void_aoe_radius")
		local best, bk
		for _, v in ipairs(L.Foes(ctx, Cast.Range(ctx, VOID) + 300)) do
			if not L.Immune(v) and v.maxMana ~= nil then
				local kills = 0
				for _, w in ipairs(L.Foes(ctx, radius, v.loc)) do
					if L.Kills(ctx, "mv" .. w.pid, H.VoidDmg(ctx, v, w), w, 0.4) then kills = kills + 1 end
				end
				if kills > 0 and (bk == nil or kills > bk) then best, bk = v, kills end
			end
		end
		if best ~= nil then return L.O(VOID, "target", "mana void " .. bk, 0.9, { target = best.unit }) end
	end

	if not Cast.Ready(ctx, BLINK) then return nil end
	local range = Cast.Range(ctx, BLINK)
	if sit == "retreat" and #foes > 0 and ctx.safe ~= nil then
		return L.O(BLINK, "point", "blink out", 0.9, { loc = U.toward(me.loc, ctx.safe, range - 20), walk = false })
	end
	if sit == "fight" and (F.shouldFight or F.targetWhy == "kill") then
		local v = F.target
		if v ~= nil and v.unit ~= nil and L.Dist(ctx, v) > me.range + 250 and L.Dist(ctx, v) < range + 150 then
			return L.O(BLINK, "point", "blink chase", 0.75, { loc = U.toward(v.loc, me.loc, 100), clamp = true })
		end
		return nil
	end
	-- farm and travel: blink along a long walk (the intent's place), when nothing is near
	local it = ctx.intent
	local dest = it and it.loc
	if dest ~= nil and #foes == 0 and (sit == "farm" or sit == "travel" or sit == "push" or sit == "idle") and L.Dist(ctx, dest) > range
		and L.Knows(ctx, "blinkfarm", 0.25) and ctx.danger < 0.6 then
		return L.O(BLINK, "point", "blink route", 0.35, { loc = U.toward(me.loc, dest, range - 30), walk = false })
	end
	return nil
end
return H
