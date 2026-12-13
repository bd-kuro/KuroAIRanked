-- Credit goes to Furious Puppy for Bot Experiment

local X = {}
local bot = GetBot()

local J = require( GetScriptDirectory()..'/FunLib/jmz_func' )
local Minion = dofile( GetScriptDirectory()..'/FunLib/aba_minion' )
local sTalentList = J.Skill.GetTalentList( bot )
local sAbilityList = J.Skill.GetAbilityList( bot )
local sRole = J.Item.GetRoleItemsBuyList( bot )

local tTalentTreeList = {
						['t25'] = {0, 10},
						['t20'] = {10, 0},
						['t15'] = {0, 10},
						['t10'] = {10, 0},
}

local tAllAbilityBuildList = {
						{3,2,2,3,2,6,2,1,1,1,1,3,3,6,6},--pos2
}

local nAbilityBuildList = J.Skill.GetRandomBuild( tAllAbilityBuildList )

local nTalentBuildList = J.Skill.GetTalentBuild( tTalentTreeList )

local sRoleItemsBuyList = {}

sRoleItemsBuyList['pos_2'] = {
    "item_tango",
    "item_double_branches",
    "item_faerie_fire",
    "item_quelling_blade",

	"item_bottle",
    "item_magic_wand",
	"item_boots",
    "item_phase_boots",
	"item_mage_slayer",
    "item_maelstrom",
	"item_kaya_and_sange",--
    "item_black_king_bar",--
    "item_shivas_guard",--
    "item_ultimate_scepter",
    "item_mjollnir",--
    "item_travel_boots",
    "item_aghanims_shard",
    "item_ultimate_scepter_2",
    "item_moon_shard",
    "item_octarine_core",--
    "item_travel_boots_2",--
}

sRoleItemsBuyList['pos_3'] = {
    "item_tango",
    "item_double_branches",
    "item_faerie_fire",
    "item_quelling_blade",

    "item_magic_wand",
	"item_boots",
    "item_phase_boots",
	"item_mage_slayer",
    "item_maelstrom",
	"item_kaya_and_sange",--
    "item_black_king_bar",--
    "item_shivas_guard",--
    "item_ultimate_scepter",
    "item_mjollnir",--
    "item_travel_boots",
    "item_aghanims_shard",
    "item_ultimate_scepter_2",
    "item_moon_shard",
    "item_octarine_core",--
    "item_travel_boots_2",--
}

sRoleItemsBuyList['pos_1'] = sRoleItemsBuyList['pos_3'] 

sRoleItemsBuyList['pos_4'] = sRoleItemsBuyList['pos_3']

sRoleItemsBuyList['pos_5'] = sRoleItemsBuyList['pos_3']

X['sBuyList'] = sRoleItemsBuyList[sRole]

X['sSellList'] = {
	"item_ultimate_scepter",
	"item_magic_wand",

	"item_cyclone",
	"item_magic_wand",
	
	"item_travel_boots",
	"item_quelling_blade",
}

if J.Role.IsPvNMode() or J.Role.IsAllShadow() then X['sBuyList'], X['sSellList'] = { 'PvN_mid' }, {} end

nAbilityBuildList, nTalentBuildList, X['sBuyList'], X['sSellList'] = J.SetUserHeroInit( nAbilityBuildList, nTalentBuildList, X['sBuyList'], X['sSellList'] )

X['sSkillList'] = J.Skill.GetSkillList( sAbilityList, nAbilityBuildList, sTalentList, nTalentBuildList )

X['bDeafaultAbility'] = false
X['bDeafaultItem'] = false

function X.MinionThink(hMinionUnit)

	if Minion.IsValidUnit( hMinionUnit )
	then
		Minion.IllusionThink( hMinionUnit )
	end
end

-- KuroLadder: Ember Spirit's spells, rewritten (Open Hyper AI's version used Sleight of Fist on creeps only to hit a
-- ranged creep next to an enemy hero, never cleared a wave or a camp with it before level 3 and 4 creeps, never
-- used Flame Guard on a wave, put Searing Chains on whatever creeps stood near the target, and never used Fire
-- Remnant to get round the map; SM1, a 6200 Ember mid: 25 last hits at 10:00 against a real 55-60).
-- Dota 2 7.41/7.42: Searing Chains binds up to max_targets random enemy units in radius (creeps included, so it is
-- cast where the hero is alone, or during Sleight of Fist, which takes Ember next to each unit he hits);
-- Sleight of Fist attacks every enemy unit in radius once, bonus_hero_damage against heroes only; Flame Guard burns
-- everything in radius and absorbs magic damage; Fire Remnant is sent ahead at 2.5x Ember's speed and Activate
-- Fire Remnant takes him to it. How well the bot uses them goes with its rating (kuro/skill.lua): the wave and camp
-- thresholds, Remnant travel and the Sleight-Chains combo are the better player's habits.
local SearingChains 		= bot:GetAbilityByName( "ember_spirit_searing_chains" )
local SleightOfFist 		= bot:GetAbilityByName( "ember_spirit_sleight_of_fist" )
local FlameGuard 			= bot:GetAbilityByName( "ember_spirit_flame_guard" )
local ActivateFireRemnant 	= bot:GetAbilityByName( "ember_spirit_activate_fire_remnant" )
local FireRemnant 			= bot:GetAbilityByName( "ember_spirit_fire_remnant" )

local okKuro, Kuro = pcall(require, GetScriptDirectory()..'/kuro/skill')
if not okKuro or type(Kuro) ~= "table" then Kuro = nil end

local remnantCastTime = -100
local remnantCastGap  = 0.5

local SLEIGHT_MODS = { 'modifier_ember_spirit_sleight_of_fist_caster', 'modifier_ember_spirit_sleight_of_fist_caster_invulnerability' }

-- an ability value, with the 7.41 value when the game gives none
local function sv(ab, key, fallback)
	if ab == nil then return fallback end
	local v = ab:GetSpecialValueInt(key)
	if v == nil or v == 0 then return fallback end
	return v
end
local function lvl(ab) return (ab ~= nil and ab:GetLevel()) or 0 end
local function ready(ab) return ab ~= nil and ab:IsFullyCastable() end

-- 0..1; no lineup skill: a decent player (0.6)
local function skill()
	if Kuro ~= nil then
		local ok, s = pcall(Kuro.Skill, bot)
		if ok and type(s) == "number" then return s end
	end
	return 0.6
end
local function knob(name, default)
	if Kuro ~= nil and Kuro.Knob then return Kuro.Knob(name, default) end
	return default
end

local function inSleight()
	for _, m in ipairs(SLEIGHT_MODS) do
		if bot:HasModifier(m) then return true end
	end
	return false
end

local function farmingNow()
	return J.IsFarming(bot) or (bot.kuroFarm ~= nil and bot:GetActiveMode() == BOT_MODE_FARM) or J.IsPushing(bot) or J.IsDefending(bot)
end

local function enemyHeroesNear(loc, r)
	local out = {}
	for _, h in pairs(J.GetNearbyHeroes(bot, 1600, true, BOT_MODE_NONE) or {}) do
		if J.IsValidHero(h) and not J.IsSuspiciousIllusion(h) and GetUnitToLocationDistance(h, loc) <= r then out[#out + 1] = h end
	end
	return out
end

-- Searing Chains' targets around a spot: how many enemy units would share the chains with this hero
local function chainsCrowd(loc, r)
	local n = 0
	for _, c in pairs(bot:GetNearbyCreeps(1600, true) or {}) do
		if J.IsValid(c) and GetUnitToLocationDistance(c, loc) <= r then n = n + 1 end
	end
	return n + #enemyHeroesNear(loc, r)
end

-- what one Sleight of Fist hit does to a creep (7.41 has no creep penalty; a creep_damage_penalty value is used if the
-- game has one)
local function sleightCreepDamage()
	local pen = math.abs(sv(SleightOfFist, 'creep_damage_penalty', 0))
	return bot:GetAttackDamage() * (1 - math.min(90, pen) / 100)
end

-- The best spot for Sleight of Fist among these units: (location, units in radius, of them killed by one hit, heroes)
local function bestSleightSpot(units, castRange, radius, dmg)
	local best, bestN, bestK, bestH = nil, 0, 0, 0
	local heroes = J.GetNearbyHeroes(bot, castRange + radius, true, BOT_MODE_NONE) or {}
	for _, u in pairs(units) do
		if J.IsValid(u) and GetUnitToUnitDistance(bot, u) <= castRange then
			local c = u:GetLocation()
			local n, k = 0, 0
			for _, v in pairs(units) do
				if J.IsValid(v) and GetUnitToLocationDistance(v, c) <= radius then
					n = n + 1
					if v:GetHealth() <= v:GetActualIncomingDamage(dmg, DAMAGE_TYPE_PHYSICAL) then k = k + 1 end
				end
			end
			local h = 0
			for _, e in pairs(heroes) do
				if J.IsValidHero(e) and GetUnitToLocationDistance(e, c) <= radius then h = h + 1 end
			end
			if k > bestK or (k == bestK and n > bestN) then best, bestN, bestK, bestH = c, n, k, h end
		end
	end
	return best, bestN, bestK, bestH
end

-- mana kept back for Sleight of Fist + Searing Chains when an enemy hero may be about
local function reserve()
	local m = 0
	if lvl(SleightOfFist) > 0 then m = m + SleightOfFist:GetManaCost() end
	if lvl(SearingChains) > 0 then m = m + SearingChains:GetManaCost() end
	return m
end

function X.SkillsComplement()
	-- During Sleight of Fist Ember stands beside each unit he hits: the moment to cast Searing Chains on a hero
	-- (Open Hyper AI's own check below stops every spell while he is untargetable, so this comes first).
	if inSleight() then
		if X.ConsiderChainsInSleight() > 0 then bot:Action_UseAbility(SearingChains) end
		return
	end
	if J.CanNotUseAbility(bot) then return end

	local d, loc = X.ConsiderSleightChains()
	if d > 0 then
		bot:Action_UseAbilityOnLocation(SleightOfFist, loc)
		bot.kuroEmberCombo = DotaTime()
		return
	end

	d, loc = X.ConsiderSleightOfFist()
	if d > 0 then
		bot:Action_UseAbilityOnLocation(SleightOfFist, loc)
		return
	end

	d = X.ConsiderSearingChains()
	if d > 0 then
		bot:Action_UseAbility(SearingChains)
		return
	end

	d, loc = X.ConsiderFireRemnant()
	if d > 0 then
		bot:Action_UseAbilityOnLocation(FireRemnant, loc)
		remnantCastTime = DotaTime()
		return
	end

	d, loc = X.ConsiderActivateFireRemnant()
	if d > 0 then
		bot:Action_UseAbilityOnLocation(ActivateFireRemnant, loc)
		return
	end

	d = X.ConsiderFlameGuard()
	if d > 0 then
		bot:Action_UseAbility(FlameGuard)
		return
	end
end

-- Searing Chains while in Sleight of Fist: a hero within the chains' radius of where Ember stands now, with few
-- other units there to share them.
function X.ConsiderChainsInSleight()
	if not ready(SearingChains) then return BOT_ACTION_DESIRE_NONE end
	if bot:GetMana() < SearingChains:GetManaCost() then return BOT_ACTION_DESIRE_NONE end
	local r = sv(SearingChains, 'radius', 400)
	local here = bot:GetLocation()
	local foes = enemyHeroesNear(here, r)
	if #foes == 0 then return BOT_ACTION_DESIRE_NONE end
	local maxT = sv(SearingChains, 'unit_count', 2)
	-- a weaker player times it worse: he waits for the hero only half the time
	if bot.kuroEmberCombo == nil and RandomFloat(0, 1) > 0.5 + 0.5 * skill() then return BOT_ACTION_DESIRE_NONE end
	if chainsCrowd(here, r) <= maxT + 1 or bot.kuroEmberCombo ~= nil then return BOT_ACTION_DESIRE_HIGH end
	return BOT_ACTION_DESIRE_NONE
end

function X.ConsiderSearingChains()
	if not ready(SearingChains) then return BOT_ACTION_DESIRE_NONE end

	local nRadius = sv(SearingChains, 'radius', 400)
	local nDamage = sv(SearingChains, 'damage_per_second', 50) * math.max(1, sv(SearingChains, 'duration', 2))
	local maxT = sv(SearingChains, 'unit_count', 2)
	local here = bot:GetLocation()
	local crowd = chainsCrowd(here, nRadius)
	local botTarget = J.GetProperTarget(bot)

	for _, enemyHero in pairs(enemyHeroesNear(here, nRadius)) do
		if J.CanCastOnNonMagicImmune(enemyHero) and not J.IsDisabled(enemyHero) then
			-- an interrupt is worth the chance that it lands on a creep
			if enemyHero:IsChanneling() or J.IsCastingUltimateAbility(enemyHero) then return BOT_ACTION_DESIRE_HIGH end
			if crowd <= maxT and J.CanKillTarget(enemyHero, nDamage, DAMAGE_TYPE_MAGICAL) then return BOT_ACTION_DESIRE_HIGH end
		end
	end

	if J.IsGoingOnSomeone(bot) then
		-- with Sleight of Fist up the chains go in during the sleight (X.ConsiderSleightChains)
		if J.IsValidHero(botTarget) and J.IsInRange(bot, botTarget, nRadius) and J.CanCastOnNonMagicImmune(botTarget)
		and not J.IsDisabled(botTarget) and not J.IsSuspiciousIllusion(botTarget) and not X.CanSleightChains() then
			local allies = J.GetNearbyHeroes(bot, nRadius + 200, false, BOT_MODE_NONE) or {}
			local foes = J.GetNearbyHeroes(bot, nRadius + 50, true, BOT_MODE_NONE) or {}
			if #allies >= #foes and (crowd <= maxT + 1 or skill() < 0.35) then return BOT_ACTION_DESIRE_HIGH end
		end
	end

	if J.IsRetreating(bot) then
		local allies = J.GetNearbyHeroes(bot, nRadius + 200, false, BOT_MODE_NONE) or {}
		local foes = enemyHeroesNear(here, nRadius)
		if #foes > #allies and (#foes >= 2 or J.GetHP(bot) < 0.6 or bot:WasRecentlyDamagedByAnyHero(2))
		and J.CanCastOnNonMagicImmune(foes[1]) and not J.IsDisabled(foes[1]) and crowd <= maxT + 1 then
			return BOT_ACTION_DESIRE_HIGH
		end
	end

	if J.IsDoingRoshan(bot) and J.IsRoshan(botTarget) and J.IsInRange(bot, botTarget, nRadius) and crowd <= 1 then
		return BOT_ACTION_DESIRE_HIGH
	end

	return BOT_ACTION_DESIRE_NONE
end

function X.CanSleightChains()
	if not (ready(SleightOfFist) and ready(SearingChains)) then return false end
	return bot:GetMana() >= SleightOfFist:GetManaCost() + SearingChains:GetManaCost()
end

-- Sleight of Fist onto a hero followed by Searing Chains (cast in the sleight): the kill combo of every Ember.
function X.ConsiderSleightChains()
	if not X.CanSleightChains() then return BOT_ACTION_DESIRE_NONE, nil end
	if skill() < knob("ember_combo_from", 0.2) then return BOT_ACTION_DESIRE_NONE, nil end
	local nCastRange = SleightOfFist:GetCastRange()
	local botTarget = J.GetProperTarget(bot)

	if J.IsGoingOnSomeone(bot) and J.IsValidHero(botTarget) and J.CanCastOnMagicImmune(botTarget)
	and J.IsInRange(bot, botTarget, nCastRange) and not J.IsSuspiciousIllusion(botTarget) and not J.IsDisabled(botTarget)
	and not botTarget:HasModifier('modifier_faceless_void_chronosphere') then
		local allies = J.GetNearbyHeroes(bot, nCastRange + 300, false, BOT_MODE_NONE) or {}
		local foes = J.GetNearbyHeroes(bot, nCastRange + 300, true, BOT_MODE_NONE) or {}
		if #allies >= #foes or J.WeAreStronger(bot, 1000) then return BOT_ACTION_DESIRE_HIGH, botTarget:GetLocation() end
	end

	-- in lane: an enemy hero within reach and low enough that the combo kills or nearly kills him
	if J.IsLaning(bot) or J.IsFarming(bot) then
		local dmgS = bot:GetAttackDamage() + sv(SleightOfFist, 'bonus_hero_damage', 45)
		local dmgC = sv(SearingChains, 'damage_per_second', 50) * math.max(1, sv(SearingChains, 'duration', 2))
		for _, e in pairs(J.GetNearbyHeroes(bot, nCastRange, true, BOT_MODE_NONE) or {}) do
			if J.IsValidHero(e) and J.CanCastOnNonMagicImmune(e) and not J.IsSuspiciousIllusion(e)
			and e:GetHealth() <= (e:GetActualIncomingDamage(dmgS, DAMAGE_TYPE_PHYSICAL) + e:GetActualIncomingDamage(dmgC, DAMAGE_TYPE_MAGICAL)) * (0.8 + 0.4 * skill())
			and #(bot:GetNearbyTowers(900, true) or {}) == 0 then
				return BOT_ACTION_DESIRE_HIGH, e:GetLocation()
			end
		end
	end

	if J.IsRetreating(bot) then
		local foes = J.GetNearbyHeroes(bot, nCastRange, true, BOT_MODE_NONE) or {}
		local allies = J.GetNearbyHeroes(bot, nCastRange + 250, false, BOT_MODE_NONE) or {}
		if #foes > #allies and J.IsValidHero(foes[1]) and bot:WasRecentlyDamagedByAnyHero(2) and not J.IsDisabled(foes[1]) then
			return BOT_ACTION_DESIRE_HIGH, foes[1]:GetLocation()
		end
	end
	return BOT_ACTION_DESIRE_NONE, nil
end

function X.ConsiderSleightOfFist()
	if not ready(SleightOfFist) then return BOT_ACTION_DESIRE_NONE, nil end

	local nRadius = sv(SleightOfFist, 'radius', 250)
	local nCastRange = SleightOfFist:GetCastRange()
	local nManaCost = SleightOfFist:GetManaCost()
	local nHeroDamage = bot:GetAttackDamage() + sv(SleightOfFist, 'bonus_hero_damage', 45)
	local botTarget = J.GetProperTarget(bot)
	local s = skill()
	local mana = bot:GetMana()
	local manaFrac = mana / math.max(1, bot:GetMaxMana())

	-- a kill
	for _, e in pairs(J.GetNearbyHeroes(bot, nCastRange, true, BOT_MODE_NONE) or {}) do
		if J.IsValidHero(e) and J.CanCastOnMagicImmune(e) and not J.IsSuspiciousIllusion(e)
		and e:GetHealth() <= e:GetActualIncomingDamage(nHeroDamage, DAMAGE_TYPE_PHYSICAL) then
			return BOT_ACTION_DESIRE_HIGH, e:GetLocation()
		end
	end

	-- dodge a stun on its way
	if J.IsStunProjectileIncoming(bot, 600) then
		local any = bot:GetNearbyCreeps(nCastRange, true) or {}
		local foes = J.GetNearbyHeroes(bot, nCastRange, true, BOT_MODE_NONE) or {}
		if #foes > 0 then return BOT_ACTION_DESIRE_HIGH, foes[1]:GetLocation() end
		if #any > 0 then return BOT_ACTION_DESIRE_HIGH, any[1]:GetLocation() end
	end

	-- a team fight: as many heroes as it reaches
	if J.IsInTeamFight(bot, 1200) then
		local heroes = J.GetNearbyHeroes(bot, nCastRange + nRadius, true, BOT_MODE_NONE) or {}
		local spot, n = bestSleightSpot(heroes, nCastRange, nRadius, nHeroDamage)
		if spot ~= nil and n >= 2 then return BOT_ACTION_DESIRE_HIGH, spot end
	end

	if J.IsGoingOnSomeone(bot) and J.IsValidHero(botTarget) and J.CanCastOnMagicImmune(botTarget)
	and J.IsInRange(bot, botTarget, nCastRange) and not J.IsSuspiciousIllusion(botTarget)
	and not botTarget:HasModifier('modifier_faceless_void_chronosphere') then
		local allies = J.GetNearbyHeroes(bot, nCastRange + 100, false, BOT_MODE_NONE) or {}
		local foes = J.GetNearbyHeroes(bot, nCastRange, true, BOT_MODE_NONE) or {}
		if #allies >= #foes or J.WeAreStronger(bot, 1000) then return BOT_ACTION_DESIRE_HIGH, botTarget:GetLocation() end
	end

	if J.IsRetreating(bot) then
		local foes = J.GetNearbyHeroes(bot, nCastRange + 100, true, BOT_MODE_NONE) or {}
		local allies = J.GetNearbyHeroes(bot, nCastRange + 250, false, BOT_MODE_NONE) or {}
		if #foes > #allies and (#foes >= 2 or J.GetHP(bot) < 0.6 or bot:WasRecentlyDamagedByAnyHero(2.5))
		and J.IsValidHero(foes[1]) and not J.IsDisabled(foes[1]) then
			return BOT_ACTION_DESIRE_HIGH, foes[1]:GetLocation()
		end
	end

	-- Farming with it. The rating sets how many creeps one sleight has to be worth: a better player takes two
	-- last hits with it (and hits the enemy mid on the way), a weaker one waits for a big group or never does.
	local foesAround = J.GetNearbyHeroes(bot, 1400, true, BOT_MODE_NONE) or {}
	local keep = (#foesAround > 0) and (reserve() - nManaCost) or 0
	if mana - nManaCost < keep then return BOT_ACTION_DESIRE_NONE, nil end
	local creepDmg = sleightCreepDamage()

	-- lane last hits (the laning stage and any wave after it)
	if J.IsLaning(bot) or farmingNow() then
		local lane = bot:GetNearbyLaneCreeps(nCastRange + nRadius, true) or {}
		local spot, n, k, h = bestSleightSpot(lane, nCastRange, nRadius, creepDmg)
		if spot ~= nil and #(bot:GetNearbyTowers(900, true) or {}) == 0 then
			local needK = s >= knob("ember_sof_lh2", 0.6) and 2 or (s >= knob("ember_sof_lh3", 0.3) and 3 or 99)
			if k >= needK and (h > 0 or manaFrac > knob("ember_sof_lh_mana", 0.35)) then return BOT_ACTION_DESIRE_HIGH, spot end
			-- From level 3 a good Ember mid sleights one last hit that the enemy hero stands next to (a hit on him on
			-- the way: the lane's main harass) whenever he has the mana for it (SM3: 31 last hits at 10:00).
			if k >= 1 and h > 0 and s >= knob("ember_sof_harass", 0.5) and bot:GetLevel() >= 3
			and manaFrac > knob("ember_sof_harass_mana", 0.45) then return BOT_ACTION_DESIRE_HIGH, spot end
			-- clearing a wave after the laning stage: most of it in one sleight, with mana to spare
			if farmingNow() and not J.IsLaning(bot) and lvl(SleightOfFist) >= 2 and n >= (s >= 0.5 and 3 or 4)
			and manaFrac > knob("ember_sof_wave_mana", 0.4) then
				return BOT_ACTION_DESIRE_HIGH, spot
			end
		end
	end

	-- a camp
	if farmingNow() and lvl(SleightOfFist) >= 2 then
		local camp = bot:GetNearbyNeutralCreeps(nCastRange + nRadius) or {}
		local spot, n = bestSleightSpot(camp, nCastRange, nRadius, creepDmg)
		if spot ~= nil and n >= (s >= 0.5 and 3 or 4) and manaFrac > knob("ember_sof_camp_mana", 0.4) then return BOT_ACTION_DESIRE_HIGH, spot end
	end

	-- A ranged or siege creep he can kill now but cannot walk to in time (a good player's secure)
	if (J.IsLaning(bot) or farmingNow()) and s >= knob("ember_sof_secure", 0.5) and manaFrac > knob("ember_sof_secure_mana", 0.5) then
		for _, creep in pairs(bot:GetNearbyLaneCreeps(nCastRange, true) or {}) do
			if J.IsValid(creep) and (J.IsKeyWordUnit('ranged', creep) or J.IsKeyWordUnit('siege', creep))
			and creep:GetHealth() <= creep:GetActualIncomingDamage(creepDmg, DAMAGE_TYPE_PHYSICAL)
			and GetUnitToUnitDistance(bot, creep) > bot:GetAttackRange() + 250 and #(bot:GetNearbyTowers(900, true) or {}) == 0 then
				return BOT_ACTION_DESIRE_HIGH, creep:GetLocation()
			end
		end
	end

	-- Open Hyper AI's lane trick: a ranged or siege creep it can kill that stands next to an enemy hero
	if J.IsLaning(bot) and J.AllowedToSpam(bot, nManaCost) then
		for _, creep in pairs(bot:GetNearbyLaneCreeps(nCastRange, true) or {}) do
			if J.IsValid(creep) and (J.IsKeyWordUnit('ranged', creep) or J.IsKeyWordUnit('siege', creep))
			and creep:GetHealth() <= creepDmg then
				local foes = J.GetNearbyHeroes(bot, 1600, true, BOT_MODE_NONE) or {}
				if #foes >= 1 and GetUnitToUnitDistance(creep, foes[1]) <= nRadius then return BOT_ACTION_DESIRE_HIGH, creep:GetLocation() end
			end
		end
	end

	return BOT_ACTION_DESIRE_NONE, nil
end

function X.ConsiderFlameGuard()
	if not ready(FlameGuard) then return BOT_ACTION_DESIRE_NONE end

	local nRadius = sv(FlameGuard, 'radius', 400)
	local botTarget = J.GetProperTarget(bot)
	local manaFrac = bot:GetMana() / math.max(1, bot:GetMaxMana())
	local here = bot:GetLocation()

	if J.IsInTeamFight(bot, 1200) and #enemyHeroesNear(here, nRadius) >= 1 then return BOT_ACTION_DESIRE_HIGH end

	if J.IsGoingOnSomeone(bot) and J.IsValidHero(botTarget) and J.IsInRange(bot, botTarget, nRadius - 75)
	and J.CanCastOnNonMagicImmune(botTarget) and not J.IsSuspiciousIllusion(botTarget)
	and not botTarget:HasModifier('modifier_abaddon_borrowed_time') then
		return BOT_ACTION_DESIRE_HIGH
	end

	-- the shield: magic damage coming in from a hero (a mid trading spells, a gank)
	if bot:WasRecentlyDamagedByAnyHero(1.5) and #enemyHeroesNear(here, 900) >= 1 and J.GetHP(bot) < (J.IsLaning(bot) and 0.6 or 0.8) then
		return BOT_ACTION_DESIRE_HIGH
	end

	if J.IsRetreating(bot) and #enemyHeroesNear(here, 900) >= 1 and (J.GetHP(bot) < 0.7 or bot:WasRecentlyDamagedByAnyHero(2)) then
		return BOT_ACTION_DESIRE_MODERATE
	end

	-- farming: a wave or a camp that stays in the burn (lane creeps clump on the wave, camps stand still)
	if farmingNow() and lvl(FlameGuard) >= 2 and manaFrac > knob("ember_fg_mana", 0.45) - 0.15 * skill() then
		local n = 0
		for _, c in pairs(bot:GetNearbyCreeps(nRadius, true) or {}) do
			if J.IsValid(c) and c:GetHealth() > 150 then n = n + 1 end
		end
		if n >= (skill() >= 0.5 and 3 or 4) then return BOT_ACTION_DESIRE_HIGH end
	end

	if J.IsDoingRoshan(bot) and J.IsRoshan(botTarget) and J.IsInRange(bot, botTarget, nRadius) then return BOT_ACTION_DESIRE_HIGH end

	return BOT_ACTION_DESIRE_NONE
end

local function remnantsOut()
	local out = {}
	for _, u in pairs(GetUnitList(UNIT_LIST_ALLIES) or {}) do
		if u ~= nil and not u:IsNull() and u:GetUnitName() == 'npc_dota_ember_spirit_remnant' then out[#out + 1] = u end
	end
	return out
end

-- Remnant travel: where the farm loop (kuro/farm.lua) sends Ember, more than ember_trip_min away with nobody of
-- theirs in sight near either end, a remnant goes ahead and he follows it (real Embers move between the lanes and
-- camps this way). One charge is always kept for getting out.
local function tripTarget()
	local f = bot.kuroFarm
	if f == nil or f.loc == nil or (f.kind ~= "camp" and f.kind ~= "walk") then return nil end
	if skill() < knob("ember_trip_from", 0.55) then return nil end
	local d = GetUnitToLocationDistance(bot, f.loc)
	if d < knob("ember_trip_min", 2200) then return nil end
	if #enemyHeroesNear(bot:GetLocation(), 1600) > 0 then return nil end
	return f.loc, d
end

function X.ConsiderActivateFireRemnant()
	if not ready(ActivateFireRemnant) then return BOT_ACTION_DESIRE_NONE, nil end
	if DotaTime() < remnantCastTime + remnantCastGap + 0.5 then return BOT_ACTION_DESIRE_NONE, nil end

	-- a trip under way: follow the remnant once it is there
	local trip = bot.kuroEmberTrip
	if trip ~= nil then
		if DotaTime() > trip.at + 12 or not bot.kuroFarm then bot.kuroEmberTrip = nil
		elseif DotaTime() >= trip.eta and #enemyHeroesNear(trip.loc, 1200) == 0 then
			bot.kuroEmberTrip = nil
			return BOT_ACTION_DESIRE_HIGH, trip.loc
		end
	end

	local botTarget = J.GetProperTarget(bot)
	local remnants = remnantsOut()
	if #remnants == 0 then return BOT_ACTION_DESIRE_NONE, nil end

	if J.IsGoingOnSomeone(bot) and J.IsValidHero(botTarget) and not X.CanSleightChains() then
		local best, bestD = nil, 1e9
		for _, u in pairs(remnants) do
			local dd = GetUnitToUnitDistance(u, botTarget)
			if dd < bestD then best, bestD = u, dd end
		end
		local allies = J.GetNearbyHeroes(bot, 1200, false, BOT_MODE_NONE) or {}
		local foes = J.GetNearbyHeroes(bot, 1200, true, BOT_MODE_NONE) or {}
		if best ~= nil and bestD < 400 and (#allies >= #foes or J.WeAreStronger(bot, 1200)) then
			return BOT_ACTION_DESIRE_HIGH, best:GetLocation()
		end
	end

	if J.IsRetreating(bot) then
		local best, bestD = nil, 1e9
		for _, u in pairs(remnants) do
			local dd = GetUnitToUnitDistance(u, GetAncient(GetTeam()))
			if dd < bestD then best, bestD = u, dd end
		end
		local allies = J.GetNearbyHeroes(bot, 1200, false, BOT_MODE_NONE) or {}
		local foes = J.GetNearbyHeroes(bot, 1200, true, BOT_MODE_NONE) or {}
		if best ~= nil and #foes >= #allies and (#foes >= 2 or J.GetHP(bot) < 0.7)
		and bestD < GetUnitToUnitDistance(bot, GetAncient(GetTeam())) then
			return BOT_ACTION_DESIRE_HIGH, best:GetLocation()
		end
	end

	return BOT_ACTION_DESIRE_NONE, nil
end

function X.ConsiderFireRemnant()
	if not ready(FireRemnant) or lvl(ActivateFireRemnant) + lvl(FireRemnant) == 0 or bot:IsRooted() then return BOT_ACTION_DESIRE_NONE, nil end
	if DotaTime() < remnantCastTime + remnantCastGap then return BOT_ACTION_DESIRE_NONE, nil end
	if #remnantsOut() > 0 then return BOT_ACTION_DESIRE_NONE, nil end
	if bot.kuroEmberTrip ~= nil and DotaTime() < bot.kuroEmberTrip.at + 12 then return BOT_ACTION_DESIRE_NONE, nil end   -- one on its way

	local nCastRange = math.min(FireRemnant:GetCastRange(), 1600)
	local nCastPoint = FireRemnant:GetCastPoint()
	local nDamage = sv(ActivateFireRemnant, 'damage', sv(FireRemnant, 'damage', 100))
	local nSpeed = bot:GetCurrentMovementSpeed() * (sv(FireRemnant, 'speed_multiplier', 250) / 100)
	local activateCost = ActivateFireRemnant ~= nil and ActivateFireRemnant:GetManaCost() or 100
	local botTarget = J.GetProperTarget(bot)

	if bot:GetMana() < activateCost then return BOT_ACTION_DESIRE_NONE, nil end

	for _, e in pairs(J.GetNearbyHeroes(bot, nCastRange, true, BOT_MODE_NONE) or {}) do
		if J.IsValidHero(e) and J.CanCastOnNonMagicImmune(e) and J.CanKillTarget(e, nDamage, DAMAGE_TYPE_MAGICAL)
		and not J.IsSuspiciousIllusion(e) and not e:HasModifier('modifier_abaddon_borrowed_time')
		and GetUnitToUnitDistance(bot, e) > bot:GetAttackRange() + 100 then
			return BOT_ACTION_DESIRE_HIGH, e:GetExtrapolatedLocation(GetUnitToUnitDistance(bot, e) / nSpeed + nCastPoint)
		end
	end

	if J.IsGoingOnSomeone(bot) and not X.CanSleightChains() and J.IsValidHero(botTarget)
	and J.IsInRange(bot, botTarget, nCastRange) and GetUnitToUnitDistance(bot, botTarget) > 600
	and not J.IsSuspiciousIllusion(botTarget) and not botTarget:HasModifier('modifier_faceless_void_chronosphere') then
		local allies = J.GetNearbyHeroes(botTarget, nCastRange + 100, false, BOT_MODE_NONE) or {}
		local foes = J.GetNearbyHeroes(botTarget, nCastRange, true, BOT_MODE_NONE) or {}
		if #allies >= #foes then
			return BOT_ACTION_DESIRE_HIGH, botTarget:GetExtrapolatedLocation(GetUnitToUnitDistance(bot, botTarget) / nSpeed + nCastPoint)
		end
	end

	if J.IsRetreating(bot) and bot:WasRecentlyDamagedByAnyHero(2.5) then
		local allies = J.GetNearbyHeroes(bot, 1200, false, BOT_MODE_NONE) or {}
		local foes = J.GetNearbyHeroes(bot, 1200, true, BOT_MODE_NONE) or {}
		if #foes >= #allies and (#foes >= 2 or J.GetHP(bot) < 0.7) then
			local loc = J.GetEscapeLoc()
			local far = math.max(600, nCastRange * (1 - J.GetHP(bot)))
			return BOT_ACTION_DESIRE_HIGH, J.Site.GetXUnitsTowardsLocation(bot, loc, far)
		end
	end

	-- getting round the map between waves and camps (one charge always kept; mana for the jump and a sleight after)
	local loc, d = tripTarget()
	if loc ~= nil and FireRemnant:GetCurrentCharges() >= 2
	and bot:GetMana() >= activateCost + (lvl(SleightOfFist) > 0 and SleightOfFist:GetManaCost() or 0) + knob("ember_trip_mana", 60) then
		local hop = math.min(d, nCastRange - 50)
		local here = bot:GetLocation()
		local k = hop / math.max(1, d)
		local spot = Vector(here.x + (loc.x - here.x) * k, here.y + (loc.y - here.y) * k, here.z or 0)
		bot.kuroEmberTrip = { loc = spot, at = DotaTime(), eta = DotaTime() + nCastPoint + hop / math.max(300, nSpeed) + 0.3 }
		return BOT_ACTION_DESIRE_HIGH, spot
	end

	return BOT_ACTION_DESIRE_NONE, nil
end

return X
