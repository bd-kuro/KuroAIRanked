-- Timbersaw (shredder) (heroes_c). Position: 3 (also 2).
--
-- Whirling Death (no target, 325 around, 6-7.5 s cd): 60-240 pure damage (more per tree cut), heroes hit lose 13% of
--   their main stat for 7-13 s. Strong use: on a hero in reach in lane trades and fights, as he lands from a chain
--   next to trees, on camps and waves to farm; weak use: cast in the air with nobody in 325.
-- Timber Chain (point 750-1200, latches the first tree within 90 of its line, pulls him there at 2200-2800/s; 45-225
--   pure damage to enemies within 225 of his path): his mobility. Strong use: escape to a tree away from the enemy and
--   toward safety; the gap-close through the target (a tree behind the hero, so the path cuts him); the trees he picks
--   must exist on the line. Weak use: a chain straight toward the enemy team to run away, or into a tree beside them.
-- Reactive Armor (passive): armour and regen per hit taken; he wants to be hit by many weak attacks, not burst.
-- Chakram (ultimate, point 1200, 200 radius, 8 s cd): a saw that flies out, hits on the way, then stays spinning
--   (50-90 dps, slow) while it drains 10-20 mana a second; Return Chakram pulls it back (hits again). Strong use: on
--   the clump / the held hero / a wave or camp, returned the moment nothing is left in it or mana runs low; weak use:
--   left spinning on nothing (mana burnt) or thrown at a moving lone hero.
-- Flamethrower (shard, no target): 70 dps in a 400 cone in front of him for 8 s. On the target in front.
-- Exposure Therapy (innate): mana from trees he cuts.
-- Combos: chain through the target -> Whirling Death as he lands -> Chakram on the slowed hero.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_shredder"

local WD, CHAIN, ARMOR, FLAME, CHAKRAM, RETURN = "shredder_whirling_death", "shredder_timber_chain", "shredder_reactive_armor",
	"shredder_flamethrower", "shredder_chakram", "shredder_return_chakram"
H.spells = { [WD] = { manual = true }, [CHAIN] = { manual = true }, [FLAME] = { manual = true }, [CHAKRAM] = { manual = true },
	[RETURN] = { manual = true } }
H.items = { bkb = { minHeroes = 2 }, blink = { mode = "init" } }

local function wdR(ctx)
	local r = Cast.Val(ctx, WD, "whirling_radius")
	return r > 0 and r or 325
end

-- trees the bot sees: { loc } nearest first
local function trees(ctx, r)
	local ok, ids = pcall(ctx.bot.GetNearbyTrees, ctx.bot, r)
	local out = {}
	if not ok or type(ids) ~= "table" then return out end
	for i = 1, math.min(#ids, 60) do
		local okL, p = pcall(GetTreeLocation, ids[i])
		if okL and p ~= nil then out[#out + 1] = { id = ids[i], loc = p } end
	end
	return out
end
-- Where a chain thrown at `aim` really latches: the first tree within 90 of the line (or nil)
function H.Latch(ctx, aim, list, range)
	local me = ctx.me.loc
	local endp = U.toward(me, aim, range)
	local best, bf
	for _, tr in ipairs(list) do
		local d, f = L.SegDist(me, endp, tr.loc)
		if d <= 90 and f > 0.05 and f <= 1 then
			if bf == nil or f < bf then best, bf = tr, f end
		end
	end
	return best
end

-- A chain toward safety: a tree that takes him away from the nearest enemy (and toward ctx.safe)
function H.EscapeTree(ctx, from)
	local range = Cast.Range(ctx, CHAIN)
	local list = trees(ctx, range)
	local me = ctx.me.loc
	local best, bs
	for _, tr in ipairs(list) do
		local d = U.dist(me, tr.loc)
		if d >= 450 then
			local latch = H.Latch(ctx, tr.loc, list, d + 20)
			if latch ~= nil then
				local gain = U.dist(latch.loc, from) - U.dist(me, from)
				local toSafe = ctx.safe and (U.dist(me, ctx.safe) - U.dist(latch.loc, ctx.safe)) or 0
				local score = gain + 0.5 * toSafe
				if gain > 300 and (bs == nil or score > bs) then best, bs = latch, score end
			end
		end
	end
	return best
end
-- A chain through the target: a tree behind it whose line passes within 225 of it
function H.ThroughTree(ctx, v)
	local range = Cast.Range(ctx, CHAIN)
	local list = trees(ctx, range)
	local me = ctx.me.loc
	local hitR = Cast.Val(ctx, CHAIN, "radius")
	if hitR <= 0 then hitR = 225 end
	for _, tr in ipairs(list) do
		local latch = H.Latch(ctx, tr.loc, list, U.dist(me, tr.loc) + 20)
		if latch ~= nil and latch.id == tr.id then
			local d, f = L.SegDist(me, tr.loc, v.loc)
			if d <= hitR - 40 and f > 0.3 and f < 1 then return tr end
		end
	end
	return nil
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local t = GameTime()
	local foes = L.Foes(ctx, 1500)
	local go = (sit == "fight" or sit == "gank" or sit == "defend") and (F.shouldFight or F.targetWhy == "kill" or sit == "defend")
	local v = F.target
	if v ~= nil and (not v.live or v.unit == nil) then v = nil end

	-- 0. the chakram out there: return it when nothing is in it, mana is low, or he runs
	local ck = hm.chakram
	if ck ~= nil and Cast.Ready(ctx, RETURN) then
		local r = Cast.Val(ctx, CHAKRAM, "radius")
		if r <= 0 then r = 200 end
		local inIt = #L.Foes(ctx, r + 60, ck.loc) + #L.CreepsAt(ctx, ck.loc, r + 30)
		local idle = t - ck.at > 1.5 and inIt == 0
		if (idle and not L.Sloppy(ctx, "chakramleave", 0.6, 6)) or me.manaPct < 0.12 or sit == "retreat" then
			hm.chakram = nil
			return L.O(RETURN, "self", "return chakram", 0.6, { instant = true })
		end
	elseif ck ~= nil and t - ck.at > 25 then
		hm.chakram = nil
	end

	-- 1. escape: a chain toward safety
	if sit == "retreat" and Cast.Ready(ctx, CHAIN) and #foes > 0 and (me.hpPct < 0.6 or me.lastHitByHero < 1.5) then
		local near = foes[1]
		local tr
		if L.Knows(ctx, "chainout", 0.25) then tr = H.EscapeTree(ctx, near.loc)
		else
			local list = trees(ctx, Cast.Range(ctx, CHAIN))
			tr = list[1]                                       -- the nearest tree, wherever it is
		end
		if tr ~= nil then return L.O(CHAIN, "point", "chain out", 0.9, { loc = tr.loc }) end
	end

	-- 2. Whirling Death: a hero in reach (lane trade, fight), a camp
	if Cast.Ready(ctx, WD) then
		local inR = L.Foes(ctx, wdR(ctx) - 20)
		if #inR > 0 and (go or sit == "retreat") then return L.O(WD, "self", "whirling " .. #inR, 0.8) end
		if #inR > 0 and sit == "lane" and me.manaPct > 0.45 then return L.O(WD, "self", "whirling harass", 0.55) end
		if (sit == "farm" or sit == "push") and #foes == 0 and #L.CreepsAt(ctx, me.loc, wdR(ctx) - 30) >= 3 and me.manaPct > 0.4 then
			return L.O(WD, "self", "whirling farm", 0.35)
		end
		if go and #inR == 0 and #foes > 0 and L.Sloppy(ctx, "wdair", 0.5, 6) then return L.O(WD, "self", "whirling air", 0.4) end
	end

	-- 3. Chakram: clumps, the held / slowed target, waves and camps
	if Cast.Ready(ctx, CHAKRAM) and hm.chakram == nil then
		local range = Cast.Range(ctx, CHAKRAM)
		local r = Cast.Val(ctx, CHAKRAM, "radius")
		if r <= 0 then r = 200 end
		if go and #foes > 0 then
			local loc, n = Cast.BestAoE(ctx, L.Foes(ctx, range + r), r + 40, range)
			local held = v ~= nil and (L.Disabled(v) or L.Rooted(v) or L.Steady(v) > 0.9)
			if loc ~= nil and (n >= 2 or held or L.Sloppy(ctx, "chakramlone", 0.6, 6)) then
				if held and n < 2 then loc = v.loc end
				hm.chakram = { loc = loc, at = t }
				return L.O(CHAKRAM, "point", "chakram " .. n, 0.78, { loc = loc })
			end
		end
		if (sit == "farm" or sit == "push") and #foes == 0 and me.manaPct > 0.5 then
			local cr = L.CreepsAt(ctx, me.loc, range)
			local loc, n = Cast.BestAoE(ctx, cr, r, range)
			if loc ~= nil and n >= 3 then
				hm.chakram = { loc = loc, at = t }
				return L.O(CHAKRAM, "point", "chakram farm", 0.4, { loc = loc })
			end
		end
	end

	-- 4. Chain in: through the target (a strong Timber), or at any tree past it (a weak one)
	if Cast.Ready(ctx, CHAIN) and go and v ~= nil then
		local d = L.Dist(ctx, v)
		if d > 350 and d < Cast.Range(ctx, CHAIN) then
			local tr = H.ThroughTree(ctx, v)
			if tr ~= nil then return L.O(CHAIN, "point", "chain through", 0.8, { loc = tr.loc }) end
		end
	end

	-- 5. Flamethrower (shard): the target in front of him
	if Cast.Ready(ctx, FLAME) and go and v ~= nil and L.Dist(ctx, v) < 380 and U.angleTo(ctx.bot, v.loc) < 30 then
		return L.O(FLAME, "self", "flamethrower", 0.6)
	end
	return nil
end

-- Lane: a strong trading offlaner (Whirling Death, Reactive Armor against right-clicks).
function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.35)
	return plan
end
return H
