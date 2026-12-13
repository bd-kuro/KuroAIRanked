-- Phantom Lancer (heroes2). Position: 1.
--
-- Spirit Lance (unit 600-750, 7-10 s cd): 100-280 magic damage, a 14-35% slow for 3 s and an illusion that hits the
--   target. Strong use: lane harass and kill threat, the slow on a runner, the finish; weak use: lances until no mana is
--   left for Doppelganger.
-- Doppelganger (point 575, 10-22 s cd): he and his illusions vanish for 1 s and reappear around the point with two more
--   illusions (it dodges projectiles and breaks targeting). Strong use: out of a disable's way / a targeted spell, the
--   escape toward safety, onto a runner; weak use: into their team, or kept while he dies.
-- Phantom Rush (toggle on in the game: the rush onto an attack target from range); the bot keeps it on.
-- Juxtapose (ultimate, passive illusions), Illusory Armaments (innate).
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_phantom_lancer"

local LANCE, DOPPEL, EDGE = "phantom_lancer_spirit_lance", "phantom_lancer_doppelwalk", "phantom_lancer_phantom_edge"
H.spells = { [LANCE] = { manual = true }, [DOPPEL] = { manual = true }, [EDGE] = { manual = true } }
H.items = { bkb = { minHeroes = 2 }, item_manta = { mode = "dodge" }, item_diffusal_blade = { mode = "chase" } }

-- an enemy in reach seen casting (a player reads the animation): something is coming at him
local function castNear(ctx, r)
	for _, v in ipairs(L.Foes(ctx, r)) do
		local ok, ab = pcall(v.unit.GetCurrentActiveAbility, v.unit)
		if ok and ab ~= nil then return v end
	end
	return nil
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1400)

	-- 0. Phantom Rush stays on (the game remembers the toggle; the bot turns it on once)
	if Cast.Ready(ctx, EDGE) and not L.ToggleOn(ctx, EDGE) and #foes == 0 then
		local s = Cast.Spec(ctx, EDGE)
		if s.behavior == "toggle" then return L.O(EDGE, "toggle", "rush on", 0.2) end
	end
	if #foes == 0 then return nil end
	local go = (sit == "fight" or sit == "gank") and (F.shouldFight or F.targetWhy == "kill")
	local range = Cast.Range(ctx, DOPPEL)
	if range <= 0 then range = 575 end

	-- 1. Doppelganger: dodge a cast at him (strong bots react to the animation), the escape
	if Cast.Ready(ctx, DOPPEL) then
		local c = castNear(ctx, 900)
		if c ~= nil and L.Knows(ctx, "doppeldodge", 0.45) and (sit == "fight" or sit == "retreat") then
			local to = ctx.safe and U.toward(me.loc, ctx.safe, range - 25) or me.loc
			if sit == "fight" and F.target ~= nil and F.target.loc ~= nil then to = U.toward(me.loc, F.target.loc, math.min(range - 25, L.Dist(ctx, F.target))) end
			return L.O(DOPPEL, "point", "doppel dodge", 0.9, { loc = to, walk = false, instant = true })
		end
		if sit == "retreat" and me.lastHitByHero < 1.5 and ctx.safe ~= nil and L.Dist(ctx, foes[1]) < 800 then
			return L.O(DOPPEL, "point", "doppel out", 0.88, { loc = U.toward(me.loc, ctx.safe, range - 25), walk = false })
		end
		-- onto a runner out of reach (not into their team)
		local v = F.target
		if go and v ~= nil and v.unit ~= nil and L.Dist(ctx, v) > me.range + 300 and L.Dist(ctx, v) < range + 300 and #L.Foes(ctx, 700, v.loc) <= 1 then
			return L.O(DOPPEL, "point", "doppel chase", 0.65, { loc = U.toward(me.loc, v.loc, math.min(range - 25, L.Dist(ctx, v))) })
		end
	end

	-- 2. Spirit Lance: kill, runner, harass with Doppelganger's mana kept
	if Cast.Ready(ctx, LANCE) then
		local lr = Cast.Range(ctx, LANCE) + 100
		for _, v in ipairs(L.Foes(ctx, lr)) do
			if not L.Immune(v) and L.Kills(ctx, "sl" .. v.pid, Cast.Damage(ctx, LANCE, v) + L.Dps(ctx, v) * 0.5, v, 0.5) then
				return L.O(LANCE, "target", "lance kill", 0.85, { target = v.unit })
			end
		end
		local v = F.target
		if v ~= nil and v.unit ~= nil and not L.Immune(v) and L.Dist(ctx, v) < lr then
			if go then return L.O(LANCE, "target", "lance", 0.7, { target = v.unit }) end
			local keep = 0
			local dab = Cast.Handle(ctx, DOPPEL)
			if dab ~= nil and dab:GetLevel() > 0 and not L.Sloppy(ctx, "lancemana", 0.6, 8) then keep = dab:GetManaCost() end
			local lab = Cast.Handle(ctx, LANCE)
			if sit == "lane" and lab ~= nil and me.mana - lab:GetManaCost() >= keep and me.manaPct > L.Est(ctx, "lmana", 0.5) and ctx.danger < 0.85 then
				return L.O(LANCE, "target", "lance harass", 0.5, { target = v.unit, walk = false })
			end
		end
		if sit == "retreat" and L.Dist(ctx, foes[1]) < lr and not L.Immune(foes[1]) then
			return L.O(LANCE, "target", "lance chaser", 0.7, { target = foes[1].unit, walk = false })
		end
	end
	return nil
end
-- Dodge (the core asks when a projectile is coming): Doppelganger disjoints it; a strong PL does it for disables
function H.Dodge(ctx, th)
	if th.kind ~= "tracking" or th.eta < 0.12 or not Cast.Ready(ctx, DOPPEL) or not L.ThreatBad(th, 250) then return nil end
	if not L.Knows(ctx, "doppeldodge", 0.45) then return nil end
	local to = ctx.safe and U.toward(ctx.me.loc, ctx.safe, 400) or ctx.me.loc
	return L.O(DOPPEL, "point", "doppel dodge", 0.95, { loc = to, walk = false })
end

return H
