-- Night Stalker (heroes_a). Positions: 3, 4.
--
-- Void (unit 525: 80-320, a 0.1 s mini-stun, 50% move / attack slow; 1.25 s by day, 1.6-3.4 s by night): the opener of
--   every gank, the channel interrupt, the slow on a runner, the lane kill. Strong use: the first thing on the target
--   as he reaches it (by night), kept for the runner; weak use: on a creep, or as harass that leaves it down for the kill.
-- Crippling Fear (no target, a 350 aura that silences enemies inside it, 3 s by day, 4.5-6 s by night): on when the
--   casters are next to him in a fight or a gank (the silence keeps them from escaping or disabling him).
-- Hunter in the Night (innate): attack and move speed by night. Midnight Feast (passive): heal per hit.
-- Dark Ascension (ult, data name night_stalker_darkness: 30 s of night, flying vision, +50-150 damage): the gank and
--   teamfight steroid. Strong use: by day before a gank / fight (turns his spells to their night values); weak use:
--   pressed on nothing, or by night when the fight is not on.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local A = require(GetScriptDirectory() .. "/kl/heroes/lib/hlib_heroes_a")
local H = {}
H.name = "npc_dota_hero_night_stalker"

local VOID, FEAR, FEAST, DARK = "night_stalker_void", "night_stalker_crippling_fear", "night_stalker_midnight_feast", "night_stalker_darkness"
H.spells = { [VOID] = { manual = true }, [FEAR] = { manual = true }, [DARK] = { manual = true } }
H.items = { bkb = { minHeroes = 2 }, blink = { mode = "init" } }

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1400)
	local go = A.Go(ctx, sit)
	local v = A.Target(ctx)
	local night = A.Night()
	if #foes == 0 then return nil end

	-- 1. Void on a channel
	if Cast.Ready(ctx, VOID) then
		for _, w in ipairs(L.Foes(ctx, Cast.Range(ctx, VOID) + 120)) do
			if L.Channeling(w) and not L.Immune(w) then return L.O(VOID, "target", "void channel", 0.9, { target = w.unit }) end
		end
	end
	-- 2. Dark Ascension: by day before the fight / gank he means to take (in sight of the target)
	if Cast.Ready(ctx, DARK) and go and v ~= nil and L.Dist(ctx, v) < 1200 then
		local want = not night or (#L.Foes(ctx, 1200) >= 2 and L.Knows(ctx, "darknight", 0.5))
		if L.Sloppy(ctx, "darkany", 0.5, 8) then want = true end
		if want then return L.O(DARK, "self", night and "darkness fight" or "darkness day", 0.78) end
	end
	-- 3. Crippling Fear: a hero inside the aura in a fight / gank
	if Cast.Ready(ctx, FEAR) and (go or sit == "retreat") then
		local r = Cast.Val(ctx, FEAR, "radius")
		if r <= 0 then r = 350 end
		local n = #A.Hittable(ctx, r - 40)
		if n >= 1 then return L.O(FEAR, "self", "crippling fear " .. n, 0.72) end
	end
	-- 4. Void: the opener / the runner / the kill
	if Cast.Ready(ctx, VOID) then
		local range = Cast.Range(ctx, VOID) + 120
		for _, w in ipairs(A.Hittable(ctx, range)) do
			if L.Kills(ctx, "void" .. w.pid, Cast.Damage(ctx, VOID, w), w, 0.4) then return L.O(VOID, "target", "void kill", 0.86, { target = w.unit }) end
		end
		if (go or sit == "retreat") then
			local w = v
			if sit == "retreat" then w = L.Foes(ctx, 600)[1] end
			if w ~= nil and not L.Immune(w) and L.Dist(ctx, w) < range then return L.O(VOID, "target", "void", 0.78, { target = w.unit }) end
		end
		if sit == "lane" then
			local w = A.Hittable(ctx, range)[1]
			local ok = w ~= nil and (F.killChance or 0) > 0.4
			if w ~= nil and L.Sloppy(ctx, "voidpoke", 0.6, 6) then ok = true end
			if ok then return L.O(VOID, "target", "void lane", 0.55, { target = w.unit, walk = false }) end
		end
	end
	return nil
end
return H
