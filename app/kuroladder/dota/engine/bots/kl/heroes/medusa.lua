-- Medusa (heroes_d). Positions: 1 (sometimes 2).
--
-- Split Shot (toggle): 4 extra arrows at 50-80% damage. Strong use: on while farming (waves, stacked camps) and in
--   team fights; OFF in the lane (it pushes the wave and draws creep aggro) and for a single-target kill when her
--   procs do not need it. Weak use: on in lane all game (wave pushed to their tower, no last hits for her).
-- Mystic Snake (unit 750, 15-12 s): bounces 3-6 times among enemies in 450, 90-240 magic, steals mana, then
--   returns the mana to her (her Mana Shield is her hp). Strong use: waves and camps for gold and mana, into a
--   clump in fights, harass on a hero standing among his creeps. Weak use: on a lone hero for little, or keeping
--   none of her mana for the shield.
-- Gorgon Grasp (point 625, lands after 0.8 s, 30-15 s): roots 0.8-2 s and pulses damage in 150 (+50 a pulse).
--   Strong use: on a hero standing still / held / walking straight toward her, to stop a runner. Weak use: on a
--   juking hero who steps out in the delay.
-- Mana Shield (innate): 98% of the damage taken comes off her mana (2 damage a mana); her mana is her life.
-- Stone Gaze (ult, 1200, 90 s): enemies facing her are slowed, then turned to stone after 2 s of facing her.
--   Strong use: when they commit onto her (2+ in range) or her team starts the fight; the save when jumped.
--   Weak use: alone vs one hero, or so late that she is already out of mana.
-- Combos: Grasp the held target -> Snake -> Split Shot attacks; Stone Gaze as they jump in.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_medusa"

local SPLIT, SNAKE, GRASP, GAZE = "medusa_split_shot", "medusa_mystic_snake", "medusa_gorgon_grasp", "medusa_stone_gaze"
H.spells = { [SPLIT] = { manual = true }, [SNAKE] = { manual = true }, [GRASP] = { manual = true }, [GAZE] = { manual = true } }
H.items = { bkb = { minHeroes = 3 } }

-- mana is her hp: keep enough for the shield before spending
function H.Reserve(ctx)
	return math.min(ctx.me.maxMana * 0.35, 400)
end
local function spare(ctx, name)
	local ab = Cast.Handle(ctx, name)
	local cost = ab and ab:GetManaCost() or 0
	return ctx.me.mana - cost >= H.Reserve(ctx) * (L.Sloppy(ctx, "nomanareserve", 0.7, 20) and 0 or 1)
end

-- what Split Shot should be now
local function splitWanted(ctx, sit)
	if sit == "lane" then return L.Sloppy(ctx, "splitlane", 0.8, 60) end           -- a weak Medusa leaves it on
	if sit == "farm" or sit == "push" or sit == "defend" then return true end
	if sit == "fight" then return #L.Foes(ctx, 900) >= 2 or (#ctx.creeps.enemy + #(ctx.creeps.neutral or {})) == 0 end
	return nil
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local foes = L.Foes(ctx, 1300)

	-- 1. Stone Gaze: 2+ heroes close on her (they jumped), or 3+ in range in a fight her team takes
	if Cast.Ready(ctx, GAZE) and (sit == "fight" or sit == "retreat") then
		local close = #L.Foes(ctx, 700)
		local inRange = #L.Foes(ctx, Cast.Radius(ctx, GAZE) > 0 and Cast.Radius(ctx, GAZE) - 200 or 1000)
		if close >= 2 or (inRange >= 3 and F.shouldFight) or (close >= 1 and me.manaPct < 0.3 and me.lastHitByHero < 1) then
			return L.O(GAZE, "self", "stone gaze " .. inRange, 0.9)
		end
	end

	-- 2. Split Shot on / off (not more than once in 3 s)
	local want = splitWanted(ctx, sit)
	if want ~= nil and Cast.Ready(ctx, SPLIT) and L.ToggleOn(ctx, SPLIT) ~= want and GameTime() - (hm.splitAt or -99) > 3 then
		hm.splitAt = GameTime()
		return L.O(SPLIT, "toggle", want and "split on" or "split off", 0.4, { instant = true })
	end

	if #foes == 0 then
		if sit == "farm" or sit == "push" then return H.Farm(ctx, nil) end
		return nil
	end

	if sit == "fight" or sit == "gank" or sit == "retreat" then
		-- 3. Gorgon Grasp on a held / still / straight-moving target (or a chaser while running)
		if Cast.Ready(ctx, GRASP) and spare(ctx, GRASP) then
			local v = (sit == "retreat") and foes[1] or F.target
			if v ~= nil and v.unit ~= nil and not L.Immune(v) and L.Dist(ctx, v) <= Cast.Range(ctx, GRASP) + 100 then
				local sure = L.Disabled(v) or L.Rooted(v) or L.Steady(v) > 0.75 or L.Sloppy(ctx, "graspjuke", 0.6, 6)
				if sure then return L.O(GRASP, "point", sit == "retreat" and "grasp chaser" or "grasp", 0.8, { loc = v.loc, target = v, aim = "lead" }) end
			end
		end
		-- 4. Snake into the most heroes (bounces count heroes and creeps among them)
		if Cast.Ready(ctx, SNAKE) and (sit ~= "retreat" or me.manaPct < 0.5) then
			local best, bn
			for _, v in ipairs(L.Foes(ctx, Cast.Range(ctx, SNAKE) + 100)) do
				if not L.Immune(v) then
					local n = #L.Foes(ctx, 450, v.loc)
					if bn == nil or n > bn then best, bn = v, n end
				end
			end
			if best ~= nil and (bn >= 2 or sit == "retreat" or F.targetWhy == "kill" or me.manaPct < 0.6) then
				return L.O(SNAKE, "target", "snake " .. bn, 0.72, { target = best.unit })
			end
		end
		return nil
	end

	-- 5. lane: Snake a hero who stands among his creeps (it bounces between them), mana spare
	if sit == "lane" and Cast.Ready(ctx, SNAKE) and me.manaPct > L.Est(ctx, "snakelane", 0.7) then
		for _, v in ipairs(L.Foes(ctx, Cast.Range(ctx, SNAKE))) do
			local n = L.CountAt(ctx.creeps.enemy, v.loc, 450)
			if n >= 2 and not L.Immune(v) and L.Knows(ctx, "snakeharass", 0.35) then
				return L.O(SNAKE, "target", "snake harass", 0.5, { target = v.unit, walk = false })
			end
		end
	end
	return nil
end

-- Farm: Snake the camp / wave (3+ units) for gold and mana
function H.Farm(ctx, group)
	if not Cast.Ready(ctx, SNAKE) or #L.Foes(ctx, 1300) > 0 then return nil end
	local units = (group and group.units) or ctx.creeps.neutral or {}
	if #units == 0 then units = ctx.creeps.enemy end
	if #units >= 3 and L.Knows(ctx, "snakefarm", 0.25) then
		for _, c in ipairs(units) do
			if U.valid(c) and U.dist(ctx.me.loc, c:GetLocation()) <= Cast.Range(ctx, SNAKE) then
				return L.O(SNAKE, "target", "snake farm " .. #units, 0.35, { target = c })
			end
		end
	end
	return nil
end

return H
