-- KuroLadder engine: helpers for the heroes_d hero modules (Muerta ... Lone Druid). Shared hero helpers live in
-- heroes/hlib.lua; this file only adds what the heroes_d batch needs and hlib does not have: units the hero
-- controls (summons, illusions, clones, the Spirit Bear, brewlings, familiars, persuaded creeps) and a few geometry
-- questions (what stands behind a target, trees near a place).
--
-- UNIT CONTROL CONTRACT (proposal; the core does not call it yet, see heroes-d-report.md):
--   H.Minion(ctx, unit) -> minion order or nil (nil = the core's default for that unit)
--   minion order = { kind = "attack" | "amove" | "move" | "cast" | "hold", target = unit handle or E record,
--                    loc = Vector, ability = name (an ability of the unit), on = "target" | "point" | "self",
--                    why = "trace text" }
--   ctx is the OWNER's ctx (its fight read, view, rating, intent); `unit` is the controlled unit's handle.
--   The core would call it from MinionThink(hMinionUnit) for engine bots, apply the owner's rating (reaction, APM
--   budget shared with the hero, attention lapses) and issue the order with the unit's own Action_*.
--   Hero files never issue Action_* themselves: they only return these orders.
--
-- Lives in heroes/lib/ with the other per-batch helpers (hlib_heroes_a.lua): files there are not hero modules, so it
-- names no hero (test_kl_heroes_load.py skips hlib* and lib/).
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local D = {}
local sqrt = math.sqrt

-- ------------------------------------------------------------------------------------------- minion orders
function D.MO(kind, why, extra)
	local o = { kind = kind, why = why }
	if extra ~= nil then for k, v in pairs(extra) do o[k] = v end end
	return o
end

local function ownerOf(u)
	local ok, id = pcall(u.GetPlayerOwnerID, u)
	if ok and type(id) == "number" then return id end
	return nil
end
D.OwnerOf = ownerOf
local function nameOf(u)
	local ok, n = pcall(u.GetUnitName, u)
	return ok and n or ""
end
D.NameOf = nameOf

-- Units this hero controls (alive, not the hero itself), optionally filtered by `pred(unit, name)`.
-- Cached per frame on the bot's hero memory.
function D.Owned(ctx, pred)
	local m = L.Mem(ctx)
	local t = GameTime()
	if m.ownedAt ~= t or m.owned == nil then
		local out = {}
		local ok, list = pcall(GetUnitList, UNIT_LIST_ALLIES)
		if ok and type(list) == "table" then
			for i = 1, #list do
				local u = list[i]
				if u ~= ctx.bot and U.valid(u) and ownerOf(u) == ctx.pid then out[#out + 1] = u end
			end
		end
		m.owned, m.ownedAt = out, t
	end
	if pred == nil then return m.owned end
	local out = {}
	for _, u in ipairs(m.owned) do if pred(u, nameOf(u)) then out[#out + 1] = u end end
	return out
end
-- Owned units whose name contains `pat` (plain find).
function D.OwnedNamed(ctx, pat)
	return D.Owned(ctx, function(_, n) return n:find(pat, 1, true) ~= nil end)
end

-- Is the ability of a controlled unit castable now (trained, shown, off cooldown, mana, unit not stunned)?
function D.UnitReady(unit, name)
	if not U.valid(unit) then return nil end
	local ok, ab = pcall(unit.GetAbilityByName, unit, name)
	if not ok or ab == nil then return nil end
	local okL, lv = pcall(ab.GetLevel, ab)
	if okL and type(lv) == "number" and lv < 1 then return nil end
	local okH, hid = pcall(ab.IsHidden, ab)
	if okH and hid then return nil end
	local okS, st = pcall(unit.IsStunned, unit)
	if okS and st then return nil end
	local okF, fc = pcall(ab.IsFullyCastable, ab)
	if not okF or not fc then return nil end
	return ab
end

local function uloc(u)
	if u == nil then return nil end
	if U.isRec(u) then return u.loc end
	if not U.valid(u) then return nil end
	return u:GetLocation()
end
D.Loc = uloc
local function hpPct(u)
	if U.isRec(u) then return L.HpPct(u) end
	if not U.seen(u) then return 1 end
	local ok1, h = pcall(u.GetHealth, u)
	local ok2, mx = pcall(u.GetMaxHealth, u)
	if ok1 and ok2 and type(h) == "number" and type(mx) == "number" and mx > 0 then return h / mx end
	return 1
end
D.HpPct = hpPct

-- The enemy (record) nearest a place among the bot's live foes, within r.
function D.FoeNear(ctx, loc, r)
	local best, bd
	for _, v in ipairs(ctx.foes) do
		if v.live and v.unit ~= nil and v.loc ~= nil then
			local d = U.dist(loc, v.loc)
			if d <= r and (bd == nil or d < bd) then best, bd = v, d end
		end
	end
	return best, bd
end
-- the enemy creep (lane or neutral) nearest a place within r
function D.CreepNear(ctx, loc, r)
	local best, bd
	for _, list in ipairs({ ctx.creeps.enemy or {}, ctx.creeps.neutral or {} }) do
		for i = 1, #list do
			local c = list[i]
			if U.valid(c) then
				local d = U.dist(loc, c:GetLocation())
				if d <= r and (bd == nil or d < bd) then best, bd = c, d end
			end
		end
	end
	return best, bd
end

-- Default behaviour of a fighting summon / illusion / clone-like unit:
--   retreat with the hero, fight what the hero fights (its focus, else the nearest hero), farm the creeps the hero
--   farms, stay out of the lane's creep wave while laning, else follow the hero.
--   o.leash (how far from the hero it may go, default 1200), o.farm (clear creeps in farm / push, default true),
--   o.lane ("follow" | "hit": stand behind the hero, or hit the wave too)
-- A weak player does not micro: his units walk after him and hit whatever is close (an a-move on the hero's spot).
function D.Basic(ctx, unit, o)
	-- the engine's minion layer (kl/minion) plays the default for every unit; this baseline only runs without it
	if D.layer then return nil end
	o = o or {}
	local here = uloc(unit)
	if here == nil then return nil end
	local me, F, sit = ctx.me, ctx.fight, ctx.sit
	local leash = o.leash or 1200
	if not L.Knows(ctx, "micro" .. (o.key or ""), o.need or 0.35) then
		if U.dist(here, me.loc) > 350 or sit == "retreat" then return D.MO("amove", "follow (no micro)", { loc = me.loc }) end
		return nil
	end
	if sit == "retreat" then
		local to = ctx.safe or me.loc
		return D.MO("move", "retreat with hero", { loc = to })
	end
	if sit == "fight" or sit == "gank" then
		local v = F and F.target
		if v ~= nil and v.live and v.unit ~= nil and v.alive and v.loc ~= nil and U.dist(v.loc, me.loc) <= leash then
			return D.MO("attack", "hit focus", { target = v.unit })
		end
		local w = D.FoeNear(ctx, here, 700)
		if w ~= nil then return D.MO("attack", "hit nearest hero", { target = w.unit }) end
	end
	if (sit == "farm" or sit == "push" or sit == "defend") and o.farm ~= false then
		local c = D.CreepNear(ctx, me.loc, 900)
		if c ~= nil then return D.MO("attack", "farm", { target = c }) end
	end
	if sit == "lane" and o.lane ~= "hit" then
		local spot = U.toward(me.loc, ctx.safe or me.loc, 200)
		if U.dist(here, spot) > 250 then return D.MO("move", "behind hero", { loc = spot }) end
		return D.MO("hold", "lane wait")
	end
	if U.dist(here, me.loc) > 400 then return D.MO("move", "follow", { loc = U.toward(me.loc, here, 150) }) end
	return nil
end

-- Neutral creep actives (their rows are not in kl/data/abilities.lua): how each is cast. Names from kl/data/units.lua;
-- the kinds are GUESSES from the tooltips: "aoe" (no target, hits around the creep), "unit" (enemy unit),
-- "point" (enemy place), "heal" / "buff" (ally unit). range / radius are rough.
D.NEUTRAL = {
	centaur_khan_war_stomp = { kind = "aoe", radius = 250, disable = true },
	big_thunder_lizard_slam = { kind = "aoe", radius = 300, disable = true },
	polar_furbolg_ursa_warrior_thunder_clap = { kind = "aoe", radius = 300, disable = true },
	spawnlord_master_stomp = { kind = "aoe", radius = 300, disable = true },
	eimermole_miners_slam = { kind = "aoe", radius = 250 },
	giant_wolf_intimidate = { kind = "aoe", radius = 300 },
	mud_golem_hurl_boulder = { kind = "unit", range = 800, disable = true },
	mud_golem_hurl_big_boulder = { kind = "unit", range = 800, disable = true },
	dark_troll_warlord_ensnare = { kind = "unit", range = 550, disable = true },
	satyr_trickster_purge = { kind = "unit", range = 350, disable = true },
	satyr_soulstealer_mana_burn = { kind = "unit", range = 600 },
	harpy_storm_chain_lightning = { kind = "unit", range = 900 },
	ice_shaman_incendiary_bomb = { kind = "unit", range = 700 },
	spawnlord_master_freeze = { kind = "unit", range = 600, disable = true },
	kobold_disarm = { kind = "unit", range = 400 },
	warpine_raider_seed_shot = { kind = "unit", range = 600 },
	enraged_wildkin_hurricane = { kind = "unit", range = 600, disable = true },
	black_dragon_fireball = { kind = "point", range = 750 },
	satyr_hellcaller_shockwave = { kind = "point", range = 800 },
	ogre_bruiser_ogre_smash = { kind = "point", range = 300, disable = true },
	forest_troll_high_priest_heal = { kind = "heal", range = 350 },
	ogre_magi_frost_armor = { kind = "buff", range = 600 },
}

-- The castable abilities of a controlled unit (slots 0..5): { {name, ab, spec}, ... }; spec from D.NEUTRAL, else
-- made from the data row (summons that have one), else skipped.
function D.UnitSpells(unit)
	local out = {}
	for slot = 0, 5 do
		local ok, ab = pcall(unit.GetAbilityInSlot, unit, slot)
		if ok and ab ~= nil then
			local okN, name = pcall(ab.GetName, ab)
			if okN and type(name) == "string" and D.UnitReady(unit, name) ~= nil then
				local spec = D.NEUTRAL[name]
				local row = Cast.Data[name]
				if spec == nil and row ~= nil and row.behavior ~= "passive" then
					local e = row.effect or {}
					local kind = (row.behavior == "target" and "unit") or (row.behavior == "point" and "point") or "aoe"
					if row.team == "ally" then kind = (e.heal and "heal") or "buff" end
					spec = { kind = kind, range = Cast.AtLevel(row.castRange, 1) or 0, radius = Cast.AtLevel(row.radius, 1) or 250,
						disable = (e.stun or e.hex or e.root or e.silence or e.sleep or e.cyclone) ~= nil }
				end
				if spec ~= nil then out[#out + 1] = { name = name, ab = ab, spec = spec } end
			end
		end
	end
	return out
end
-- A cast for a controlled creep (persuaded / dominated neutrals, summons): a disable or nuke on the focus or the
-- nearest enemy hero in reach, an area spell with a hero in it, a heal / buff on a hurt ally. Nil when nothing fits.
function D.CreepSpell(ctx, unit)
	local here = uloc(unit)
	if here == nil then return nil end
	for _, s in ipairs(D.UnitSpells(unit)) do
		local sp = s.spec
		local reach = math.max(sp.range or 0, sp.radius or 0, 150)
		if sp.kind == "heal" or sp.kind == "buff" then
			local a = D.AllyInTrouble(ctx, reach + 300, sp.kind == "heal" and 0.6 or 0.8)
			if a ~= nil and a.unit ~= nil then return D.MO("cast", "creep " .. s.name, { ability = s.name, on = "target", target = a.unit }) end
		else
			local v = ctx.fight and ctx.fight.target
			if v == nil or not v.live or v.unit == nil or v.loc == nil or U.dist(here, v.loc) > reach + 50 then v = D.FoeNear(ctx, here, reach + 50) end
			if v ~= nil and not L.Immune(v) and not (sp.disable and L.Disabled(v)) then
				if sp.kind == "unit" then return D.MO("cast", "creep " .. s.name, { ability = s.name, on = "target", target = v.unit }) end
				if sp.kind == "point" then return D.MO("cast", "creep " .. s.name, { ability = s.name, on = "point", loc = v.loc }) end
				if sp.kind == "aoe" and U.dist(here, v.loc) <= (sp.radius or 250) - 30 then
					return D.MO("cast", "creep " .. s.name, { ability = s.name, on = "self" })
				end
			end
		end
	end
	return nil
end

-- ------------------------------------------------------------------------------------------- geometry
-- Units (handles or records) in the strip from `a` past `b` (the shot's line continued `len` beyond b), width w,
-- other than `skip`: what a ricochet / continuing projectile meets behind its first target.
function D.Behind(a, b, len, w, units, skip)
	local dx, dy = b.x - a.x, b.y - a.y
	local l = sqrt(dx * dx + dy * dy)
	if l < 1 then return {} end
	local e = Vector(b.x + dx / l * len, b.y + dy / l * len, 0)
	local out = {}
	for i = 1, #units do
		local u = units[i]
		if u ~= skip and not (U.isRec(u) and u.unit ~= nil and u.unit == skip) then
			local p = uloc(u)
			if p ~= nil then
				local d, f = L.SegDist(b, e, p)
				if f > 0 and f <= 1 and d <= w then out[#out + 1] = u end
			end
		end
	end
	return out
end
-- trees within r of a place: { {id, loc}, ... } nearest first (from the bot's own nearby trees)
function D.Trees(ctx, loc, r)
	local ok, ids = pcall(ctx.bot.GetNearbyTrees, ctx.bot, 1600)
	local out = {}
	if not ok or type(ids) ~= "table" then return out end
	for _, id in ipairs(ids) do
		local okT, p = pcall(GetTreeLocation, id)
		if okT and p ~= nil and U.dist(p, loc) <= r then out[#out + 1] = { id = id, loc = p } end
	end
	table.sort(out, function(x, y) return U.dist2(x.loc, loc) < U.dist2(y.loc, loc) end)
	return out
end
-- number of enemy heroes (live records) within r of loc, and the list
function D.FoesAt(ctx, loc, r)
	local list = L.Foes(ctx, r, loc)
	return #list, list
end
-- creeps (enemy lane + neutral) within r of loc
function D.CreepsAt(ctx, loc, r)
	return L.CreepsAt(ctx, loc, r)
end
-- is any ally hero (record) in trouble near a place: hp under pct and an enemy within 600 of him
function D.AllyInTrouble(ctx, r, pct)
	local best, bh
	for _, a in ipairs(L.Allies(ctx, r)) do
		if (a.hpPct or 1) < pct and #L.Foes(ctx, 650, a.loc) > 0 and (bh == nil or a.hpPct < bh) then best, bh = a, a.hpPct end
	end
	return best
end

return D
