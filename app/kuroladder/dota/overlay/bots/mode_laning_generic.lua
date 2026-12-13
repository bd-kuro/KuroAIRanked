local Utils = require( GetScriptDirectory()..'/FunLib/utils')
local J = require( GetScriptDirectory()..'/FunLib/jmz_func')

local Version      = require(GetScriptDirectory()..'/FunLib/version')
local Localization = require(GetScriptDirectory()..'/FunLib/localization')


local bot = GetBot()
local botName = bot:GetUnitName()
if bot == nil or bot:IsInvulnerable() or not bot:IsHero() or not bot:IsAlive() or not string.find(botName, "hero") or bot:IsIllusion() then return end

local local_mode_laning_generic = nil
-- KuroLadder: per-bot skill (nil = layer off)
local okKuro, Kuro = pcall(require, GetScriptDirectory()..'/kuro/skill')
local kuroSkill = nil
if okKuro and Kuro then kuroSkill = Kuro.Skill(bot) end
local nAllyCreeps = nil
local nEnemyCreeps = nil
local nFurthestEnemyAttackRange = 0
local nInRangeEnemy = nil
local botAssignedLane = nil
local botAttackRange = bot:GetAttackRange()
local attackDamage = bot:GetAttackDamage()
local nH, enemyBots = J.Utils.NumHumanBotPlayersInTeam(GetOpposingTeam())
local teamHumans, teamBots = J.Utils.NumHumanBotPlayersInTeam(GetTeam())

-- Announcer state
local hasPickedOneAnnouncer      = false
local lastAnnouncePrintedTime    = 0
local numberAnnouncePrinted      = 1
local announcementGapSeconds     = 6
local isChangePosMessageDone     = false

if Utils.BuggyHeroesDueToValveTooLazy[botName] then local_mode_laning_generic = dofile( GetScriptDirectory().."/FunLib/override_generic/mode_laning_generic" ) end

function GetDesire()
	if okKuro and Kuro and Kuro.Track then Kuro.Track(bot) end
	PickOneAnnouncer()
	AnnounceMessages()

	if bot:IsInvulnerable() or not bot:IsHero() or not bot:IsAlive() or not string.find(botName, "hero") or bot:IsIllusion() then return BOT_MODE_DESIRE_NONE end
	local botLV = bot:GetLevel()
	local currentTime = DotaTime()

	botAttackRange = bot:GetAttackRange()
	nAllyCreeps = bot:GetNearbyLaneCreeps(1200, false)
	nEnemyCreeps = bot:GetNearbyLaneCreeps(800, true)
	nInRangeEnemy = bot:GetNearbyHeroes(1600, true, BOT_MODE_NONE)
	nFurthestEnemyAttackRange = GetFurthestEnemyAttackRange(nInRangeEnemy)
	if local_mode_laning_generic then
		botAssignedLane = local_mode_laning_generic.GetBotTargetLane()
	else
		botAssignedLane = bot:GetAssignedLane()
	end
	attackDamage = bot:GetAttackDamage()
	if bot:GetItemSlotType(bot:FindItemSlot("item_quelling_blade")) == ITEM_SLOT_TYPE_MAIN then
		if bot:GetAttackRange() > 310 or bot:GetUnitName() == "npc_dota_hero_templar_assassin" then
			attackDamage = attackDamage + 4
		else
			attackDamage = attackDamage + 8
		end
	end

	if GetGameMode() == 23 then currentTime = currentTime * 1.65 end
	if currentTime < 0 then return BOT_ACTION_DESIRE_NONE end

	-- if DotaTime() > 20 and DotaTime() - skipLaningState.lastCheckTime < skipLaningState.checkGap then
	-- 	if skipLaningState.count > 6 then
	-- 		print('[WARN] Bot ' ..botName.. ' switching modes too often, now stop it for laning to avoid conflicts.')
	-- 		return 0
	-- 	end
	-- else
	-- 	skipLaningState.lastCheckTime = DotaTime()
	-- 	skipLaningState.count = 0
	-- end

	if J.GetEnemiesAroundAncient(bot, 3200) > 0 then
		return BOT_MODE_DESIRE_NONE
	end

	-- if J.GetDistanceFromAncient( bot, true ) < 6900 then
	-- 	return BOT_MODE_DESIRE_NONE
	-- end

	-- KuroLadder: a core that has taken one hit from a hero used to stop laning for five seconds (unless its side was
	-- the stronger), so a melee core standing in its creep line spent much of the lane walking away from it. Real
	-- cores keep last hitting through harassment and step back when they are getting low (bots died a third as often
	-- in lane as real players and took 0.55-0.7 of their last hits). With a skill: positions 1-3 drop the lane for
	-- lane_stay_s seconds after a hit only when under lane_stay_hp health; the rest as before.
	local kuroStay = kuroSkill ~= nil and Kuro.Knob("lane_stay", 1) == 1 and J.GetPosition(bot) <= 3
	if bot:WasRecentlyDamagedByAnyHero(kuroStay and Kuro.Knob("lane_stay_s", 2) or 5)
	and #J.Utils.GetLastSeenEnemyIdsNearLocation(bot:GetLocation(), 800) > 0
	and (not kuroStay or J.GetHP(bot) < Kuro.Knob("lane_stay_hp", 0.65)) then
		local nLaneFrontLocation = GetLaneFrontLocation(GetTeam(), bot:GetAssignedLane(), 0)
		local nDistFromLane = GetUnitToLocationDistance(bot, nLaneFrontLocation)
		if not J.WeAreStronger(bot, 1200) or (nDistFromLane > 700 and J.GetHP(bot) < 0.7) then
			return BOT_MODE_DESIRE_NONE
		end
	end

	-- 如果在打高地 就别撤退去干别的
	if J.Utils.IsTeamPushingSecondTierOrHighGround(bot) then
		return BOT_MODE_DESIRE_NONE
	end
	-- if J.ShouldGoFarmDuringLaning(bot) then
	-- 	return 0.2
	-- end

	if kuroSkill or local_mode_laning_generic or (J.GetPosition(bot) == 1 and J.IsPosxHuman(5)) then
		-- last hit
		if J.IsInLaningPhase() then
			local hitCreep, _ = GetBestLastHitCreep(nEnemyCreeps)
			if J.IsValid(hitCreep) then
				if J.GetPosition(bot) <= 2 or not J.IsThereNonSelfCoreNearby(700) -- this is for e.g lone druid bear as pos1-2 with core LD nearby to do last hit.
				then
					return 0.9
				end
			end
		end
	end
	if local_mode_laning_generic and local_mode_laning_generic.GetDesire ~= nil then return local_mode_laning_generic.GetDesire() end

	if GetGameMode() == GAMEMODE_1V1MID or GetGameMode() == GAMEMODE_MO then
		return 1
	end

	-- KuroLadder: a core stays at its wave between last hits. The base laning desire (0.2-0.45 with no creep about to
	-- die) lost to rune, roam, attack and farm, and the cores were away from the wave most of the lane (O1, 6000:
	-- offlaners Tiny and Nyx laning 43% of the first ten minutes, 20 and 25 last hits against a real 46-48; they took
	-- nearly every creep they saw, too few came in reach). Positions 1-3 with a skill, in the laning phase, near their
	-- lane and healthy: lane_hold_lo 0.55 .. lane_hold_hi 0.65 by skill.
	if kuroSkill and Kuro.Knob("lane_hold", 1) == 1 and J.GetPosition(bot) <= 3 and J.IsInLaningPhase()
	and J.GetHP(bot) > Kuro.Knob("lane_stay_hp", 0.65) then
		local front = GetLaneFrontLocation(GetTeam(), botAssignedLane or bot:GetAssignedLane(), 0)
		if GetUnitToLocationDistance(bot, front) < Kuro.Knob("lane_hold_range", 2500) then
			local lo = Kuro.Knob("lane_hold_lo", 0.55)
			return lo + (Kuro.Knob("lane_hold_hi", 0.65) - lo) * kuroSkill
		end
	end

	if currentTime <= 10 then return 0.268 end
	if currentTime <= 9 * 60 and botLV <= 7 then return 0.446 end
	if currentTime <= 12 * 60 and botLV <= 11 then return 0.369 end
	if botLV <= 14 and J.GetCoresAverageNetworth() < 7000 then return 0.2 end

	J.Utils.GameStates.passiveLaningTime = true
	return 0.01
end

function GetFurthestEnemyAttackRange(enemyList)
	local attackRange = 0
	for _, enemy in pairs(enemyList) do
		if J.IsValidHero(enemy) and not J.IsSuspiciousIllusion(enemy) then
			local enemyAttackRange = enemy:GetAttackRange()
			if enemyAttackRange > attackRange then
				attackRange = enemyAttackRange
			end
		end
	end

	return attackRange
end

-- KuroLadder: melee last hitting. Open Hyper AI decides a creep can be killed from its health, the hero's damage and
-- the attacks already in the air, which is right for a hero that hits from where it stands. A melee hero has to
-- walk first, and the creep keeps losing health to the wave for the whole walk: started on that rule it arrives
-- after the creep is dead. So a melee hero works out how fast each creep is dying (the damage per second of the
-- friendly creeps hitting it) and sets off when the walk plus the swing would land just as the creep can be
-- killed, takes the one dying soonest, and waits beside it for the hit. A weaker player sets off later.
-- (melee_line = 0 puts back the older rule: a fixed health margin and the stepping below.)
local function KuroMeleeLine()
	return kuroSkill ~= nil and botAttackRange <= 310 and Kuro.Knob("melee_line", 1) == 1
end
local function KuroDyingRate(creep)
	local dps = 0
	for _, c in pairs(nAllyCreeps or {}) do
		if J.IsValid(c) and c:GetAttackTarget() == creep then
			dps = dps + c:GetAttackDamage() / math.max(0.5, c:GetSecondsPerAttack())
		end
	end
	if dps <= 0 then return 0 end
	return creep:GetActualIncomingDamage(dps, DAMAGE_TYPE_PHYSICAL)
end
local function KuroMeleeLead()
	-- seconds of slack on setting off: early at the top (arrive and wait), late at the bottom (arrive as it dies)
	local late = Kuro.Knob("melee_late", 0.7) * (1 - kuroSkill)
	return Kuro.Knob("melee_lead", 0.45) - late
end

-- KuroLadder: a last hit once swung at is seen through. Think runs every frame and used to pick again: a creep
-- whose kill prediction changed mid-swing (a creep attack landing in the prediction window), or another creep that
-- had become the better pick, sent a ClearActions (the "wait for it" step) or a move to the creep line, and an
-- order given during the attack point cancels the swing in Dota. That lost the hit and the next one (SM3, 6200
-- Ember mid: 32 last hits of 48 chances it saw by 10:00, Sven 19 of 30, Tiny 16 of 39, while the ranged Medusa and
-- the cleaving Kunkka took every one). The swing is kept for its attack point and a little over.
local function KuroCommitted()
	if not kuroSkill or Kuro.Knob("lh_commit", 1) ~= 1 then return nil end
	local c = bot.kuroLHCommit
	if c == nil then return nil end
	if not J.IsValid(c.u) or DotaTime() - c.at > bot:GetAttackPoint() + Kuro.Knob("lh_commit_pad", 0.25) or DotaTime() < c.at then
		bot.kuroLHCommit = nil
		return nil
	end
	return c.u
end
-- Melee reach: Dota measures attack range between the two units' edges, so a melee hero hits a creep from about
-- 40 further than its range from centre to centre. The laning code used centre distance and walked in for every
-- creep already in reach.
local function KuroReach()
	if kuroSkill and botAttackRange <= 310 then return Kuro.Knob("melee_reach_pad", 40) end
	return 0
end

function GetBestLastHitCreep(hCreepList)
	local held = KuroCommitted()
	if held ~= nil then return held, false end
	local dmgDelta = attackDamage * 0.7
	local line = KuroMeleeLine()
	-- KuroLadder: a melee hero has to walk to the creep, so it starts earlier (it was arriving after the creep died)
	if kuroSkill and botAttackRange <= 310 then dmgDelta = attackDamage * Kuro.Knob("melee_delta", 1.6) end

	local moveToCreep, soonest = nil, 1e9
	local bestHit, bestDelay = nil, 1e9
	local chase = line and Kuro.Knob("melee_chase", 1) == 1
	for _, creep in pairs(hCreepList) do
		if J.IsValid(creep) and J.CanBeAttacked(creep) and not creep.kuroSkipLH then
			local nDelay = J.GetAttackProDelayTime(bot, creep)
			local kill = J.WillKillTarget(creep, attackDamage, DAMAGE_TYPE_PHYSICAL, nDelay)
			-- KuroLadder: Open Hyper AI's prediction counts only the attacks already under way, which for a hero that has
			-- to walk first leaves out the wave's swings during the walk. A melee hero then set off for a creep that was
			-- dead before it got there (and the list order, not the distance, chose which). Now a creep its own wave
			-- kills before the walk ends is left alone, and the nearest killable one is taken.
			local doomed = false
			if kill and chase and GetUnitToUnitDistance(bot, creep) > botAttackRange + 50 then
				local rate = KuroDyingRate(creep)
				if rate > 0 and creep:GetHealth() - rate * nDelay * Kuro.Knob("melee_chase_rate", 1) <= 0 then
					kill, doomed = false, true
				end
			end
			if kill then
				-- KuroLadder: one roll per creep; a failed roll means this bot misses that last hit
				if kuroSkill and creep.kuroRolledLH == nil then
					creep.kuroRolledLH = true
					bot.kuroLHSeen = (bot.kuroLHSeen or 0) + 1                  -- for the trace line: chances it saw
					if RandomFloat(0, 1) > Kuro.LastHitChance(kuroSkill) then
						creep.kuroSkipLH = true
						bot.kuroLHSkip = (bot.kuroLHSkip or 0) + 1
					end
				end
				if not creep.kuroSkipLH then
					if not chase then return creep, false end
					if nDelay < bestDelay then bestHit, bestDelay = creep, nDelay end
				end
			elseif doomed then
				-- (not counted as a chance: it was never this bot's to take)
			elseif line then
				local rate = KuroDyingRate(creep)
				if rate > 0 then
					local walk = math.max(0, GetUnitToUnitDistance(bot, creep) - botAttackRange - 30) / math.max(100, bot:GetCurrentMovementSpeed())
					local untilKill = (creep:GetHealth() - creep:GetActualIncomingDamage(attackDamage, DAMAGE_TYPE_PHYSICAL)) / rate
					if untilKill <= walk + bot:GetAttackPoint() + KuroMeleeLead() and untilKill < soonest then
						moveToCreep, soonest = creep, untilKill
					end
				end
			elseif J.WillKillTarget(creep, attackDamage + dmgDelta, DAMAGE_TYPE_PHYSICAL, nDelay) then
				moveToCreep = creep
			end
		end
	end
	if bestHit then return bestHit, false end
	if moveToCreep then
		return moveToCreep, true
	end

	return nil
end

function GetBestDenyCreep(hCreepList)
	for _, creep in pairs(hCreepList)
	do
		if J.IsValid(creep)
		and J.GetHP(creep) < 0.49
		and J.CanBeAttacked(creep)
		and creep:GetHealth() <= attackDamage
		and not creep.kuroSkipDN
		then
			if kuroSkill and creep.kuroRolledDN == nil then
				creep.kuroRolledDN = true
				if RandomFloat(0, 1) > Kuro.DenyChance(kuroSkill) then creep.kuroSkipDN = true end
			end
			if not creep.kuroSkipDN then return creep end
		end
	end

	return nil
end

if kuroSkill or local_mode_laning_generic or (J.GetPosition(bot) == 1 and J.IsPosxHuman(5)) then
	function Think()
		local hitCreep, moveToCreep = GetBestLastHitCreep(nEnemyCreeps)
		if J.IsValid(hitCreep) then
			if J.GetPosition(bot) <= 2 or not J.IsThereNonSelfCoreNearby(700)
			then
				if GetUnitToUnitDistance(bot, hitCreep) > botAttackRange + KuroReach()
				or (moveToCreep and GetUnitToUnitDistance(bot, hitCreep) > (botAttackRange + KuroReach()) * 0.8) then
					bot:Action_MoveToUnit(hitCreep)
					return
				elseif moveToCreep and kuroSkill and kuroSkill >= Kuro.PatienceFrom() then
					-- KuroLadder: a better player waits for the creep to get low instead of hitting it early
					bot:Action_ClearActions(true)
					return
				else
					if kuroSkill and (bot.kuroLHCommit == nil or bot.kuroLHCommit.u ~= hitCreep) then
						bot.kuroLHCommit = { u = hitCreep, at = DotaTime() }
					end
					bot:SetTarget(hitCreep)
					bot:Action_AttackUnit(hitCreep, true)
					return
				end
			end
		end

		-- KuroLadder: melee stepping. A melee hero cannot wait at arm's length like a ranged one: by the time a creep is
		-- low enough to kill it has to already be standing next to it. So it walks up to the enemy creep that is
		-- dying soonest and waits there for the kill, then drops back. A better player commits earlier (and so lands
		-- more of them); a weak one steps in late. Not with low health, never under the enemy tower.
		if kuroSkill and botAttackRange <= 310 and Kuro.Knob("step", 1) == 1 and not KuroMeleeLine()
		and bot:GetHealth() > Kuro.Knob("step_hp", 0.45) * bot:GetMaxHealth()
		and (J.GetPosition(bot) <= 3) then
			local lo = Kuro.Knob("step_lo", 0.25)
			local frac = lo + (Kuro.Knob("step_hi", 0.6) - lo) * kuroSkill
			local low, lowHp = nil, 2
			for _, c in pairs(nEnemyCreeps) do
				if J.IsValid(c) and J.CanBeAttacked(c) and not c.kuroSkipLH then
					local hp = c:GetHealth() / math.max(1, c:GetMaxHealth())
					if hp < frac and hp < lowHp then low, lowHp = c, hp end
				end
			end
			if low ~= nil then
				local towers = bot:GetNearbyTowers(1200, true)
				local underTower = towers ~= nil and towers[1] ~= nil and GetUnitToUnitDistance(low, towers[1]) < 800
				if not underTower then
					if GetUnitToUnitDistance(bot, low) > botAttackRange + 40 then
						bot:Action_MoveToUnit(low)
					end
					return
				end
			end
		end

		local denyCreep = GetBestDenyCreep(nAllyCreeps)
		if J.IsValid(denyCreep) then
			bot:SetTarget(denyCreep)
			bot:Action_AttackUnit(denyCreep, true)
			return
		end

		if local_mode_laning_generic then
			local_mode_laning_generic.Think()
		end

		local fLaneFrontAmount = GetLaneFrontAmount(GetTeam(), botAssignedLane, false)
		local fLaneFrontAmount_enemy = GetLaneFrontAmount(GetOpposingTeam(), botAssignedLane, false)

		local nLongestAttackRange = math.max(botAttackRange, 250, nFurthestEnemyAttackRange)
		-- KuroLadder: melee waits closer to the wave than the enemy's full attack range (still out of melee reach)
		if kuroSkill and botAttackRange <= 310 then
			nLongestAttackRange = math.max(250, math.min(nLongestAttackRange, Kuro.Knob("melee_stand_max", 430), nFurthestEnemyAttackRange * Kuro.Knob("melee_stand", 0.65)))
			-- A melee core waits in its own creep line, a step from the enemy creeps, the way melee carries lane:
			-- from there every last hit is a short step instead of a run. Closer the better and the bolder it is.
			-- It drops back to the distance above when it is hurt, is being hit by a hero, or the wave is at the
			-- enemy tower.
			if KuroMeleeLine() and J.GetPosition(bot) <= 3 then
				local hp = bot:GetHealth() / math.max(1, bot:GetMaxHealth())
				local pressed = bot:WasRecentlyDamagedByAnyHero(2.0) and hp < Kuro.Knob("melee_line_press", 0.75)
				local towers = bot:GetNearbyTowers(1100, true)
				if hp > Kuro.Knob("step_hp", 0.45) and not pressed and (towers == nil or #towers == 0) then
					local lo = Kuro.Knob("melee_line_lo", 260)
					local stand = lo + (Kuro.Knob("melee_line_hi", 140) - lo) * kuroSkill
					local okP, p = pcall(Kuro.Persona, bot)
					if okP and type(p) == "table" and Kuro.Knob("persona", 1) == 1 then stand = stand + (0.5 - p.aggr) * Kuro.Knob("melee_line_aggr", 80) end
					nLongestAttackRange = math.max(100, math.min(nLongestAttackRange, stand))
				end
			end
		end

		local target_loc = GetLaneFrontLocation(GetTeam(), botAssignedLane, -nLongestAttackRange)
		if fLaneFrontAmount_enemy < fLaneFrontAmount then
			target_loc = GetLaneFrontLocation(GetOpposingTeam(), botAssignedLane, -nLongestAttackRange)
		end

		bot:Action_MoveToLocation(target_loc + RandomVector(50))
	end
end


function PickOneAnnouncer()
	if not hasPickedOneAnnouncer then
		for i, _ in pairs(GetTeamPlayers(GetTeam())) do
			local member = GetTeamMember(i)
			if member ~= nil and member.isAnnouncer then return end
		end
		bot.isAnnouncer = true
		hasPickedOneAnnouncer = true
	end
end

function AnnounceMessages()
	-- Only pre-game chatter
	if DotaTime() > 60 then return end

	local welcomeMessages = Localization.Get('welcome_msgs')
	local inTurbo         = J.IsModeTurbo()

	-- Staggered lines during negative DotaTime pre-game
	if ((inTurbo and DotaTime() > -50 + GetTeam() * 2) or (not inTurbo and DotaTime() > -75 + GetTeam() * 2))
	   and numberAnnouncePrinted < #welcomeMessages + 1
	   and bot.isAnnouncer
	   and DotaTime() < 0
	then
		if GameTime() - lastAnnouncePrintedTime >= announcementGapSeconds then
			local message      = welcomeMessages[numberAnnouncePrinted]
			local isFirstLine  = (numberAnnouncePrinted == 1)
			if message then
				-- Match original behavior: first line (or if no enemy bots) can be global
				bot:ActionImmediate_Chat(isFirstLine and (message .. Version.number) or message, enemyBots == 0 or isFirstLine)
			end
			numberAnnouncePrinted   = numberAnnouncePrinted + 1
			lastAnnouncePrintedTime = GameTime()
		end
	end

	-- Announce role during pre-game
	if GetGameMode() ~= GAMEMODE_1V1MID
	   and GetGameState() == GAME_STATE_PRE_GAME
	   and (bot.announcedRole == nil or bot.announcedRole ~= J.GetPosition(bot))
	then
		bot.announcedRole = J.GetPosition(bot)
		bot:ActionImmediate_Chat(Localization.Get('say_play_pos') .. J.GetPosition(bot), false)
	end

	-- Close position selection after horn if humans and bots mixed
	if GetGameMode() ~= GAMEMODE_1V1MID and not isChangePosMessageDone then
		if DotaTime() >= 0 and teamHumans > 0 and teamBots > 0 then
			bot:ActionImmediate_Chat(Localization.Get('pos_select_closed'), true)
			isChangePosMessageDone = true
		end
	end
end
