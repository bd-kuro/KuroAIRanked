-- Bane (heroes_d). Positions: 5, 4.
--
-- Enfeeble (unit 700-1000, 22-7 s): 9 s of -55-70% damage dealt (and a small pure damage tick) on one enemy.
--   Strong use: on their right-click core as he jumps in, on the hero trading with his carry in lane. Weak use: on a
--   support nuker (it barely matters) or on whoever is nearest.
-- Brain Sap (unit 625, 17-11 s): 90-300 pure, Bane heals that much. Strong use: the kill, the lane trade, the
--   heal when he is low. Weak use: on creeps or a full-hp tank in the middle of nothing.
-- Nightmare (unit 550-700, allies or enemies, 25-16 s): 3-6 s sleep (the first 1 s invulnerable); damage wakes the
--   sleeper; a hero who attacks the sleeper catches it. Strong use: the second dangerous enemy while the team kills
--   the first (never the focus), a channel, an ally about to die (1 s invulnerable, then asleep and ignored).
--   Weak use: Nightmare on the hero the team is hitting (it wakes at once), on the focus target of the carry.
-- Fiend's Grip (unit 625, channel up to 5 s, 125-95 s): the long disable and drain. Strong use: on their core
--   when nobody near can interrupt him (their stuns used / far), after a blink or from fog. Weak use: on a support
--   or into a hero who has a stun up and stands next to Bane.
-- Combos: blink -> Grip on the core; Nightmare the second hero -> Enfeeble the core -> Brain Sap the kill.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_bane"

local ENF, SAP, NIGHT, GRIP, NEND = "bane_enfeeble", "bane_brain_sap", "bane_nightmare", "bane_fiends_grip", "bane_nightmare_end"
H.spells = { [ENF] = { manual = true }, [SAP] = { manual = true }, [NIGHT] = { manual = true }, [GRIP] = { manual = true },
	[NEND] = { manual = true } }
H.items = { blink = { mode = "init" }, item_glimmer_cape = { mode = "save" } }

local function core(v, ctx) local p = L.PosOf(v, ctx) return (p ~= nil and p <= 3) or (v.dmg or 0) >= 110 end
local function hitter(v) return (v.dmg or 50) / math.max(0.3, v.aps or 1.6) end

-- could anyone near the target stop a channel now (by what the bot knows)?
local function gripSafe(ctx, v)
	for _, w in ipairs(L.Foes(ctx, 900)) do
		if w ~= v and not L.Disabled(w) and L.DisableUp(w) then return false end
	end
	return true                                    -- the gripped hero himself cannot act
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1300)
	if #foes == 0 then return nil end

	-- 1. channels: Nightmare (sleep breaks it)
	if Cast.Ready(ctx, NIGHT) then
		for _, v in ipairs(foes) do
			if L.Channeling(v) and not L.Immune(v) and Cast.InRange(ctx, NIGHT, v, 50) then return L.O(NIGHT, "target", "nightmare channel", 0.9, { target = v.unit }) end
		end
	end

	-- 2. save: Nightmare the ally about to die to right-clicks / a burst (1 s invulnerable, then sleep)
	if Cast.Ready(ctx, NIGHT) and (sit == "fight" or sit == "retreat" or sit == "lane") then
		local a = Fight.Save(ctx)
		if a ~= nil and a.unit ~= nil and a.unit ~= ctx.bot and L.Knows(ctx, "nightsave", 0.55) and Cast.InRange(ctx, NIGHT, a.unit, 50) then
			return L.O(NIGHT, "target", "nightmare save", 0.88, { target = a.unit })
		end
	end

	-- 3. Brain Sap: the kill, or the heal when he is low
	if Cast.Ready(ctx, SAP) then
		for _, v in ipairs(L.Foes(ctx, Cast.Range(ctx, SAP) + 150)) do
			if not L.Immune(v) and L.Kills(ctx, "sap" .. v.pid, Cast.Damage(ctx, SAP, v), v, 0.4) then
				return L.O(SAP, "target", "sap kill", 0.88, { target = v.unit })
			end
		end
		if me.hpPct < 0.4 and (sit == "fight" or sit == "retreat") then
			local v = foes[1]
			if v ~= nil and not L.Immune(v) and Cast.InRange(ctx, SAP, v, 0) then return L.O(SAP, "target", "sap heal", 0.8, { target = v.unit, walk = false }) end
		end
	end

	if sit == "fight" and (F.shouldFight or F.targetWhy == "kill") then
		-- 4. Fiend's Grip on the core, when it is safe to channel (a weak Bane grips whoever is in front)
		if Cast.Ready(ctx, GRIP) then
			local best
			for _, v in ipairs(L.Foes(ctx, Cast.Range(ctx, GRIP) + 300)) do
				if not L.Immune(v) and (core(v, ctx) or L.Sloppy(ctx, "gripany", 0.6, 8)) and (gripSafe(ctx, v) or L.Sloppy(ctx, "gripunsafe", 0.6, 8)) then
					if best == nil or hitter(v) > hitter(best) then best = v end
				end
			end
			if best ~= nil then return L.O(GRIP, "target", "grip", 0.86, { target = best.unit }) end
			local bl = L.Blink(ctx)
			if bl ~= nil and L.Knows(ctx, "blinkgrip", 0.45) then
				for _, v in ipairs(L.Foes(ctx, 1150 + Cast.Range(ctx, GRIP))) do
					if core(v, ctx) and not L.Immune(v) and L.Dist(ctx, v) > Cast.Range(ctx, GRIP) + 100 and gripSafe(ctx, v) then
						return L.O(bl, "point", "blink for grip", 0.85, { loc = U.toward(v.loc, me.loc, 300), clamp = true })
					end
				end
			end
		end
		-- 5. Nightmare the second dangerous hero (never the focus; the weak Bane sleeps the focus)
		if Cast.Ready(ctx, NIGHT) then
			local focus = F.target
			for _, v in ipairs(foes) do
				local other = focus == nil or v.pid ~= focus.pid
				if not L.Immune(v) and not L.Disabled(v) and Cast.InRange(ctx, NIGHT, v, 100) and (other or L.Sloppy(ctx, "nightfocus", 0.6, 6))
					and (#foes >= 2 or not other) then
					return L.O(NIGHT, "target", other and "nightmare second" or "nightmare focus", 0.78, { target = v.unit })
				end
			end
		end
		-- 6. Enfeeble the hardest hitter
		if Cast.Ready(ctx, ENF) then
			local best
			for _, v in ipairs(L.Foes(ctx, Cast.Range(ctx, ENF) + 100)) do
				if not L.Immune(v) and (best == nil or hitter(v) > hitter(best)) then best = v end
			end
			if L.Sloppy(ctx, "enfnearest", 0.6, 8) then best = foes[1] end
			if best ~= nil then return L.O(ENF, "target", "enfeeble", 0.7, { target = best.unit }) end
		end
		if Cast.Ready(ctx, SAP) and F.target ~= nil and F.target.unit ~= nil and Cast.InRange(ctx, SAP, F.target, 100) then
			return L.O(SAP, "target", "sap focus", 0.65, { target = F.target.unit })
		end
		return nil
	end

	-- 7. running: Nightmare the chaser
	if sit == "retreat" and Cast.Ready(ctx, NIGHT) then
		local v = foes[1]
		if v ~= nil and L.Dist(ctx, v) < 600 and not L.Immune(v) and Cast.InRange(ctx, NIGHT, v, 0) then
			return L.O(NIGHT, "target", "nightmare chaser", 0.86, { target = v.unit, walk = false })
		end
		return nil
	end

	-- 8. lane: Enfeeble on the hero trading with our core, Brain Sap trades when mana allows
	if sit == "lane" and ctx.danger < 0.8 then
		if Cast.Ready(ctx, SAP) and me.manaPct > L.Est(ctx, "saplane", 0.6) and L.Knows(ctx, "saptrade", 0.25) then
			local v = L.Weakest(L.Foes(ctx, Cast.Range(ctx, SAP)))
			if v ~= nil and not L.Immune(v) then return L.O(SAP, "target", "sap lane", 0.55, { target = v.unit, walk = false }) end
		end
		if Cast.Ready(ctx, ENF) and me.manaPct > 0.5 then
			for _, v in ipairs(L.Foes(ctx, Cast.Range(ctx, ENF))) do
				if hitter(v) > 45 and v.melee and #L.Allies(ctx, 600, v.loc) > 0 then
					return L.O(ENF, "target", "enfeeble lane", 0.5, { target = v.unit, walk = false })
				end
			end
		end
	end
	return nil
end

return H
