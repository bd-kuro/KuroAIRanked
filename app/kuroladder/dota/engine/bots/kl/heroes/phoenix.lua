-- Phoenix (heroes_c). Position: 4 (also 3, 5).
--
-- Icarus Dive (point, 1100-1400 dash, 25-40 s cd, costs 15% hp): dashes out in an arc and back over 2 s, burning and
--   slowing what it touches. Strong use: the initiation through their heroes (the arc crosses them), the escape
--   toward safety (the dash is long), the chase; weak use: a dive into four heroes with his team far away, or a dive
--   at low hp that costs the hp he needed.
-- Fire Spirits (no target, 20-50 s cd, costs 20% hp): five spirits; Launch Fire Spirit (point 1400) throws one for a
--   200-radius burn and an attack-speed slow. Strong use: lane harass and the fight (on the right-clickers), every
--   spirit thrown; weak use: called with low hp, or never thrown.
-- Sun Ray (point 1200, 6 s): a beam that burns enemies (% of their max hp) and heals allies along it, at a 5% hp cost
--   per second. Strong use: on the fight target or a team-mate to heal, stopped when the beam has nothing in it or
--   his hp is low; weak use: left running on nothing.
-- Supernova (ultimate, 120 s cd): he becomes an egg for 6 s that burns everything in 1200 and stuns them all when it
--   hatches; it dies to 6-10 hero hits. Strong use: in the middle of the fight when he is low (it heals him in full) and
--   their heroes cannot hit it down fast; the stun on two or more; weak use: alone next to three right-clickers.
-- Dying Light (innate passive).
-- Combos: Dive through them -> spirits on the slowed heroes -> Supernova in the middle.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_phoenix"

local DIVE, SPIRITS, RAY, MOVE, NOVA, LAUNCH, DIVESTOP, RAYSTOP = "phoenix_icarus_dive", "phoenix_fire_spirits", "phoenix_sun_ray",
	"phoenix_sun_ray_toggle_move", "phoenix_supernova", "phoenix_launch_fire_spirit", "phoenix_icarus_dive_stop", "phoenix_sun_ray_stop"
H.spells = { [DIVE] = { manual = true }, [SPIRITS] = { manual = true }, [RAY] = { manual = true }, [MOVE] = { manual = true },
	[NOVA] = { manual = true }, [LAUNCH] = { manual = true }, [DIVESTOP] = { manual = true }, [RAYSTOP] = { manual = true } }
H.items = { item_force_staff = { mode = "escape" } }

local function diveLen(ctx)
	local d = Cast.Val(ctx, DIVE, "dash_length")
	return d > 0 and d or 1100
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local t = GameTime()
	local foes = L.Foes(ctx, 1500)
	local go = (sit == "fight" or sit == "gank" or sit == "defend") and (F.shouldFight or F.targetWhy == "kill" or sit == "defend")
	local v = F.target
	if v ~= nil and (not v.live or v.unit == nil) then v = nil end
	local team = #L.Allies(ctx, 1500)

	-- 0. a sun ray running: stop it when the beam has nothing or he is low
	local rayOn, rayAt = L.CastSince(ctx, RAY, t - 6.5)
	if rayOn and Cast.Ready(ctx, RAYSTOP) and t - rayAt > 0.8 then
		local useful = (v ~= nil and L.Dist(ctx, v) < 1250) or #L.Foes(ctx, 1200) > 0
		if (not useful and not L.Sloppy(ctx, "raylinger", 0.6, 6)) or me.hpPct < 0.2 then
			return L.O(RAYSTOP, "self", "sun ray stop", 0.8, { instant = true })
		end
	end

	-- 1. Supernova: low in the middle, or the stun on two, when the egg lives
	if Cast.Ready(ctx, NOVA) and (go or sit == "retreat") and #foes > 0 then
		local near = L.Foes(ctx, 900)
		local hitters = 0
		for _, w in ipairs(near) do if not L.Disabled(w) then hitters = hitters + 1 end end
		local eggLives = hitters <= 2 or team >= hitters - 1
		if not L.Knows(ctx, "novasafe", 0.4) then eggLives = true end
		if eggLives and ((me.hpPct < 0.35 and #near >= 1) or (#L.Foes(ctx, 700) >= 2 and go)) then
			return L.O(NOVA, "self", "supernova " .. #near, 0.9)
		end
	end

	-- 2. Icarus Dive: out toward safety; in through their heroes
	if Cast.Ready(ctx, DIVE) then
		local len = diveLen(ctx)
		if sit == "retreat" and #foes > 0 and L.Dist(ctx, foes[1]) < 700 and ctx.safe ~= nil and me.hpPct > 0.15 then
			return L.O(DIVE, "point", "dive out", 0.88, { loc = U.toward(me.loc, ctx.safe, 600), clamp = true })
		end
		if go and v ~= nil and me.hpPct > 0.4 then
			local around = #L.Foes(ctx, 800, v.loc)
			local ok = around <= team + 2 or L.Sloppy(ctx, "diveinto", 0.6, 8)
			local d = L.Dist(ctx, v)
			if ok and d > 400 and d < len * 0.8 then
				return L.O(DIVE, "point", "dive in", 0.8, { loc = U.toward(me.loc, v.loc, d + 200), clamp = true })
			end
		end
	end

	-- 3. Fire Spirits: call them (hp to spare), throw every one at heroes
	if Cast.Ready(ctx, LAUNCH) and (go or sit == "lane" or sit == "retreat") then
		local range = Cast.Range(ctx, LAUNCH)
		local cand = L.Foes(ctx, range)
		if #cand > 0 then
			local loc, n = Cast.BestAoE(ctx, cand, 180, range)
			local tgt = (n < 2 and v ~= nil and L.Dist(ctx, v) <= range) and v or nil
			return L.O(LAUNCH, "point", "launch spirit " .. n, 0.65, { loc = tgt and tgt.loc or loc, target = tgt, aim = tgt and "lead" or nil })
		end
	end
	if Cast.Ready(ctx, SPIRITS) and (go or (sit == "lane" and me.hpPct > 0.6 and ctx.danger < 0.8)) and #L.Foes(ctx, 1300) > 0 then
		if me.hpPct > 0.45 or L.Sloppy(ctx, "spiritslow", 0.6, 8) then return L.O(SPIRITS, "self", "fire spirits", 0.6) end
	end

	-- 4. Sun Ray: the fight target; a team-mate to heal
	if Cast.Ready(ctx, RAY) and me.hpPct > 0.35 then
		local range = Cast.Range(ctx, RAY)
		if go and v ~= nil and L.Dist(ctx, v) <= range then
			return L.O(RAY, "point", "sun ray", 0.6, { loc = v.loc })
		end
		for _, a in ipairs(L.Allies(ctx, range)) do
			if a.hpPct < 0.4 and #L.Foes(ctx, 1200, a.loc) > 0 then return L.O(RAY, "point", "sun ray heal", 0.6, { loc = a.loc }) end
		end
	end
	return nil
end
return H
