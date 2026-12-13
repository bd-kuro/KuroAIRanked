-- Grimstroke (heroes_a). Positions: 4, 5 (sometimes 2).
--
-- Stroke of Fate (point 1400, a line that widens 120 -> 160, more damage per unit it passed, slow 1.75 s): the lane's
--   harass when the line goes through his creeps into the hero (each creep adds damage), the fight slow on two heroes in
--   a line, the wave clear in a push. Strong use: through creeps onto the hero, onto two heroes, led; weak use: straight
--   at a lone hero who steps aside, or into creeps only with the mana the fight needs.
-- Phantom's Embrace (unit 900, a creature runs to the target and latches: silence 5 s, then pops for 120-360): the
--   silence on the caster / initiator before he casts, the kill on a low hero. The latched ink is killed by 2-3 hits,
--   so a strong Grimstroke sends it at a hero whose allies are not standing on him; a weak one sends it into a group.
-- Ink Swell (ally 650-800, 3 s buff: move speed, damage to enemies around, then a stun that grows with time near them):
--   put on the melee ally who walks into them (or himself when he is the one closest), a save that turns into a stun
--   on the divers. Weak use: on an ally far from any enemy (no stun).
-- Soul Bind (ult, hero 800, chains the target to the nearest hero within 600 for 6-8 s: spells on one hit both): only
--   when a second hero is close, then Embrace / Stroke on one of them. A weak Grimstroke binds a lone hero.
-- Dark Portrait (scepter, hero): an illusion of the core: cast on the right-clicker with the most damage.
-- Combos: Soul Bind -> Phantom's Embrace -> Stroke of Fate.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local A = require(GetScriptDirectory() .. "/kl/heroes/lib/hlib_heroes_a")
local H = {}
H.name = "npc_dota_hero_grimstroke"

local STROKE, EMBRACE, SWELL, PORTRAIT, BIND, INKOVER = "grimstroke_dark_artistry", "grimstroke_ink_creature", "grimstroke_spirit_walk",
	"grimstroke_dark_portrait", "grimstroke_soul_chain", "grimstroke_ink_over"
H.spells = { [STROKE] = { manual = true, aim = "line" }, [EMBRACE] = { manual = true }, [SWELL] = { manual = true }, [PORTRAIT] = { manual = true },
	[BIND] = { manual = true }, [INKOVER] = { manual = true } }
H.items = { item_glimmer_cape = { mode = "save" }, item_force_staff = { mode = "save" } }

-- heroes and creeps along a stroke at v (from the bot, full length)
function H.StrokeHits(ctx, v)
	local len = Cast.Range(ctx, STROKE)
	if len <= 0 then len = 1400 end
	local endp = U.toward(ctx.me.loc, v.loc, len)
	local w = 140
	local heroes, creeps = 0, 0
	for _, f in ipairs(A.Hittable(ctx, len + 100)) do
		if L.SegDist(ctx.me.loc, endp, f.loc) <= w + 24 then heroes = heroes + 1 end
	end
	for _, c in ipairs(ctx.creeps.enemy) do
		if U.valid(c) and L.SegDist(ctx.me.loc, endp, c:GetLocation()) <= w + 24 then creeps = creeps + 1 end
	end
	return heroes, creeps
end

-- is the other hero for Soul Bind there (another live enemy hero within 600 of v)?
local function bindPartner(ctx, v)
	local r = Cast.Val(ctx, BIND, "chain_latch_radius")
	if r <= 0 then r = 600 end
	for _, w in ipairs(L.Foes(ctx, r, v.loc)) do if w.pid ~= v.pid then return w end end
	return nil
end

-- the ally for Ink Swell: the one walking into them (enemies within the stun radius), melee and core first
local function swellAlly(ctx)
	local r = Cast.Val(ctx, SWELL, "radius")
	if r <= 0 then r = 375 end
	local range = Cast.Range(ctx, SWELL) + 100
	local best, bv
	for _, a in ipairs(L.Allies(ctx, range)) do
		local n = #A.Hittable(ctx, r + 150, a.loc)
		if n > 0 then
			local val = n + ((a.pos or 5) <= 3 and 0.5 or 0) + (1 - (a.hpPct or 1))
			if bv == nil or val > bv then best, bv = a, val end
		end
	end
	return best
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1500)
	local go = A.Go(ctx, sit)
	local v = A.Target(ctx)
	local m = L.Mem(ctx)
	local t = GameTime()
	if #foes == 0 then return nil end

	-- 1. Embrace on a channel (the silence stops it when it latches)
	if Cast.Ready(ctx, EMBRACE) then
		for _, w in ipairs(L.Foes(ctx, Cast.Range(ctx, EMBRACE) + 100)) do
			if L.Channeling(w) and not L.Immune(w) then return L.O(EMBRACE, "target", "embrace channel", 0.88, { target = w.unit }) end
		end
	end

	-- 2. Ink Swell as a save on the ally being hit (the stun goes off on the divers)
	if Cast.Ready(ctx, SWELL) and (sit == "fight" or sit == "retreat" or sit == "lane") then
		local a = Fight.Save(ctx)
		if a ~= nil and a.unit ~= nil and L.Dist(ctx, a) < Cast.Range(ctx, SWELL) + 100 and #A.Hittable(ctx, 450, a.loc) > 0 then
			return L.O(SWELL, "target", "swell save", 0.88, { target = a.unit })
		end
	end

	-- 3. Soul Bind: two heroes together; then Embrace and Stroke land on both
	if Cast.Ready(ctx, BIND) and go and v ~= nil and not L.Immune(v) and L.Dist(ctx, v) < Cast.Range(ctx, BIND) + 150 then
		local p = bindPartner(ctx, v)
		if p ~= nil or (L.Sloppy(ctx, "bindone", 0.6, 8) and Cast.Ready(ctx, EMBRACE)) then
			m.bound = t
			return L.O(BIND, "target", p and "soul bind" or "soul bind alone", 0.86, { target = v.unit })
		end
	end
	local bound = m.bound ~= nil and t - m.bound < 4

	-- 4. Embrace: the caster in a fight (or bound pair), the kill; not into his team (the ink gets hit off)
	if Cast.Ready(ctx, EMBRACE) and (go or sit == "lane" or sit == "retreat") then
		local range = Cast.Range(ctx, EMBRACE) + 100
		local pop = Cast.Val(ctx, EMBRACE, "pop_damage")
		for _, w in ipairs(L.Foes(ctx, range)) do
			if not L.Immune(w) and L.Kills(ctx, "emb" .. w.pid, Cast.Resist(w, pop, "magical"), w, 5) and L.HpPct(w) < 0.3 then
				return L.O(EMBRACE, "target", "embrace kill", 0.8, { target = w.unit })
			end
		end
		if go then
			local best, bv
			for _, w in ipairs(L.Foes(ctx, range)) do
				if not L.Immune(w) and not L.Disabled(w) then
					local guards = #L.Foes(ctx, 350, w.loc) - 1
					if L.Sloppy(ctx, "embraceguard", 0.6, 6) then guards = 0 end
					local hd = L.HeroData[w.name or ""]
					local val = (hd and hd.attr == "int" and 2 or 1) + (bound and 2 or 0) - guards * 1.5 + (w == v and 0.5 or 0)
					if val > 0 and (bv == nil or val > bv) then best, bv = w, val end
				end
			end
			if best ~= nil then return L.O(EMBRACE, "target", bound and "embrace bound" or "embrace", 0.78, { target = best.unit }) end
		end
		if sit == "retreat" then
			local c = L.Foes(ctx, 500)[1]
			if c ~= nil and not L.Immune(c) then return L.O(EMBRACE, "target", "embrace chaser", 0.8, { target = c.unit, walk = false }) end
		end
	end

	-- 5. Ink Swell to start: the ally (or himself) walking into two
	if Cast.Ready(ctx, SWELL) and go then
		local a = swellAlly(ctx)
		if a ~= nil and #A.Hittable(ctx, 450, a.loc) >= 1 then return L.O(SWELL, "target", "swell ally in", 0.72, { target = a.unit }) end
		if #A.Hittable(ctx, 300) >= 1 and me.hpPct > 0.5 then return L.O(SWELL, "target", "swell self", 0.7, { target = ctx.bot }) end
		if L.Sloppy(ctx, "swellfar", 0.6, 6) then
			local any = L.Allies(ctx, Cast.Range(ctx, SWELL))[1]
			if any ~= nil then return L.O(SWELL, "target", "swell far", 0.6, { target = any.unit }) end
		end
	end

	-- 6. Stroke of Fate: the line through most (heroes count, creeps add damage)
	if Cast.Ready(ctx, STROKE) then
		local range = Cast.Range(ctx, STROKE)
		local best, bv
		for _, w in ipairs(A.Hittable(ctx, range + 50)) do
			local h, c = H.StrokeHits(ctx, w)
			local val = h * 2 + math.min(c, 5) * 0.3
			if bv == nil or val > bv then best, bv = w, val end
		end
		if best ~= nil then
			local dmg = Cast.Val(ctx, STROKE, "damage")
			local h, c = H.StrokeHits(ctx, best)
			local total = dmg + c * Cast.Val(ctx, STROKE, "bonus_damage_per_creep") + (h - 1) * Cast.Val(ctx, STROKE, "bonus_damage_per_hero")
			if L.Kills(ctx, "stroke" .. best.pid, Cast.Resist(best, total, "magical"), best, 0.8) then
				return L.O(STROKE, "point", "stroke kill", 0.8, { target = best, aim = "lead" })
			end
			if go or sit == "retreat" then return L.O(STROKE, "point", "stroke " .. h, 0.66, { target = best, aim = "lead" }) end
			-- lane: only through creeps onto the hero (damage + a predictable line), with mana kept for the fight
			if sit == "lane" and ctx.danger < 0.85 then
				local through = c >= 2 or L.Steady(best) > 0.85
				if L.Sloppy(ctx, "strokebare", 0.6, 6) then through = true end
				if through and me.manaPct > L.Est(ctx, "strokemana", 0.5) then
					return L.O(STROKE, "point", "stroke harass", 0.5, { target = best, aim = "lead", walk = false })
				end
			end
		end
	end

	-- 7. Dark Portrait (scepter) on their best right-clicker
	if Cast.Ready(ctx, PORTRAIT) and go then
		local w = L.MostValuable(L.Foes(ctx, Cast.Range(ctx, PORTRAIT)), ctx)
		if w ~= nil and not L.Immune(w) then return L.O(PORTRAIT, "target", "dark portrait", 0.6, { target = w.unit }) end
	end
	return nil
end

-- a push wave: a stroke through four or more creeps
function H.Farm(ctx, group)
	if ctx.sit ~= "push" or not Cast.Ready(ctx, STROKE) or ctx.me.manaPct < 0.7 then return nil end
	local loc, n = Cast.BestLine(ctx, group.units or {}, 130, Cast.Range(ctx, STROKE))
	if loc ~= nil and n >= 4 and L.Knows(ctx, "strokewave", 0.3) then return L.O(STROKE, "point", "stroke wave " .. n, 0.3, { loc = loc, walk = false }) end
	return nil
end

function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.3)
	return plan
end
return H
