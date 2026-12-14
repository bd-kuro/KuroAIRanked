-- Wraith King (heroes2; was core's reference module). Position: 1 (and 3).
--
-- Wraithfire Blast (unit 525, projectile 1200/s, 1.2-1.8 s stun + 80-140 damage, then 20-80/s for 2 s with a 20%
--   slow): his only disable. Strong use: the fight's target when the stun is the start of the kill, a channel, the
--   chaser on his way out; chained after a team-mate's disable runs out (not on a hero who is already stunned); in
--   lane only for a kill. Never at the price of Reincarnation's mana. Weak use: lane harass that leaves him without
--   the mana to reincarnate, stuns stacked on a stunned hero.
-- Bone Guard (no target, 45 s cd): raises his stored skeletons (kills store charges, a hero kill four) for 40 s.
--   Strong use: on a tower or a lane to push, on a camp, or as a fight starts (skeletons body-block and hit).
--   Weak use: raised far from anything to hit.
-- Mortal Strike (passive crit), Vampiric Spirit (innate lifesteal aura), Spectral Blade (passive curse).
-- Reincarnation (ultimate, passive revive with mana 220/110/0 and a 4 s 75% slow around where he rises): the
--   bot keeps its mana (H.Reserve) and plays braver while it is up (fights a strong WK takes are ones he wins twice).
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_skeleton_king"

local BLAST, GUARD, REINC = "skeleton_king_hellfire_blast", "skeleton_king_bone_guard", "skeleton_king_reincarnation"
H.spells = { [BLAST] = { manual = true }, [GUARD] = { manual = true }, [REINC] = { manual = true } }
H.items = { bkb = { minHeroes = 2 }, blink = { mode = "init" } }

-- Reincarnation needs its mana: keep it once the ultimate is trained (a weak WK forgets it now and then)
function H.Reserve(ctx)
	local ab = ctx.bot:GetAbilityByName(REINC)
	if ab ~= nil and ab:GetLevel() > 0 and ab:GetCooldownTimeRemaining() < 3 then return ab:GetManaCost() end
	return 0
end
local function reincUp(ctx)
	local ab = ctx.bot:GetAbilityByName(REINC)
	return ab ~= nil and ab:GetLevel() > 0 and ab:GetCooldownTimeRemaining() <= 0 and ctx.me.mana >= ab:GetManaCost()
end
H.ReincUp = reincUp

-- can he blast without eating the revive's mana?
local function blastAffordable(ctx)
	local ab = Cast.Handle(ctx, BLAST)
	if ab == nil then return false end
	local keep = H.Reserve(ctx)
	if L.Sloppy(ctx, "wkmana", 0.6, 10) then keep = 0 end
	return ctx.me.mana - ab:GetManaCost() >= keep
end

-- a stun would be wasted: the hero is held now and will still be when the blast lands
local function heldThrough(ctx, v)
	if not L.Disabled(v) then return false end
	return not L.Sloppy(ctx, "wkstack", 0.6, 5)
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1300)

	if Cast.Ready(ctx, BLAST) and blastAffordable(ctx) then
		-- a channel in reach first
		for _, v in ipairs(L.Foes(ctx, Cast.Range(ctx, BLAST) + 150)) do
			if L.Channeling(v) and not L.Immune(v) then return L.O(BLAST, "target", "blast channel", 0.92, { target = v.unit }) end
		end
		if sit == "retreat" then
			local near = foes[1]
			if near ~= nil and not L.Immune(near) and Cast.InRange(ctx, BLAST, near, 0) and L.Dist(ctx, near) < 450 then
				return L.O(BLAST, "target", "blast chaser", 0.85, { target = near.unit, walk = false })
			end
		elseif sit == "fight" and (F.shouldFight or F.targetWhy == "kill") then
			local v = F.target
			if v ~= nil and v.unit ~= nil and not L.Immune(v) and not heldThrough(ctx, v) and L.Dist(ctx, v) < Cast.Range(ctx, BLAST) + 300 then
				return L.O(BLAST, "target", "blast", 0.8, { target = v.unit })
			end
		elseif sit == "lane" then
			for _, v in ipairs(L.Foes(ctx, Cast.Range(ctx, BLAST) + 50)) do
				local dmg = Cast.Damage(ctx, BLAST, v) + L.Dps(ctx, v) * 2
				if not L.Immune(v) and L.Kills(ctx, "wkl" .. v.pid, dmg, v, 0.5) then
					return L.O(BLAST, "target", "blast lane kill", 0.8, { target = v.unit, walk = false })
				end
				if L.Sloppy(ctx, "wkharass", 0.5, 8) then return L.O(BLAST, "target", "blast harass", 0.45, { target = v.unit, walk = false }) end
			end
		end
	end

	-- Bone Guard: skeletons where they hit something
	if Cast.Ready(ctx, GUARD) then
		local creeps = L.CountAt(ctx.creeps.neutral or {}, me.loc, 500) + L.CountAt(ctx.creeps.enemy, me.loc, 600)
		if sit == "fight" and (F.shouldFight or F.targetWhy == "kill") and #L.Foes(ctx, 600) > 0 then return L.O(GUARD, "self", "skeletons fight", 0.65) end
		if (sit == "push" and ctx.towers.enemy ~= nil and U.dist(me.loc, ctx.towers.enemy:GetLocation()) < 900)
			or ((sit == "farm" or sit == "push") and creeps >= 3 and #foes == 0) then
			if not L.Sloppy(ctx, "wkguard", 0.3, 10) then return L.O(GUARD, "self", "skeletons " .. sit, 0.4) end
		end
	end
	return nil
end

-- Fight read: with the revive up he has another life (a strong WK counts it; the core's read does not). The bot's
-- own entry only: the core's numbers with the effective hp raised (knob kl_wk_reinc_ehp, he rises with full hp).
local inPower = false
function H.Power(ctx, rec)
	if rec ~= ctx or inPower or not reincUp(ctx) or not L.Knows(ctx, "wkreinc", 0.3) then return nil end
	inPower = true
	local ok, p = pcall(Fight.Power, ctx, rec)
	inPower = false
	if not ok or type(p) ~= "table" or p.ehp == nil then return nil end
	p.ehp = p.ehp * U.knob("kl_wk_reinc_ehp", 1.8)
	return p
end
return H
