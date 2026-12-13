-- Clinkz (heroes_a). Positions: 1, 2, 4.
--
-- Strafe (no target, 3.5 s: +120-240 attack speed, +200 range): his burst. Strong use: when he starts hitting a hero he
--   can kill or the fight is on, on Roshan / a tower, on a big camp late; weak use: popped while walking up (half of it
--   spent out of range).
-- Searing Arrows (attack modifier, autocast, 10 mana: +20-65 physical per arrow): on every hit on a hero; at the top
--   not on lane creeps (the mana is the lane's harass).
-- Death Pact (creep 700: eats it for 175-400 health for 45 s): before a fight / gank on the biggest creep near, and when
--   low to keep farming. Weak use: on a small creep, or forgotten.
-- Burning Barrage (shard, channel 2 s in a direction): a line of arrows; on two heroes in a line that cannot reach him.
-- Burning Army (scepter, vector): not cast.
-- Skeleton Walk (ult, 35-45 s invisibility and speed, archers when it breaks): the walk to a pick (unseen, then Strafe)
--   and the escape. Weak use: pressed with a sentry / gem next to him, or attacking out of it into five.
-- Infernal Shred (innate): his hits shred armor.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local A = require(GetScriptDirectory() .. "/kl/heroes/lib/hlib_heroes_a")
local H = {}
H.name = "npc_dota_hero_clinkz"

local STRAFE, ARROWS, PACT, BARRAGE, ARMY, WALK = "clinkz_strafe", "clinkz_searing_arrows", "clinkz_death_pact", "clinkz_burning_barrage",
	"clinkz_burning_army", "clinkz_wind_walk"
H.spells = { [STRAFE] = { manual = true }, [ARROWS] = { manual = true }, [PACT] = { manual = true }, [BARRAGE] = { manual = true },
	[ARMY] = { manual = true }, [WALK] = { manual = true }, clinkz_tar_bomb = { manual = true } }
H.items = { bkb = { minHeroes = 2 }, item_hurricane_pike = { mode = "escape" } }

local function invis(ctx) return ctx.me.invis or A.Modifier(ctx.bot, "modifier_clinkz_wind_walk") end
-- the biggest creep (lane or neutral) in Death Pact range
local function pactCreep(ctx)
	local range = Cast.Range(ctx, PACT) + 50
	local best, bh
	for _, list in ipairs({ ctx.creeps.enemy, ctx.creeps.neutral or {} }) do
		for _, c in ipairs(list) do
			if U.valid(c) and U.dist(ctx.me.loc, c:GetLocation()) < range then
				local ok, anc = pcall(c.IsAncientCreep, c)
				if not (ok and anc) then
					local h = c:GetMaxHealth()
					if bh == nil or h > bh then best, bh = c, h end
				end
			end
		end
	end
	return best, bh
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1500)
	local go = A.Go(ctx, sit)
	local v = A.Target(ctx)
	local hidden = invis(ctx)

	-- 1. Skeleton Walk: out, or in to a pick that is still out of reach
	if Cast.Ready(ctx, WALK) and not hidden then
		if sit == "retreat" and #L.Foes(ctx, 1000) > 0 then return L.O(WALK, "self", "skeleton walk out", 0.9) end
		if go and v ~= nil and L.Dist(ctx, v) > me.range + 400 and L.Knows(ctx, "walkin", 0.3) then return L.O(WALK, "self", "skeleton walk in", 0.72) end
	end
	-- 2. Death Pact: before the fight, or low in a fight / farm
	if Cast.Ready(ctx, PACT) and not hidden then
		local c, mh = pactCreep(ctx)
		if c ~= nil then
			local want = (go and me.hpPct < 0.9) or me.hpPct < 0.5
			if want and (mh >= 500 or L.Sloppy(ctx, "pactsmall", 0.6, 6)) then return L.O(PACT, "target", "death pact", 0.7, { target = c }) end
		end
	end
	if #foes == 0 then return nil end
	if hidden and v ~= nil and L.Dist(ctx, v) > me.range + 50 then return nil end      -- the first hit opens
	if v == nil or L.Immune(v) then return nil end
	local d = L.Dist(ctx, v)

	-- 3. Strafe when he starts hitting the hero he can kill / in a fight
	if Cast.Ready(ctx, STRAFE) and (go or (sit == "lane" and (F.killChance or 0) > 0.5)) then
		local reach = me.range + 200 + 50
		if L.Sloppy(ctx, "strafewalk", 0.6, 5) then reach = reach + 600 end
		if d < reach then return L.O(STRAFE, "self", "strafe", 0.75) end
	end
	-- 4. Burning Barrage (shard): two heroes in a line and nobody on him
	if Cast.Ready(ctx, BARRAGE) and go and #L.Foes(ctx, 450) == 0 then
		local endp = U.toward(me.loc, v.loc, 850)
		local n = 0
		for _, w in ipairs(A.Hittable(ctx, 900)) do if L.SegDist(me.loc, endp, w.loc) <= 124 then n = n + 1 end end
		if n >= 2 then return L.O(BARRAGE, "point", "burning barrage", 0.65, { loc = v.loc }) end
	end
	-- 5. Searing Arrows on the hero he hits
	if Cast.Ready(ctx, ARROWS) and d < me.range + 100 and (go or sit == "lane" or sit == "retreat") then
		if sit ~= "lane" or me.manaPct > 0.35 then return L.O(ARROWS, "target", "searing arrows", 0.55, { target = v.unit, attack = true, walk = false }) end
	end
	return nil
end

-- a big camp late: Strafe on it when the hp is worth it
function H.Farm(ctx, group)
	if not Cast.Ready(ctx, STRAFE) or ctx.me.level < 10 then return nil end
	if (group.hp or 0) > ctx.me.dmg * 12 and L.CountAt(group.units or {}, ctx.me.loc, ctx.me.range + 100) >= 2 and L.Knows(ctx, "strafefarm", 0.3) then
		return L.O(STRAFE, "self", "strafe farm", 0.35)
	end
	return nil
end
return H
