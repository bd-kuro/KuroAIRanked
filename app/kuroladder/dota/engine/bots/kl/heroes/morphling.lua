-- Morphling (heroes_b). Positions: 1, 2.
--
-- Waveform (point 700-925, he travels with the wave at 1250, cast point 0.25): magic damage to everything on the line.
--   Strong use: the escape (over cliffs / away from the chaser), the gap closer onto a kill, the line through a wave
--   or camp. Weak use: waveforming into their team for one hit, or burning it so there is no escape left.
-- Adaptive Strike (Agility) (unit 600-825): magic damage that grows with his agility over strength, a knockback and a
--   stun that grows with strength over agility (0.5 -> 1.4-2.6 s). Strong use: the finish when he is agility-heavy, the
--   stun on a channel or a held target when he is strength-heavy; weak use: as a stun at full agility (0.5 s).
-- Attribute Shift (two toggles, Agility / Strength): moves points between the two every tick. Strong use: shift to
--   strength when the damage starts (more hp, it saves him), back to agility to fight and farm; weak use: forgets and
--   dies with points in agility, or sits in strength while farming.
-- Morph (Replicate, ult): an illusion of a hero he can swap into. Not handled here (manual, never cast): the swap
--   needs the replicate's position, which the engine does not track (GUESS: left to the person / a later pass).
-- Ebb and Flow (innate): his stats swell.
-- Combos: Waveform in -> Adaptive Strike (agility) for the finish; Strength shift -> Waveform out.
-- Roles: pos 1 farms with Waveform and fights with the shift; pos 2 the same with more ganks.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_morphling"

local WAVE, STRIKE, AGI, STR, REPL, SWAP = "morphling_waveform", "morphling_adaptive_strike_agi", "morphling_morph_agi",
	"morphling_morph_str", "morphling_replicate", "morphling_morph_replicate"
H.spells = { [WAVE] = { manual = true }, [STRIKE] = { manual = true }, [AGI] = { manual = true }, [STR] = { manual = true },
	[REPL] = { manual = true }, [SWAP] = { manual = true } }
H.items = { bkb = { minHeroes = 2 }, item_manta = { mode = "dodge" } }

-- agility / strength as the hero has them (what the player sees on his stat panel)
local function stats(ctx)
	local bot = ctx.bot
	local okA, a = pcall(bot.GetAttributeValue, bot, ATTRIBUTE_AGILITY)
	local okS, s = pcall(bot.GetAttributeValue, bot, ATTRIBUTE_STRENGTH)
	a = (okA and type(a) == "number") and a or 30
	s = (okS and type(s) == "number") and s or 30
	return a, s
end
H.Stats = stats
-- Adaptive Strike: damage and stun at this split (linear between the min and max multipliers by the agility share)
function H.Strike(ctx, v)
	local a, s = stats(ctx)
	local f = U.clamp((a - 0.5 * s) / math.max(1, 1.0 * s), 0, 1)        -- GUESS: agility past 1.5x strength = full damage
	local dmg = Cast.Val(ctx, STRIKE, "damage_base") + a * (Cast.Val(ctx, STRIKE, "damage_min") + (Cast.Val(ctx, STRIKE, "damage_max") - Cast.Val(ctx, STRIKE, "damage_min")) * f)
	local g = U.clamp((s - 0.5 * a) / math.max(1, 1.0 * a), 0, 1)
	local stun = Cast.Val(ctx, STRIKE, "stun_min") + (Cast.Val(ctx, STRIKE, "stun_max") - Cast.Val(ctx, STRIKE, "stun_min")) * g
	return Cast.Resist(v, dmg, "magical"), stun
end

-- the toggle he wants on now: "str" (hurt and hit), "agi" (fight / farm healthy), nil (leave it)
function H.ShiftWant(ctx, sit)
	local me = ctx.me
	local hurt = me.hpPct < L.Est(ctx, "shiftline", 0.4) and (me.lastHitByHero < 3 or sit == "retreat")
	if hurt then
		if not L.Knows(ctx, "shiftstr", 0.35) then return nil end
		return "str"
	end
	if me.hpPct > 0.75 and (sit == "farm" or sit == "fight" or sit == "lane" or sit == "push") then return "agi" end
	return nil
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1500)

	-- 1. Attribute Shift (no cast time: it never takes a frame from a spell)
	local want = H.ShiftWant(ctx, sit)
	local strOn, agiOn = L.ToggleOn(ctx, STR), L.ToggleOn(ctx, AGI)
	if want == "str" and not strOn and Cast.Ready(ctx, STR) then return L.O(STR, "toggle", "shift str", 0.9, { instant = true }) end
	if want == "agi" and strOn and Cast.Ready(ctx, STR) then return L.O(STR, "toggle", "stop str", 0.5, { instant = true }) end

	-- 2. Waveform out, away from the chaser toward safety
	if sit == "retreat" and Cast.Ready(ctx, WAVE) and #L.Foes(ctx, 900) > 0 and (me.lastHitByHero < 3 or ctx.danger > 0.6) and ctx.safe ~= nil then
		return L.O(WAVE, "point", "wave out", 0.9, { loc = U.toward(me.loc, ctx.safe, Cast.Range(ctx, WAVE)), instant = true })
	end

	-- 3. channels: Adaptive Strike stun
	for _, v in ipairs(L.Foes(ctx, Cast.Range(ctx, STRIKE) + 100)) do
		if L.Channeling(v) and Cast.Ready(ctx, STRIKE) and not L.Immune(v) then
			return L.O(STRIKE, "target", "strike channel", 0.9, { target = v })
		end
	end

	if sit == "fight" or sit == "gank" or (sit == "lane" and F.shouldFight) then
		local v = F.target
		if v ~= nil and v.live and v.unit ~= nil and v.loc ~= nil and not L.Immune(v) then
			local d = L.Dist(ctx, v)
			local dmg = H.Strike(ctx, v)
			-- 4. the finish: Strike (and Waveform) when the damage kills
			if Cast.Ready(ctx, STRIKE) and d <= Cast.Range(ctx, STRIKE) + 150 then
				local burst = dmg + (Cast.Ready(ctx, WAVE) and Cast.Damage(ctx, WAVE, v) or 0)
				if L.Kills(ctx, "strike" .. v.pid, dmg, v, 0.5) or (F.shouldFight and L.Kills(ctx, "strike2" .. v.pid, burst + L.Dps(ctx, v) * 2, v, 1)) then
					return L.O(STRIKE, "target", "adaptive strike", 0.82, { target = v })
				end
			end
			-- 5. Waveform in onto the kill (not into their team)
			if Cast.Ready(ctx, WAVE) and F.shouldFight and d > me.range + 150 and d <= Cast.Range(ctx, WAVE) + 100 then
				local theirs = #L.Foes(ctx, 800, v.loc)
				if theirs <= 2 or L.Sloppy(ctx, "wavein", 0.6, 8) then
					return L.O(WAVE, "point", "wave in", 0.75, { loc = U.toward(me.loc, v.loc, math.max(100, d - me.range + 50)), clamp = true })
				end
			end
		end
	end

	-- 6. farm: Waveform through a line of creeps
	if (sit == "farm" or sit == "push") and #foes == 0 then
		local o = H.Farm(ctx, nil)
		if o ~= nil then return o end
	end
	-- 7. healthy: points back into agility (nothing else to cast this frame)
	if want == "agi" and not agiOn and not strOn and Cast.Ready(ctx, AGI) and L.Knows(ctx, "shiftagi", 0.3) then
		local a, s = stats(ctx)
		if s > 25 then return L.O(AGI, "toggle", "shift agi", 0.4, { instant = true }) end
	end
	return nil
end

function H.Farm(ctx, group)
	if not Cast.Ready(ctx, WAVE) or ctx.me.manaPct < 0.5 or #L.Foes(ctx, 1300) > 0 then return nil end
	local units = {}
	for _, c in ipairs(ctx.creeps.enemy) do if U.valid(c) then units[#units + 1] = c end end
	for _, c in ipairs(ctx.creeps.neutral or {}) do if U.valid(c) then units[#units + 1] = c end end
	local loc, n = Cast.BestLine(ctx, units, 100, Cast.Range(ctx, WAVE))
	if loc ~= nil and n >= 3 and L.Knows(ctx, "wavefarm", 0.35) then return L.O(WAVE, "point", "wave farm " .. n, 0.35, { loc = loc }) end
	return nil
end
return H
