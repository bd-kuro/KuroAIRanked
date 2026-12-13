-- Pugna (heroes_b). Positions: 2, 4, 5.
--
-- Nether Blast (point 600, 400, lands 0.9 s after the cast, 5 s cd): 95-320 magic, 65% to buildings. Strong use: towers
--   (it is his job), waves, a hero who stands still / is held / is Decrepified. Weak use: at a walking hero's feet
--   (he is gone when it lands), spammed on creeps in lane until the mana for the kill is gone.
-- Decrepify (unit 550-700, ally or enemy, cast point 0.2): ethereal for 3.5 s: no attacks in or out, slow and more
--   magic damage on an enemy. Strong use: the save of a team-mate (or himself) from right-clickers, an enemy carry
--   taken out of his hits, Decrepify -> Blast for the kill. Weak use: on an ally hit by spells (magic hurts more), or on
--   himself against a caster.
-- Nether Ward (point 175, 1400 aura, 21-30 s): hurts every enemy who casts near it. Strong use: dropped behind him as
--   a fight against casters starts, in lane against a spell laner; weak use: nobody near to cast.
-- Life Drain (ult, unit 700, channel, ally or enemy): drains an enemy hero to heal him, or gives his life to an ally.
--   Strong use: on a held / Decrepified hero when nobody can reach him to cut it, finishing a hero who runs too slowly;
--   weak use: channelling in front of their team while they hit him (cut and killed).
-- Oblivion Savant (innate): towers. Combos: Decrepify -> Nether Blast -> Life Drain; Blast on the tower from range.
-- Roles: pos 2 pushes towers with Blast and harasses; pos 4/5 save with Decrepify and ward fights.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_pugna"

local BLAST, DECREP, WARD, DRAIN = "pugna_nether_blast", "pugna_decrepify", "pugna_nether_ward", "pugna_life_drain"
H.spells = { [BLAST] = { manual = true }, [DECREP] = { manual = true }, [WARD] = { manual = true }, [DRAIN] = { manual = true } }
H.items = { item_glimmer_cape = { mode = "save" }, item_force_staff = { mode = "save" } }

local function blastR(ctx)
	local r = Cast.Val(ctx, BLAST, "radius")
	return r > 0 and r or 400
end
local function rightClicker(v)
	local hd = L.HeroData[v.name or ""]
	return hd ~= nil and hd.attr ~= "int"
end
-- Is the channel safe? Nobody but the target can reach him to cut it (a weak Pugna channels anyway).
function H.DrainSafe(ctx, v)
	if L.Sloppy(ctx, "drainfront", 0.8, 6) then return true end
	for _, w in ipairs(L.Foes(ctx, 650)) do
		if w ~= v and not L.Disabled(w) then return false end
	end
	if v ~= nil and not L.Disabled(v) and not L.Rooted(v) and L.Dist(ctx, v) < (v.range or 150) + 150 then return false end
	return ctx.me.hpPct > 0.3 or ctx.me.lastHitByHero > 2
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1500)

	-- 1. Decrepify: the save (team-mate or himself from right-clickers)
	if Cast.Ready(ctx, DECREP) then
		local range = Cast.Range(ctx, DECREP)
		local a = Fight.Save(ctx)
		if a ~= nil and U.dist(a.loc, me.loc) <= range + 100 then
			local hitters = 0
			for _, v in ipairs(L.Foes(ctx, 700, a.loc)) do if rightClicker(v) then hitters = hitters + 1 end end
			if hitters >= 1 or L.Sloppy(ctx, "decrepmagic", 0.6, 6) then
				return L.O(DECREP, "target", "decrepify save", 0.9, { target = a.unit })
			end
		end
		if (sit == "retreat" or sit == "fight") and me.lastHitByHero < 1 and me.hpPct < 0.4 then
			local near = L.Foes(ctx, 600)
			if near[1] ~= nil and rightClicker(near[1]) then return L.O(DECREP, "target", "decrepify self", 0.88, { target = ctx.bot, instant = true }) end
		end
	end

	if sit == "fight" or sit == "gank" or (sit == "lane" and F.shouldFight) then
		local v = F.target
		if v ~= nil and v.live and v.unit ~= nil and v.loc ~= nil and not L.Immune(v) then
			local d = L.Dist(ctx, v)
			-- 2. Decrepify -> Blast for the kill
			local blastDmg = Cast.Damage(ctx, BLAST, v)
			local amp = 1 - Cast.Val(ctx, DECREP, "bonus_spell_damage_pct") / 100
			if Cast.Ready(ctx, DECREP) and Cast.Ready(ctx, BLAST) and d <= Cast.Range(ctx, DECREP)
				and L.Kills(ctx, "decblast" .. v.pid, blastDmg * amp, v, 1.2) then
				return L.O(DECREP, "target", "decrepify for blast", 0.82, { target = v })
			end
			-- 3. Nether Blast on the held / slowed / standing target
			if Cast.Ready(ctx, BLAST) and d <= Cast.Range(ctx, BLAST) + blastR(ctx) * 0.5 then
				local held = L.Disabled(v) or L.Rooted(v)
				local loc = v.loc
				if not held then loc = Cast.Lead(ctx, v, 0, 0.9 + Cast.CastPoint(ctx, BLAST)) or v.loc end
				return L.O(BLAST, "point", "nether blast", 0.78, { loc = loc, clamp = true })
			end
			-- 4. Life Drain when nobody can cut it
			if Cast.Ready(ctx, DRAIN) and d <= Cast.Range(ctx, DRAIN) and H.DrainSafe(ctx, v) then
				return L.O(DRAIN, "target", "life drain", 0.75, { target = v })
			end
		end
		-- 5. Nether Ward as the fight starts against casters
		if Cast.Ready(ctx, WARD) and #foes >= 1 then
			local casters = 0
			for _, w in ipairs(foes) do if not rightClicker(w) then casters = casters + 1 end end
			if casters >= 1 then
				local spot = U.toward(me.loc, ctx.safe or me.loc, 150)
				return L.O(WARD, "point", "nether ward", 0.6, { loc = spot })
			end
		end
	end

	-- 6. lane: Blast the hero when it also catches creeps (mana kept); ward against a spell laner
	if sit == "lane" then
		if Cast.Ready(ctx, BLAST) and me.manaPct > L.Est(ctx, "blastlane", 0.55) then
			for _, v in ipairs(L.Foes(ctx, Cast.Range(ctx, BLAST) + 150)) do
				if L.CountAt(ctx.creeps.enemy, v.loc, blastR(ctx)) >= 2 and not L.Immune(v) then
					return L.O(BLAST, "point", "blast harass", 0.5, { loc = v.loc, walk = false, clamp = true })
				end
			end
		end
	end

	-- 7. towers and waves
	if (sit == "push" or sit == "farm") and #L.Foes(ctx, 1300) == 0 then
		local tw = ctx.towers and ctx.towers.enemy
		if Cast.Ready(ctx, BLAST) and tw ~= nil and U.valid(tw) and U.dist(me.loc, tw:GetLocation()) <= Cast.Range(ctx, BLAST) + 200 then
			return L.O(BLAST, "point", "blast tower", 0.5, { loc = tw:GetLocation() })
		end
		return H.Farm(ctx, nil)
	end
	return nil
end

function H.Farm(ctx, group)
	if not Cast.Ready(ctx, BLAST) or ctx.me.manaPct < 0.4 or #L.Foes(ctx, 1300) > 0 then return nil end
	local units = {}
	for _, c in ipairs(ctx.creeps.enemy) do if U.valid(c) then units[#units + 1] = c end end
	for _, c in ipairs(ctx.creeps.neutral or {}) do if U.valid(c) then units[#units + 1] = c end end
	local loc, n = Cast.BestAoE(ctx, units, blastR(ctx) - 40, Cast.Range(ctx, BLAST))
	if loc ~= nil and n >= 3 then return L.O(BLAST, "point", "blast farm " .. n, 0.35, { loc = loc }) end
	return nil
end
return H
