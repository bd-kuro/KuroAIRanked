-- Brewmaster (heroes_d). Positions: 3, 4 (sometimes 2).
--
-- Thunder Clap (no target, 400, 18-12 s): 80-320 magic and a 20-50% move / attack slow. Strong use: on 2+ heroes,
--   after Cinder Brew (it ignites the brew: the burn), farming. Weak use: on one hero walking out of 400.
-- Cinder Brew (point 950, 400 radius, 19-13 s): drenches enemies (24-36% slow, 5 s); a fire spell or Clap ignites
--   them (burn 75-300). Strong use: first, on the clump, then Clap. Weak use: Brew alone, never ignited.
-- Drunken Brawler (no target, 0 mana): "Brew Up": dodge, crits, armour and speed for the fight (GUESS: a short
--   active, then a hangover; used as the fight starts, never while running out with no fight).
-- Primal Split (ult, 0.55 s cast, 0.6 s invulnerable split, 16-24 s): Brewmaster splits into the Earth (Hurl Boulder
--   stun, magic-resistant tank), Storm (Cyclone, Dispel Magic, Wind Walk), Fire (burning melee) and Void (Astral
--   Pulse slow) brewlings; when all die he dies, when it ends he returns where one stands. Strong use: as the fight
--   opens on 2+ heroes, or to dodge death (the split is invulnerable); then Cyclone their carry, Boulder the
--   runner, Dispel their saves / our silences, Earth tanks. Weak use: split at full hp vs one support, or split
--   too late (dead first), brewlings that only right-click.
-- Combos: Cinder Brew -> Thunder Clap -> Brawler; Primal Split -> Cyclone the core -> Boulder the second -> Pulse.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local D = require(GetScriptDirectory() .. "/kl/heroes/lib/hlib_heroes_d")
local H = {}
H.name = "npc_dota_hero_brewmaster"

local CLAP, BREW, BRAWL, SPLIT = "brewmaster_thunder_clap", "brewmaster_cinder_brew", "brewmaster_drunken_brawler", "brewmaster_primal_split"
local BOULDER, CYCLONE, DISPEL, WINDWALK, PULSE = "brewmaster_earth_hurl_boulder", "brewmaster_storm_cyclone", "brewmaster_storm_dispel_magic",
	"brewmaster_storm_wind_walk", "brewmaster_void_astral_pulse"
H.spells = { [CLAP] = { manual = true }, [BREW] = { manual = true }, [BRAWL] = { manual = true }, [SPLIT] = { manual = true } }
H.items = { blink = { mode = "init" }, bkb = { minHeroes = 2 } }

local function clapR(ctx)
	local r = Cast.Val(ctx, CLAP, "radius")
	return r > 0 and r or 400
end
local function core(v, ctx) local p = L.PosOf(v, ctx) return (p ~= nil and p <= 2) or (v.dmg or 0) >= 110 end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1300)
	if #foes == 0 then
		if sit == "farm" or sit == "push" then return H.Farm(ctx, nil) end
		return nil
	end
	local close = L.Foes(ctx, clapR(ctx) - 40)

	-- 1. Primal Split: about to die (the split is invulnerable), or the fight opens on 2+
	if Cast.Ready(ctx, SPLIT) and (sit == "fight" or sit == "retreat" or sit == "gank") then
		local dying = me.hpPct < L.Est(ctx, "splitdie", 0.25) and me.lastHitByHero < 1.5
		if dying and L.Knows(ctx, "splitsave", 0.35) then return L.O(SPLIT, "self", "split dodge", 0.93) end
		if sit == "fight" and F.shouldFight and (#L.Foes(ctx, 800) >= 2 or (L.Sloppy(ctx, "splitone", 0.5, 8) and #close >= 1)) then
			return L.O(SPLIT, "self", "primal split", 0.88)
		end
	end

	if sit == "fight" or sit == "gank" or (sit == "lane" and (F.killChance or 0) > 0.55) then
		-- 2. Cinder Brew first on the clump / the focus, then the Clap ignites it
		if Cast.Ready(ctx, BREW) then
			local loc, n = Cast.BestAoE(ctx, L.Foes(ctx, Cast.Range(ctx, BREW) + 400), 350, Cast.Range(ctx, BREW))
			if loc ~= nil and n >= 1 and (n >= 2 or (F.target ~= nil and L.Dist(ctx, F.target) < 700)) then
				return L.O(BREW, "point", "cinder brew " .. n, 0.8, { loc = loc })
			end
		end
		if Cast.Ready(ctx, CLAP) and #close > 0 then
			-- a strong Brew claps after his Brew landed (it ignites); a weak one claps whenever
			local brewed = L.CastSince(ctx, BREW, GameTime() - 4)
			if brewed or not Cast.Ready(ctx, BREW) or #close >= 2 or L.Sloppy(ctx, "clapnow", 0.5, 4) then
				return L.O(CLAP, "self", "thunder clap " .. #close, 0.82)
			end
		end
		if Cast.Ready(ctx, BRAWL) and #L.Foes(ctx, 400) > 0 and F.shouldFight then return L.O(BRAWL, "self", "brew up", 0.6, { instant = true }) end
		return nil
	end

	-- 3. running: Clap the chaser
	if sit == "retreat" and Cast.Ready(ctx, CLAP) and #close > 0 then return L.O(CLAP, "self", "clap chaser", 0.84) end
	-- 4. lane: Clap the melee contest when he wins the trade
	if sit == "lane" and Cast.Ready(ctx, CLAP) and #close > 0 and (F.odds or 0.5) > 0.55 and me.manaPct > 0.5 and L.Knows(ctx, "claplane", 0.35) then
		return L.O(CLAP, "self", "clap trade", 0.55)
	end
	return nil
end

function H.Farm(ctx, group)
	if not Cast.Ready(ctx, CLAP) or ctx.me.manaPct < 0.45 or #L.Foes(ctx, 1300) > 0 then return nil end
	local n = L.CountAt((group and group.units) or ctx.creeps.neutral or {}, ctx.me.loc, clapR(ctx) - 60) + L.CountAt(ctx.creeps.enemy, ctx.me.loc, clapR(ctx) - 60)
	if n >= 3 then return L.O(CLAP, "self", "clap farm " .. n, 0.35) end
	return nil
end

-- Brewlings (the hero is gone while split; ctx is still Brewmaster's own, its fight read around where he was).
-- Earth: Hurl Boulder on the runner / a channel, tank the front. Storm: Cyclone their core (out of the fight for
-- 3-5 s), Dispel Magic on our silenced / their buffed heroes, Wind Walk out when low. Void: Astral Pulse on the pile.
-- Fire: hits the focus. A weak Brewmaster only right-clicks with them.
function H.Minion(ctx, unit)
	local name = D.NameOf(unit)
	local here = D.Loc(unit)
	if here == nil then return nil end
	local micro = L.Knows(ctx, "brewmicro", 0.45)
	local foes = L.Foes(ctx, 1400, here)
	if micro and #foes > 0 then
		if name:find("earth", 1, true) then
			local ab = D.UnitReady(unit, BOULDER)
			if ab ~= nil then
				for _, v in ipairs(foes) do
					if not L.Immune(v) and (L.Channeling(v) or L.HpPct(v) < 0.4) and U.dist(here, v.loc) <= 850 then
						return D.MO("cast", "boulder", { ability = BOULDER, on = "target", target = v.unit })
					end
				end
			end
		elseif name:find("storm", 1, true) then
			local cy = D.UnitReady(unit, CYCLONE)
			if cy ~= nil then
				local best
				for _, v in ipairs(foes) do
					if not L.Immune(v) and U.dist(here, v.loc) <= 650 and (core(v, ctx) or L.Channeling(v)) and (best == nil or (v.dmg or 0) > (best.dmg or 0)) then best = v end
				end
				if best ~= nil and #foes >= 2 then return D.MO("cast", "cyclone core", { ability = CYCLONE, on = "target", target = best.unit }) end
			end
			if D.UnitReady(unit, WINDWALK) ~= nil and D.HpPct(unit) < 0.3 then return D.MO("cast", "wind walk out", { ability = WINDWALK, on = "self" }) end
		elseif name:find("void", 1, true) then
			if D.UnitReady(unit, PULSE) ~= nil and #L.Foes(ctx, 450, here) >= 1 then return D.MO("cast", "astral pulse", { ability = PULSE, on = "self" }) end
		end
	end
	-- every brewling: hit the focus (Earth in front), run when the split is losing
	return D.Basic(ctx, unit, { key = "brew", need = 0.2, leash = 1600, lane = "hit" })
end

return H
