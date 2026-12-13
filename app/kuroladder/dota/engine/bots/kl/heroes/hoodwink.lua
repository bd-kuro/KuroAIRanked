-- Hoodwink (heroes2). Position: 4 (and 2 / 3).
--
-- Acorn Shot (unit 675-750, 10-19 s cd): an attack that bounces 2-5 times between units (100% slow for 0.3 s each).
--   Strong use: on the hero with other heroes / creeps near it for the bounces, lane harass, the finish.
-- Bushwhack (point 1000, 275 radius, 12-15 s cd): heroes inside are pulled to the nearest tree and stunned 1.4-2 s;
--   without a tree in the net nothing is held. Strong use: on heroes next to trees; weak use: in open ground.
-- Scurry (no target): speed and evasion. Strong use: the escape, the catch.
-- Sharpshooter (ultimate, point 3000): charges up to 3 s, released (Sharpshooter Release) as a 125-wide arrow for up
--   to 550-1200 damage and a slow. Strong use: on a held target (Bushwhack, a team-mate's stun) or one that cannot dodge,
--   released when charged; weak use: on a free walker, released at once (little damage).
-- Mistwoods Wayfarer (innate). Decoy (scepter) / Hunter's Boomerang (shard) stay with the generic rules.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local World = require(GetScriptDirectory() .. "/kl/world")
local H = {}
H.name = "npc_dota_hero_hoodwink"

local ACORN, BUSH, SCURRY, SHARP, RELEASE = "hoodwink_acorn_shot", "hoodwink_bushwhack", "hoodwink_scurry", "hoodwink_sharpshooter",
	"hoodwink_sharpshooter_release"
H.spells = { [ACORN] = { manual = true }, [BUSH] = { manual = true }, [SCURRY] = { manual = true }, [SHARP] = { manual = true },
	[RELEASE] = { manual = true } }
H.items = { item_force_staff = { mode = "escape" } }

-- a tree within the net around loc (what Bushwhack needs to hold anybody)
function H.TreeNear(ctx, loc, r)
	local ok, trees = pcall(ctx.bot.GetNearbyTrees, ctx.bot, 1600)
	if not ok or type(trees) ~= "table" then return false end
	for _, id in ipairs(trees) do
		local p = GetTreeLocation(id)
		if p ~= nil and U.dist(p, loc) <= r then return true end
	end
	return false
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local t = GameTime()

	-- 0. Sharpshooter charging: release when charged enough (a weak one lets go at once), the target re-read live
	if hm.sharpAt ~= nil and Cast.Ready(ctx, RELEASE) then
		local held = t - hm.sharpAt
		local want = L.Sloppy(ctx, "sharpearly", 0.7, 6) and 0.4 or 2.2
		local w = hm.sharpPid and World.Enemy(ctx, hm.sharpPid)
		local lost = w == nil or not w.alive or not w.live or w.loc == nil
		if held >= want or (lost and held > 0.8) or held > 2.9 then
			hm.sharpAt = nil
			return L.O(RELEASE, "self", "sharpshooter release", 0.95, { instant = true })
		end
		return nil
	end
	if hm.sharpAt ~= nil and t - hm.sharpAt > 6 then hm.sharpAt = nil end

	local foes = L.Foes(ctx, 1600)
	if #foes == 0 then return nil end
	local go = (sit == "fight" or sit == "gank") and (F.shouldFight or F.targetWhy == "kill")
	local v = F.target
	if v ~= nil and (v.unit == nil or not v.live) then v = nil end

	-- 1. Scurry out
	if sit == "retreat" and Cast.Ready(ctx, SCURRY) and me.lastHitByHero < 2 then return L.O(SCURRY, "self", "scurry out", 0.85, { instant = true }) end

	-- 2. Bushwhack: heroes with a tree in the net (a weak Hoodwink throws it in open ground)
	if Cast.Ready(ctx, BUSH) and (go or sit == "lane" or sit == "retreat") then
		local range = Cast.Range(ctx, BUSH)
		local r = Cast.Radius(ctx, BUSH)
		if r <= 0 then r = 275 end
		local loc, n = Cast.BestAoE(ctx, L.Foes(ctx, range + r), r - 50, range)
		if loc ~= nil and n >= 1 and (H.TreeNear(ctx, loc, r + 50) or L.Sloppy(ctx, "bushopen", 0.6, 6)) then
			return L.O(BUSH, "point", "bushwhack " .. n, 0.82, { loc = loc })
		end
	end

	-- 3. Sharpshooter on a held / slowed target in a fight
	if Cast.Ready(ctx, SHARP) and go and v ~= nil and not L.Immune(v) and L.Dist(ctx, v) < 2000 then
		if L.Disabled(v) or L.Rooted(v) or L.Steady(v) > 0.85 or L.Sloppy(ctx, "sharpfree", 0.6, 8) then
			hm.sharpAt, hm.sharpPid = t + Cast.CastPoint(ctx, SHARP) + 0.1, v.pid
			return L.O(SHARP, "point", "sharpshooter", 0.85, { loc = v.loc })
		end
	end

	-- 4. Acorn Shot: the finish, the fight, lane harass
	if Cast.Ready(ctx, ACORN) then
		local range = Cast.Range(ctx, ACORN) + 100
		local dmg = function(w) return Cast.Resist(w, Cast.Val(ctx, ACORN, "acorn_shot_damage") + me.dmg * Cast.Val(ctx, ACORN, "base_damage_pct") / 100, "physical") end
		for _, w in ipairs(L.Foes(ctx, range)) do
			if L.Kills(ctx, "ac" .. w.pid, dmg(w), w, 0.4) then return L.O(ACORN, "target", "acorn kill", 0.82, { target = w.unit }) end
		end
		if v ~= nil and L.Dist(ctx, v) < range then
			if go then return L.O(ACORN, "target", "acorn", 0.65, { target = v.unit }) end
			if sit == "lane" and me.manaPct > L.Est(ctx, "acmana", 0.55) and ctx.danger < 0.85 then return L.O(ACORN, "target", "acorn harass", 0.45, { target = v.unit, walk = false }) end
		end
	end

	-- 5. Scurry for the catch
	if go and Cast.Ready(ctx, SCURRY) and v ~= nil and L.Dist(ctx, v) > me.range + 100 then return L.O(SCURRY, "self", "scurry chase", 0.5, { instant = true }) end
	return nil
end
return H
