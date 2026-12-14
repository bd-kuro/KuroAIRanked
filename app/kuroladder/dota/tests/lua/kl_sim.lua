-- A small physical arena for the KuroLadder engine tests (bots/kl). Unlike mock_api.lua (a constant world for the
-- old base's hooks) this one models what the engine's mechanics depend on:
--   attack animations (turn, attack point, time between attacks), cancelling a swing by any order before its
--   attack point, melee hits and ranged projectiles in flight, armour, last hits and denies, creep and tower
--   targeting, spell cast points, cooldowns, mana, channels, stuns, movement, and fog of war.
-- It is strict: a method the sim does not model raises an error, and so does reading hidden state
-- (an enemy that cannot be seen, an enemy's cooldowns, gold or buyback). One Lua state = one game.
local S = {}
local sqrt, max, min, floor, abs, atan2, cos, sin = math.sqrt, math.max, math.min, math.floor, math.abs, math.atan2, math.cos, math.sin
local PI = math.pi

local W                                   -- the world
local VecMT = {}
VecMT.__index = VecMT
function Vector(x, y, z) return setmetatable({ x = x or 0, y = y or 0, z = z or 0 }, VecMT) end
VecMT.__add = function(a, b) return Vector(a.x + b.x, a.y + b.y, 0) end
VecMT.__sub = function(a, b) return Vector(a.x - b.x, a.y - b.y, 0) end
VecMT.__mul = function(a, b) if type(a) == "number" then return Vector(a * b.x, a * b.y, 0) end return Vector(a.x * b, a.y * b, 0) end
function VecMT.Length2D(v) return sqrt(v.x * v.x + v.y * v.y) end
local function dist(a, b) local dx, dy = a.x - b.x, a.y - b.y return sqrt(dx * dx + dy * dy) end
S.dist = dist

-- ---------------------------------------------------------------------------------------- constants
TEAM_RADIANT, TEAM_DIRE, TEAM_NEUTRAL, TEAM_NONE = 2, 3, 4, 5
LANE_NONE, LANE_TOP, LANE_MID, LANE_BOT = 0, 1, 2, 3
DAMAGE_TYPE_PHYSICAL, DAMAGE_TYPE_MAGICAL, DAMAGE_TYPE_PURE, DAMAGE_TYPE_ALL = 1, 2, 4, 7
BOT_MODE_NONE, BOT_MODE_LANING, BOT_MODE_ATTACK, BOT_MODE_ROAM, BOT_MODE_RETREAT, BOT_MODE_FARM = 0, 1, 2, 3, 4, 17
BOT_ACTION_DESIRE_NONE, BOT_MODE_DESIRE_NONE = 0, 0
UNIT_LIST_ALL, UNIT_LIST_ALLIES, UNIT_LIST_ALLIED_HEROES, UNIT_LIST_ALLIED_CREEPS, UNIT_LIST_ENEMIES, UNIT_LIST_ENEMY_HEROES,
	UNIT_LIST_ENEMY_CREEPS, UNIT_LIST_NEUTRAL_CREEPS = 0, 1, 2, 3, 6, 7, 8, 12
TOWER_TOP_1, TOWER_TOP_2, TOWER_TOP_3, TOWER_MID_1, TOWER_MID_2, TOWER_MID_3, TOWER_BOT_1, TOWER_BOT_2, TOWER_BOT_3, TOWER_BASE_1, TOWER_BASE_2 = 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10
BARRACKS_TOP_MELEE, BARRACKS_TOP_RANGED, BARRACKS_MID_MELEE, BARRACKS_MID_RANGED, BARRACKS_BOT_MELEE, BARRACKS_BOT_RANGED = 0, 1, 2, 3, 4, 5
BOT_MODE_PUSH_TOWER_TOP, BOT_MODE_PUSH_TOWER_MID, BOT_MODE_PUSH_TOWER_BOT, BOT_MODE_DEFEND_TOWER_TOP, BOT_MODE_DEFEND_TOWER_MID,
	BOT_MODE_DEFEND_TOWER_BOT, BOT_MODE_ASSEMBLE, BOT_MODE_TEAM_ROAM, BOT_MODE_DEFEND_ALLY, BOT_MODE_EVASIVE_MANEUVERS, BOT_MODE_ROSHAN,
	BOT_MODE_ITEM, BOT_MODE_WARD, BOT_MODE_RUNE, BOT_MODE_SECRET_SHOP, BOT_MODE_SIDE_SHOP, BOT_MODE_OUTPOST = 8, 9, 10, 11, 12, 13, 14, 16, 18, 19, 20, 21, 22, 5, 6, 7, 23
RUNE_STATUS_UNKNOWN, RUNE_STATUS_AVAILABLE, RUNE_STATUS_MISSING = 0, 1, 2
RUNE_POWERUP_1, RUNE_POWERUP_2, RUNE_BOUNTY_1, RUNE_BOUNTY_2 = 0, 1, 2, 3
PURCHASE_ITEM_SUCCESS = 0
COURIER_ACTION_BURST, COURIER_ACTION_RETURN, COURIER_ACTION_SECRET_SHOP, COURIER_ACTION_RETURN_STASH_ITEMS, COURIER_ACTION_TAKE_STASH_ITEMS,
	COURIER_ACTION_TRANSFER_ITEMS, COURIER_ACTION_TAKE_AND_TRANSFER_ITEMS = 0, 2, 3, 4, 5, 6, 7
COURIER_STATE_IDLE, COURIER_STATE_AT_BASE, COURIER_STATE_MOVING, COURIER_STATE_DELIVERING_ITEMS, COURIER_STATE_RETURNING_TO_BASE, COURIER_STATE_DEAD = 0, 1, 2, 3, 4, 5
ATTRIBUTE_STRENGTH, ATTRIBUTE_AGILITY, ATTRIBUTE_INTELLECT = 0, 1, 2
local B_PASSIVE, B_NOTARGET, B_UNIT, B_POINT, B_AOE, B_CHANNEL, B_TOGGLE = 2, 4, 8, 16, 32, 128, 512
S.B = { passive = B_PASSIVE, none = B_NOTARGET, target = B_UNIT, point = B_POINT, aoe = B_AOE, channel = B_CHANNEL, toggle = B_TOGGLE }

-- ---------------------------------------------------------------------------------------- fog
local VISION = 1800
local function visibleTo(u, team)
	if u._team == team then return true end
	if u._hidden then return false end
	if u._invis then return false end
	for i = 1, #W.units do
		local o = W.units[i]
		if o._team == team and o._alive and dist(o._loc, u._loc) <= (o._vision or VISION) then return true end
	end
	return false
end
S.visibleTo = visibleTo
local function viewer() return W.current and W.current._team or W.viewTeam end

-- ---------------------------------------------------------------------------------------- abilities
local Ability = {}
local AbilityRaw = {}
function AbilityRaw:GetName() return self._name end
function AbilityRaw:GetLevel() return self._level end
function AbilityRaw:IsHidden() return self._hidden == true end
function AbilityRaw:IsPassive() return self._behavior == B_PASSIVE end
function AbilityRaw:IsTalent() return self._talent == true end
function AbilityRaw:GetMaxLevel() return self._ult and 3 or 4 end
function AbilityRaw:CanAbilityBeUpgraded()
	local o = self._owner
	if (o._abilityPoints or 0) <= 0 or self._item then return false end
	if self._level >= (self._ult and 3 or 4) then return false end
	if self._ult then return (o._level or 1) >= 6 * (self._level + 1) end
	return self._level < math.ceil((o._level or 1) / 2) + 0 or self._level == 0
end
function AbilityRaw:IsUltimate() return self._ult == true end
function AbilityRaw:IsItem() return self._item == true end
function AbilityRaw:IsTrained() return self._level > 0 end
function AbilityRaw:GetBehavior() return self._behavior end
function AbilityRaw:GetTargetTeam() return self._targetTeam or 2 end
function AbilityRaw:GetDamageType() return self._dmgType or DAMAGE_TYPE_MAGICAL end
function AbilityRaw:GetAbilityDamage() return self._damage or 0 end
function AbilityRaw:GetCastRange() return self._range or 0 end
function AbilityRaw:GetCastPoint() return self._castPoint or 0.3 end
function AbilityRaw:GetChannelTime() return self._channel or 0 end
function AbilityRaw:GetManaCost() return self._mana or 0 end
function AbilityRaw:GetCooldown() return self._cd or 10 end
function AbilityRaw:GetAOERadius() return self._radius or 0 end
function AbilityRaw:GetSpecialValueFloat(k) return (self._special and self._special[k]) or 0 end
function AbilityRaw:GetSpecialValueInt(k) return floor((self._special and self._special[k]) or 0) end
function AbilityRaw:GetCurrentCharges() return self._charges or 0 end
function AbilityRaw:GetToggleState() return self._on == true end
function AbilityRaw:GetPowerTreadsStat() return self._stat or ATTRIBUTE_STRENGTH end
function AbilityRaw:IsCombineLocked() return false end
function AbilityRaw:GetSecondaryCharges() return self._charges2 or 0 end
function AbilityRaw:GetPurchaseTime() return self._boughtAt or -100 end
function AbilityRaw:IsFullyCastableItem() return true end
function AbilityRaw:IsInAbilityPhase() return self._owner._cast ~= nil and self._owner._cast.ab == self and not self._owner._cast.done end
-- the owner's private state: asking it of an enemy's ability is reading hidden information
local PRIVATE = {
	GetCooldownTimeRemaining = function(self) return max(0, (self._readyAt or -1) - W.time) end,
	IsCooldownReady = function(self) return W.time >= (self._readyAt or -1) end,
	IsFullyCastable = function(self)
		local o = self._owner
		return self._level > 0 and W.time >= (self._readyAt or -1) and o._mana >= (self._mana or 0) and self._behavior ~= B_PASSIVE
			and not (o._silenced and not self._item) and W.time >= (o._stunUntil or -1)
	end,
}
for k, f in pairs(AbilityRaw) do Ability[k] = f end
for k, f in pairs(PRIVATE) do
	Ability[k] = function(self, ...)
		if self._owner._team ~= viewer() then
			W.violations[#W.violations + 1] = "hidden: " .. k .. " on an enemy's " .. self._name
			error("HIDDEN INFORMATION: " .. k .. " on an enemy's " .. self._name, 2)
		end
		return f(self, ...)
	end
end
local AbilityMT = { __index = function(_, k)
	local f = Ability[k]
	if f == nil then
		if type(k) == "string" and k:sub(1, 1) == "_" then return nil end
		error("kl_sim: ability method not modelled: " .. tostring(k), 2)
	end
	return f
end }
local function newAbility(owner, def)
	local a = { _owner = owner, _name = def.name, _level = def.level or 1, _behavior = def.behavior or B_NOTARGET, _range = def.range,
		_castPoint = def.castPoint, _mana = def.mana or 0, _cd = def.cd or 10, _damage = def.damage, _radius = def.radius, _channel = def.channel,
		_ult = def.ult, _item = def.item, _stun = def.stun, _effect = def.effect, _special = def.special, _targetTeam = def.targetTeam,
		_dmgType = def.dmgType, _blink = def.blink, _hidden = def.hidden, _speed = def.speed }
	if type(a._behavior) == "string" then a._behavior = S.B[a._behavior] end
	return setmetatable(a, AbilityMT)
end

-- ---------------------------------------------------------------------------------------- units
local Unit = {}
local Raw = {}
-- what may be asked of any handle, seen or not
local ALWAYS = { IsNull = true, IsAlive = true, CanBeSeen = true, GetTeam = true, GetPlayerID = true, IsHero = true, GetUnitName = true,
	IsCreep = true, IsTower = true, IsBuilding = true, IsIllusion = true }
-- never of an enemy
local BUILDING_KNOWN = { GetLocation = true, GetAttackDamage = true, GetSecondsPerAttack = true, GetAttackRange = true, GetUnitName = true, GetBoundingRadius = true }
local NEVER = { GetGold = true, GetNetWorth = true, HasBuyback = true, GetBuybackCooldown = true, GetAbilityPoints = true, GetStashValue = true, GetCourierValue = true }

function Raw:IsNull() return self._gone == true end
function Raw:IsAlive() return self._alive end
function Raw:CanBeSeen() return self._alive and visibleTo(self, viewer()) end
function Raw:GetTeam() return self._team end
function Raw:GetPlayerID() return self._pid or -1 end
function Raw:IsHero() return self._kind == "hero" end
function Raw:IsCreep() return self._kind == "creep" or self._kind == "neutral" end
function Raw:IsTower() return self._kind == "tower" end
function Raw:IsBuilding() return self._kind == "tower" or self._kind == "ancient" end
function Raw:IsIllusion() return self._illusion == true end
-- summons, illusions and hero-like units (minion layer tests)
function Raw:GetPlayerOwnerID() return self._ownerPid or self._pid or -1 end
function Raw:GetRemainingLifespan() if self._dieAt ~= nil then return math.max(0, self._dieAt - W.time) end return 9999 end
function Raw:HasScepter() return self._scepter == true end
function Raw:IsNightmared() return false end
function Raw:IsAncientCreep() return self._ancientCreep == true end
function Raw:GetUnitName() return self._name end
function Raw:GetLocation() return self._loc end
function Raw:GetHealth() return self._alive and self._hp or 0 end
function Raw:GetMaxHealth() return self._maxHp end
function Raw:GetHealthRegen() return self._hpRegen or 0 end
function Raw:GetMana() return self._mana end
function Raw:GetMaxMana() return self._maxMana end
function Raw:GetLevel() return self._level or 1 end
function Raw:GetAttackRange() return self._range end
function Raw:GetAttackDamage() return self._dmg end
function Raw:GetBaseDamageVariance() return self._dmgVar or 0 end
function Raw:GetAttackPoint() return self._ap end
function Raw:GetSecondsPerAttack() return self._spa end
function Raw:GetAttackProjectileSpeed() return self._projSpeed or 0 end
function Raw:GetLastAttackTime()
	if W.noLastAttack and self._kind ~= "hero" then return 0 end      -- a game whose creeps do not report it
	-- (review 14: in the T19 replay a tower's m_flLastAttackTime is not its launch moment; W.towerLastLag shifts what
	-- a tower reports, to check that the bots' forecast of tower shots does not lean on it)
	if W.towerLastLag and self._kind == "tower" and self._lastAttack ~= nil then return self._lastAttack + W.towerLastLag end
	return self._lastAttack or -1
end
function Raw:GetAttackTarget() local t = self._atk and self._atk.target if t ~= nil and t._alive then return t end return nil end
function Raw:GetAttackSpeed() return self._attackSpeed or 1 end
-- the attack animation: 1503 while a unit is in its attack cycle, the cycle 0..1 over one attack
function Raw:GetAnimActivity()
	local at = self._swingStart
	if self._atk ~= nil and at ~= nil and W.time - at < self._spa then return 1503 end
	return 1500
end
function Raw:GetAnimCycle()
	local at = self._swingStart
	if at == nil then return 0 end
	return max(0, min(1, (W.time - at) / self._spa))
end
function Raw:GetBoundingRadius() return self._hull or 24 end
function Raw:GetCurrentMovementSpeed() return self._ms or 300 end
function Raw:GetArmor() return self._armor or 0 end
function Raw:GetMagicResist() return self._magicRes or 0.25 end
function Raw:GetFacing() return self._facing or 0 end
function Raw:GetActualIncomingDamage(d, kind)
	if kind == DAMAGE_TYPE_PHYSICAL then
		local a = self._armor or 0
		return d * (1 - 0.06 * a / (1 + 0.06 * abs(a)))
	elseif kind == DAMAGE_TYPE_MAGICAL then
		if self._immune then return 0 end
		return d * (1 - (self._magicRes or 0.25))
	end
	return d
end
function Raw:GetExtrapolatedLocation(t)
	local v = self._vel
	if v == nil then return self._loc end
	return Vector(self._loc.x + v.x * t, self._loc.y + v.y * t, 0)
end
function Raw:IsStunned() return W.time < (self._stunUntil or -1) end
function Raw:IsHexed() return false end
function Raw:IsSilenced() return self._silenced == true end
function Raw:IsRooted() return self._rooted == true end
function Raw:IsDisarmed() return self._disarmed == true end
function Raw:IsMagicImmune() return self._immune == true end
function Raw:IsInvulnerable() return false end
function Raw:IsAttackImmune() return false end
function Raw:IsInvisible() return self._invis == true end
function Raw:IsChanneling() return self._cast ~= nil and self._cast.done == true and self._cast.channelTill ~= nil end
function Raw:IsCastingAbility() return self._cast ~= nil and not self._cast.done end
function Raw:IsUsingAbility() return self._cast ~= nil end
function Raw:GetCurrentActiveAbility() return self._cast and self._cast.ab or nil end
function Raw:HasModifier(n) return self._mods ~= nil and self._mods[n] == true end
function Raw:TimeSinceDamagedByAnyHero() return self._hitByHero and (W.time - self._hitByHero) or 999 end
function Raw:WasRecentlyDamagedByAnyHero(t) return self._hitByHero ~= nil and W.time - self._hitByHero <= t end
function Raw:WasRecentlyDamagedByTower(t) return self._hitByTower ~= nil and W.time - self._hitByTower <= t end
function Raw:WasRecentlyDamagedByCreep(t) return self._hitByCreep ~= nil and W.time - self._hitByCreep <= t end
function Raw:GetLastHits() return self._lastHits or 0 end
function Raw:GetDenies() return self._denies or 0 end
function Raw:GetGold() return self._gold or 0 end
function Raw:GetNetWorth() return self._gold or 0 end
function Raw:GetAssignedLane() return self._lane or LANE_MID end
function Raw:GetActiveMode() return self._mode or BOT_MODE_NONE end
function Raw:DistanceFromFountain() return dist(self._loc, W.fountain[self._team]) end
function Raw:GetAbilityByName(n) return self._abByName[n] end
function Raw:GetAbilityInSlot(i) return self._abilities[i + 1] end
function Raw:GetItemInSlot(i) return self._items[i] end
-- (for the team brain, kl/team: answers of the right type for what it reads of its own heroes)
function Raw:IsBot() return not self._human end
function Raw:FindItemSlot(name)
	for slot, it in pairs(self._items) do if it ~= nil and it._name == name then return slot end end
	return -1
end
function Raw:WasRecentlyDamagedByHero(h, t) return self._hitByHero ~= nil and W.time - self._hitByHero <= t end
function Raw:GetRespawnTime() return self._alive and 0 or math.max(0, (self._respawnAt or W.time) - W.time) end
function Raw:HasBuyback() return self._buyback ~= false end
function Raw:GetBuybackCost() return self._buybackCost or 1500 end
function Raw:GetMostRecentPing() return self._ping or { location = self._loc, time = -1000, normal_ping = true, player_id = self._pid } end

local function near(self, radius, pred)
	if radius > 1600 then radius = 1600 end
	local out = {}
	local team = self._team
	for i = 1, #W.units do
		local u = W.units[i]
		if u ~= self and u._alive and pred(u) and dist(u._loc, self._loc) <= radius and visibleTo(u, team) then out[#out + 1] = u end
	end
	table.sort(out, function(a, b) return dist(a._loc, self._loc) < dist(b._loc, self._loc) end)
	return out
end
function Raw:GetNearbyHeroes(r, enemies) return near(self, r, function(u) return u._kind == "hero" and (u._team ~= self._team) == (enemies and true or false) end) end
function Raw:GetNearbyLaneCreeps(r, enemies) return near(self, r, function(u) return u._kind == "creep" and (u._team ~= self._team) == (enemies and true or false) end) end
function Raw:GetNearbyCreeps(r, enemies) return near(self, r, function(u) return (u._kind == "creep" or u._kind == "neutral") and (u._team ~= self._team) == (enemies and true or false) end) end
function Raw:GetNearbyNeutralCreeps(r) return near(self, r, function(u) return u._kind == "neutral" end) end
function Raw:GetNearbyBarracks(r, enemies) return near(self, r, function(u) return u._kind == "barracks" and (u._team ~= self._team) == (enemies and true or false) end) end
function Raw:GetNearbyTowers(r, enemies) return near(self, r, function(u) return u._kind == "tower" and (u._team ~= self._team) == (enemies and true or false) end) end

-- orders
local function order(self, o)
	W.orders = W.orders + 1
	self._orders = (self._orders or 0) + 1
	self._lastOrder = o
	if W.time < (self._stunUntil or -1) then return end
	if self._deaf then return end                 -- a unit the game does not let the script order (test)
	-- an order during the attack point cancels the swing
	local a = self._atk
	if a ~= nil and a.swingAt ~= nil and not a.fired then
		if a.target._alive and not (o.kind == "attack" and o.target == a.target) then
			self._swingCancels = (self._swingCancels or 0) + 1
			W.log[#W.log + 1] = string.format("%.3f %s cancelled its swing with %s", W.time, self._name, o.kind)
		end
	end
	local c = self._cast
	if c ~= nil then
		if not c.done then
			if c.startAt ~= nil then
				self._castCancels = (self._castCancels or 0) + 1
				W.log[#W.log + 1] = string.format("%.3f %s cancelled its cast of %s with %s", W.time, self._name, c.ab._name, o.kind)
			end
		elseif c.channelTill ~= nil then self._channelCancels = (self._channelCancels or 0) + 1 end
		self._cast = nil
	end
	if o.kind == "attack" then
		if a ~= nil and a.target == o.target and not a.fired then a.once = o.once return end        -- the same swing goes on
		self._atk = { target = o.target, once = o.once }
		self._move = nil
	elseif o.kind == "move" then
		self._atk = nil
		self._move = o.loc
	elseif o.kind == "stop" then
		self._atk, self._move = nil, nil
	elseif o.kind == "cast" then
		self._atk, self._move = nil, nil
		self._cast = { ab = o.ab, target = o.target, loc = o.loc, orderAt = W.time }
	end
end
function Raw:Action_AttackUnit(target, once) order(self, { kind = "attack", target = target, once = once }) end
function Raw:Action_MoveToLocation(loc) order(self, { kind = "move", loc = Vector(loc.x, loc.y, 0) }) end
function Raw:Action_AttackMove(loc) order(self, { kind = "move", loc = Vector(loc.x, loc.y, 0), amove = true }) end
function Raw:Action_ClearActions() order(self, { kind = "stop" }) end
function Raw:Action_UseAbilityOnTree(ab, id)
	local p = W.treeLoc and W.treeLoc[id] or self._loc
	self._treeCasts = (self._treeCasts or 0) + 1
	order(self, { kind = "cast", ab = ab, loc = Vector(p.x, p.y, 0), tree = id })
end
function Raw:Action_UseAbility(ab) order(self, { kind = "cast", ab = ab }) end
function Raw:Action_UseAbilityOnEntity(ab, target) order(self, { kind = "cast", ab = ab, target = target }) end
function Raw:Action_UseAbilityOnLocation(ab, loc) order(self, { kind = "cast", ab = ab, loc = Vector(loc.x, loc.y, 0) }) end
-- projectiles a test puts in the air: W.tracking[unit] = { {location=, caster=, ability=, is_attack=, is_dodgeable=} },
-- W.linear = { {location=, velocity=, radius=, caster=, ability=, handle=} }; runes: W.runes[id] = { loc = Vector, status = }
function Raw:GetIncomingTrackingProjectiles()
	local out = {}
	for _, p in ipairs((W.tracking and W.tracking[self]) or {}) do out[#out + 1] = p end
	if W.noShotApi then return out end
	for i = 1, #W.shots do
		local sh = W.shots[i]
		if sh.target == self then out[#out + 1] = { location = sh.loc, caster = sh.from, is_attack = true, is_dodgeable = false } end
	end
	return out
end
function Raw:Action_PickUpRune(id)
	W.orders = W.orders + 1
	self._orders = (self._orders or 0) + 1
	local r = W.runes and W.runes[id]
	if r ~= nil and r.status == RUNE_STATUS_AVAILABLE and dist(self._loc, r.loc) < 250 then
		r.status = RUNE_STATUS_MISSING
		self._runes = (self._runes or 0) + 1
	end
end
function Raw:ActionImmediate_Buyback()
	if not self._alive and self._buyback ~= false then
		self._alive, self._hp, self._mana, self._diedAt, self._buyback = true, self._maxHp, self._maxMana, nil, false
		self._loc = Vector(W.fountain[self._team].x, W.fountain[self._team].y, 0)
		self._buybacks = (self._buybacks or 0) + 1
	end
end
-- skill points, the shop, the courier (full takeover)
function Raw:GetAbilityPoints() return self._abilityPoints or 0 end
function Raw:ActionImmediate_LevelAbility(name)
	local ab = self._abByName[name]
	if ab == nil or not AbilityRaw.CanAbilityBeUpgraded(ab) then return end
	ab._level = ab._level + 1
	self._abilityPoints = self._abilityPoints - 1
	self._skilled = self._skilled or {}
	self._skilled[#self._skilled + 1] = name
end
local function itemCost(name) return (W.costOf and W.costOf(name)) or 100 end
-- an item as the shop makes it: W.itemDefs[name] = { behavior=, cd=, charges=, effect=, ... } for items a test wants usable
local function makeItem(u, name)
	local d = (W.itemDefs and W.itemDefs[name]) or {}
	local def = { name = name, item = true, behavior = d.behavior or B_PASSIVE }
	for k, v in pairs(d) do def[k] = v end
	def.name, def.item = name, true
	local it = newAbility(u, def)
	it._charges = d.charges or (W.stack and W.stack[name]) or nil
	it._boughtAt = W.time
	return it
end
S.makeItem = makeItem
local function give(u, name, item)
	-- stackable consumables join the stack (wards, tangos, salves...)
	if item == nil and W.stack and W.stack[name] then
		for slot = 0, 8 do
			local it = u._items[slot]
			if it ~= nil and it._name == name then it._charges = (it._charges or 1) + (W.stack[name] or 1) return true end
		end
	end
	for slot = 0, 8 do
		if u._items[slot] == nil then
			local it = item or makeItem(u, name)
			it._owner = u
			u._items[slot] = it
			return true
		end
	end
	return false
end
S.give = give
function Raw:ActionImmediate_PurchaseItem(name)
	local buyer = self._payer or (self._kind == "courier" and W.byPid[self._pid]) or self
	local cost = itemCost(name)
	if (buyer._gold or 0) < cost then return 1 end
	if W.secret and W.secret[name] and Raw.DistanceFromSecretShop(self) > 0 then return 2 end
	buyer._gold = buyer._gold - cost
	buyer._bought = buyer._bought or {}
	buyer._bought[#buyer._bought + 1] = name
	if W.stock ~= nil and W.stock[name] ~= nil then
		if W.stock[name] <= 0 then buyer._gold = buyer._gold + cost return 3 end
		W.stock[name] = W.stock[name] - 1
	end
	if self._kind == "courier" then
		self._carry = self._carry or {}
		self._carry[#self._carry + 1] = name
		give(self, name)
		buyer._courierValue = (buyer._courierValue or 0) + cost
	elseif (dist(self._loc, W.fountain[self._team]) < 1500 or (W.secret and W.secret[name])) and give(self, name) then
		-- (in hand)
	else
		self._stash = self._stash or {}
		self._stash[#self._stash + 1] = name
		self._stashValue = (self._stashValue or 0) + cost
		for slot = 9, 14 do
			if self._items[slot] == nil then self._items[slot] = makeItem(self, name) break end
		end
	end
	return PURCHASE_ITEM_SUCCESS
end
function Raw:GetStashValue() return self._stashValue or 0 end
function Raw:GetCourierValue() return self._courierValue or 0 end
function Raw:DistanceFromSecretShop()
	local sh = W.secretShop and W.secretShop[self._team]
	if sh == nil then return 9999 end
	return max(0, dist(self._loc, sh) - 300)
end
function Raw:GetNearbyTrees() return W.trees or {} end
function Raw:ActionImmediate_Courier(c, action)
	local owner = W.byPid[c._pid]
	W.courierOrders = W.courierOrders or {}
	W.courierOrders[#W.courierOrders + 1] = action
	if action == COURIER_ACTION_TAKE_STASH_ITEMS then
		c._carry = c._carry or {}
		for _, n in ipairs(owner._stash or {}) do c._carry[#c._carry + 1] = n end
		for slot = 9, 14 do
			local it = owner._items[slot]
			if it ~= nil then owner._items[slot] = nil give(c, it._name, it) end
		end
		owner._courierValue = (owner._courierValue or 0) + (owner._stashValue or 0)
		owner._stash, owner._stashValue = {}, 0
		c._state = COURIER_STATE_MOVING
	elseif action == COURIER_ACTION_TRANSFER_ITEMS then
		-- what does not fit in the hero's nine slots stays on the courier
		local keep = {}
		for slot = 0, 8 do
			local it = c._items[slot]
			if it ~= nil then
				c._items[slot] = nil
				if not give(owner, it._name, it) then keep[#keep + 1] = it end
			end
		end
		for i, it in ipairs(keep) do c._items[i - 1] = it end
		c._carry, owner._courierValue = {}, (#keep > 0) and 1 or 0
		c._state = COURIER_STATE_AT_BASE
		c._loc = Vector(W.fountain[c._team].x, W.fountain[c._team].y, 0)
	elseif action == COURIER_ACTION_SECRET_SHOP then
		local sh = W.secretShop and W.secretShop[c._team]
		if sh ~= nil then c._loc = Vector(sh.x, sh.y, 0) end
		c._state = COURIER_STATE_IDLE
	end
end
-- inventory: swaps (a swap puts the moved items on a 6 s cooldown, as in the game), selling (only at a shop),
-- dropped items (W.dropped = { {item=, owner=, playerid=, location=} }) and picking them up
function Raw:ActionImmediate_SwapItems(a, b)
	W.swaps = (W.swaps or 0) + 1
	local ia, ib = self._items[a], self._items[b]
	self._items[a], self._items[b] = ib, ia
	for _, it in ipairs({ ia, ib }) do if it ~= nil then it._readyAt = math.max(it._readyAt or -1, W.time + 6) end end
end
function Raw:ActionImmediate_SellItem(it)
	if it == nil then return end
	local atShop = dist(self._loc, W.fountain[self._team]) < 1000 or Raw.DistanceFromSecretShop(self) == 0
	if not atShop then W.badSells = (W.badSells or 0) + 1 return end
	for slot = 0, 16 do
		if self._items[slot] == it then
			self._items[slot] = nil
			self._sold = self._sold or {}
			self._sold[#self._sold + 1] = it._name
			self._gold = (self._gold or 0) + math.floor(itemCost(it._name) / 2)
			return
		end
	end
end
function GetDroppedItemList()
	local out = {}
	for _, d in ipairs(W.dropped or {}) do out[#out + 1] = d end
	return out
end
function Raw:Action_PickUpItem(it)
	W.orders = W.orders + 1
	self._orders = (self._orders or 0) + 1
	self._atk, self._move = nil, nil
	for i, d in ipairs(W.dropped or {}) do
		if d.item == it then
			if dist(self._loc, d.location) <= 150 then
				if give(self, it._name, it) then
					table.remove(W.dropped, i)
					self._picked = self._picked or {}
					self._picked[#self._picked + 1] = it._name
				end
			else
				self._move = Vector(d.location.x, d.location.y, 0)
			end
			return
		end
	end
end
function Raw:Action_DropItem(it, loc)
	W.orders = W.orders + 1
	for slot = 0, 8 do
		if self._items[slot] == it then
			self._items[slot] = nil
			W.dropped = W.dropped or {}
			W.dropped[#W.dropped + 1] = { item = it, location = Vector(loc.x, loc.y, 0), owner = self, playerid = self._pid }
			return
		end
	end
end
function GetItemStockCount(name) if W.stock == nil or W.stock[name] == nil then return 5 end return W.stock[name] end
-- buildings by id: W.towerIds[team][TOWER_x] = unit, W.raxIds[team][BARRACKS_x] = unit; the glyph
function GetGlyphCooldown() return math.max(0, (W.glyphReady and W.glyphReady[W.current._team] or -1) - W.time) end
function Raw:ActionImmediate_Glyph()
	W.glyphs = W.glyphs or {}
	W.glyphs[#W.glyphs + 1] = { team = self._team, t = W.time }
	W.glyphReady = W.glyphReady or {}
	W.glyphReady[self._team] = W.time + 300
end
function Raw:ActionImmediate_Chat(text) W.chat[#W.chat + 1] = { self._pid, text } end
function Raw:ActionImmediate_Ping(x, y) W.pings[#W.pings + 1] = { self._pid, x, y } end

for k, f in pairs(Raw) do
	if ALWAYS[k] or k:sub(1, 6) == "Action" or k == "GetIncomingTrackingProjectiles" then
		Unit[k] = f
	else
		Unit[k] = function(self, ...)
			local team = viewer()
			if team ~= nil and self._team ~= team and self._team ~= TEAM_NEUTRAL then
				if NEVER[k] then
					W.violations[#W.violations + 1] = "hidden: " .. k .. " on enemy " .. self._name
					error("HIDDEN INFORMATION: " .. k .. " on enemy " .. tostring(self._name), 2)
				end
				-- (buildings stand where every player knows them: where a tower is and what it hits for are known in
				-- the fog too, as on the minimap)
				if self._alive and self._kind ~= "ancient" and not (self._kind == "tower" and BUILDING_KNOWN[k]) and not visibleTo(self, team) then
					W.violations[#W.violations + 1] = "fog: " .. k .. " on unseen " .. self._name
					error("FOG VIOLATION: " .. k .. " on unseen enemy " .. tostring(self._name), 2)
				end
			end
			return f(self, ...)
		end
	end
end
local UnitMT = { __index = function(t, k)
	local f = Unit[k]
	if f ~= nil then return f end
	if type(k) == "string" and (k:sub(1, 1) == "_" or k:sub(1, 2) == "kl" or k:sub(1, 4) == "kuro" or k == "assignedRole") then return nil end
	error("kl_sim: unit method not modelled: " .. tostring(k), 2)
end }

local function add(u)
	setmetatable(u, UnitMT)
	u._alive = true
	u._maxHp = u._maxHp or u._hp
	u._mana = u._mana or 0
	u._maxMana = u._maxMana or u._mana
	u._abilities, u._abByName, u._items = u._abilities or {}, u._abByName or {}, u._items or {}
	u._id = #W.units + 1
	W.units[#W.units + 1] = u
	return u
end

-- A hero. def: name, team, pid, loc = {x, y}, hp, mana, dmg, range, ap, spa, projSpeed, ms, armor, level, pos, bot,
--   abilities = { {name=, behavior=, range=, castPoint=, mana=, cd=, damage=, stun=, radius=, channel=, ult=, effect=fn} },
--   items = { [slot] = same }, script = function(u, W, dt) for a scripted (non-engine) hero
function S.hero(def)
	local u = { _kind = "hero", _name = def.name, _team = def.team, _pid = def.pid, _loc = Vector(def.loc[1], def.loc[2], 0), _hp = def.hp or 600,
		_maxHp = def.maxHp, _mana = def.mana or 300, _maxMana = def.maxMana, _dmg = def.dmg or 50, _dmgVar = def.dmgVar or 0, _range = def.range or 150,
		_ap = def.ap or 0.4, _spa = def.spa or 1.5, _projSpeed = def.projSpeed or ((def.range or 150) > 300 and 900 or 0), _ms = def.ms or 300,
		_armor = def.armor or 2, _level = def.level or 1, _lane = def.lane or LANE_MID, _script = def.script, _bot = def.bot ~= false and def.script == nil,
		_hpRegen = def.hpRegen or 0, _facing = def.facing or 0, _turn = def.turn or 0.6, _gold = 600, _magicRes = def.magicRes }
	u.assignedRole = def.pos
	add(u)
	for i, a in ipairs(def.abilities or {}) do
		local ab = newAbility(u, a)
		u._abilities[i] = ab
		u._abByName[a.name] = ab
	end
	for slot, a in pairs(def.items or {}) do
		a.item = true
		u._items[slot] = newAbility(u, a)
	end
	W.byPid[def.pid] = u
	W.players[def.team][#W.players[def.team] + 1] = def.pid
	return u
end
-- A lane creep. def: team, loc, hp, ranged, dmg, target (a unit it is told to hit), still (does not move or pick targets)
function S.creep(def)
	local ranged = def.ranged == true
	local u = { _kind = "creep", _name = (def.team == TEAM_RADIANT and "npc_dota_creep_goodguys_" or "npc_dota_creep_badguys_") .. (ranged and "ranged" or "melee"),
		_team = def.team, _loc = Vector(def.loc[1], def.loc[2], 0), _hp = def.hp or (ranged and 300 or 550), _maxHp = def.maxHp or (ranged and 300 or 550),
		_dmg = def.dmg or (ranged and 23.5 or 21), _range = ranged and 500 or 100, _ap = def.ap or (ranged and 0.5 or 0.467), _spa = def.spa or 1.0,
		_projSpeed = ranged and 900 or 0, _ms = 325, _armor = def.armor or (ranged and 0 or 2), _hull = 16, _still = def.still, _goal = def.goal,
		_facing = 0, _turn = 0.5, _magicRes = 0 }
	add(u)
	if def.target ~= nil then u._atk = { target = def.target } end
	return u
end
function S.neutral(def)
	local u = { _kind = "neutral", _name = def.name or "npc_dota_neutral_kobold", _team = TEAM_NEUTRAL, _loc = Vector(def.loc[1], def.loc[2], 0), _hp = def.hp or 400,
		_dmg = def.dmg or 20, _range = 100, _ap = 0.4, _spa = 1.35, _ms = 300, _armor = 1, _hull = 16, _still = true, _facing = 0, _turn = 0.5 }
	return add(u)
end
-- A courier for a hero (pid): W.couriers[i]
function S.courier(hero, i)
	local u = add({ _kind = "courier", _name = "npc_dota_courier", _team = hero._team, _pid = hero._pid, _loc = Vector(W.fountain[hero._team].x, W.fountain[hero._team].y, 0),
		_hp = 100, _dmg = 0, _range = 0, _ap = 1, _spa = 1, _ms = 400, _hull = 16, _state = COURIER_STATE_AT_BASE, _vision = 0 })
	W.couriers = W.couriers or {}
	W.couriers[i] = u
	return u
end
function S.tower(def)
	-- a tier 1 as the game's data and the T19 replay (review 14) have it: 88-92 damage (90 here), BAT 0.9 at 110 attack
	-- speed = one shot every 0.818 s, attack point 0.6, projectile 750, range 700 edge to edge
	local u = { _kind = "tower", _name = "npc_dota_tower", _team = def.team, _loc = Vector(def.loc[1], def.loc[2], 0), _hp = def.hp or 1800, _dmg = def.dmg or 90,
		_range = 700, _ap = 0.6, _spa = def.spa or (0.9 / 1.1), _projSpeed = 750, _ms = 0, _armor = 12, _hull = 144, _facing = 0, _turn = 100, _vision = 1900 }
	return add(u)
end

-- A unit a hero controls: an illusion, a summon, a dominated creep, or a hero-like unit with its own bot script.
-- def: owner (hero), name, kind ("summon" default; "hero" for a Tempest Double / Meepo clone; "bear"), loc, hp, dmg,
--   range, ap, spa, ms, armor, illusion, life (seconds), bot (runs the think function as its own bot), abilities
function S.unit(def)
	local o = def.owner
	local ranged = (def.range or 150) > 300
	local u = { _kind = def.kind or "summon", _name = def.name, _team = def.team or o._team, _pid = def.pid or o._pid, _ownerPid = o._pid,
		_loc = Vector(def.loc[1], def.loc[2], 0), _hp = def.hp or 500, _maxHp = def.maxHp, _mana = def.mana or 300, _maxMana = def.maxMana,
		_dmg = def.dmg or 30, _dmgVar = 0, _range = def.range or 150, _ap = def.ap or 0.4, _spa = def.spa or 1.4,
		_projSpeed = def.projSpeed or (ranged and 900 or 0), _ms = def.ms or 320, _armor = def.armor or 2, _level = def.level or o._level or 1,
		_lane = def.lane or o._lane, _illusion = def.illusion == true, _facing = 0, _turn = 0.6, _hull = def.hull or 24,
		_vision = def.vision, _invis = def.invis, _scepter = def.scepter, _mods = def.mods, _minionOf = (not def.bot) and o or nil,
		_subBot = def.bot == true, _bot = def.bot == true, _gold = 0, _magicRes = def.magicRes }
	if def.life ~= nil then u._dieAt = W.time + def.life end
	u.assignedRole = def.pos
	add(u)
	for i, a in ipairs(def.abilities or {}) do
		local ab = newAbility(u, a)
		u._abilities[i] = ab
		u._abByName[a.name] = ab
	end
	for slot, a in pairs(def.items or {}) do
		a.item = true
		u._items[slot] = newAbility(u, a)
	end
	return u
end

-- ---------------------------------------------------------------------------------------- the world
function S.new(cfg)
	cfg = cfg or {}
	W = { time = cfg.time or 0, units = {}, byPid = {}, players = { [TEAM_RADIANT] = {}, [TEAM_DIRE] = {} }, shots = {}, orders = 0, log = {},
		chat = {}, pings = {}, violations = {}, teleports = {}, front = {}, errors = {}, offset = cfg.offset or 0,
		fountain = { [TEAM_RADIANT] = Vector(-7000, -6500, 0), [TEAM_DIRE] = Vector(7000, 6400, 0) } }
	S.W = W
	W.ancient = {
		[TEAM_RADIANT] = add({ _kind = "ancient", _name = "npc_dota_goodguys_fort", _team = TEAM_RADIANT, _loc = Vector(-5900, -5400, 0), _hp = 4500, _dmg = 0, _range = 0, _ap = 1, _spa = 1, _hull = 200, _vision = 2600 }),
		[TEAM_DIRE] = add({ _kind = "ancient", _name = "npc_dota_badguys_fort", _team = TEAM_DIRE, _loc = Vector(5500, 5000, 0), _hp = 4500, _dmg = 0, _range = 0, _ap = 1, _spa = 1, _hull = 200, _vision = 2600 }),
	}
	return W
end

function GetBot() return W.current end
function GetTeam() return W.current._team end
function GetOpposingTeam() return W.current._team == TEAM_RADIANT and TEAM_DIRE or TEAM_RADIANT end
function GetScriptDirectory() return "bots" end
function GameTime() return W.time end
function DotaTime() return W.time - W.offset end
function RealTime() return W.time end
function GetTeamPlayers(team) local o = {} for i, p in ipairs(W.players[team] or {}) do o[i] = p end return o end
function GetTeamMember(i) return W.byPid[W.players[W.current._team][i] or -1] end
function IsHeroAlive(pid) local h = W.byPid[pid] return h ~= nil and h._alive end
function GetHeroLevel(pid) local h = W.byPid[pid] return h and h._level or 1 end
function GetAncient(team) return W.ancient[team] end
function GetTower(team, id) local t = W.towerIds and W.towerIds[team] and W.towerIds[team][id] if t ~= nil and t._alive then return t end return nil end
function GetUnitToUnitDistance(a, b) return dist(a:GetLocation(), b:GetLocation()) end
function GetUnitToLocationDistance(a, l) return dist(a:GetLocation(), l) end
function IsLocationVisible(loc)
	local team = W.current._team
	for i = 1, #W.units do
		local o = W.units[i]
		if o._team == team and o._alive and dist(o._loc, loc) <= (o._vision or VISION) then return true end
	end
	return false
end
function GetIncomingTeleports() return W.teleports end
function GetItemCost(name) return (W.costOf and W.costOf(name)) or 0 end
function IsItemPurchasedFromSecretShop(name) return W.secret ~= nil and W.secret[name] == true end
function GetCourier(i) return W.couriers and W.couriers[i] or nil end
function GetCourierState(c) return c._state or COURIER_STATE_AT_BASE end
function GetLinearProjectiles() return W.linear or {} end
function GetRuneStatus(id) local r = W.runes and W.runes[id] return r and r.status or RUNE_STATUS_UNKNOWN end
function GetRuneSpawnLocation(id) local r = W.runes and W.runes[id] return r and r.loc or Vector(0, 0, 0) end
-- (for the team brain: the scoreboard, buildings and lanes it reads; no barracks or Roshan in this arena)
function GetHeroKills(pid) return (W.kills and W.kills[pid]) or 0 end
function GetBarracks(team, id) local t = W.raxIds and W.raxIds[team] and W.raxIds[team][id] if t ~= nil and t._alive then return t end return nil end
function GetRoshanKillTime() return W.roshanKill or 0 end
function GetLaneFrontAmount(team, lane)
	local f = W.front[lane]
	if f == nil then return 0.5 end
	local a, b = W.ancient[team]._loc, W.ancient[team == TEAM_RADIANT and TEAM_DIRE or TEAM_RADIANT]._loc
	local dx, dy = b.x - a.x, b.y - a.y
	return math.max(0, math.min(1, ((f.x - a.x) * dx + (f.y - a.y) * dy) / (dx * dx + dy * dy)))
end
function GetAmountAlongLane(lane, loc)
	local f = W.front[lane] or Vector(0, 0, 0)
	return { amount = 0.5, distance = dist(f, loc) }
end
function GetLaneFrontLocation(team, lane, delta)
	local f = W.front[lane]
	if f ~= nil then
		local base = W.ancient[team]._loc
		local dx, dy = f.x - base.x, f.y - base.y
		local l = sqrt(dx * dx + dy * dy)
		return Vector(f.x + dx / l * (delta or 0), f.y + dy / l * (delta or 0), 0)
	end
	return Vector(0, 0, 0)
end
SHOP_HOME, SHOP_SIDE, SHOP_SECRET = 0, 1, 2
function GetShopLocation(team, shop) if shop == SHOP_HOME then return W.fountain[team] end return nil end
function GetTreeLocation(id) return W.treeLoc and W.treeLoc[id] or nil end
function GetUnitList(kind)
	local team = W.current._team
	local out = {}
	for i = 1, #W.units do
		local u = W.units[i]
		if u._alive then
			if kind == UNIT_LIST_ALLIES then
				if u._team == team and u._kind ~= "ancient" then out[#out + 1] = u end
			elseif kind == UNIT_LIST_ENEMY_HEROES then
				if u._kind == "hero" and u._team ~= team and visibleTo(u, team) then out[#out + 1] = u end
			elseif kind == UNIT_LIST_ALLIED_HEROES then
				if u._kind == "hero" and u._team == team then out[#out + 1] = u end
			elseif kind == UNIT_LIST_ALLIED_CREEPS then
				if u._kind == "creep" and u._team == team then out[#out + 1] = u end
			elseif kind == UNIT_LIST_ENEMY_CREEPS then
				if u._kind == "creep" and u._team ~= team and visibleTo(u, team) then out[#out + 1] = u end
			else
				error("kl_sim: GetUnitList kind not modelled: " .. tostring(kind), 2)
			end
		end
	end
	return out
end
-- Dota's own random stream (the old base and kuro/skill.lua use it)
local rs = 12345
function RandomFloat(a, b) rs = (rs * 16807) % 2147483647 return a + (b - a) * ((rs - 1) / 2147483646) end
function RandomInt(a, b) return floor(RandomFloat(a, b + 0.999)) end

-- ---------------------------------------------------------------------------------------- physics
local function damage(target, raw, kind, from)
	if not target._alive then return end
	local d = Raw.GetActualIncomingDamage(target, raw, kind)
	target._hp = target._hp - d
	if from ~= nil then
		if from._kind == "hero" then target._hitByHero = W.time
		elseif from._kind == "tower" then target._hitByTower = W.time
		else target._hitByCreep = W.time end
		target._dmgTaken = (target._dmgTaken or 0) + d
		if from._kind == "hero" and target._kind == "hero" then
			target._heroDmgTaken = (target._heroDmgTaken or 0) + d
			from._heroDmgDealt = (from._heroDmgDealt or 0) + d
		end
	end
	if target._hp <= 0 then
		target._alive = false
		target._diedAt = W.time
		target._killer = from
		-- where the lane creeps go (the gate the PM's root-cause review asks for): by killer type
		if target._kind == "creep" then
			local k = "other"
			if from ~= nil then
				if from._kind == "hero" then k = (target._team == from._team) and "deny" or "hero"
				elseif from._kind == "tower" then k = "tower"
				elseif from._kind == "creep" then k = "creep" end
			end
			W.creepDeaths = W.creepDeaths or {}
			W.creepDeaths[k] = (W.creepDeaths[k] or 0) + 1
		end
		if from ~= nil and from._kind == "hero" and (target._kind == "creep" or target._kind == "neutral") then
			if target._team == from._team then from._denies = (from._denies or 0) + 1
			else from._lastHits = (from._lastHits or 0) + 1 end
		end
		W.log[#W.log + 1] = string.format("%.3f %s died to %s", W.time, target._name, from and from._name or "?")
	end
end
S.damage = damage
function S.stun(u, seconds)
	u._stunUntil = max(u._stunUntil or -1, W.time + seconds)
	u._atk, u._move, u._cast = nil, nil, nil
end

local function face(u, loc, dt)
	local dx, dy = loc.x - u._loc.x, loc.y - u._loc.y
	if dx * dx + dy * dy < 1 then return true end
	local want = atan2(dy, dx) * 180 / PI
	local d = (want - (u._facing or 0)) % 360
	if d > 180 then d = d - 360 end
	if abs(d) <= 11.5 then return true end
	local stepDeg = (u._turn or 0.6) / 0.03 * dt * 180 / PI
	if abs(d) <= stepDeg then u._facing = want else u._facing = (u._facing or 0) + (d > 0 and stepDeg or -stepDeg) end
	d = (want - u._facing) % 360
	if d > 180 then d = d - 360 end
	return abs(d) <= 11.5
end
local function walk(u, loc, dt)
	local dx, dy = loc.x - u._loc.x, loc.y - u._loc.y
	local l = sqrt(dx * dx + dy * dy)
	local stepLen = (u._ms or 300) * dt
	local old = u._loc
	if l <= stepLen then u._loc = Vector(loc.x, loc.y, 0) else u._loc = Vector(old.x + dx / l * stepLen, old.y + dy / l * stepLen, 0) end
	u._vel = Vector((u._loc.x - old.x) / dt, (u._loc.y - old.y) / dt, 0)
	u._facing = atan2(dy, dx) * 180 / PI
	u._walked = (u._walked or 0) + dist(old, u._loc)
	return l <= stepLen
end
local function reach(a, b) return a._range + (a._hull or 24) + (b._hull or 24) end

local function castEffect(u, c)
	local ab = c.ab
	ab._readyAt = W.time + (ab._cd or 10)
	u._mana = u._mana - (ab._mana or 0)
	ab._casts = (ab._casts or 0) + 1
	u._casts = u._casts or {}
	u._casts[#u._casts + 1] = { name = ab._name, t = W.time, target = c.target, loc = c.loc }
	if ab._effect ~= nil then ab._effect(S, u, c.target, c.loc, ab) return end
	if ab._blink and c.loc ~= nil then
		u._loc = Vector(c.loc.x, c.loc.y, 0)
		return
	end
	local kind = ab._dmgType or DAMAGE_TYPE_MAGICAL
	local function hit(t)
		if ab._damage then damage(t, ab._damage, kind, u) end
		if ab._stun and t._alive and not t._immune then S.stun(t, ab._stun) end
	end
	if c.target ~= nil then
		hit(c.target)
	elseif (c.loc ~= nil or ab._behavior == B_NOTARGET) and (ab._radius or 0) > 0 then
		local centre = c.loc or u._loc
		for i = 1, #W.units do
			local t = W.units[i]
			if t._alive and t._team ~= u._team and t._kind ~= "ancient" and dist(t._loc, centre) <= ab._radius then hit(t) end
		end
	end
end

local function stepUnit(u, dt)
	u._vel = nil
	if W.time < (u._stunUntil or -1) then return end
	if u._hpRegen and u._hpRegen > 0 then u._hp = min(u._maxHp, u._hp + u._hpRegen * dt) end
	if u._kind == "hero" and dist(u._loc, W.fountain[u._team]) < 900 then
		u._hp = min(u._maxHp, u._hp + u._maxHp * 0.1 * dt)
		u._mana = min(u._maxMana, u._mana + u._maxMana * 0.1 * dt)
	end
	-- casting
	local c = u._cast
	if c ~= nil then
		local ab = c.ab
		if not c.done then
			local loc = c.target and c.target._loc or c.loc
			if c.startAt == nil then
				local ok = true
				if loc ~= nil then
					local r = (ab._range or 0) + (c.target and ((u._hull or 24) + (c.target._hull or 24)) or 0)
					if (ab._range or 0) > 0 and dist(u._loc, loc) > r + 1 then walk(u, loc, dt) ok = false
					elseif not face(u, loc, dt) then ok = false end
				end
				if ok then c.startAt = W.time end
			end
			if c.startAt ~= nil and W.time >= c.startAt + (ab._castPoint or 0.3) - 1e-9 then
				if c.target ~= nil and not c.target._alive then u._cast = nil return end
				c.done = true
				castEffect(u, c)
				if (ab._channel or 0) > 0 then c.channelTill = W.time + ab._channel else u._cast = nil end
			end
		elseif c.channelTill ~= nil and W.time >= c.channelTill then
			ab._channelsDone = (ab._channelsDone or 0) + 1
			if ab._onChannelEnd then ab._onChannelEnd(S, u, c) end
			u._cast = nil
		end
		return
	end
	-- tower aggro, as the game's: a hero that attacks a hero of the tower's team inside the tower's range is its
	-- target at once (a shot already in its attack point is let go first), and stays so while it is in range
	if u._kind == "tower" then
		for i = 1, #W.units do
			local o = W.units[i]
			if o._alive and o._kind == "hero" and o._team ~= u._team and dist(o._loc, u._loc) <= reach(u, o) and o._atk ~= nil
				and o._atk.target ~= nil and o._atk.target._kind == "hero" and o._atk.target._team == u._team and o._atk.target._alive then
				if u._atk == nil or (u._atk.target ~= o and u._atk.swingAt == nil) then u._atk = { target = o, since = W.time } end
				break
			end
		end
	end
	-- attacking
	local a = u._atk
	if a ~= nil then
		local t = a.target
		-- a creep lets go of a hero that walks away, and looks again for something nearer every second
		if u._kind == "creep" and not u._still and a.swingAt == nil and t ~= nil and (dist(u._loc, t._loc) > 550 or (t._kind == "hero" and W.time - (a.since or W.time) > 1)) then
			u._atk = nil
			return
		end
		if t == nil or not t._alive or (t._kind == "hero" and t._team ~= u._team and not visibleTo(t, u._team)) then u._atk = nil return end
		-- a tower lets go of a target that left its range (it cannot walk), between shots
		if u._kind == "tower" and a.swingAt == nil and dist(u._loc, t._loc) > reach(u, t) then u._atk = nil return end
		if a.swingAt ~= nil and not a.fired then
			if W.time >= a.swingAt + u._ap - 1e-9 then
				a.fired = true
				u._lastAttack = W.time
				u._nextSwing = a.swingAt + u._spa
				u._swings = (u._swings or 0) + 1
				local dmg = u._dmg
				if (u._projSpeed or 0) > 0 then
					W.shots[#W.shots + 1] = { from = u, target = t, loc = Vector(u._loc.x, u._loc.y, 0), speed = u._projSpeed, dmg = dmg }
				else
					damage(t, dmg, DAMAGE_TYPE_PHYSICAL, u)
				end
				if a.once then u._atk = nil else a.swingAt, a.fired = nil, false end
			end
			return
		end
		if dist(u._loc, t._loc) > reach(u, t) then
			if (u._ms or 0) > 0 and not u._still then walk(u, t._loc, dt) end
			return
		end
		if not face(u, t._loc, dt) then return end
		if W.time >= (u._nextSwing or -1) - 1e-9 then a.swingAt = W.time u._swingStart = W.time end
		return
	end
	if u._move ~= nil then
		if walk(u, u._move, dt) then u._move = nil end
		return
	end
	-- creeps and towers pick their own targets
	if u._kind == "tower" then
		-- the game's next-target order (Dota 2 wiki, Buildings): an enemy attacking the tower, then one attacking an
		-- ally of the tower, then any other, nearest first within a class; heroes and creeps alike; only what is in
		-- range (attack range edge to edge). It keeps that target until it dies or leaves range (review 14: 48 of
		-- 48 switches in T19 came after the old target died; 90% went to the nearest enemy creep).
		local best, bc, bd
		for i = 1, #W.units do
			local o = W.units[i]
			if o._alive and o._team ~= u._team and o._team ~= TEAM_NEUTRAL and o._kind ~= "ancient" and o._kind ~= "tower" and o._kind ~= "courier"
				and (o._kind ~= "hero" or visibleTo(o, u._team)) then
				local d = dist(o._loc, u._loc)
				if d <= reach(u, o) then
					local at = o._atk and o._atk.target
					local c = 3
					if at == u then c = 1 elseif at ~= nil and at._alive and at._team == u._team then c = 2 end
					if best == nil or c < bc or (c == bc and d < bd) then best, bc, bd = o, c, d end
				end
			end
		end
		if best ~= nil then u._atk = { target = best, since = W.time } end
	elseif u._kind == "creep" and not u._still then
		local best, bd
		local acquire = 500
		for i = 1, #W.units do
			local o = W.units[i]
			if o._alive and o._team ~= u._team and o._team ~= TEAM_NEUTRAL and o._kind ~= "ancient" then
				local d = dist(o._loc, u._loc)
				-- creeps before heroes
				local w = d + ((o._kind == "hero") and 250 or 0)
				if d <= acquire and (bd == nil or w < bd) then best, bd = o, w end
			end
		end
		if best ~= nil then u._atk = { target = best, since = W.time }
		elseif u._kind == "creep" and u._goal ~= nil then walk(u, u._goal, dt) end
	end
end

function S.step(dt)
	W.time = W.time + dt
	-- heroes come back at their fountain (W.respawn = seconds; nil = they stay dead)
	if W.respawn ~= nil then
		for _, u in pairs(W.byPid) do
			if not u._alive and u._diedAt ~= nil and W.time - u._diedAt >= W.respawn then
				u._alive, u._hp, u._mana, u._diedAt = true, u._maxHp, u._maxMana, nil
				u._loc = Vector(W.fountain[u._team].x, W.fountain[u._team].y, 0)
				u._atk, u._move, u._cast, u._stunUntil = nil, nil, nil, nil
				u._deaths = (u._deaths or 0) + 1
			end
		end
	end
	for i = 1, #W.units do
		local u = W.units[i]
		if u._alive and u._dieAt ~= nil and W.time >= u._dieAt then u._alive = false u._diedAt = W.time end
		if u._alive then stepUnit(u, dt) end
	end
	local shots, n = W.shots, 0
	for i = 1, #shots do
		local s = shots[i]
		if s.target._alive then
			local d = dist(s.loc, s.target._loc)
			local stepLen = s.speed * dt
			if d - (s.target._hull or 24) <= stepLen then
				damage(s.target, s.dmg, DAMAGE_TYPE_PHYSICAL, s.from)
			else
				local dx, dy = s.target._loc.x - s.loc.x, s.target._loc.y - s.loc.y
				s.loc = Vector(s.loc.x + dx / d * stepLen, s.loc.y + dy / d * stepLen, 0)
				n = n + 1
				shots[n] = s
			end
		end
	end
	for i = n + 1, #shots do shots[i] = nil end
end

-- ---------------------------------------------------------------------------------------- running bots
-- think: function(bot) run for each engine bot each frame (set by the test: the brain directly, or the wrapped modes)
function S.frame(dt, think)
	dt = dt or 1 / 30
	for i = 1, #W.units do
		local u = W.units[i]
		if (u._kind == "hero" or u._subBot) and u._alive then
			if u._script ~= nil then
				W.current = u
				u._script(u, W, dt)
			elseif u._bot and think ~= nil then
				W.current = u
				local ok, err = xpcall(function() think(u) end, debug.traceback)
				if not ok then
					W.errors[#W.errors + 1] = tostring(err)
					if W.strict ~= false then error(err, 0) end
				end
			end
		end
	end
	-- the bots' own units: MinionThink(unit) with GetBot() = the owner, as Dota calls it from bot_generic.lua
	if W.minionThink ~= nil then
		for i = 1, #W.units do
			local u = W.units[i]
			local o = u._minionOf
			if o ~= nil and u._alive and o._bot then
				W.current = o
				local ok, err = xpcall(function() W.minionThink(o, u) end, debug.traceback)
				if not ok then
					W.errors[#W.errors + 1] = tostring(err)
					if W.strict ~= false then error(err, 0) end
				end
			end
		end
	end
	W.current = nil
	S.step(dt)
end
function S.run(seconds, think, dt, stop)
	local till = W.time + seconds
	while W.time < till - 1e-9 do
		S.frame(dt, think)
		if stop ~= nil and stop() then break end
	end
end
function S.as(u, f, ...)
	local prev = W.current
	W.current = u
	local r = { pcall(f, ...) }
	W.current = prev
	if not r[1] then error(r[2], 0) end
	return unpack(r, 2)
end

-- names starting with a capital that nobody defined: the script is using API this sim does not model
setmetatable(_G, { __index = function(_, k)
	if type(k) == "string" and k:match("^[A-Z]") and not S.optional[k] then error("kl_sim: global not modelled: " .. k, 2) end
	return nil
end })
S.optional = { Customize = true }

return S
