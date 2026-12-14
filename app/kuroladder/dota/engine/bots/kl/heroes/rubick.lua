-- Rubick (heroes1). Positions: 4 (and 5).
--
-- Telekinesis (unit 550-625 +Arcane Supremacy, lift 0.95-1.7 s, the landing stuns enemies around it): the catch
--   and the peel (lift the hero on our core), a channel interrupt. While the target is up, Telekinesis Land throws
--   it up to 375: onto other enemies (the landing stuns them) or toward Rubick's team; a weak Rubick never throws.
-- Fade Bolt (unit 800, jumps 440 between enemy units, damage, -attack/spell damage): lane harass through the
--   creeps onto the hero, fight damage, a wave when the lane needs clearing.
-- Spell Steal (hero 1000, the last spell that hero cast): the hero. A strong Rubick knows the spells worth stealing
--   (the fight-winning ultimates first, then long disables and big nukes), steals from the hero that just cast one,
--   keeps a good spell instead of swapping it for a worse one, and re-steals once his copy is on cooldown. A weak
--   Rubick steals whatever was cast last, from whoever is nearest. Stolen spells are then played by the generic
--   rules from their data (heroes/generic.lua: tags, effects, ultimates need two heroes or a kill).
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_rubick"

local TK, LAND, BOLT, STEAL = "rubick_telekinesis", "rubick_telekinesis_land", "rubick_fade_bolt", "rubick_spell_steal"
H.spells = { [TK] = { manual = true }, [LAND] = { manual = true }, [BOLT] = { manual = true }, [STEAL] = { manual = true },
	rubick_telekinesis_land_self = { manual = true } }
H.items = { blink = { mode = "both" } }

-- Spells worth stealing (a hand list on top of the scores from the data's tags).
H.STEAL_TOP = {
	enigma_black_hole = 10, faceless_void_chronosphere = 10, magnataur_reverse_polarity = 10, tidehunter_ravage = 10,
	earthshaker_echo_slam = 9.5, warlock_rain_of_chaos = 8, phoenix_supernova = 8, dark_seer_wall_of_replica = 8,
	puck_dream_coil = 8, treant_overgrowth = 9, winter_wyvern_winters_curse = 9, elder_titan_earth_splitter = 7.5,
	kunkka_ghostship = 7.5, invoker_chaos_meteor = 6, invoker_deafening_blast = 6, invoker_tornado = 6,
	sandking_epicenter = 8, mars_arena_of_blood = 8, monkey_king_wukongs_command = 7, disruptor_static_storm = 8,
	jakiro_macropyre = 6.5, lina_laguna_blade = 7.5, lion_finger_of_death = 7.5, zuus_thundergods_wrath = 7,
	necrolyte_reapers_scythe = 7.5, bane_fiends_grip = 7.5, shadow_shaman_mass_serpent_ward = 7,
	pudge_dismember = 6.5, axe_berserkers_call = 7, legion_commander_duel = 6, beastmaster_primal_roar = 7,
	queenofpain_sonic_wave = 6.5, skywrath_mage_mystic_flare = 6, death_prophet_exorcism = 5.5,
	slardar_slithereen_crush = 5, centaur_hoof_stomp = 5.5, lion_voodoo = 5.5, shadow_shaman_voodoo = 5.5,
	crystal_maiden_freezing_field = 6.5, ancient_apparition_ice_blast = 6.5, witch_doctor_death_ward = 6.5,
	silencer_global_silence = 6.5, spirit_breaker_nether_strike = 5.5, earthshaker_fissure = 5, sven_storm_bolt = 5,
	pudge_meat_hook = 5, mirana_arrow = 5, vengefulspirit_nether_swap = 5,
}
-- how much a spell is worth holding (0..10)
function H.StealValue(name)
	if name == nil then return 0 end
	local v = H.STEAL_TOP[name]
	if v ~= nil then return v end
	local d = Cast.Data[name]
	if d == nil then return 1 end
	if d.behavior == "passive" or d.behavior == "toggle" then return 0.2 end
	local tg = {}
	for _, x in ipairs(d.tags or {}) do tg[x] = true end
	local sc = 1
	if d.ult then sc = sc + 2.5 end
	if tg.stun or tg.hex or tg.sleep or tg.fear or tg.taunt or tg.cyclone then sc = sc + 2 end
	if tg.root or tg.silence then sc = sc + 1 end
	if tg.nuke then sc = sc + 1 end
	if tg.aoe then sc = sc + 0.7 end
	if tg.save or tg.escape then sc = sc + 0.5 end
	if tg.summon or tg.buff then sc = sc - 0.3 end
	return math.min(9, sc)
end

-- the stolen spell Rubick holds now (slot 4, 0-based 3) and whether it is ready
local function held(ctx)
	local ab = ctx.bot:GetAbilityInSlot(3)
	if ab == nil then return nil, false end
	local name = ab:GetName()
	if name:sub(1, 12) == "rubick_empty" or name:sub(1, 13) == "rubick_hidden" then return nil, false end
	local ok, ready = pcall(ab.IsFullyCastable, ab)
	return name, ok and ready == true
end
H.Held = held

-- the spell each enemy in range cast last (as this bot saw it): best { v, name, value }
local function stealTarget(ctx)
	local range = Cast.Range(ctx, STEAL) + 100
	local best
	local sloppy = L.Sloppy(ctx, "anysteal", 0.8, 10)
	for _, v in ipairs(L.Foes(ctx, range)) do
		local last, lastAt = nil, nil
		for name, at in pairs(v.castSeen or {}) do
			if name:sub(1, 5) ~= "item_" and (lastAt == nil or at > lastAt) then last, lastAt = name, at end
		end
		if last ~= nil and GameTime() - lastAt < 120 then
			local val = sloppy and 9 or H.StealValue(last)
			if best == nil or val > best.value or (sloppy and L.Dist(ctx, v) < L.Dist(ctx, best.v)) then
				best = { v = v, name = last, value = val }
			end
		end
	end
	return best
end
H.StealTarget = stealTarget

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local t = GameTime()
	local lc = ctx.mem.lastCast
	if lc ~= nil and lc.at ~= hm.seen then
		hm.seen = lc.at
		if lc.name == TK then
			local c = ctx.mem.casting
			hm.lifted, hm.liftedAt = L.RecOf(ctx, c and c.target or nil), lc.at
		end
	end

	-- 1. a lifted enemy: throw it onto his friends, or toward us
	if hm.lifted ~= nil and t - (hm.liftedAt or 0) < 1.5 and Cast.Ready(ctx, LAND) and L.Knows(ctx, "throw", 0.45) then
		local v = L.Fresh(ctx, hm.lifted)                 -- kept from the cast frame: re-read live (point 9)
		local p = v ~= nil and Cast.LocOf(v) or nil
		if p == nil then hm.lifted = nil end
		if p ~= nil then
			local maxd = Cast.Val(ctx, TK, "max_land_distance")
			if maxd <= 0 then maxd = 375 end
			local r = Cast.Radius(ctx, TK)
			local others = {}
			for _, w in ipairs(L.Foes(ctx, 1600)) do if w.unit ~= Cast.UnitOf(v) and U.dist(w.loc, p) < maxd + r then others[#others + 1] = w end end
			local to
			if #others > 0 then
				local loc = Cast.BestAoE(ctx, others, r - 40, nil)
				if loc ~= nil then to = U.toward(p, loc, math.min(maxd, U.dist(p, loc))) end
			end
			if to == nil then to = U.toward(p, me.loc, maxd) end
			hm.lifted = nil
			return L.O(LAND, "point", "throw " .. #others, 0.8, { loc = to, instant = true, walk = false })
		end
	end

	-- 2. Spell Steal: a better spell than the one held, from the hero who just cast it
	if Cast.Ready(ctx, STEAL) and sit ~= "retreat" then
		local cur, curReady = held(ctx)
		local cand = stealTarget(ctx)
		if cand ~= nil and cand.name ~= cur then
			local keep = H.StealValue(cur)
			if not curReady and L.Knows(ctx, "restealcd", 0.5) then keep = keep * 0.3 end
			if cand.value > keep + 0.5 or cur == nil then
				return L.O(STEAL, "target", "steal " .. cand.name, 0.7, { target = cand.v.unit, walk = sit == "fight" })
			end
		end
	end

	local foes = L.Foes(ctx, 1200)
	if #foes == 0 and sit ~= "farm" and sit ~= "push" then return nil end

	-- 3. Telekinesis: channel, peel, the fight's catch, a chaser
	if Cast.Ready(ctx, TK) then
		for _, v in ipairs(foes) do
			if L.Channeling(v) and not L.Immune(v) and Cast.InRange(ctx, TK, v, 60) then
				return L.O(TK, "target", "lift channel", 0.9, { target = v.unit })
			end
		end
		if sit == "fight" or sit == "retreat" then
			local a = Fight.Save(ctx)
			if a ~= nil then
				local v = L.Foes(ctx, 450, a.loc)[1]
				if v ~= nil and not L.Disabled(v) and not L.Immune(v) and Cast.InRange(ctx, TK, v, 100) then
					return L.O(TK, "target", "lift peel", 0.88, { target = v.unit })
				end
			end
		end
		if sit == "fight" and (F.shouldFight or F.targetWhy == "kill") then
			local v = F.target
			if v ~= nil and v.unit ~= nil and not L.Disabled(v) and not L.Immune(v) and L.Dist(ctx, v) < Cast.Range(ctx, TK) + 250 then
				return L.O(TK, "target", "lift focus", 0.78, { target = v.unit })
			end
		elseif sit == "retreat" then
			local v = foes[1]
			if v ~= nil and L.Dist(ctx, v) < 600 and not L.Disabled(v) then
				return L.O(TK, "target", "lift chaser", 0.86, { target = v.unit, walk = false })
			end
		end
	end

	-- 4. Fade Bolt
	if Cast.Ready(ctx, BOLT) then
		local range = Cast.Range(ctx, BOLT)
		if sit == "fight" and (F.shouldFight or F.targetWhy == "kill") then
			local v = F.target
			if v ~= nil and v.unit ~= nil and not L.Immune(v) and L.Dist(ctx, v) <= range + 200 then
				return L.O(BOLT, "target", "bolt focus", 0.65, { target = v.unit })
			end
		elseif sit == "lane" and me.manaPct > L.Est(ctx, "bm", 0.55) and ctx.danger < 0.9 then
			-- through a creep next to the hero (the bolt jumps 440) or straight on him
			local jump = Cast.Radius(ctx, BOLT)
			for _, v in ipairs(L.Foes(ctx, range + jump)) do
				if not L.Immune(v) then
					if L.Dist(ctx, v) <= range then return L.O(BOLT, "target", "bolt harass", 0.5, { target = v.unit, walk = false }) end
					for _, c in ipairs(ctx.creeps.enemy) do
						if U.valid(c) and U.dist(ctx.me.loc, c:GetLocation()) <= range and U.dist(c:GetLocation(), v.loc) < jump - 40 then
							return L.O(BOLT, "target", "bolt bounce harass", 0.5, { target = c, walk = false })
						end
					end
				end
			end
		elseif (sit == "push" or sit == "defend") and #foes == 0 and me.manaPct > 0.6 then
			local cs = Cast.Units(ctx, "enemy_creeps", range)
			if #cs >= 4 then return L.O(BOLT, "target", "bolt wave", 0.35, { target = cs[1], walk = false }) end
		end
	end
	return nil
end
return H
