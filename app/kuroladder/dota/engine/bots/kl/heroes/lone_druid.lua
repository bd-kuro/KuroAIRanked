-- Lone Druid (heroes_d). Positions: 1, 2. The Spirit Bear's logic lives here too (H.Bear), used either through
-- H.Minion (if the game gives the bear to MinionThink) or by heroes/lone_druid_bear.lua (if the bear runs the bot
-- script as its own hero, as the old base assumed: GetBot() == the bear, unit name npc_dota_hero_lone_druid_bear).
--
-- Summon Spirit Bear (innate, 120 s): the bear (1500+ hp, strong melee, carries items); it dies -> resummon.
--   Strong use: the bear always out, re-summoned the moment it is up; resummoned next to the Druid as a teleport
--   back. Weak use: the bear left dead / far away.
-- Entangle (point 700, 350 area, 20-17 s): marks enemies; the bear's and Druid's hits then root them (1.2-2.4 s).
--   Strong use: on the focus at the start (the bear roots him), on the runner. Weak use: on creeps.
-- Spirit Link (passive): lifesteal shared both ways, speed. Savage Roar (no target, 350, 29-20 s): fears enemy
--   heroes around him 1.1-2 s. Strong use: when divers land on him, to peel off the bear or an ally, the escape.
--   Weak use: as damage in a fight that he is winning (it sends them away).
-- True Form (ult, 1.9 s transform, 25 s): melee bear form, +500-1500 hp, armour, damage. Strong use: in a fight he
--   is in front of, to tank a dive; weak use: transforming in the middle of their stuns (1.9 s), or to farm.
-- The bear: hits the focus (its hits root with Entangle, Demolish against buildings), stays within 1100 of the
--   Druid (its leash without scepter), Savage Roar (bear) to peel, Return to the Druid when it is lost or low.
--   A weak Lone Druid moves the bear with him and lets it hit whatever is near.
-- Combos: Entangle -> bear on the target (root) -> True Form -> Roar on divers.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local D = require(GetScriptDirectory() .. "/kl/heroes/lib/hlib_heroes_d")
local H = {}
H.name = "npc_dota_hero_lone_druid"

local BEAR, ENT, LINK, ROAR, FORM = "lone_druid_spirit_bear", "lone_druid_entangle", "lone_druid_spirit_link", "lone_druid_savage_roar", "lone_druid_true_form"
local B_RETURN, B_ROAR, B_FETCH = "lone_druid_spirit_bear_return", "lone_druid_savage_roar_bear", "lone_druid_spirit_bear_fetch"
H.spells = { [BEAR] = { manual = true }, [ENT] = { manual = true }, [ROAR] = { manual = true }, [FORM] = { manual = true } }
H.items = { bkb = { minHeroes = 2 } }

-- the Druid's bear (handle) or nil
function H.FindBear(ctx)
	local list = D.OwnedNamed(ctx, "lone_druid_bear")
	return list[1]
end
local function roarR(ctx)
	local r = Cast.Val(ctx, ROAR, "radius")
	return r > 0 and r or 350
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local bear = H.FindBear(ctx)

	-- 1. the bear: summon it when it is not there; resummon to bring it back when it is far and low / lost
	if Cast.Ready(ctx, BEAR) then
		if bear == nil and L.Knows(ctx, "bearup", 0.1) then return L.O(BEAR, "self", "summon bear", 0.7) end
		if bear ~= nil then
			local far = U.dist(bear:GetLocation(), me.loc) > 2500
			if far and (D.HpPct(bear) < 0.3 or sit == "fight") and L.Knows(ctx, "bearrecall", 0.45) then return L.O(BEAR, "self", "resummon bear", 0.75) end
		end
	end
	local foes = L.Foes(ctx, 1300)
	if #foes == 0 then return nil end
	local close = L.Foes(ctx, roarR(ctx) - 40)

	-- 2. Savage Roar: divers on him (or a weak Druid roars in a fight he is winning)
	if Cast.Ready(ctx, ROAR) and #close > 0 then
		local hit = me.lastHitByHero < 1.5 and (me.hpPct < 0.6 or #close >= 2)
		if (sit == "retreat") or (sit == "fight" and hit) or (sit == "fight" and L.Sloppy(ctx, "roarwin", 0.5, 6)) then
			return L.O(ROAR, "self", "savage roar " .. #close, 0.86, { instant = true })
		end
	end

	if sit == "fight" or sit == "gank" then
		local v = F.target
		if v ~= nil and (v.unit == nil or L.Immune(v)) then v = nil end
		-- 3. Entangle the focus as the bear goes in
		if Cast.Ready(ctx, ENT) and v ~= nil and L.Dist(ctx, v) <= Cast.Range(ctx, ENT) + 100 then
			return L.O(ENT, "point", "entangle", 0.78, { loc = v.loc })
		end
		-- 4. True Form when he is the one in front and no stun of theirs is waiting (1.9 s transform)
		if Cast.Ready(ctx, FORM) and F.shouldFight and #L.Foes(ctx, 600) > 0 then
			local safe = true
			for _, w in ipairs(L.Foes(ctx, 700)) do if L.DisableUp(w) and not L.Disabled(w) then safe = false end end
			if safe or L.Sloppy(ctx, "formunsafe", 0.6, 8) or #L.Foes(ctx, 700) == 0 then return L.O(FORM, "self", "true form", 0.76) end
		end
	end
	if sit == "retreat" and Cast.Ready(ctx, ENT) then
		local c = foes[1]
		if c ~= nil and L.Dist(ctx, c) < 700 then return L.O(ENT, "point", "entangle chaser", 0.78, { loc = c.loc }) end
	end
	return nil
end

-- The bear's order. `owner` is the Druid's ctx; `bear` the bear's handle. Leash 1100 from the Druid without scepter.
function H.Bear(ctx, bear)
	local here = D.Loc(bear)
	if here == nil then return nil end
	local me, F, sit = ctx.me, ctx.fight, ctx.sit
	local leash = L.Scepter(ctx) and 1e9 or (Cast.Val(ctx, BEAR, "bear_attack_leash_range") > 0 and Cast.Val(ctx, BEAR, "bear_attack_leash_range") or 1100)
	if not L.Knows(ctx, "bearmicro", 0.3) then
		if U.dist(here, me.loc) > 400 then return D.MO("amove", "bear follows (no micro)", { loc = me.loc }) end
		return nil
	end
	-- lost or low and far: Return to the Druid
	if D.UnitReady(bear, B_RETURN) ~= nil and (U.dist(here, me.loc) > leash + 600 or (D.HpPct(bear) < 0.25 and #L.Foes(ctx, 600, here) > 0))
		and #L.Foes(ctx, 250, here) == 0 then
		return D.MO("cast", "bear return", { ability = B_RETURN, on = "self" })
	end
	local foesNear = L.Foes(ctx, 700, here)
	-- Savage Roar (bear) when heroes jump the Druid or the bear is low among them
	if D.UnitReady(bear, B_ROAR) ~= nil then
		local onDruid = #L.Foes(ctx, 330) > 0 and U.dist(here, me.loc) < 300 and me.hpPct < 0.5
		if onDruid or (#L.Foes(ctx, 330, here) >= 1 and D.HpPct(bear) < 0.3) then return D.MO("cast", "bear roar", { ability = B_ROAR, on = "self" }) end
	end
	if sit == "retreat" then return D.MO("move", "bear with druid", { loc = ctx.safe or me.loc }) end
	if sit == "fight" or sit == "gank" then
		local v = F.target
		if v ~= nil and v.live and v.unit ~= nil and v.loc ~= nil and U.dist(v.loc, me.loc) <= leash then
			if D.UnitReady(bear, B_FETCH) ~= nil and U.dist(here, v.loc) <= 250 and not L.Immune(v) then
				return D.MO("cast", "bear fetch", { ability = B_FETCH, on = "target", target = v.unit })
			end
			return D.MO("attack", "bear on focus", { target = v.unit })
		end
		local w = D.FoeNear(ctx, here, 500)
		if w ~= nil and U.dist(w.loc, me.loc) <= leash then return D.MO("attack", "bear on nearest", { target = w.unit }) end
	end
	-- farm / push: the creeps near the Druid (in leash); lane: the bear takes the last hits the Druid cannot (core)
	return D.Basic(ctx, bear, { key = "bear", need = 0.3, leash = leash, lane = "hit" })
end

function H.Minion(ctx, unit)
	if D.NameOf(unit):find("bear", 1, true) then return H.Bear(ctx, unit) end
	return D.Basic(ctx, unit, { key = "ld" })
end

return H
