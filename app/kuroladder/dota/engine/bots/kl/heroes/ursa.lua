-- Ursa (heroes_a). Positions: 1, 3.
--
-- Earthshock (no target: hops 250 forward, then 385 around: 80-260 and a 16-40% slow for 4 s): the gap-close and the
--   slow that keeps the target in his swipes, camp damage. Strong use: when the hop lands next to the target (facing
--   him) or he is already in the ring; weak use: hopping away from the target, or opening with it from too far.
-- Overpower (self, 3-6 attacks at +400% attack speed): before the hits that matter: the first hits on a hero (Fury
--   Swipes stack fast), a camp, Roshan. Weak use: popped while walking, the attacks spent on a creep or timed out.
-- Fury Swipes (passive): each hit on the same unit adds damage. He keeps hitting one target; switching resets it.
-- Enrage (ult, 4-5 s: 80% damage reduction and 50% status resistance; usable while disabled? No: GUESS it is not
--   castable when stunned, the files only say it is immediate): pressed as the burst lands, or as the stuns come.
--   Weak use: at the first hit, or after he is already low.
-- Maul (innate): his health adds to his attack damage.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local A = require(GetScriptDirectory() .. "/kl/heroes/lib/hlib_heroes_a")
local H = {}
H.name = "npc_dota_hero_ursa"

local SHOCK, OVER, SWIPES, ENRAGE = "ursa_earthshock", "ursa_overpower", "ursa_fury_swipes", "ursa_enrage"
H.spells = { [SHOCK] = { manual = true }, [OVER] = { manual = true }, [ENRAGE] = { manual = true } }
H.items = { bkb = { minHeroes = 2 }, blink = { mode = "init" } }

local function shockR(ctx) local r = Cast.Val(ctx, SHOCK, "shock_radius") return r > 0 and r or 385 end
local function hop(ctx) local h = Cast.Val(ctx, SHOCK, "hop_distance") return h > 0 and h or 250 end
local function overpowered(ctx) return A.Modifier(ctx.bot, "modifier_ursa_overpower") end
-- would the shock (after the hop in the direction he faces) reach loc?
function H.ShockReaches(ctx, loc)
	local d = U.dist(ctx.me.loc, loc)
	if d <= shockR(ctx) - 40 then return true end
	-- the hop goes where he faces: only when he faces the target
	return A.Faces(ctx.bot, loc, 25) and d <= hop(ctx) + shockR(ctx) - 60
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1400)
	local go = A.Go(ctx, sit)
	local v = A.Target(ctx)

	-- 1. Enrage: the burst is on him (heavy hits, many enemies on him), or the stuns are coming in a fight
	if Cast.Ready(ctx, ENRAGE) and #foes > 0 and (sit == "fight" or sit == "retreat") then
		local onMe = #L.Foes(ctx, 700)
		local burst = F.threatToMe ~= nil and F.threatToMe > me.hp * 0.15
		local low = me.hpPct < L.Est(ctx, "enragehp", 0.45) and me.lastHitByHero < 1
		local need = (burst and onMe >= 1) or low or (onMe >= 2 and me.lastHitByHero < 0.6)
		if L.Sloppy(ctx, "enragefirst", 0.6, 6) and onMe >= 1 then need = true end
		if need then return L.O(ENRAGE, "self", "enrage", 0.92) end
	end
	if #foes == 0 then return nil end
	if v == nil or L.Immune(v) then
		if sit == "retreat" and Cast.Ready(ctx, SHOCK) then
			local c = L.Foes(ctx, shockR(ctx) - 40)[1]
			if c ~= nil and not L.Immune(c) then return L.O(SHOCK, "self", "shock chaser", 0.8) end
		end
		return nil
	end
	local d = L.Dist(ctx, v)

	-- 2. Earthshock: gap-close / slow when it lands on the target
	if Cast.Ready(ctx, SHOCK) and (go or sit == "lane" and (F.killChance or 0) > 0.4) then
		local reaches = H.ShockReaches(ctx, v.loc)
		if L.Sloppy(ctx, "shockfar", 0.6, 5) and d < 900 then reaches = true end
		if reaches then return L.O(SHOCK, "self", "earthshock", 0.75) end
	end
	-- 3. Overpower: the target is in reach (or will be within a swing) and he is not already overpowered
	if Cast.Ready(ctx, OVER) and not overpowered(ctx) and (go or (sit == "lane" and (F.killChance or 0) > 0.4)) then
		local reach = me.range + 120
		if L.Sloppy(ctx, "overwalk", 0.6, 5) then reach = 900 end
		if d < reach then return L.O(OVER, "self", "overpower", 0.7) end
	end
	-- 4. retreat: slow the chaser
	if sit == "retreat" and Cast.Ready(ctx, SHOCK) and d < shockR(ctx) - 40 then return L.O(SHOCK, "self", "shock chaser", 0.8) end
	return nil
end

-- camps and Roshan: Overpower on the big camp next to him; Earthshock on three
function H.Farm(ctx, group)
	local me = ctx.me
	local units = group.units or {}
	local near = L.CountAt(units, me.loc, me.range + 150)
	if Cast.Ready(ctx, OVER) and not overpowered(ctx) and near >= 1 and (group.hp or 0) > me.dmg * 6 and L.Knows(ctx, "overfarm", 0.25) then
		return L.O(OVER, "self", "overpower farm", 0.35)
	end
	if Cast.Ready(ctx, SHOCK) and me.manaPct > 0.5 and L.CountAt(units, me.loc, shockR(ctx) - 40) >= 3 then
		return L.O(SHOCK, "self", "shock farm", 0.3)
	end
	return nil
end
return H
