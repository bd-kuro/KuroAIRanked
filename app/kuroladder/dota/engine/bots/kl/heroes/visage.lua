-- Visage (heroes_d). Positions: 2, 4 (sometimes 1).
--
-- Grave Chill (unit 625, 17-11 s): steals 40-70 attack speed and 12-30% move speed for 5 s. Strong use: on the
--   right-clicker on him or on a runner, the lane trade. Weak use: on a support with no attack to steal.
-- Soul Assumption (unit 1000, 4 s): a bolt of 20 + 70 per charge (charges come from big damage dealt near him,
--   3-6 max). Strong use: at full charges on the hero it kills or the focus; a last hit on a ranged creep early.
--   Weak use: at 0-1 charges on full-hp heroes.
-- Gravekeeper's Cloak (passive): layers that cut damage taken; the familiars give layers back.
-- Silent as the Grave (innate, 45 s): flies invisible for a while with bonus damage after. Strong use: the gank
--   approach and the escape. Weak use: on cooldown when nothing happens.
-- Stone Form (self, scepter / shard GUESS): becomes stone: stuns 375 around after 0.55 s and regenerates.
-- Summon Familiars (ult, 120-100 s): two flying familiars (fast, 180 range attackers). Their Stone Form (11 s) stuns
--   375 around them after 0.55 s and heals them. Strong use: familiars fly onto the target and stone one after the
--   other (a stun chain), they farm a lane / scout / harass, and they stone in front of a running ally. Weak use:
--   the familiars only follow Visage and right-click (no stones), or both stone at the same moment.
-- Combos: Grave Chill -> familiar stone -> second familiar stone as the first ends -> Soul Assumption at full charges.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local D = require(GetScriptDirectory() .. "/kl/heroes/lib/hlib_heroes_d")
local H = {}
H.name = "npc_dota_hero_visage"

local CHILL, SOUL, SELFSTONE, FAMS, GRAVE, FSTONE = "visage_grave_chill", "visage_soul_assumption", "visage_stone_form_self_cast",
	"visage_summon_familiars", "visage_silent_as_the_grave", "visage_summon_familiars_stone_form"
H.spells = { [CHILL] = { manual = true }, [SOUL] = { manual = true }, [SELFSTONE] = { manual = true }, [FAMS] = { manual = true },
	[GRAVE] = { manual = true }, [FSTONE] = { manual = true } }

-- charges of Soul Assumption (the buff's stack count on Visage; GUESS: modifier name)
function H.Charges(ctx)
	local bot = ctx.bot
	local ok, n = pcall(function()
		local i = bot:GetModifierByName("modifier_visage_soul_assumption")
		if i == nil or i < 0 then return 0 end
		return bot:GetModifierStackCount(i)
	end)
	return (ok and type(n) == "number") and n or 0
end
local function soulDmg(ctx, v)
	local base = Cast.Val(ctx, SOUL, "soul_base_damage")
	local per = Cast.Val(ctx, SOUL, "soul_charge_damage")
	return Cast.Resist(v, (base > 0 and base or 20) + (per > 0 and per or 70) * H.Charges(ctx), "magical")
end
local function maxCharges(ctx)
	local n = Cast.Val(ctx, SOUL, "stack_limit")
	return n > 0 and n or 3
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1400)

	-- 1. Familiars whenever they are not out (they are his lane pressure, farm and stuns)
	if Cast.Ready(ctx, FAMS) and #D.OwnedNamed(ctx, "familiar") == 0 then return L.O(FAMS, "self", "summon familiars", 0.6) end

	-- 2. escape: Silent as the Grave, then Stone Form when caught low
	if sit == "retreat" and #L.Foes(ctx, 900) > 0 then
		if Cast.Ready(ctx, GRAVE) then return L.O(GRAVE, "self", "grave out", 0.88, { instant = true }) end
		if Cast.Ready(ctx, SELFSTONE) and me.hpPct < 0.3 and #L.Foes(ctx, 350) > 0 then return L.O(SELFSTONE, "self", "stone self", 0.86) end
		if Cast.Ready(ctx, CHILL) then
			local v = foes[1]
			if v ~= nil and Cast.InRange(ctx, CHILL, v, 0) then return L.O(CHILL, "target", "chill chaser", 0.8, { target = v.unit, walk = false }) end
		end
		return nil
	end
	if #foes == 0 then return nil end

	-- 3. Soul Assumption: the kill, or full charges on the focus (a weak Visage fires it at any charge)
	if Cast.Ready(ctx, SOUL) then
		for _, v in ipairs(L.Foes(ctx, Cast.Range(ctx, SOUL) + 100)) do
			if not L.Immune(v) and L.Kills(ctx, "soul" .. v.pid, soulDmg(ctx, v), v, 0.6) then return L.O(SOUL, "target", "soul kill", 0.88, { target = v.unit }) end
		end
		local v = F.target
		if (sit == "fight" or sit == "lane") and v ~= nil and v.unit ~= nil and not L.Immune(v) and L.Dist(ctx, v) <= Cast.Range(ctx, SOUL)
			and (H.Charges(ctx) >= maxCharges(ctx) or L.Sloppy(ctx, "soulearly", 0.6, 5)) then
			return L.O(SOUL, "target", "soul " .. H.Charges(ctx), 0.72, { target = v.unit })
		end
	end

	if sit == "fight" or sit == "gank" then
		-- 4. Grave Chill on the hardest hitter near him, else the focus
		if Cast.Ready(ctx, CHILL) then
			local best
			for _, v in ipairs(L.Foes(ctx, Cast.Range(ctx, CHILL) + 100)) do
				if not L.Immune(v) and (best == nil or (v.dmg or 0) / (v.aps or 1.6) > (best.dmg or 0) / (best.aps or 1.6)) then best = v end
			end
			if best ~= nil then return L.O(CHILL, "target", "grave chill", 0.75, { target = best.unit }) end
		end
		if Cast.Ready(ctx, SELFSTONE) and #L.Foes(ctx, 330) >= 2 then return L.O(SELFSTONE, "self", "stone self stun", 0.78) end
		return nil
	end

	-- 5. lane: Chill on the hero trading (melee contest) when mana allows
	if sit == "lane" and Cast.Ready(ctx, CHILL) and me.manaPct > L.Est(ctx, "chilllane", 0.6) and ctx.danger < 0.8 and L.Knows(ctx, "chilltrade", 0.3) then
		local v = L.Weakest(L.Foes(ctx, Cast.Range(ctx, CHILL)))
		if v ~= nil and not L.Immune(v) then return L.O(CHILL, "target", "chill lane", 0.5, { target = v.unit, walk = false }) end
	end
	return nil
end

-- Familiars. Shared per Visage: when the last familiar stone lands ends, so the next one chains instead of stacking.
-- In a fight: fly onto the focus and Stone Form when on it and its stun is not running (strong); a weak Visage lets
-- them only hit. Peel: stone on the hero chasing Visage / an ally. Out of fights: farm the nearest creeps or harass
-- the lane hero (the core decides where), come back when low (Stone Form heals them).
function H.Minion(ctx, unit)
	local name = D.NameOf(unit)
	if not name:find("familiar", 1, true) then return D.Basic(ctx, unit, { key = "visage" }) end
	local here = D.Loc(unit)
	if here == nil then return nil end
	local hm = L.Mem(ctx)
	local t = GameTime()
	local stoneR = 375
	local ready = D.UnitReady(unit, FSTONE) ~= nil
	-- low familiar: stone to heal when nothing will kill it in the stone
	if ready and D.HpPct(unit) < 0.3 then
		hm.famStoneTill = t + 0.55 + 1.0
		return D.MO("cast", "familiar stone heal", { ability = FSTONE, on = "self" })
	end
	if (ctx.sit == "fight" or ctx.sit == "gank" or ctx.sit == "retreat") and L.Knows(ctx, "famstone", 0.4) then
		local v = (ctx.sit == "retreat") and L.Foes(ctx, 700)[1] or ctx.fight.target
		if v ~= nil and v.live and v.unit ~= nil and v.loc ~= nil and not L.Immune(v) then
			local chained = (hm.famStoneTill or 0) > t + 0.3
			if ready and U.dist(here, v.loc) <= stoneR - 120 and not chained and not L.Disabled(v) then
				local dur = 1.0
				hm.famStoneTill = t + 0.55 + dur
				return D.MO("cast", "familiar stone", { ability = FSTONE, on = "self" })
			end
			return D.MO("attack", "familiar hits target", { target = v.unit })
		end
	end
	return D.Basic(ctx, unit, { key = "visage", need = 0.2, leash = 2500, lane = "hit" })
end

return H
