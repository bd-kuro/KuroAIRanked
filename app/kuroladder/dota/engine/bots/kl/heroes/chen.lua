-- Chen (heroes_d). Positions: 5, 4.
--
-- Penitence (unit 800, 20-11 s): 60-240 pure, a 12-30% slow for 5-8 s and our heroes attack the target faster.
--   Strong use: on the focus as the fight starts, on the runner. Weak use: on a hero nobody of ours can hit.
-- Holy Persuasion (unit 600, 15 s): takes a neutral (up to 1-4, level limit 3-6) as a controlled unit; on an ally
--   hero (GUESS: the old Test of Faith teleport) it brings him to Chen after 6-3 s. Strong use: the creeps with spells
--   (stuns, auras, heals: centaur, wildkin, mud golem, satyr, troll priest), a fresh army before a fight / a push,
--   pulling a caught ally home to Chen. Weak use: taking whatever creep is near (kobolds), never using their spells.
-- Divine Favor (ally 1200, 20-14 s): heal and armour for 6 s. Strong use: the ally being hit now. Weak use: on full
--   hp allies.
-- Hand of God (ult, global, 150-110 s): heals every ally hero 200-400 at once plus over time. Strong use: when two
--   or more allies (anywhere) are low in a fight, or one is about to die out of his reach. Weak use: after they died.
-- Zealot (innate): an extra creep.
-- Combos: persuaded centaur stomp + wildkin tornado + Penitence on the focus; Hand of God as the fight turns.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local D = require(GetScriptDirectory() .. "/kl/heroes/lib/hlib_heroes_d")
local H = {}
H.name = "npc_dota_hero_chen"

local PEN, PERS, FAVOR, HAND, ZEAL = "chen_penitence", "chen_holy_persuasion", "chen_divine_favor", "chen_hand_of_god", "chen_zealot"
H.spells = { [PEN] = { manual = true }, [PERS] = { manual = true }, [FAVOR] = { manual = true }, [HAND] = { manual = true },
	[ZEAL] = { manual = true } }

-- How much a neutral is worth keeping: spells that disable / heal / auras, then its hp (a weak Chen takes the nearest)
function H.CreepValue(u)
	local v = 0
	for slot = 0, 5 do
		local ok, ab = pcall(u.GetAbilityInSlot, u, slot)
		if ok and ab ~= nil then
			local sp = D.NEUTRAL[ab:GetName()]
			if sp ~= nil and sp.disable then v = v + 3
			elseif sp ~= nil and sp.kind == "heal" then v = v + 2
			elseif sp ~= nil then v = v + 1 end
		end
	end
	local okH, mx = pcall(u.GetMaxHealth, u)
	return v + ((okH and mx or 400) / 1000)
end

local function maxUnits(ctx)
	local n = Cast.Val(ctx, PERS, "max_units")
	return n > 0 and n or 1
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight

	-- 1. Hand of God: two allies low (in sight or as the team knows them), or one about to die
	if Cast.Ready(ctx, HAND) then
		local low, dying = 0, false
		for _, a in pairs(ctx.W.allies or {}) do
			if a.alive and a.unit ~= nil and (a.hpPct or 1) < 0.35 then
				low = low + 1
				local ok, hit = pcall(a.unit.WasRecentlyDamagedByAnyHero, a.unit, 1.5)
				if ok and hit and (a.hpPct or 1) < 0.2 then dying = true end
			end
		end
		for _, a in ipairs(ctx.allies) do if (a.hpPct or 1) < 0.35 then low = low + 1 end end
		if me.hpPct < 0.35 then low = low + 1 end
		if low >= 2 or (dying and L.Knows(ctx, "handglobal", 0.4)) then return L.O(HAND, "self", "hand of god " .. low, 0.9) end
	end

	-- 2. Divine Favor: the ally being hit
	if Cast.Ready(ctx, FAVOR) then
		local a = Fight.Save(ctx) or D.AllyInTrouble(ctx, Cast.Range(ctx, FAVOR), 0.5)
		if a ~= nil and a.unit ~= nil then return L.O(FAVOR, "target", "divine favor", 0.82, { target = a.unit }) end
	end

	local foes = L.Foes(ctx, 1300)
	-- 3. Penitence on the focus / the runner our team can hit
	if Cast.Ready(ctx, PEN) and #foes > 0 and (sit == "fight" or sit == "gank" or sit == "retreat") then
		local v = (sit == "retreat") and foes[1] or F.target
		if v ~= nil and v.unit ~= nil and not L.Immune(v) and Cast.InRange(ctx, PEN, v, 150) then
			local hitters = #L.Allies(ctx, 900, v.loc) + #D.Owned(ctx)
			if sit == "retreat" or hitters > 0 or L.Sloppy(ctx, "penalone", 0.5, 6) then
				return L.O(PEN, "target", sit == "retreat" and "penitence chaser" or "penitence", 0.78, { target = v.unit })
			end
		end
	end

	-- 4. Persuade a better creep while the army is not full (out of fights)
	if Cast.Ready(ctx, PERS) and #foes == 0 and sit ~= "retreat" then
		local have = #D.Owned(ctx, function(u, n) return n:find("neutral", 1, true) ~= nil end)
		if have < maxUnits(ctx) then
			local best, bv
			local lim = Cast.Val(ctx, PERS, "level_req")
			for _, c in ipairs(ctx.creeps.neutral or {}) do
				if U.valid(c) and U.dist(me.loc, c:GetLocation()) <= Cast.Range(ctx, PERS) + 400 then
					local okL, lv = pcall(c.GetLevel, c)
					local ancient = false
					local okA, an = pcall(c.IsAncientCreep, c)
					if okA and an then ancient = true end
					if not ancient and (not okL or type(lv) ~= "number" or lim <= 0 or lv <= lim) then
						local val = L.Knows(ctx, "pickcreep", 0.3) and H.CreepValue(c) or -U.dist(me.loc, c:GetLocation())
						if bv == nil or val > bv then best, bv = c, val end
					end
				end
			end
			if best ~= nil then return L.O(PERS, "target", "persuade", 0.5, { target = best }) end
		end
	end
	if Cast.Ready(ctx, ZEAL) and #D.Owned(ctx) < maxUnits(ctx) + 1 and sit ~= "retreat" then return L.O(ZEAL, "self", "zealot", 0.4) end
	return nil
end

-- Persuaded creeps: their spells first (data-driven: stuns on the focus, heals on hurt allies), then fight / farm
-- with Chen. A weak Chen never uses their spells (they only follow and hit).
function H.Minion(ctx, unit)
	if L.Knows(ctx, "chenmicro", 0.4) and (ctx.sit == "fight" or ctx.sit == "gank" or ctx.sit == "retreat" or ctx.sit == "lane") then
		local o = D.CreepSpell(ctx, unit)
		if o ~= nil then return o end
	end
	return D.Basic(ctx, unit, { key = "chen", need = 0.25, leash = 1400, lane = "hit" })
end

return H
