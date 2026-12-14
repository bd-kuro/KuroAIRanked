-- KuroLadder engine: playing a hero from data. For every castable spell the spec (tags, effect, behaviour; from
-- kl/data/abilities.lua, the built-in table, the hero module's H.spells, or the live ability when nothing else
-- knows it) decides which situations it is for; this file turns that into one order per frame. It is also the
-- fallback for the parts of a hero a module does not write: the skill order and the item build (section 4 below).
-- A hero module's `use` table for a spell overrides the defaults below:
--   use = { fight = true | { minHeroes = n, orKill = true }, harass = { minMana = 0.5 } | false,
--           lasthit = { minKills = 1 } | false, farm = { minUnits = 3, minMana = 0.4 } | false,
--           escape = true, save = true, chaser = true, buff = true, summon = true }
--
-- What any hero gets from here (heroes_fix, 13 Dec):
--   disables on the focus (not stacked on a held hero), AoE where it hits most, single-target nukes, ultimates only for
--   two heroes or a kill; steroids and summons at the start of a fight (self, or the core ally for an ally buff);
--   heals / shields on the most hurt ally in a fight and on a dying one anywhere; escapes and chaser-stops in a retreat;
--   cheap nukes as lane harass; AoE and summons to clear waves and camps; toggles kept in the state that fits the moment
--   (an aura that burns mana or hp only while something is in it, an attack toggle on) and never flipped back and forth.
--   Vector-targeted spells are not cast (the order API has no vector order). Records are re-checked every frame
--   (INTERFACES rev 3 point 9): nothing here keeps a unit across frames.
local U = require(GetScriptDirectory() .. "/kl/util")
local Rating = require(GetScriptDirectory() .. "/kl/rating")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local M = {}
local max, min = math.max, math.min

local DISABLE = { "stun", "hex", "root", "sleep", "taunt", "fear", "silence" }
-- Toggles the generic rules never touch: they need a hero's own judgment (Morphling's stat shift).
local TOGGLE_SKIP = { morphling_morph_agi = true, morphling_morph_str = true }

-- an enemy record usable this frame (point 9: live, alive, a place, a handle)
local function liveRec(v)
	return v ~= nil and v.live and v.alive ~= false and v.loc ~= nil and v.unit ~= nil
end
M.LiveRec = liveRec

-- The situations a spell is for, from its spec.
local function uses(spec)
	if spec.useDone then return spec.use end
	local use = spec.use or {}
	local t, e = spec.tagset or {}, spec.effect or {}
	local function def(k, v) if use[k] == nil then use[k] = v end end
	local disable = false
	for _, d in ipairs(DISABLE) do if e[d] ~= nil or t[d] then disable = true end end
	spec.isDisable = disable and (e.stun ~= nil or e.hex ~= nil or e.root ~= nil or e.sleep ~= nil or e.taunt ~= nil or e.fear ~= nil
		or t.stun or t.hex or t.root)
	local dmg = spec.damage ~= nil or spec.dps ~= nil or t.nuke or t.dot
	local team = spec.team or "enemy"
	-- a damage spell centred on the caster that the data files mark as "ally" (Eclipse, Bedlam): it hits enemies
	if (team == "ally" or team == "self") and spec.behavior == "none" and (t.nuke or t.dot) and not (t.heal or e.heal ~= nil) then
		team = "enemy"
		spec.teamFix = "enemy"
	end
	local summon = t.summon or e.summon ~= nil or e.illusion ~= nil
	if team == "enemy" or team == "both" then
		if disable or dmg or t.debuff or t.slow or e.slow ~= nil then def("fight", true) end
		if disable or e.slow ~= nil or t.slow then def("chaser", true) end
		if dmg and not spec.ult then
			def("harass", { minMana = 0.55 })
			if spec.flags and spec.flags.aoe or t.aoe or spec.behavior == "none" or t.farm or t.wave then def("farm", { minUnits = 3, minMana = 0.45 }) end
		end
		if use.fight == nil and not (t.escape or t.save or t.heal or t.buff or t.summon) then def("fight", true) end      -- unknown enemy spell: a fight spell
	end
	if t.escape or e.blink ~= nil or e.invis ~= nil then def("escape", true) end
	if t.save or t.heal or e.heal ~= nil or e.shield ~= nil then def("save", true) end
	if t.steroid or t.buff or e.haste ~= nil or e.immune ~= nil then def("buff", true) end
	if summon and not (spec.behavior == "target" and team == "enemy") then
		-- a summon / illusion: at the start of a fight, and to clear when the data says it farms or pushes
		def("summon", true)
		if (t.farm or t.push) and not spec.ult then def("farm", { minUnits = 2, minMana = 0.4 }) end
	end
	if team == "self" and next(use) == nil and spec.behavior == "none" then def("buff", true) end
	spec.use, spec.useDone = use, true
	return use
end
M.Uses = uses

local function teamOf(spec) return spec.teamFix or spec.team or "enemy" end

-- castable spells this frame: { {name, ab, spec, use} ... } (names re-read every 2 s). Toggles and vector spells are
-- not in it (toggles: see toggles() below).
local function kit(ctx)
	local m = ctx.mem
	if m.kitNames == nil or U.every(m, "kit", 2.0) then
		local names = {}
		for slot = 0, 5 do
			local ab = ctx.bot:GetAbilityInSlot(slot)
			if ab ~= nil and not ab:IsPassive() and not ab:IsHidden() and not ab:IsTalent() then names[#names + 1] = ab:GetName() end
		end
		m.kitNames = names
	end
	local out = {}
	local reserve = 0
	if ctx.hero and ctx.hero.Reserve then
		local okR, r = pcall(ctx.hero.Reserve, ctx)
		if okR and type(r) == "number" then reserve = r end
	end
	for i = 1, #m.kitNames do
		local name = m.kitNames[i]
		local ab = Cast.Ready(ctx, name)
		if ab ~= nil and reserve > 0 and ctx.me.mana - ab:GetManaCost() < reserve then ab = nil end
		if ab ~= nil then
			local spec = Cast.Spec(ctx, name)
			if spec.ult == nil then spec.ult = ab:IsUltimate() end
			if spec.behavior ~= "passive" and spec.behavior ~= "toggle" and spec.behavior ~= "vector" and not spec.manual then
				out[#out + 1] = { name = name, ab = ab, spec = spec, use = uses(spec) }
			end
		end
	end
	return out
end
M.Kit = kit

-- How the order is issued for this spec on a target (hero record or unit) or on a group.
local function aimAt(ctx, k, target)
	local spec = k.spec
	local o = { ability = k.name }
	if spec.behavior == "target" then
		o.on, o.target = "target", target
	elseif spec.behavior == "point" then
		o.on, o.target = "point", target
		if spec.aim == "cone" or spec.aim == "line" then o.clamp = true end
		o.aim = "lead"
	elseif spec.behavior == "toggle" or spec.behavior == "vector" then
		return nil
	else
		o.on = "self"
		-- a no-target spell only counts when the target is inside its radius
		local r = Cast.Radius(ctx, k.name)
		local p = Cast.LocOf(target)
		if r > 0 and p ~= nil and U.dist(ctx.me.loc, p) > r - 20 then return nil end
	end
	return o
end

local function inCast(ctx, k, target, pad)
	if k.spec.behavior == "none" or k.spec.behavior == "toggle" then
		local r = Cast.Radius(ctx, k.name)
		if r <= 0 then r = max(250, ctx.me.range + 100) end
		local p = Cast.LocOf(target)
		return p ~= nil and U.dist(ctx.me.loc, p) <= r - 20
	end
	return Cast.InRange(ctx, k.name, target, pad)
end

-- ------------------------------------------------------------------------------------------- toggles
-- What a toggle is kept at: "damage" (an aura that costs mana or hp: on only while an enemy is in it), "heal" (a
-- healing aura: on while a hurt ally is in it), "fight" (an ultimate toggle: on in a fight), "always" (an attack
-- toggle, on). nil = not ours to touch.
local function toggleKind(spec)
	if spec.manual or TOGGLE_SKIP[spec.name] or (spec.flags and spec.flags.hidden) then return nil end
	local t, e = spec.tagset or {}, spec.effect or {}
	if (spec.team == "ally" or spec.team == "self") and (t.heal or e.heal ~= nil) then return "heal" end
	if t.nuke or t.dot or spec.dps ~= nil or spec.damage ~= nil then return "damage" end
	if t.buff or t.steroid or t.gapclose or t.farm then return spec.ult and "fight" or "always" end
	return nil
end
M.ToggleKind = toggleKind

local function toggleWant(ctx, sit, kind, name)
	local me = ctx.me
	if kind == "always" then return true end
	if kind == "fight" then
		if sit ~= "fight" then return false end
		for _, v in ipairs(ctx.foes) do if liveRec(v) and U.dist(me.loc, v.loc) < 900 then return true end end
		return false
	end
	local r = Cast.Radius(ctx, name)
	if r <= 0 then r = 300 end
	if kind == "heal" then
		if me.manaPct < 0.1 then return false end
		if me.hpPct < 0.85 then return true end
		for _, a in ipairs(ctx.allies) do
			if a.alive and a.loc ~= nil and (a.hpPct or 1) < 0.85 and U.dist(me.loc, a.loc) <= r then return true end
		end
		return false
	end
	-- damage aura: an enemy hero in it (fight, lane only when the trade is on), or creeps to clear
	if me.manaPct < 0.08 or me.hpPct < 0.25 then return false end
	if sit == "fight" or sit == "retreat" or sit == "lane" then
		for _, v in ipairs(ctx.foes) do
			if liveRec(v) and not v.immune and U.dist(me.loc, v.loc) <= r + 30 then
				if sit ~= "lane" or ctx.fight.shouldFight then return true end
			end
		end
	end
	if (sit == "farm" or sit == "push") and #ctx.foes == 0 then
		local n = #Cast.Units(ctx, "enemy_creeps", r) + #Cast.Units(ctx, "neutrals", r)
		if n >= 2 then return true end
	end
	return false
end

-- one toggle order, or nil (each toggle is changed at most once a second: no flicker)
local function toggles(ctx, sit)
	local m = ctx.mem
	local names = m.kitNames
	if names == nil then return nil end
	local t = GameTime()
	m.gtog = m.gtog or {}
	for i = 1, #names do
		local name = names[i]
		local spec = Cast.Spec(ctx, name)
		if spec.behavior == "toggle" then
			local kind = toggleKind(spec)
			local ab = kind and Cast.Ready(ctx, name)
			if ab ~= nil and t - (m.gtog[name] or -9) > 1.0 then
				local okS, on = pcall(ab.GetToggleState, ab)
				on = okS and on == true
				local want = toggleWant(ctx, sit, kind, name)
				if want ~= on then
					return { ability = name, on = "toggle", why = (want and "toggle on " or "toggle off ") .. kind, prio = 0.55, instant = true }
				end
			end
		end
	end
	return nil
end

-- ------------------------------------------------------------------------------------------- allies
-- the most hurt ally hero (or the bot) in reach of k under `pct`, with an enemy near it
local function hurtAlly(ctx, k, pct, needFoe)
	local best, bh
	local cands = { { unit = ctx.bot, loc = ctx.me.loc, hpPct = ctx.me.hpPct, self = true } }
	for _, a in ipairs(ctx.allies) do
		if a.alive and a.loc ~= nil and a.unit ~= nil and U.seen(a.unit) then cands[#cands + 1] = a end
	end
	for _, a in ipairs(cands) do
		local hp = a.hpPct or 1
		if hp < pct and (bh == nil or hp < bh) and (a.self or Cast.InRange(ctx, k.name, a.unit, 100)) then
			local foe = not needFoe
			if needFoe then
				for _, v in ipairs(ctx.foes) do if liveRec(v) and U.dist(v.loc, a.loc) < 900 then foe = true break end end
			end
			if foe then best, bh = a, hp end
		end
	end
	return best
end
-- the ally to buff in a fight: the lowest position number (the core) in reach and near the fight, else the bot
local function buffAlly(ctx, k, v)
	local best, bp
	for _, a in ipairs(ctx.allies) do
		if a.alive and a.loc ~= nil and a.unit ~= nil and U.seen(a.unit) and Cast.InRange(ctx, k.name, a.unit, 50)
			and (v == nil or U.dist(a.loc, v.loc) < 900) then
			local p = a.pos or 3
			if bp == nil or p < bp then best, bp = a, p end
		end
	end
	if best ~= nil and (bp or 5) < (ctx.pos or 5) then return best.unit end
	return ctx.bot
end

-- ------------------------------------------------------------------------------------------- the order
local think
function M.Think(ctx, sit)
	local K = kit(ctx)
	local tog = toggles(ctx, sit)
	local o = nil
	if #K > 0 then o = think(ctx, sit, K) end
	-- a save, an escape, a disable or a kill goes first; a toggle is a free instant order otherwise
	if tog ~= nil and (o == nil or (o.prio or 0.5) < 0.8) then
		ctx.mem.gtog[tog.ability] = GameTime()
		return tog
	end
	return o
end

think = function(ctx, sit, K)
	local me, P, F = ctx.me, ctx.P, ctx.fight

	if sit == "fight" or sit == "retreat" then
		-- an ally who dies without help
		local a = Fight.Save(ctx)
		if a ~= nil and a.alive and a.unit ~= nil and U.seen(a.unit) then
			for _, k in ipairs(K) do
				local team = teamOf(k.spec)
				if k.use.save and (team == "ally" or team == "both") and k.spec.behavior == "target" and Cast.InRange(ctx, k.name, a.unit, 100) then
					return { ability = k.name, on = "target", target = a.unit, why = "save", prio = 0.9 }
				end
				if k.use.save and (team == "ally" or team == "both") and k.spec.behavior == "point" and Cast.InRange(ctx, k.name, a.unit, 100) then
					return { ability = k.name, on = "point", loc = a.loc, why = "save", prio = 0.9 }
				end
			end
		end
	end

	if sit == "retreat" then
		local n, near, nd = 0, nil, nil
		for _, v in ipairs(ctx.foes) do
			if liveRec(v) then
				local d = U.dist(me.loc, v.loc)
				n = n + 1
				if nd == nil or d < nd then near, nd = v, d end
			end
		end
		if near == nil then return nil end
		for _, k in ipairs(K) do
			if k.use.escape and nd < 900 then
				if k.spec.behavior == "point" and ctx.safe ~= nil then
					return { ability = k.name, on = "point", loc = U.toward(me.loc, ctx.safe, max(300, Cast.Range(ctx, k.name) - 20)), why = "escape", prio = 0.9 }
				elseif k.spec.behavior ~= "target" then
					return { ability = k.name, on = "self", why = "escape", prio = 0.9 }
				end
			end
		end
		for _, k in ipairs(K) do
			if k.use.chaser and nd < 600 and not near.stunned and not (near.immune and not k.spec.pierce) and inCast(ctx, k, near, 0) then
				local o = aimAt(ctx, k, near)
				if o ~= nil then o.why, o.prio, o.walk = "stop chaser", 0.85, false return o end
			end
		end
		for _, k in ipairs(K) do
			local team = teamOf(k.spec)
			if k.use.save and me.hpPct < 0.5 then
				if team == "self" or k.spec.behavior == "none" then return { ability = k.name, on = "self", why = "self save", prio = 0.8 } end
				if (team == "ally" or team == "both") and k.spec.behavior == "target" then
					return { ability = k.name, on = "target", target = ctx.bot, why = "self save", prio = 0.8 }
				end
			end
		end
		return nil
	end

	if sit == "fight" then
		local v = F.target
		if not liveRec(v) then return nil end
		local d = U.dist(me.loc, v.loc)
		local commit = F.shouldFight or F.targetWhy == "kill"
		if not commit then return nil end
		-- 1. lock the target down (not on top of another disable)
		for _, k in ipairs(K) do
			if k.use.fight and k.spec.isDisable and teamOf(k.spec) ~= "ally" and not v.stunned and not (v.immune and not k.spec.pierce) then
				if not (k.spec.ult and F.them.n < 1.5 and F.targetWhy ~= "kill" and (F.ttk[v.pid] or 9) > 4) then
					local o
					if k.spec.behavior == "point" and (k.spec.flags.aoe or Cast.Radius(ctx, k.name) > 0) then
						local loc, cnt = Cast.BestAoE(ctx, Cast.Units(ctx, "enemy_heroes", Cast.Range(ctx, k.name) + Cast.Radius(ctx, k.name)), max(150, Cast.Radius(ctx, k.name)), Cast.Range(ctx, k.name))
						if loc ~= nil and cnt >= 1 then o = { ability = k.name, on = "point", loc = loc, aim = "aoe" } end
					else
						o = aimAt(ctx, k, v)
					end
					if o ~= nil then o.why, o.prio = "disable " .. (F.targetWhy or ""), 0.8 return o end
				end
			end
		end
		-- 2. heals and shields on a hurt team-mate (or the bot) with enemies on it
		for _, k in ipairs(K) do
			local team = teamOf(k.spec)
			if k.use.save and (team == "ally" or team == "both" or team == "self") and not k.spec.ult then
				local a = hurtAlly(ctx, k, 0.55, true)
				if a ~= nil then
					if k.spec.behavior == "target" and (team ~= "self" or a.self) then
						return { ability = k.name, on = "target", target = a.unit, why = "heal / shield", prio = 0.7 }
					elseif k.spec.behavior == "point" then
						return { ability = k.name, on = "point", loc = a.loc, why = "heal / shield", prio = 0.7 }
					elseif k.spec.behavior == "none" and (a.self or U.dist(me.loc, a.loc) < max(250, Cast.Radius(ctx, k.name)) - 20) then
						return { ability = k.name, on = "self", why = "heal / shield", prio = 0.7 }
					end
				end
			end
		end
		-- 3. steroids and summons at the start
		for _, k in ipairs(K) do
			local team = teamOf(k.spec)
			if (k.use.buff or k.use.summon) and (team == "self" or team == "ally" or k.spec.behavior == "none" or k.use.summon) and d < me.range + 500 then
				local why = k.use.summon and "summon" or "buff"
				if k.spec.behavior == "target" then
					local tgt = (team == "ally" or team == "both") and buffAlly(ctx, k, v) or ctx.bot
					if team == "enemy" then tgt = v.unit end
					return { ability = k.name, on = "target", target = tgt, why = why, prio = 0.6 }
				elseif k.spec.behavior == "point" then
					local at = (team == "enemy") and v.loc or U.toward(me.loc, v.loc, min(200, d))
					return { ability = k.name, on = "point", loc = at, why = why, prio = 0.6, clamp = true }
				end
				return { ability = k.name, on = "self", why = why, prio = 0.6 }
			end
		end
		-- 4. damage: AoE where it hits most, single target on the focus; the ultimate needs a reason
		for _, k in ipairs(K) do
			if k.use.fight and not k.spec.isDisable and teamOf(k.spec) ~= "ally" and not (v.immune and not k.spec.pierce and (k.spec.dmgType or "magical") == "magical") then
				local uf = type(k.use.fight) == "table" and k.use.fight or {}
				local need = uf.minHeroes or (k.spec.ult and 2 or 1)
				local kill = Cast.Killable(ctx, k.name, v)
				local o, cnt
				if k.spec.behavior == "point" and (k.spec.flags.aoe or Cast.Radius(ctx, k.name) > 0) and k.spec.aim == nil then
					local r = max(150, Cast.Radius(ctx, k.name))
					local loc
					loc, cnt = Cast.BestAoE(ctx, Cast.Units(ctx, "enemy_heroes", Cast.Range(ctx, k.name) + r), r, Cast.Range(ctx, k.name))
					if loc ~= nil then o = { ability = k.name, on = "point", loc = loc, aim = "aoe" } end
				else
					o = aimAt(ctx, k, v)
					cnt = 1
					if o ~= nil and k.spec.behavior == "none" then
						cnt = #Cast.Units(ctx, "enemy_heroes", max(150, Cast.Radius(ctx, k.name)))
					end
				end
				if o ~= nil and ((cnt or 0) >= need or (kill and uf.orKill ~= false and (not k.spec.ult or (F.ttk[v.pid] or 0) > 1.5))) then
					o.why, o.prio = kill and "kill" or "damage", kill and 0.8 or 0.6
					return o
				end
			end
		end
		return nil
	end

	if sit == "lane" then
		if me.manaPct < 0.25 then return nil end
		-- a cheap heal on a hurt lane partner (or the bot) when no ultimate and mana to spare
		if me.manaPct > 0.5 then
			for _, k in ipairs(K) do
				local team = teamOf(k.spec)
				if k.use.save and not k.spec.ult and (team == "ally" or team == "both") and k.spec.behavior == "target"
					and ((k.spec.tagset or {}).heal or (k.spec.effect or {}).heal ~= nil) then
					local a = hurtAlly(ctx, k, 0.4, false)
					if a ~= nil then return { ability = k.name, on = "target", target = a.unit, why = "lane heal", prio = 0.5, walk = false } end
				end
			end
		end
		-- harass: a cheap nuke on a hero in range, as the bot's mana and its nerve allow
		for _, k in ipairs(K) do
			local h = k.use.harass
			if h and not k.spec.ult and teamOf(k.spec) ~= "ally" then
				local minMana = type(h) == "table" and h.minMana or 0.55
				if me.manaPct >= minMana and Rating.Roll(ctx.bot, "har" .. k.name, 0.35 + 0.5 * P.s, 6) then
					for _, v in ipairs(ctx.foes) do
						if liveRec(v) and not v.immune and inCast(ctx, k, v, 0) and ctx.danger < 0.9 then
							local o = aimAt(ctx, k, v)
							if o ~= nil then o.why, o.prio, o.walk = "harass", 0.5, false return o end
						end
					end
				end
			end
		end
		return nil
	end

	if sit == "farm" or sit == "push" then
		if #ctx.foes > 0 then return nil end
		for _, k in ipairs(K) do
			local f = k.use.farm
			if f and not k.spec.ult then
				local minUnits = type(f) == "table" and f.minUnits or 3
				local minMana = type(f) == "table" and f.minMana or 0.45
				if me.manaPct >= minMana then
					local r = max(200, Cast.Radius(ctx, k.name))
					if k.use.summon then r = max(r, 700) end           -- a summon clears what is near, not what is in a radius
					local range = k.spec.behavior == "none" and 0 or Cast.Range(ctx, k.name)
					local units = Cast.Units(ctx, "enemy_creeps", range + r)
					for _, nu in ipairs(Cast.Units(ctx, "neutrals", range + r)) do units[#units + 1] = nu end
					if #units >= minUnits then
						if k.spec.behavior == "point" then
							if k.use.summon and teamOf(k.spec) ~= "enemy" then
								return { ability = k.name, on = "point", loc = U.toward(me.loc, units[1]:GetLocation(), 150), why = "summon clear", prio = 0.4, clamp = true }
							end
							local loc, cnt = Cast.BestAoE(ctx, units, r, range)
							if loc ~= nil and cnt >= minUnits then return { ability = k.name, on = "point", loc = loc, why = "clear " .. cnt, prio = 0.4 } end
						elseif k.spec.behavior == "none" then
							local cnt = #Cast.Units(ctx, "enemy_creeps", r) + #Cast.Units(ctx, "neutrals", r)
							if cnt >= minUnits then return { ability = k.name, on = "self", why = "clear " .. cnt, prio = 0.4 } end
						elseif k.spec.behavior == "target" and ((k.spec.flags and k.spec.flags.aoe) or k.spec.tagset.aoe or k.use.summon) then
							return { ability = k.name, on = "target", target = units[1], why = "clear", prio = 0.4 }
						end
					end
				end
			end
		end
	end
	return nil
end

-- ------------------------------------------------------------------------------------------- 4. skill order and items
-- Every hero gets a skill order and an item build: from kuro/builds_data.lua (ours: the most common build of strong
-- players for the hero and position, 123 heroes), else derived here from the data tables. A hero module may give its
-- own with H.SkillOrder(ctx) / H.ItemBuild(ctx) (heroes/init.lua asks the module first).
--
-- Points: an ability point at hero levels 1-9, 11-14, 16, 18 (fifteen: three basics to 4, the ultimate to 3); a
-- talent at 10, 15, 20, 25 (the game also allows taking a missed one later). A basic at level j needs hero level
-- 2j-1, the ultimate 6j.
local POINT_LV = { 1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 13, 14, 16, 18 }
local TALENT_LV = { 10, 15, 20, 25 }
M.POINT_LV, M.TALENT_LV = POINT_LV, TALENT_LV

local BuildsData, HeroData = nil, nil
local function buildsRow(name, pos)
	if BuildsData == nil then
		local ok, d = pcall(require, GetScriptDirectory() .. "/kuro/builds_data")
		BuildsData = (ok and type(d) == "table") and d or false
	end
	local h = BuildsData and BuildsData.heroes and BuildsData.heroes[name]
	if h == nil then return nil end
	local row = h[pos or 1]
	if row == nil then for p = 1, 5 do if h[p] ~= nil then row = h[p] break end end end
	return row
end
M.BuildsRow = buildsRow
local function heroRow(name)
	if HeroData == nil then
		local ok, d = pcall(require, GetScriptDirectory() .. "/kl/data/heroes")
		HeroData = (ok and type(d) == "table") and d or false
	end
	return HeroData and HeroData[name] or nil
end

local function validOrder(order, ult)
	if #order ~= 15 then return false end
	local have = {}
	for k = 1, 15 do
		local n = order[k]
		local j = (have[n] or 0) + 1
		have[n] = j
		if n == ult then
			if j > 3 or POINT_LV[k] < 6 * j then return false end
		else
			if j > 4 or POINT_LV[k] < 2 * j - 1 then return false end
		end
	end
	return true
end
M.ValidOrder = validOrder

-- the learnable basics (bar order) and the ultimate of a hero, from the data tables
local function learnable(name)
	local hd = heroRow(name)
	if hd == nil or hd.abilities == nil then return {}, nil end
	local basics, ult = {}, nil
	for _, an in ipairs(hd.abilities) do
		local row = Cast.Data[an] or {}
		local fl = row.flags or {}
		if not (row.innate or row.scepter or row.shard or fl.hidden or fl.notLearnable) and an ~= hd.innate then
			if row.ult then
				-- the ultimate learned with the hero's ult points sits in slot 6 (Dark Willow's Bedlam is flagged too)
				if ult == nil or (row.slot == 6 and (Cast.Data[ult] or {}).slot ~= 6) then ult = an end
			elseif #basics < 3 then
				basics[#basics + 1] = an
			end
		end
	end
	return basics, ult
end
M.Learnable = learnable

-- how much a basic is worth maxing first for a position (a guess from the tags: judgment, not data)
local function basicScore(an, pos)
	local row = Cast.Data[an] or {}
	local t, e = {}, row.effect or {}
	for _, x in ipairs(row.tags or {}) do t[x] = true end
	local core = (pos or 1) <= 3
	local s = 0
	if t.stun or t.hex or t.root or e.stun ~= nil or e.hex ~= nil or e.root ~= nil then s = s + (core and 2 or 3) end
	if t.nuke or row.damage ~= nil or row.dps ~= nil then s = s + 2 end
	if (t.farm or t.wave or t.aoe) and core then s = s + 1 end
	if (t.steroid or t.buff) and core then s = s + 1.5 end
	if (t.heal or t.save or e.heal ~= nil or e.shield ~= nil) and not core then s = s + 1.5 end
	if row.behavior == "passive" and core then s = s + 0.5 end
	if t.escape then s = s + 0.5 end
	return s
end

-- The skill order: { [hero level] = ability or talent name } for levels 1..25 (levels without a point are absent),
-- plus .src ("builds_data" / "derived") and .unverified (talent sides taken from the data's KV order).
function M.SkillOrder(name, pos)
	local out = { src = "derived" }
	local E = buildsRow(name, pos)
	local hd = heroRow(name)
	local order
	if E ~= nil and type(E.ab) == "table" and #E.ab == 4 and type(E.order) == "string" and #E.order == 15 then
		local o = {}
		for k = 1, 15 do o[k] = E.ab[tonumber(string.sub(E.order, k, k)) or 0] end
		if #o == 15 and validOrder(o, E.ult or E.ab[4]) then order, out.src = o, "builds_data" end
	end
	if order == nil then
		local basics, ult = learnable(name)
		table.sort(basics, function(a, b)
			local sa, sb = basicScore(a, pos), basicScore(b, pos)
			if sa ~= sb then return sa > sb end
			return a < b
		end)
		-- A B A C A U A B B B U C C C U (A maxed first with a point in B and C; valid for every point level)
		local A, B, C = basics[1], basics[2] or basics[1], basics[3] or basics[2] or basics[1]
		local pat = { A, B, A, C, A, ult or B, A, B, B, B, ult or C, C, C, C, ult or C }
		order = {}
		local have = {}
		for k = 1, 15 do
			local n = pat[k]
			if n ~= nil then
				local cap = (n == ult) and 3 or 4
				if (have[n] or 0) < cap then have[n] = (have[n] or 0) + 1 order[#order + 1] = n
				else order[#order + 1] = false end      -- nothing left to put it in (a hero with fewer than three basics)
			else
				order[#order + 1] = false
			end
		end
	end
	for k = 1, 15 do if order[k] then out[POINT_LV[k]] = order[k] end end
	-- talents: the build's pick per tier, else the data's first (KV order: which side that is in the client is unchecked)
	for i, lv in ipairs(TALENT_LV) do
		local pick = E and type(E.talents) == "table" and E.talents[i] or nil
		local tier = hd and hd.talents and hd.talents[lv]
		if pick == nil and tier ~= nil then pick = tier[1] out.unverified = true end
		if pick ~= nil then out[lv] = pick end
	end
	return out
end

-- The ability the bot should put its next point into now (nil = none / nothing fits). Reads only the bot's own
-- abilities. The caller levels it (bot:ActionImmediate_LevelAbility(name)).
function M.NextSkill(ctx, order)
	local bot = ctx.bot
	local okP, points = pcall(bot.GetAbilityPoints, bot)
	if okP and type(points) == "number" and points <= 0 then return nil end
	local level = (ctx.me ~= nil and ctx.me.level) or bot:GetLevel()
	order = order or M.SkillOrder(ctx.name, ctx.pos)
	local want = {}
	local function canTake(ab)
		local okU, can = pcall(ab.CanAbilityBeUpgraded, ab)
		if okU and type(can) ~= "nil" then return can == true or can == 1 end
		return true
	end
	for lv = 1, min(level, 30) do
		local n = order[lv]
		if n then
			want[n] = (want[n] or 0) + 1
			local ab = bot:GetAbilityByName(n)
			if ab ~= nil and ab:GetLevel() < want[n] and canTake(ab) then return n end
		end
	end
	-- a point the order has no place for (a missed talent, a level the order skips): the first ability that takes it
	if okP and type(points) == "number" and points > 0 then
		for lv = 1, 25 do
			local n = order[lv]
			if n then
				local ab = bot:GetAbilityByName(n)
				local okM, mx = false, nil
				if ab ~= nil then okM, mx = pcall(ab.GetMaxLevel, ab) end
				if ab ~= nil and canTake(ab) and ab:GetLevel() < ((okM and type(mx) == "number") and mx or 4) and lv <= level then return n end
			end
		end
	end
	return nil
end

-- Default item builds for a hero builds_data does not have (GUESS: judgment, by attribute, melee / ranged and position).
local DEFAULT_START = {
	core = { "item_tango", "item_branches", "item_branches", "item_quelling_blade", "item_circlet" },
	coreRanged = { "item_tango", "item_branches", "item_branches", "item_circlet", "item_slippers" },
	support = { "item_tango", "item_branches", "item_branches", "item_blood_grenade", "item_magic_stick" },
}
local DEFAULT_BUILD = {
	agi = { "item_wraith_band", "item_magic_wand", "item_power_treads", "item_maelstrom", "item_black_king_bar", "item_manta", "item_butterfly", "item_satanic" },
	str = { "item_bracer", "item_magic_wand", "item_phase_boots", "item_blink", "item_black_king_bar", "item_assault", "item_heart" },
	int = { "item_null_talisman", "item_magic_wand", "item_power_treads", "item_kaya", "item_black_king_bar", "item_ultimate_scepter", "item_sheepstick" },
	all = { "item_bracer", "item_magic_wand", "item_power_treads", "item_maelstrom", "item_black_king_bar", "item_ultimate_scepter", "item_assault" },
	support = { "item_magic_wand", "item_boots", "item_wind_lace", "item_tranquil_boots", "item_glimmer_cape", "item_force_staff", "item_aether_lens", "item_ghost" },
}
-- The build: { start = { names }, build = { names in buying order }, src = "builds_data" | "default" }.
function M.Build(name, pos)
	local E = buildsRow(name, pos)
	if E ~= nil and type(E.build) == "table" then
		local b = {}
		for _, e in ipairs(E.build) do
			local n = type(e) == "table" and e[1] or e
			if type(n) == "string" then b[#b + 1] = n end
		end
		return { start = E.start or {}, build = b, src = "builds_data" }
	end
	local hd = heroRow(name) or {}
	local sup = (pos or 1) >= 4
	local start = sup and DEFAULT_START.support or (hd.melee == false and DEFAULT_START.coreRanged or DEFAULT_START.core)
	local build = sup and DEFAULT_BUILD.support or DEFAULT_BUILD[hd.attr or "str"] or DEFAULT_BUILD.str
	return { start = start, build = build, src = "default" }
end

return M
