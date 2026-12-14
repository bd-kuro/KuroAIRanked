-- Offline harness for the engine's hero layer (kl/heroes/*.lua): one team VM with the Dota mock (mock_api.lua),
-- the engine's own modules loaded from the source tree, heroes built from the real 7.42a data tables
-- (kl/data/heroes.lua + abilities.lua: abilities in bar order with their per-level values, cast range, mana, cast
-- point), and a hand-made situation (ctx) per test: where everybody stands, their hp, the fight read.
-- The hero module's decisions (Think, Lane, LastHit, Farm, combos) are then asked and checked; orders can be run
-- through the real Cast.Issue to see the Action_* they become.
--
-- H = dofile(this)(Mock, engineDir, coreDir, overlayDir)
--   H.hero(name, {team, pid, level, loc, hp, mana, items = {...}, facing, vel, str})  -> unit
--   H.creep(team, loc, hp)  H.neutral(loc, hp)
--   H.ctx(bot, { foes = {units}, allies = {units}, creeps = {...}, fight = {...}, s = rating, sit = "fight", pos = 4 })
--   H.think(ctx, sit) -> order or nil        H.issue(ctx, order) -> result, bot._lastAction
return function(Mock, engineDir, coreDir, overlayDir)
	local H = {}
	local W = Mock.newWorld({ seed = 7 })
	Mock.setWorld(W)
	W.allVisible = true
	W.time = 600
	W.state = Mock.K.GAME_STATE_GAME_IN_PROGRESS
	H.W = W
	local RAD, DIRE = Mock.K.TEAM_RADIANT, Mock.K.TEAM_DIRE
	local G = Mock.newTeamEnv(W, RAD)
	H.G = G
	local knobs = { trace = 0 }
	H.knobs = knobs
	local customize = { KuroKnobs = knobs }

	-- require: "bots/kl/x" from the engine tree (or the core tree for files this branch does not have yet),
	-- "bots/kuro/x" from the overlay, "game/Customize/general" from the table above.
	local loaded = {}
	G.package = { loaded = loaded, path = "./?.lua" }
	local function readFile(path)
		local f = io.open(path, "r")
		if f == nil then return nil end
		local s = f:read("*a")
		f:close()
		return s
	end
	H.missing = {}
	function G.require(name)
		if loaded[name] ~= nil then return loaded[name] end
		if name == "game/Customize/general" then loaded[name] = customize return customize end
		local src, at
		local rel = name:match("^bots/kl/(.+)$")
		if rel ~= nil then
			at = engineDir .. "/" .. rel .. ".lua"
			src = readFile(at)
			if src == nil and coreDir ~= nil then
				at = coreDir .. "/" .. rel .. ".lua"
				src = readFile(at)
			end
		else
			local krel = name:match("^bots/kuro/(.+)$")
			if krel ~= nil and overlayDir ~= nil then
				at = overlayDir .. "/" .. krel .. ".lua"
				src = readFile(at)
			end
		end
		if src == nil then
			H.missing[#H.missing + 1] = name
			error("module '" .. name .. "' not found", 2)
		end
		local chunk, err = loadstring(src, "@" .. at)
		if chunk == nil then error(err, 0) end
		setfenv(chunk, G)
		local v = chunk(name)
		if v == nil then v = true end
		loaded[name] = v
		return v
	end

	local Data = G.require("bots/kl/data/abilities")
	local HeroData = G.require("bots/kl/data/heroes")
	local ItemData = G.require("bots/kl/data/items")
	H.Data, H.HeroData, H.ItemData = Data, HeroData, ItemData

	-- ------------------------------------------------------------------------------------------- classes
	local Unit, Ability = Mock.Unit, Mock.Ability
	local HU = {}
	local HUMT = { __index = function(t, k)
		local v = HU[k]
		if v ~= nil then return v end
		return Unit[k]
	end, __tostring = function(u) return "unit<" .. tostring(u._name) .. ">" end }
	local HA = {}
	local HAMT = { __index = function(t, k)
		local v = HA[k]
		if v ~= nil then return v end
		return Ability[k]
	end }
	local function V(x, y) return G.Vector(x, y, 0) end
	H.V = V

	local function lvl(row, n)
		if type(row) ~= "table" then return row end
		if #row == 0 then return nil end
		return row[math.max(1, math.min(n, #row))]
	end
	local B = { passive = 2, none = 4, target = 8, point = 16, toggle = 512 }
	function HA:GetLevel() return self._lvl or 0 end
	function HA:IsHidden() return self._hidden == true end
	function HA:IsPassive() return self._isPassive == true end
	function HA:IsUltimate() return self._ult == true end
	function HA:IsTalent() return false end
	function HA:IsFullyCastable()
		if self._lvl ~= nil and self._lvl < 1 and not self._item then return false end
		if self._cdLeft ~= nil and self._cdLeft > 0 then return false end
		if (self._owner._mana or 0) < self:GetManaCost() then return false end
		return self._owner._alive
	end
	function HA:IsCooldownReady() return (self._cdLeft or 0) <= 0 end
	function HA:GetCooldownTimeRemaining() return self._cdLeft or 0 end
	function HA:GetManaCost() return self._mana or 0 end
	function HA:GetCastRange() return self._range or 0 end
	function HA:GetCastPoint() return self._cp or 0 end
	function HA:GetBehavior() return self._behavior or 0 end
	function HA:GetToggleState() return self._toggle == true end
	function HA:GetChannelTime() return self._channel or 0 end
	function HA:GetAOERadius() return self._radius or 0 end
	function HA:GetAbilityDamage() return self._dmg or 0 end
	function HA:GetCurrentCharges() return self._charges or 1 end
	-- special values at the ability's current level (tests change _lvl), or what a test put in _special
	local function special(self, key)
		local o = self._specialOverride and self._specialOverride[key]
		if o ~= nil then return o end
		local row = self._row and self._row.values and self._row.values[key]
		if row ~= nil then return tonumber(lvl(row, math.max(1, self._lvl or 1))) or 0 end
		local t = self._special
		return (t ~= nil and tonumber(t[key])) or 0
	end
	function HA:GetSpecialValueFloat(key) return special(self, key) end
	function HA:GetSpecialValueInt(key) return math.floor(special(self, key)) end
	function HA:GetDamageType()
		local d = self._dmgType
		if d == "physical" then return 1 elseif d == "pure" then return 4 end
		return 2
	end
	function HA:GetTargetTeam() return self._team == "ally" and 1 or (self._team == "both" and 3 or 2) end

	local function newAb(owner, name, level, slot, isItem)
		local row = Data[name] or ItemData[name] or {}
		local a = setmetatable({ _name = name, _owner = owner, _slot = slot, _item = isItem or false, _lvl = isItem and 1 or level,
			_passive = row.behavior == "passive", _isPassive = row.behavior == "passive",
			_hidden = row.flags ~= nil and row.flags.hidden == true and not isItem,
			_ult = row.ult == true, _dmgType = row.dmgType, _team = row.team, _row = row }, HAMT)
		local n = math.max(1, a._lvl or 1)
		a._range = lvl(row.castRange, n) or 0
		a._mana = lvl(row.mana, n) or 0
		a._cp = lvl(row.castPoint, n) or 0
		a._behavior = B[row.behavior or "none"] or 4
		if row.flags and row.flags.aoe then a._behavior = a._behavior + 32 end
		if row.flags and row.flags.channel then a._behavior = a._behavior + 128 end
		a._channel = lvl(row.channel, n)
		a._radius = lvl(row.radius, n)
		a._dmg = lvl(row.damage, n)
		local sp = {}
		if row.values then for k, v in pairs(row.values) do sp[k] = lvl(v, n) end end
		a._special = sp
		return a
	end
	H.newAb = newAb

	-- default ability levels at a hero level: basics (lvl+1)/2 up to 4, the ultimate at 6/12/18
	local function defaultLevel(row, heroLevel)
		if row.ult then return (heroLevel >= 18 and 3) or (heroLevel >= 12 and 2) or (heroLevel >= 6 and 1) or 0 end
		return math.min(row.maxLevel or 4, math.floor((heroLevel + 1) / 2))
	end

	local nextPid = { [RAD] = 0, [DIRE] = 5 }
	function H.hero(name, o)
		o = o or {}
		local team = o.team or RAD
		local hd = HeroData[name] or {}
		local u = setmetatable({ _kind = "hero", _name = name, _team = team, _alive = true, _loc = o.loc or V(0, 0),
			_level = o.level or 10, _range = hd.range or 150, _attackPoint = hd.attackPoint or 0.4, _damage = o.damage or 70,
			_attackTime = o.aps or 1.4, _speed = o.ms or hd.ms or 300, _facing = o.facing or 0, _vel = o.vel,
			_mods = o.mods or {}, _items = {}, _stun = o.stunned, _hex = o.hexed, _immune = o.immune, _channel = o.channeling,
			_rooted = o.rooted, _silenced = o.silenced, _hitAgo = o.hitAgo or 30, _str = o.str or 30, _stability = o.steady }, HUMT)
		u._maxHp = o.maxHp or 1500
		u._hp = o.hp or u._maxHp
		u._maxMana = o.maxMana or 1000
		u._mana = o.mana or u._maxMana
		local pid = o.pid
		if pid == nil then pid = nextPid[team] nextPid[team] = nextPid[team] + 1 end
		u._pid = pid
		local byName, bySlot = {}, {}
		local list = {}
		for _, an in ipairs(hd.abilities or {}) do list[#list + 1] = an end
		if hd.innate ~= nil then
			local dup = false
			for _, an in ipairs(list) do if an == hd.innate then dup = true end end
			if not dup then list[#list + 1] = hd.innate end
		end
		local slot = 6
		-- the bar as the game lays it out: the data's slot (1..6) is the 0-based slot + 1; the rest after it
		for _, an in ipairs(list) do
			local row = Data[an] or {}
			local l = (o.abLevels and o.abLevels[an]) or defaultLevel(row, u._level)
			if row.flags and row.flags.notLearnable then l = (o.abLevels and o.abLevels[an]) or (row.ult and defaultLevel(row, u._level)) or 1 end
			local s0
			if type(row.slot) == "number" and row.slot >= 1 and row.slot <= 6 and bySlot[row.slot - 1] == nil then s0 = row.slot - 1
			else s0 = slot slot = slot + 1 end
			local a = newAb(u, an, l, s0, false)
			if o.hidden and o.hidden[an] ~= nil then a._hidden = o.hidden[an] end
			bySlot[s0] = a
			byName[an] = a
		end
		for s0, an in pairs(o.slots or {}) do              -- a spell put in a given slot (Rubick's stolen spell ...)
			local row = Data[an] or {}
			local a = newAb(u, an, (o.abLevels and o.abLevels[an]) or defaultLevel(row, u._level), s0, false)
			a._hidden = false
			bySlot[s0] = a
			byName[an] = a
		end
		for an, l in pairs(o.extra or {}) do               -- abilities off the bar (stolen spells, invoked spells ...)
			local a = newAb(u, an, l, slot, false)
			bySlot[slot] = a
			byName[an] = a
			slot = slot + 1
		end
		u._abilities = { byName = byName, bySlot = bySlot }
		local islot = 0
		for _, it in ipairs(o.items or {}) do
			u._items[islot] = newAb(u, it, 1, islot, true)
			islot = islot + 1
		end
		return u
	end
	function HU:GetAbilityByName(name) return self._abilities and self._abilities.byName[name] or nil end
	function HU:GetAbilityInSlot(slot) return self._abilities and self._abilities.bySlot[slot] or nil end
	function HU:GetItemInSlot(slot) return self._items and self._items[slot] or nil end
	function HU:IsStunned() return self._stun == true end
	function HU:IsHexed() return self._hex == true end
	function HU:IsRooted() return self._rooted == true end
	function HU:IsSilenced() return self._silenced == true end
	function HU:IsMagicImmune() return self._immune == true end
	function HU:IsChanneling() return self._channel == true end
	function HU:IsDisarmed() return false end
	function HU:IsInvisible() return false end
	function HU:IsIllusion() return false end
	function HU:HasModifier(n) return self._mods[n] == true end
	function HU:HasScepter() return self._scepter == true end
	function HU:GetHealthRegen() return self._regen or 3 end
	function HU:GetArmor() return self._armor or 3 end
	function HU:GetMagicResist() return self._mres or 0.25 end
	function HU:GetBoundingRadius() return 24 end
	function HU:GetAttackProjectileSpeed() return 900 end
	function HU:GetBaseDamageVariance() return 4 end
	function HU:GetMovementDirectionStability() return self._stability or 0.8 end
	function HU:TimeSinceDamagedByAnyHero() return self._hitAgo or 30 end
	function HU:GetAttributeValue() return self._str or 30 end
	function HU:GetActualIncomingDamage(d, kind)
		if kind == 1 then local a = self:GetArmor() return d * (1 - 0.06 * a / (1 + 0.06 * math.abs(a))) end
		if kind == 4 then return d end
		return d * (1 - self:GetMagicResist())
	end
	function HU:CanBeSeen() return self._alive and not self._hidden end
	local function near(self, list, r, pred)
		local out = {}
		for _, u in ipairs(list) do
			if u._alive and pred(u) then
				local dx, dy = u._loc.x - self._loc.x, u._loc.y - self._loc.y
				if dx * dx + dy * dy <= r * r then out[#out + 1] = u end
			end
		end
		table.sort(out, function(a, b)
			local da = (a._loc.x - self._loc.x) ^ 2 + (a._loc.y - self._loc.y) ^ 2
			local db = (b._loc.x - self._loc.x) ^ 2 + (b._loc.y - self._loc.y) ^ 2
			return da < db
		end)
		return out
	end
	H.units = {}
	function HU:GetNearbyLaneCreeps(r, enemies)
		local me = self
		return near(self, H.units, r, function(u) return u._kind == "creep" and ((u._team ~= me._team) == (enemies == true)) end)
	end
	function HU:GetNearbyCreeps(r, enemies)
		local me = self
		return near(self, H.units, r, function(u) return (u._kind == "creep" and ((u._team ~= me._team) == (enemies == true))) or (enemies and u._kind == "neutral") end)
	end
	function HU:GetNearbyNeutralCreeps(r) return near(self, H.units, r, function(u) return u._kind == "neutral" end) end
	function HU:GetNearbyHeroes(r, enemies)
		local me = self
		return near(self, H.units, r, function(u) return u._kind == "hero" and ((u._team ~= me._team) == (enemies == true)) end)
	end
	function HU:GetNearbyTowers() return {} end
	H.trees = {}
	function HU:GetNearbyTrees(r)
		local out = {}
		for id, p in pairs(H.trees) do
			if math.sqrt((p.x - self._loc.x) ^ 2 + (p.y - self._loc.y) ^ 2) <= (r or 1600) then out[#out + 1] = id end
		end
		table.sort(out)
		return out
	end
	function G.GetTreeLocation(id) return H.trees[id] end
	-- actions are recorded
	H.actions = {}
	local function act(name)
		return function(self, a, b)
			self._lastAction, self._lastArg, self._lastArg2 = name, a, b
			H.actions[#H.actions + 1] = { who = self._name, name = name, a = a, b = b }
		end
	end
	for _, n in ipairs({ "MoveToLocation", "MoveDirectly", "AttackUnit", "AttackMove", "UseAbility", "UseAbilityOnEntity",
		"UseAbilityOnLocation", "UseAbilityOnTree", "ClearActions", "MoveToUnit" }) do
		HU["Action_" .. n] = act("Action_" .. n)
	end
	function HU:ActionImmediate_Chat(text) H.chat = H.chat or {} H.chat[#H.chat + 1] = text end

	function H.creep(team, loc, hp, name)
		local c = setmetatable({ _kind = "creep", _name = name or (team == RAD and "npc_dota_creep_goodguys_melee" or "npc_dota_creep_badguys_melee"),
			_team = team, _alive = true, _loc = loc, _hp = hp or 550, _maxHp = 550, _items = {}, _mods = {} }, HUMT)
		H.units[#H.units + 1] = c
		return c
	end
	function H.neutral(loc, hp, ancient)
		local c = setmetatable({ _kind = "neutral", _name = "npc_dota_neutral_kobold", _team = Mock.K.TEAM_NEUTRAL, _alive = true, _loc = loc,
			_hp = hp or 400, _maxHp = 400, _ancient = ancient, _items = {}, _mods = {} }, HUMT)
		H.units[#H.units + 1] = c
		return c
	end

	-- ------------------------------------------------------------------------------------------- the engine
	local U = G.require("bots/kl/util")
	local Rating = G.require("bots/kl/rating")
	local Cast = G.require("bots/kl/mech/cast")
	local Heroes = G.require("bots/kl/heroes/init")
	H.U, H.Rating, H.Cast, H.Heroes = U, Rating, Cast, Heroes

	-- An enemy record (E) as the bot's view has it, from a unit in sight.
	function H.E(u)
		return { enemy = true, pid = u._pid, name = u._name, alive = u._alive, live = u._alive and not u._hidden, unit = (not u._hidden) and u or nil,
			loc = u._loc, hp = u._hp, maxHp = u._maxHp, mana = u._mana, maxMana = u._maxMana, level = u._level, ms = u._speed,
			facing = u._facing, range = u._range, dmg = u._damage, aps = u._attackTime, armor = 3, magicRes = 0.25, melee = (u._range or 150) <= 300,
			stunned = u._stun == true, immune = u._immune == true, hpRegen = 3, items = u._itemSet or {}, cds = {}, castSeen = {}, visible = true,
			seenAt = 0, pos = u._pos }
	end
	function H.A(u)
		return { ally = true, pid = u._pid, name = u._name, unit = u, alive = u._alive, loc = u._loc, hp = u._hp, maxHp = u._maxHp,
			hpPct = u._hp / u._maxHp, mana = u._mana, manaPct = u._mana / math.max(1, u._maxMana), level = u._level, pos = u._pos or 1 }
	end

	-- profile at rating s (0..1); s = 1 with perfect = true is the engine's ceiling
	function H.profile(bot, s, perfect)
		local P = { at = G.GameTime(), s = s, persona = { aggr = 0.5, greed = 0.5, aware = 0.5, team = 0.5 } }
		if perfect then
			for k, v in pairs(Rating.PERFECT) do P[k] = v end
			P.perfect, P.bias, P.s = true, 0, 1
		else
			for name in pairs(Rating.TABLE) do P[name] = Rating.Curve(name, s) end
			P.trackN = math.max(1, math.floor(P.trackN + 0.5))
			P.perfect, P.bias, P.greed, P.aggr, P.teamish = false, 0, 0.5, 0.5, 0.5
		end
		bot.klProfile = P
		return P
	end

	function H.ctx(bot, o)
		o = o or {}
		W.current = bot
		H.units[#H.units + 1] = bot
		local m = U.mem(bot)
		local foes, view = {}, {}
		for _, f in ipairs(o.foes or {}) do
			H.units[#H.units + 1] = f
			local e = H.E(f)
			foes[#foes + 1] = e
			view[e.pid] = e
		end
		local allies = {}
		for _, a in ipairs(o.allies or {}) do
			H.units[#H.units + 1] = a
			allies[#allies + 1] = H.A(a)
		end
		local P = H.profile(bot, o.s or 1, o.perfect == true or (o.perfect == nil and (o.s or 1) >= 1))
		local me = { loc = bot._loc, hp = bot._hp, maxHp = bot._maxHp, hpPct = bot._hp / bot._maxHp, mana = bot._mana, maxMana = bot._maxMana,
			manaPct = bot._mana / math.max(1, bot._maxMana), level = bot._level, range = bot._range, melee = bot._range <= 300, hull = 24,
			dmg = bot._damage, aps = bot._attackTime, ap = bot._attackPoint, projSpeed = bot._range <= 300 and 0 or 900, ms = bot._speed,
			armor = 3, magicRes = 0.25, stunned = bot._stun == true, silenced = bot._silenced == true, rooted = bot._rooted == true,
			disarmed = false, hexed = bot._hex == true, immune = bot._immune == true, invis = false, channeling = bot._channel == true,
			lastHitByHero = bot._hitAgo or 30 }
		local ec, ac, nc = {}, {}, {}
		for _, u in ipairs(H.units) do
			if u._kind == "creep" and u._alive then
				local d = math.sqrt((u._loc.x - bot._loc.x) ^ 2 + (u._loc.y - bot._loc.y) ^ 2)
				if d <= 1200 then if u._team == bot._team then ac[#ac + 1] = u else ec[#ec + 1] = u end end
			elseif u._kind == "neutral" and u._alive then nc[#nc + 1] = u end
		end
		local F = { odds = 0.6, oddsTrue = 0.6, shouldFight = true, shouldLeave = false, ttk = {}, threatToMe = 0, seen = #foes,
			us = { n = 1 + #allies, hp = 3000, dps = 100, burst = 300, lock = 1, heroes = {} },
			them = { n = #foes, hp = 3000, dps = 100, burst = 300, lock = 1, heroes = {} }, winIfJoin = {}, towers = {} }
		if foes[1] ~= nil then F.target = foes[1] end
		for k, v in pairs(o.fight or {}) do F[k] = v end
		if o.target ~= nil then
			for _, e in ipairs(foes) do if e.unit == o.target then F.target = e end end
		end
		local Hmod = Heroes.Load(bot._name)
		local ctx = { bot = bot, mem = m, t = W.time, gt = G.GameTime(), dt = 0.03, team = bot._team, enemyTeam = bot._team == RAD and DIRE or RAD,
			pid = bot._pid, name = bot._name, short = U.short(bot._name), pos = o.pos or 2, lane = Mock.K.LANE_MID, P = P, W = { enemies = view, allies = {} },
			view = view, me = me, allies = allies, foes = foes, creeps = { enemy = ec, ally = ac, neutral = nc }, towers = {},
			sit = o.sit or "fight", fight = F, danger = o.danger or 0.2, hero = Hmod, base = V(-6000, -6000), fountain = V(-7000, -7000),
			enemyBase = V(6000, 6000), safe = o.safe or V(bot._loc.x - 1500, bot._loc.y - 1500), turnRate = 0.6,
			stats = { casts = 0, combos = 0, combosDone = 0, fumbles = 0, errors = 0, harass = 0 }, role = { pos = o.pos or 2 } }
		m.ctx = ctx
		return ctx
	end

	function H.think(ctx, sit)
		ctx.sit = sit or ctx.sit
		return Heroes.Think(ctx, ctx.sit)
	end
	function H.own(ctx, sit)
		ctx.sit = sit or ctx.sit
		if ctx.hero.Think == nil then return nil end
		return ctx.hero.Think(ctx, ctx.sit)
	end
	function H.issue(ctx, order)
		local res = Cast.Issue(ctx, order)
		return res, ctx.bot._lastAction, ctx.bot._lastArg, ctx.bot._lastArg2
	end
	function H.advance(dt) W.time = W.time + dt end
	function H.reset()
		H.units = {}
		H.actions = {}
		H.trees = {}
		nextPid[RAD], nextPid[DIRE] = 0, 5
		Cast.ClearSpecs()
	end
	return H
end
