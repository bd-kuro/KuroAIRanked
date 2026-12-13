-- Winter Wyvern (heroes_b). Positions: 5, 4.
--
-- Arctic Burn (no target): 7-10 s of flying, +250-325 attack range, and her hits burn a % of max hp and slow. Strong
--   use: a fight where she hits from far behind, lane harass, flying over trees to escape. Weak use: popped and then
--   walking around without attacking.
-- Splinter Blast (unit 1150, ally or enemy, cast point 0.3): the projectile hits the target and splinters to every
--   enemy within 500 of it (the target itself is left unaffected, per the 7.42 tooltip). Strong use: on a
--   creep (or a team-mate) next to the enemy heroes, so the splinters hit them; weak use: on the lone hero himself.
-- Cold Embrace (ally 850-1000): a team-mate frozen, healed and immune to physical damage for 4 s. Strong use: the save
--   from right-clickers; weak use: against a magic burst (it does not stop magic) or on a full-hp ally.
-- Winter's Curse (ult, unit 800, 525): the target is frozen and every enemy near it is forced to attack it (the frozen
--   one and the cursed ones take damage only from her, so her team cannot burst them meanwhile: it buys time / splits). Strong use: on the enemy in the middle of his team (they hit him), or on the one diving her team-mate;
--   weak use: on a hero standing alone (only a stun).
-- Eldwurm's Edda (innate). Combos: Curse -> Splinter on the clump; Arctic Burn -> long hits; Embrace the target of a dive.
-- Roles: pos 5 / 4 save with Embrace and win fights with Curse.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_winter_wyvern"

local BURN, SPLINTER, EMBRACE, CURSE = "winter_wyvern_arctic_burn", "winter_wyvern_splinter_blast", "winter_wyvern_cold_embrace",
	"winter_wyvern_winters_curse"
H.spells = { [BURN] = { manual = true }, [SPLINTER] = { manual = true }, [EMBRACE] = { manual = true }, [CURSE] = { manual = true } }
H.items = { item_glimmer_cape = { mode = "save" }, item_force_staff = { mode = "save" } }

local function rightClicker(v)
	local hd = L.HeroData[v.name or ""]
	return hd ~= nil and hd.attr ~= "int"
end

-- The unit to Splinter so the most enemy heroes are within the split radius of it (the target itself not counted):
-- unit (handle), heroes hit
function H.SplinterTarget(ctx)
	local r = Cast.Val(ctx, SPLINTER, "split_radius")
	if r <= 0 then r = 500 end
	r = r - 40
	local range = Cast.Range(ctx, SPLINTER)
	local heroes = L.Foes(ctx, range + r)
	if #heroes == 0 then return nil, 0 end
	local cands = {}
	for _, v in ipairs(heroes) do if L.Dist(ctx, v) <= range then cands[#cands + 1] = v.unit end end
	for _, c in ipairs(ctx.creeps.enemy) do if U.valid(c) and U.dist(ctx.me.loc, c:GetLocation()) <= range then cands[#cands + 1] = c end end
	for _, a in ipairs(L.Allies(ctx, range)) do cands[#cands + 1] = a.unit end
	local best, bn = nil, 0
	for _, u in ipairs(cands) do
		local p = u:GetLocation()
		local n = 0
		for _, v in ipairs(heroes) do
			if v.unit ~= u and not L.Immune(v) and U.dist(v.loc, p) <= r then n = n + 1 end
		end
		if n > bn then best, bn = u, n end
	end
	return best, bn
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1500)

	-- 1. the save: Cold Embrace on a team-mate under right-clicks; Curse the diver
	local a = Fight.Save(ctx)
	if a ~= nil then
		local hitters, diver = 0, nil
		for _, v in ipairs(L.Foes(ctx, 600, a.loc)) do
			if rightClicker(v) then hitters = hitters + 1 diver = diver or v end
		end
		if Cast.Ready(ctx, EMBRACE) and U.dist(a.loc, me.loc) <= Cast.Range(ctx, EMBRACE) + 100 and (hitters >= 1 or L.Sloppy(ctx, "embracemagic", 0.6, 6)) then
			return L.O(EMBRACE, "target", "embrace save", 0.9, { target = a.unit })
		end
		if Cast.Ready(ctx, CURSE) and diver ~= nil and L.Dist(ctx, diver) <= Cast.Range(ctx, CURSE) and #L.Foes(ctx, 525, diver.loc) >= 2
			and L.Knows(ctx, "cursesave", 0.45) then
			return L.O(CURSE, "target", "curse the diver", 0.9, { target = diver })
		end
	end
	if Cast.Ready(ctx, EMBRACE) and (sit == "retreat" or sit == "fight") and me.hpPct < 0.3 and me.lastHitByHero < 1 then
		local near = L.Foes(ctx, 600)
		if near[1] ~= nil and rightClicker(near[1]) then return L.O(EMBRACE, "target", "embrace self", 0.88, { target = ctx.bot, instant = true }) end
	end

	-- 2. Winter's Curse: the enemy with the most team-mates around him
	if Cast.Ready(ctx, CURSE) and (sit == "fight" or sit == "gank") and F.shouldFight then
		local r = Cast.Val(ctx, CURSE, "radius")
		if r <= 0 then r = 525 end
		local best, bn
		for _, v in ipairs(L.Foes(ctx, Cast.Range(ctx, CURSE) + 100)) do
			local n = #L.Foes(ctx, r - 60, v.loc) - 1
			if bn == nil or n > bn then best, bn = v, n end
		end
		if best ~= nil and (bn >= 1 or L.Sloppy(ctx, "curselone", 0.6, 8)) then
			return L.O(CURSE, "target", "curse " .. bn, 0.88, { target = best })
		end
	end

	-- 3. Splinter Blast through a unit next to them
	if Cast.Ready(ctx, SPLINTER) and #foes > 0 and (sit == "fight" or sit == "gank" or sit == "retreat"
		or (sit == "lane" and me.manaPct > L.Est(ctx, "splinterlane", 0.6))) then
		local u, n = H.SplinterTarget(ctx)
		if u ~= nil and n >= 1 then return L.O(SPLINTER, "target", "splinter " .. n, 0.75, { target = u, walk = sit ~= "lane" }) end
		if L.Sloppy(ctx, "splinterdirect", 0.8, 6) and foes[1] ~= nil and L.Dist(ctx, foes[1]) <= Cast.Range(ctx, SPLINTER) then
			return L.O(SPLINTER, "target", "splinter direct", 0.6, { target = foes[1] })
		end
	end

	-- 4. Arctic Burn: hit from far behind in a fight / lane; fly out
	if Cast.Ready(ctx, BURN) then
		local reach = me.range + Cast.Val(ctx, BURN, "attack_range_bonus")
		if sit == "fight" and F.shouldFight and #L.Foes(ctx, reach) > 0 then return L.O(BURN, "self", "arctic burn", 0.65, { instant = true }) end
		if sit == "retreat" and me.lastHitByHero < 2 and #L.Foes(ctx, 700) > 0 then return L.O(BURN, "self", "burn out", 0.85, { instant = true }) end
	end
	return nil
end

-- Lane: a ranged support who harasses with right-clicks.
function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.35)
	return plan
end
return H
