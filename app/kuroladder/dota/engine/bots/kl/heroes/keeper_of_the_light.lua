-- Keeper of the Light (heroes_c). Position: 4 / 5 (also 2).
--
-- Illuminate (point 1800, channel up to 3 s, 13 s cd): a wave 400 wide that travels 1550 and deals up to 185-500 by
--   how long it was charged. Strong use: a full charge on a wave and the hero behind it (lane, push, defence), in a
--   fight from where nobody reaches him, released early when a hero comes for him; weak use: channelled with an
--   enemy next to him (stunned, nothing), or released at once for a fraction of the damage.
-- Blinding Light (point 500-725, 425-500 radius, 15-24 s cd): knocks enemies back 175 and makes them miss 45% for
--   4 s. Strong use: knocks the diver off a team-mate, blinds the right-clickers in a fight, the escape (knocks the
--   chaser away); weak use: knocks a held enemy out of his own team's reach.
-- Chakra Magic (ally unit 900, 11-20 s cd, no mana): 105-300 mana and a cooldown cut to a team-mate (or himself).
--   Strong use: on the core who is out of mana, on himself when he is dry, every cooldown; weak use: left unused.
-- Radiant Bind (7.42, unit 750; shown only with its facet / upgrade): slow and magic resistance cut on the target.
-- Will-O-Wisp (scepter, point 800): a wisp that makes enemies in 725 walk to it. On a clump.
-- Spirit Form (ultimate, 75-85 s cd, 40-50 s): cast range and speed; Illuminate heals allies. As a fight starts.
-- Bright Speed (innate passive).
-- Combos: Spirit Form -> Illuminate from range; Blinding Light knocks a hero into his team's stuns.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_keeper_of_the_light"

local ILLUM, BLIND, CHAKRA, BIND, WISP, FORM, ILLEND = "keeper_of_the_light_illuminate", "keeper_of_the_light_blinding_light",
	"keeper_of_the_light_chakra_magic", "keeper_of_the_light_radiant_bind", "keeper_of_the_light_will_o_wisp",
	"keeper_of_the_light_spirit_form", "keeper_of_the_light_illuminate_end"
H.spells = { [ILLUM] = { manual = true }, [BLIND] = { manual = true }, [CHAKRA] = { manual = true }, [BIND] = { manual = true },
	[WISP] = { manual = true }, [FORM] = { manual = true }, [ILLEND] = { manual = true } }
H.items = { item_force_staff = { mode = "save" }, item_glimmer_cape = { mode = "save" } }

-- how long he can channel here before a hero reaches him (seconds, capped at 3)
local function channelTime(ctx)
	local tmax = 3
	for _, v in ipairs(L.Foes(ctx, 1600)) do
		local reach = math.max(v.range or 150, 450)
		local tt = (L.Dist(ctx, v) - reach) / math.max(200, v.ms or 300)
		if tt < tmax then tmax = tt end
	end
	return tmax
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1600)
	local go = (sit == "fight" or sit == "gank" or sit == "defend") and (F.shouldFight or F.targetWhy == "kill" or sit == "defend")
	local v = F.target
	if v ~= nil and (not v.live or v.unit == nil) then v = nil end

	-- 1. Blinding Light: the diver off a team-mate / off him, the right-clickers in a fight
	if Cast.Ready(ctx, BLIND) and #foes > 0 then
		local range = Cast.Range(ctx, BLIND)
		local r = Cast.Radius(ctx, BLIND)
		if r <= 0 then r = 450 end
		local a = Fight.Save(ctx)
		if a ~= nil and a.loc ~= nil then
			local on = L.Foes(ctx, 350, a.loc)
			if on[1] ~= nil and L.Dist(ctx, on[1]) <= range + r - 100 then
				-- centre it past the diver so he is knocked away from the team-mate
				local loc = U.toward(on[1].loc, a.loc, -150)
				return L.O(BLIND, "point", "blind peel", 0.9, { loc = loc, clamp = true })
			end
		end
		if sit == "retreat" and L.Dist(ctx, foes[1]) < 400 then
			return L.O(BLIND, "point", "blind out", 0.85, { loc = U.toward(foes[1].loc, me.loc, -100), clamp = true })
		end
		if go then
			local loc, n = Cast.BestAoE(ctx, L.Foes(ctx, range + r), r - 60, range)
			if loc ~= nil and n >= 2 then return L.O(BLIND, "point", "blind " .. n, 0.65, { loc = loc }) end
		end
	end

	-- 2. Spirit Form as the fight starts
	if Cast.Ready(ctx, FORM) and go and #foes > 0 then return L.O(FORM, "self", "spirit form", 0.7) end

	-- 3. Will-O-Wisp (scepter) on a clump
	if Cast.Ready(ctx, WISP) and go then
		local r = Cast.Val(ctx, WISP, "radius")
		if r <= 0 then r = 725 end
		local loc, n = Cast.BestAoE(ctx, foes, r - 150, Cast.Range(ctx, WISP))
		if loc ~= nil and n >= 2 then return L.O(WISP, "point", "wisp " .. n, 0.8, { loc = loc }) end
	end

	-- 4. Radiant Bind on the fight target
	if Cast.Ready(ctx, BIND) and go and v ~= nil and L.Dist(ctx, v) <= Cast.Range(ctx, BIND) + 50 then
		return L.O(BIND, "target", "bind", 0.6, { target = v.unit })
	end

	-- 5. Chakra Magic: the dry team-mate (cores first), himself
	if Cast.Ready(ctx, CHAKRA) and not L.Sloppy(ctx, "chakraforget", 0.5, 20) then
		local best, bv
		for _, a in ipairs(L.Allies(ctx, Cast.Range(ctx, CHAKRA) + 100)) do
			local missing = (1 - (a.manaPct or 1))
			local val = missing * ((a.pos or 3) <= 3 and 1.5 or 1)
			if missing > 0.3 and (bv == nil or val > bv) then best, bv = a, val end
		end
		if best ~= nil then return L.O(CHAKRA, "target", "chakra " .. (best.name or "?"), 0.5, { target = best.unit }) end
		if me.manaPct < 0.6 then return L.O(CHAKRA, "target", "chakra self", 0.45, { target = ctx.bot }) end
	end

	-- 6. Illuminate: charged as long as nobody reaches him; waves and fights
	if Cast.Ready(ctx, ILLUM) then
		local range = math.min(Cast.Range(ctx, ILLUM), 1500)
		local w = Cast.Radius(ctx, ILLUM)
		if w <= 0 then w = 400 end
		local hold = channelTime(ctx)
		if L.Sloppy(ctx, "illumopen", 0.6, 6) then hold = math.max(hold, 2.5) end
		if L.Sloppy(ctx, "illumshort", 0.5, 6) then hold = 0.3 end
		if hold >= 1.0 then
			local loc, n
			if go or sit == "lane" or sit == "defend" then
				local heroes = L.Foes(ctx, range)
				loc, n = Cast.BestLine(ctx, heroes, w * 0.5, range)
				if loc ~= nil and n >= 1 and (go or me.manaPct > 0.5) then
					return L.O(ILLUM, "point", string.format("illuminate %d %.1f", n, hold), 0.65, { loc = loc, hold = math.min(3, hold) })
				end
			end
			if sit == "push" or sit == "defend" or sit == "farm" or (sit == "lane" and me.manaPct > 0.6) then
				loc, n = Cast.BestLine(ctx, L.CreepsAt(ctx, me.loc, range), w * 0.5, range)
				if loc ~= nil and n >= 4 then
					return L.O(ILLUM, "point", string.format("illuminate wave %d", n), 0.4, { loc = loc, hold = math.min(3, hold), walk = false })
				end
			end
		end
	end
	return nil
end
return H
