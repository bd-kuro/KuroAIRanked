-- Io (wisp) (heroes_c). Position: 4 / 5.
--
-- Tether (ally unit 1600, latches at 700, 12 s cd): links Io to a team-mate; heals and mana Io gets are shared
--   (55-115% amp), the link slows enemies who cross it, Io follows. Strong use: on the core he plays for, all game,
--   in lane (the shared regen wins the lane), in fights (the core gets the Overcharge and the heals); broken when the
--   team-mate dies or drags him into death; weak use: on another support, or forgotten.
-- Spirits (no target, 15 s cd): five spirits circle him for 15 s, exploding on heroes; In / Out toggles pull them in or
--   push them out (200-650). Strong use: in fights with the radius set to the distance of the enemy; weak use: left at
--   the default radius while the enemy stands inside or outside the ring.
-- Overcharge (no target, 16-25 s cd, 7 s): attack speed, regen and spell amp for Io and the tethered team-mate.
--   In fights while tethered.
-- Relocate (ultimate, point anywhere, 3-3.5 s delay, 70-90 s cd): Io and the tethered team-mate teleport there and
--   come back after 12 s. Strong use: the core and Io join a fight across the map, the save home of a team-mate in a
--   lost fight (cast early: the delay); weak use: cast too late (dead in the delay) or with nobody tethered.
-- Equilibrium (innate passive).
-- Combos: Tether the core -> Overcharge -> Spirits; Tether -> Relocate onto a fight / home.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_wisp"

local TETHER, SPIRITS, OVER, SIN, SOUT, RELOC, BREAK = "wisp_tether", "wisp_spirits", "wisp_overcharge", "wisp_spirits_in",
	"wisp_spirits_out", "wisp_relocate", "wisp_tether_break"
H.spells = { [TETHER] = { manual = true }, [SPIRITS] = { manual = true }, [OVER] = { manual = true }, [SIN] = { manual = true },
	[SOUT] = { manual = true }, [RELOC] = { manual = true }, [BREAK] = { manual = true } }
H.items = { item_glimmer_cape = { mode = "save" } }

-- the team-mate Io plays for: the lowest position core in reach (a weak Io takes whoever is nearest)
local function partner(ctx, r)
	local best, bv
	local smart = L.Knows(ctx, "tethercore", 0.3)
	for _, a in ipairs(L.Allies(ctx, r)) do
		local val = smart and (10 - (a.pos or 3)) * 1000 - L.Dist(ctx, a) or -L.Dist(ctx, a)
		if bv == nil or val > bv then best, bv = a, val end
	end
	return best
end
-- the tethered team-mate, while the bot believes the link holds
local function tethered(ctx)
	local m = L.Mem(ctx)
	local cast, at = L.CastSince(ctx, TETHER, (m.tetherSeen or -1) + 0.01)
	if cast then m.tetherSeen, m.tether = at, m.tetherPlan end
	local u = m.tether
	if u == nil then return nil end
	if not U.valid(u) or U.dist(u:GetLocation(), ctx.me.loc) > 1600 then m.tether = nil return nil end
	return u
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local foes = L.Foes(ctx, 1500)
	local go = (sit == "fight" or sit == "gank" or sit == "defend") and (F.shouldFight or F.targetWhy == "kill" or sit == "defend")
	local v = F.target
	if v ~= nil and (not v.live or v.unit == nil) then v = nil end
	local tied = tethered(ctx)

	-- 1. Relocate: home with the tethered team-mate out of a lost fight (cast early), or onto a team fight far away
	if Cast.Ready(ctx, RELOC) then
		if tied ~= nil and (sit == "retreat" or (sit == "fight" and F.shouldLeave)) and #foes > 0 and ctx.fountain ~= nil then
			local ok, hp = pcall(tied.GetHealth, tied)
			local okM, mx = pcall(tied.GetMaxHealth, tied)
			local low = ok and okM and hp / math.max(1, mx) < 0.5
			if (low or me.hpPct < 0.4) and L.Dist(ctx, ctx.fountain) > 4000 then
				return L.O(RELOC, "point", "relocate home", 0.9, { loc = ctx.fountain })
			end
		end
		if tied ~= nil and #foes == 0 and (sit == "farm" or sit == "idle" or sit == "travel" or sit == "push") then
			for _, a in pairs(ctx.W and ctx.W.allies or {}) do
				if a.alive and a.loc ~= nil and a.intent ~= nil and a.intent.kind == "fight" and a.pid ~= ctx.pid
					and U.dist(a.loc, me.loc) > 5000 and L.Knows(ctx, "relocjoin", 0.45) then
					return L.O(RELOC, "point", "relocate to fight", 0.75, { loc = U.toward(a.loc, me.loc, 400) })
				end
			end
		end
	end

	-- 2. Tether: the core, when not already tied
	if Cast.Ready(ctx, TETHER) and tied == nil and not L.Sloppy(ctx, "tetherforget", 0.5, 15) then
		local p = partner(ctx, Cast.Range(ctx, TETHER))
		if p ~= nil and (go or sit == "lane" or sit == "retreat" or sit == "push" or sit == "defend" or sit == "follow") then
			hm.tetherPlan = p.unit
			return L.O(TETHER, "target", "tether " .. (p.name or "?"), go and 0.75 or 0.5, { target = p.unit })
		end
	end
	-- break a tether that drags him into a fight he cannot live through
	if tied ~= nil and Cast.Ready(ctx, BREAK) and me.hpPct < 0.2 and #L.Foes(ctx, 600) >= 2 and not Cast.Ready(ctx, RELOC) then
		hm.tether = nil
		return L.O(BREAK, "self", "break tether", 0.8, { instant = true })
	end

	-- 3. Overcharge: in the fight, tied (or alone when hit)
	if Cast.Ready(ctx, OVER) and go and #foes > 0 and (tied ~= nil or me.lastHitByHero < 2) then
		return L.O(OVER, "self", "overcharge", 0.65)
	end

	-- 4. Spirits: in the fight, then the ring set to the enemy's distance
	local spiritsOn = L.CastSince(ctx, SPIRITS, GameTime() - 15)
	if Cast.Ready(ctx, SPIRITS) and (go or (sit == "lane" and me.manaPct > 0.6)) and #L.Foes(ctx, 800) > 0 then
		return L.O(SPIRITS, "self", "spirits", 0.6)
	end
	if spiritsOn and v ~= nil and not L.Sloppy(ctx, "spiritsring", 0.7, 6) then
		local d = L.Dist(ctx, v)
		local hm2 = L.Mem(ctx)
		if d > 520 and Cast.Ready(ctx, SOUT) and not L.ToggleOn(ctx, SOUT) and hm2.ring ~= "out" then
			hm2.ring = "out"
			return L.O(SOUT, "toggle", "spirits out", 0.55, { instant = true })
		elseif d < 330 and Cast.Ready(ctx, SIN) and not L.ToggleOn(ctx, SIN) and hm2.ring ~= "in" then
			hm2.ring = "in"
			return L.O(SIN, "toggle", "spirits in", 0.55, { instant = true })
		end
	end
	return nil
end
return H
