-- KuroLadder engine: one bot's loop. Each frame: build the context (what the bot knows), keep any commitment
-- (a swing in its attack point, a cast point, a channel, a combo), and on a decision tick collect intents from
-- the core, the team brain, the role brain and the hero, pick one, and run it.
local U = require(GetScriptDirectory() .. "/kl/util")
local Rating = require(GetScriptDirectory() .. "/kl/rating")
local World = require(GetScriptDirectory() .. "/kl/world")
local Threat = require(GetScriptDirectory() .. "/kl/threat")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local Move = require(GetScriptDirectory() .. "/kl/move")
local Attack = require(GetScriptDirectory() .. "/kl/mech/attack")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Acts = require(GetScriptDirectory() .. "/kl/acts")
local Stats = require(GetScriptDirectory() .. "/kl/stats")
local Roles = require(GetScriptDirectory() .. "/kl/roles/init")
local Heroes = require(GetScriptDirectory() .. "/kl/heroes/init")
local Team = require(GetScriptDirectory() .. "/kl/team/init")
local Pickup = nil
do
	local okP, P = pcall(require, GetScriptDirectory() .. "/kl/own/pickup")
	if okP and type(P) == "table" then Pickup = P end
end
local M = {}
M.FOUNTAIN = {}
local max, min = math.max, math.min

local function opt(path)
	local ok, d = pcall(require, GetScriptDirectory() .. path)
	return (ok and type(d) == "table") and d or {}
end
local HeroData = opt("/kl/data/heroes")

-- intent kind -> the Valve mode that is reported for it
M.MODE = { lane = "laning", fight = "attack", retreat = "retreat", heal = "retreat", farm = "farm", stack = "farm", pull = "farm",
	gank = "roam", follow = "roam", group = "roam", hold = "assemble", rune = "rune", roshan = "roam", ward = "roam", deward = "roam",
	shop = "secret_shop", tp = "roam", custom = "roam" }
-- (roshan and ward intents from roles report "roam": those two mode files have no Think of their own to run the engine)
local LANE_NAME = { [LANE_TOP] = "top", [LANE_MID] = "mid", [LANE_BOT] = "bot" }
local SIT = { lane = "lane", fight = "fight", gank = "fight", retreat = "retreat", heal = "retreat", farm = "farm", stack = "farm", pull = "farm",
	push = "push", defend = "defend" }
-- the old base's modes the engine plays itself (never offered as "base" intents)
local OWNED = { laning = true, attack = true, retreat = true }
-- the only old-base modes an engine bot may be offered while it lanes
local LANE_BASE = { ward = true, secret_shop = true, side_shop = true }
-- what a core may leave its lane for before the lane ends, whoever proposes it (the rest is capped under the lane)
local LANE_FREE = { lane = true, fight = true, retreat = true, heal = true, rune = true }

local lazy = {
	fight = function(ctx) return Fight.Read(ctx) end,
	danger = function(ctx) return Threat.At(ctx, ctx.me.loc) end,
	safe = function(ctx) return (Move.SafeSpot(ctx)) end,
	act = function(ctx) return Acts.Api(ctx) end,
}
local CTX_MT = { __index = function(ctx, k)
	local f = lazy[k]
	if f == nil then return nil end
	local v = f(ctx)
	rawset(ctx, k, v)
	return v
end }

local function position(bot)
	local p = U.position(bot)
	if p ~= nil then return p end
	for i = 1, 5 do if GetTeamMember(i) == bot then return i end end
	return 1
end

local function clean(list)
	local out, n = {}, 0
	if type(list) ~= "table" then return out end
	for i = 1, #list do
		local u = list[i]
		if U.seen(u) then n = n + 1 out[n] = u end
	end
	return out
end

function M.Context(bot)
	local m = U.mem(bot)
	local t = GameTime()
	local ctx = m.ctx
	if ctx ~= nil and ctx.gt == t then return ctx end
	if ctx == nil then
		ctx = setmetatable({ bot = bot, mem = m, me = {}, creeps = {}, towers = {} }, CTX_MT)
		m.ctx = ctx
		ctx.team, ctx.enemyTeam = bot:GetTeam(), GetOpposingTeam()
		ctx.pid, ctx.name = bot:GetPlayerID(), bot:GetUnitName()
		ctx.short = U.short(ctx.name)
		ctx.hero = Heroes.Load(ctx.name)
		ctx.teamMod = Team
		ctx.stats = Stats.Get(bot)
		local hd = HeroData[ctx.name]
		ctx.turnRate = (hd and hd.turn) or 0.6
		local a, b = GetAncient(ctx.team), GetAncient(ctx.enemyTeam)
		if a ~= nil and b ~= nil then
			ctx.base, ctx.enemyBase = a:GetLocation(), b:GetLocation()
			ctx.fountain = U.toward(ctx.base, ctx.enemyBase, -1100)
			ctx.fountainGuess = true
		end
	end
	rawset(ctx, "fight", nil) rawset(ctx, "danger", nil) rawset(ctx, "safe", nil) rawset(ctx, "avoidTower", nil)
	ctx.dt = ctx.gt and (t - ctx.gt) or 0
	ctx.gt, ctx.t = t, DotaTime()
	ctx.acted = nil
	if ctx.pos == nil or U.every(m, "pos", 5) then
		ctx.pos = position(bot)
		ctx.role = Roles.Load(ctx.pos)
		ctx.lane = bot:GetAssignedLane()
	end
	local P = Rating.Profile(bot)
	ctx.P = P
	local W = World.Team()
	ctx.W = W
	ctx.view = World.View(bot, W, P)
	local me = ctx.me
	me.loc = bot:GetLocation()
	-- Where the fountain is. (L12a, from the replay: Disruptor and Shadow Fiend on heal trips stopped at (5344, 6816),
	-- 1800 short of the Dire fountain at (7152, 6592), and stood there for 80 s on their own regeneration while the
	-- watchdog fired every 2 s. Neither the guess behind the Ancient nor the home shop's place is the fountain.)
	-- The game tells every bot its distance from its fountain: of the candidates, the one whose distance from the
	-- bot agrees with that is the fountain. Settled once per team, when the bot is far enough for it to tell.
	if ctx.fountainGuess and ctx.base ~= nil then
		local F = M.FOUNTAIN[ctx.team]
		if F == nil then
			local okD, df = pcall(bot.DistanceFromFountain, bot)
			local here = bot:GetLocation()
			if okD and type(df) == "number" and df > 1500 and here ~= nil then
				local cands = { ctx.team == TEAM_RADIANT and Vector(-7456, -6938, 0) or Vector(7152, 6592, 0), ctx.fountain }
				if rawget(_G, "SHOP_HOME") ~= nil and rawget(_G, "GetShopLocation") ~= nil then
					local okS, sl = pcall(GetShopLocation, ctx.team, SHOP_HOME)
					if okS and sl ~= nil and type(sl.x) == "number" then cands[#cands + 1] = sl end
				end
				local best, be
				for _, c in ipairs(cands) do
					local e = math.abs(U.dist(here, c) - df)
					if be == nil or e < be then best, be = c, e end
				end
				if best ~= nil and be < 700 then F = best M.FOUNTAIN[ctx.team] = F end
			end
		end
		if F ~= nil then ctx.fountain, ctx.fountainGuess = F, false end
	end
	me.hp, me.maxHp = bot:GetHealth(), bot:GetMaxHealth()
	me.hpPct = me.maxHp > 0 and me.hp / me.maxHp or 0
	me.mana, me.maxMana = bot:GetMana(), bot:GetMaxMana()
	me.manaPct = me.maxMana > 0 and me.mana / me.maxMana or 1
	me.level = bot:GetLevel()
	me.range = bot:GetAttackRange()
	me.melee = me.range <= 300
	me.hull = U.hull(bot)
	me.dmg = bot:GetAttackDamage()
	me.aps = max(0.2, bot:GetSecondsPerAttack())
	-- the attack point in seconds: the listed point is for 100 attack speed (the old base divides the same way)
	me.ap = bot:GetAttackPoint()
	local okAS, as = pcall(bot.GetAttackSpeed, bot)
	if okAS and type(as) == "number" and as > 0.2 and as < 10 then me.ap = me.ap / as end
	me.projSpeed = me.melee and 0 or (bot:GetAttackProjectileSpeed() or 0)
	me.ms = bot:GetCurrentMovementSpeed()
	me.stunned, me.silenced, me.rooted = bot:IsStunned(), bot:IsSilenced(), bot:IsRooted()
	me.disarmed, me.hexed, me.immune = bot:IsDisarmed(), bot:IsHexed(), bot:IsMagicImmune()
	me.channeling = bot:IsChanneling()
	me.casting = bot:IsCastingAbility()
	me.lastHitByHero = bot:TimeSinceDamagedByAnyHero()
	-- who is around
	local foes, allies = {}, {}
	for _, v in pairs(ctx.view) do
		if v.alive and v.loc ~= nil and (v.live or (v.lostAt ~= nil and t - v.lostAt < 2)) and U.dist(v.loc, me.loc) <= World.SCREEN then
			foes[#foes + 1] = v
		end
	end
	for _, a in pairs(W.allies) do
		if a.alive and a.unit ~= bot and U.dist(a.loc, me.loc) <= World.SCREEN then allies[#allies + 1] = a end
	end
	ctx.foes, ctx.allies = foes, allies
	-- every unit list is cleaned once here (alive, in sight, with a place, a real handle), so nothing further down
	-- meets a handle the game has half taken away
	ctx.creeps.enemy = clean(bot:GetNearbyLaneCreeps(1200, true))
	ctx.creeps.ally = clean(bot:GetNearbyLaneCreeps(1200, false))
	ctx.creeps.neutral = clean(bot:GetNearbyNeutralCreeps(900))
	-- who has hit the bot lately (review 4: Sven took 5292 hero damage in lane and dealt 778): a hero it sees that
	-- swings at it or has just damaged it. Kept by player id; Move.LaneSpot and the lane act read it.
	do
		local hb = m.hitBy
		if hb == nil then hb = {} m.hitBy = hb end
		if me.lastHitByHero ~= nil and me.lastHitByHero < 0.5 then
			for _, v in ipairs(ctx.foes or {}) do
				if v.live and v.unit ~= nil and U.seen(v.unit) and v.pid ~= nil then
					local okT, tg = pcall(v.unit.GetAttackTarget, v.unit)
					local okD, dmg = pcall(bot.WasRecentlyDamagedByHero, bot, v.unit, 0.6)
					if (okT and tg == bot) or (okD and dmg == true and U.dist(v.loc, me.loc) < (v.range or 150) + 400) then hb[v.pid] = GameTime() end
				end
			end
		end
	end
	ctx.towers.enemy = clean(bot:GetNearbyTowers(1600, true))[1]
	ctx.towers.ally = clean(bot:GetNearbyTowers(1600, false))[1]
	ctx.swingCommitted = Attack.Committed(ctx)
	return ctx
end

local function laneEnd(ctx)
	local S = U.skill()
	if S and S.LaneEnd then
		local ok, v = pcall(S.LaneEnd, ctx.bot)
		if ok and type(v) == "number" then return v end
	end
	-- (L8: the supports' lane ended at 8:00 and they fought on odds alone from then on. Will's rule: ten minutes.)
	return U.knob("kl_lane_end", 600)
end

-- One budget for every rule that keeps a core off its wave for safety (root-cause review: careful, exposed, the
-- damage budget, the return guard, burst and danger retreats, the walk out of the creeps together took a core off
-- the wave for a third of the lane). Seconds spent are booked per rule (stats.away_<rule>, KLS aw=). Once they pass
-- kl_away_budget of the lane time so far (8% at the top rating, 25% at the bottom), only a rule that names a death
-- within three seconds (they can take all that is left: mem.killable, or `dying`) may still pull the bot back.
function M.AwaySpend(ctx, rule, dt)
	local st = ctx.stats
	if dt == nil or dt <= 0 or dt > 2 then return end
	st["away_" .. rule] = (st["away_" .. rule] or 0) + dt
	st.awayT = (st.awayT or 0) + dt
end
function M.AwayOver(ctx)
	local st = ctx.stats
	local lane = (st.t_lane or 0) + (st.t_retreat or 0)
	local share = U.knob("kl_away_budget", 0.08)
	local allow = Rating.ByNerve(ctx.bot, share * 3.1, share) * lane + U.knob("kl_away_grace", 8)
	return (st.awayT or 0) > allow
end

-- The core's own intents.
local function coreIntents(ctx, out)
	local me, m, P = ctx.me, ctx.mem, ctx.P
	local bot = ctx.bot
	local F = ctx.fight
	local t = ctx.t
	-- survive
	local inLane = t < laneEnd(ctx)
	if (F.seen or 0) > 0 then
		local dying = F.threatToMe * 3 > me.hp * 0.9 and not F.shouldFight
		-- a bad read alone is not a reason to walk off: in lane (a 1v2 lane is a bad read all day) the bot leaves
		-- only when they can actually reach it or are hitting it; the lane spot keeps it out of their reach otherwise
		-- (review 1: one harass hit used to count as "pressed": 380 intent switches in ten minutes. In lane the bot
		-- now leaves only when it is dying, or focused: hit by a hero, under kl_lane_focus_hp, and the read says leave.)
		-- (L3, the first lane-only game: Sven spent 22% of ten minutes in retreats to his tower. A core that is
		-- being harassed backs off inside the lane: m.laneCareful makes the lane executor stand out of their reach
		-- and take only what it can. It leaves the lane only when they can kill it and are on it.)
		local onMe = me.lastHitByHero < 2
		local focused = onMe and me.hpPct < U.knob("kl_lane_focus_hp", 0.35) and F.shouldLeave
		if inLane then
			-- (L4: Viper ran from Sniper 3 s at a time for 16% of the lane.) Out of the lane only when it is nearly
			-- dead and they are on it; everything short of that is the careful spot and its regeneration.
			-- (Arena, four seeds: at 25% health the cores died 1.5 to 2 times in five minutes; at 40% 1.2 to 1.5.)
			dying = F.threatToMe * 3 > me.hp * U.knob("kl_lane_dying", 0.8) and onMe and not F.shouldFight
				and me.hpPct < U.knob("kl_lane_dying_hp", 0.4)
			-- (L11, six games: cores careful 30% of the lane or more averaged 0.47 of their band's last hits,
			-- those under 20% averaged 0.63.) Careful only on real harm: hit by a hero and under 45%. Not on a
			-- low read alone. Three seconds at a time.
			local wantCareful = onMe and me.hpPct < U.knob("kl_lane_careful_hp", 0.45) * Rating.ByNerve(bot, 1.2, 0.8)
			if wantCareful and M.AwayOver(ctx) then m.sideways = GameTime() + 3 end
			if wantCareful and not M.AwayOver(ctx) then
				m.laneCareful = GameTime() + U.knob("kl_lane_careful_s", 3)
			end
		end
		-- (L8: 20 deaths by 10:30. Review 5: six of them were bots that stayed or came back at low health with
		-- stunners in sight; `dying` waits for the first stun, which is too late.) What the heroes seen in the
		-- last five seconds can do at once (Fight.BurstNear) against the health that is left:
		--   under 1.1x: exposed. Out of the longest disable's range + 150 (Move.LaneSpot), no walking in.
		--   under 0.8x and they are coming: back to the tower; home if under half health, regen or not.
		-- (a fight the read likes does not excuse standing there with a third of its health)
		-- (the read saying "fight" while the bot is not fighting does not excuse it either: Viper stood in lane
		-- losing 100 a second because its read liked the fight it was not in)
		local fighting = m.intent ~= nil and m.intent.kind == "fight"
		if inLane and (not fighting or me.hpPct < U.knob("kl_fight_min_hp", 0.35)) then
			local B = Fight.BurstNear(ctx)
			-- (review 6: on a 2.5 s timer Sven went out and back in ten times in 70 s.) Exposed from under 1.1x
			-- until over 1.2x, or until nobody who counts has been near for 2.5 s.
			-- (by nerve: a 3000 player backs off with 1.4x their burst in hand, an 8000 player at 0.95x)
			local nerveK = Rating.ByNerve(bot, 1.27, 0.86)
			if B.n > 0 and me.hp < B.burst * U.knob("kl_exposed", 1.1) * nerveK then
				m.exposedOn, m.exposedSeen = true, GameTime()
			elseif m.exposedOn then
				if B.n > 0 then
					m.exposedSeen = GameTime()
					if me.hp > B.burst * U.knob("kl_exposed_off", 1.2) * nerveK then m.exposedOn = false end
				elseif GameTime() - (m.exposedSeen or 0) > U.knob("kl_exposed_s", 2.5) then m.exposedOn = false end
			end
			-- Return guard (review 8: Nyx walked back in 3 to 4 s after a retreat at about 230 health and died that
			-- way three times). After a retreat in lane the bot stays out of their reach until it has half its
			-- health and 1.2x the burst it ran from; with nothing to heal with it goes home after 12 s of that.
			local G = m.guard
			if G ~= nil then
				-- (L11a: at 50% and 1.2x it held offlaners back for most of the lane.) Until 40% health and the
				-- burst it ran from; 20 s at most.
				local salve = bot:HasModifier("modifier_flask_healing")
				if (me.hpPct > U.knob("kl_guard_hp", 0.4) * Rating.ByNerve(bot, 1.25, 0.8) and me.hp > (G.burst or 0) * Rating.ByNerve(bot, 1.2, 0.85)) or GameTime() - G.at > U.knob("kl_guard_max_s", 20) then
					if me.hpPct < 0.4 and not salve then G.home = true else m.guard = nil end
				else
					m.exposedOn, m.exposedSeen = true, GameTime()
				end
			end
			-- Damage budget (review 8: carries took 4200 to 4900 from heroes before 10:00 and dealt 220 to 1600).
			-- Health lost to heroes in 20 s over the budget, with less than a third of it dealt back: the safe
			-- posture, out of the range of whoever hit it. (L11a: at a flat 15% for 15 s everyone was careful
			-- half the lane and Axe went from 34 last hits to 14.) The budget is 18% to 32% of max health by the
			-- bot's aggression, only hits by heroes count, it lasts 8 s, and it ends when no hero that hit the bot
			-- is within 1200.
			do
				local t = GameTime()
				local w = m.dmgW
				if w == nil or t - w.at > 20 or t < w.at then w = { at = t, taken = 0, dealt = ctx.stats.harass or 0, hp = me.hp } m.dmgW = w end
				if me.lastHitByHero < 0.12 and me.hp < w.hp then w.taken = w.taken + math.min(w.hp - me.hp, 0.25 * me.maxHp) end
				w.hp = me.hp
				local dealt = ((ctx.stats.harass or 0) - w.dealt) * (me.dmg or 55)
				local budget = U.knob("kl_budget", 0.18) + 0.14 * (P.aggr or 0.5)
				if w.taken > budget * me.maxHp and dealt < w.taken / 3 and me.hpPct < U.knob("kl_budget_hp", 0.6) then
					m.budget = t + U.knob("kl_budget_s", 5)
					m.dmgW = nil
				end
				if m.budget ~= nil and t < m.budget then
					local near = false
					for _, v in ipairs(ctx.foes) do
						local at = v.pid ~= nil and m.hitBy ~= nil and m.hitBy[v.pid] or nil
						if v.live and v.loc and at ~= nil and t - at < 20 and U.dist(v.loc, me.loc) < 1200 then near = true end
					end
					if near then m.laneCareful = math.max(m.laneCareful or 0, t + 1) else m.budget = nil end
				end
			end
			m.killable = m.exposedOn and B.n > 0 and me.hp < B.burst
			-- over the budget: exposed only while they can take all that is left
			-- (PM, step 4: once spent, the rules shift the bot sideways along the wave instead of switching off:
			-- Move.LaneSpot reads mem.sideways and stands on the side away from them, behind its creeps)
			if m.exposedOn and not m.killable and M.AwayOver(ctx) then
				m.exposedOn = false m.guard = nil m.budget = nil
				m.sideways = GameTime() + 1.0
			end
			if m.exposedOn then
				m.exposed = GameTime() + 0.5
				m.laneCareful = math.max(m.laneCareful or 0, GameTime() + 1)
				-- The answer in lane is the exposed spot, from where it still last-hits. It walks out only when
				-- they can take all of what is left and one of them has hit it in the last two seconds; and home
				-- from this rule only under 30% health.
				if B.n > 0 and me.hp < B.burst * U.knob("kl_burst_leave", 1.0) and me.lastHitByHero < 2 then
					out[#out + 1] = { kind = "retreat", score = 0.78, src = "core", ttl = U.knob("kl_retreat_hold", 3), urgent = me.hpPct < 0.3,
						why = string.format("burst %.0f hp %.0f", B.burst, me.hp) }
					if me.hpPct < U.knob("kl_burst_home_hp", 0.3) then m.healing = true end
					if m.guard == nil then m.guard = { at = GameTime(), burst = B.burst } end
				end
			end
		else
			m.exposedOn = false
		end
		-- focused in lane = stand well back for a while (the lane executor's careful spot), not a walk to the tower
		if inLane and focused then
			m.laneCareful = GameTime() + U.knob("kl_lane_focus_s", 3)
			focused = false
		end
		if dying and inLane then
			-- (heroes_fix: lane, 3 s retreat, lane, every few seconds.) After running for its life the bot stays
			-- careful for a while instead of walking straight back in.
			m.ranAt = GameTime()
			m.laneCareful = GameTime() + U.knob("kl_lane_after_run_s", 3)
		end
		if dying and inLane then m.guard = { at = GameTime(), burst = math.max(Fight.BurstNear(ctx).burst or 0, F.threatToMe * 3) } end
		if dying or (not inLane and F.shouldLeave) then
			out[#out + 1] = { kind = "retreat", score = U.clamp(0.74 + (0.45 - F.odds) * 0.5, 0.74, 0.95), src = "core", ttl = U.knob("kl_retreat_hold", 3),
				urgent = me.hpPct < 0.3, why = string.format("odds %.2f", F.odds) }
		end
	end
	-- (L5: Sniper walked home five times, 33% of the lane, harassed down by Viper with nobody able to kill him.)
	-- Home at 22% health; or at 35% when it has just had to run for its life and has nothing to heal with.
	local healFrom = U.knob("kl_heal_hp", 0.22) + 0.1 * (1 - (P.aggr or 0.5)) - 0.05
	if m.ranAt ~= nil and GameTime() - m.ranAt < 10 and GameTime() >= m.ranAt then healFrom = math.max(healFrom, U.knob("kl_heal_after_run", 0.3)) end
	-- (review 13: a perfect Shadow Fiend went home at 6%, 5% and 16%. A good player is never there: with nothing to
	-- heal with he leaves earlier the better he is, 25% at the bottom to 35% at the top, and it is a scroll home.)
	healFrom = math.max(healFrom, Rating.ByNerve(bot, 0.22, U.knob("kl_heal_top", 0.30)))
	-- something to heal with in the bag, or a salve on the courier's way (own/shop sets regenDue)
	local function hasRegen()
		for _, n in ipairs({ "item_flask", "item_tango", "item_bottle", "item_faerie_fire", "item_magic_wand", "item_magic_stick" }) do
			local okS, slot = pcall(bot.FindItemSlot, bot, n)
			if okS and type(slot) == "number" and slot >= 0 and slot <= 8 then return true end
		end
		if bot:HasModifier("modifier_flask_healing") or bot:HasModifier("modifier_tango_heal") then return true end
		return m.regenDue ~= nil and GameTime() < m.regenDue
	end
	if m.guard ~= nil and m.guard.home then
		if not m.healing and not hasRegen() then m.healing = true end
		m.guard = nil
	end
	-- (L11a: Sven used a salve and left for home 3 to 6 s later, three times.) A salve that is running is let run:
	-- no trip home starts or goes on meanwhile, unless it is nearly dead.
	if bot:HasModifier("modifier_flask_healing") and me.hpPct >= 0.12 and m.healing
		and (ctx.fountain == nil or U.dist(me.loc, ctx.fountain) > 3000) then
		m.healing = false
		m.laneCareful = math.max(m.laneCareful or 0, GameTime() + 4)
	end
	if m.healing then
		-- (review 2: it stayed to 85% health and 50% mana.) Back to the lane at 70% health.
		if me.hpPct > U.knob("kl_heal_done", 0.7) then m.healing = false
		-- (review 5: the old rule turned a heal trip round at 15% health once a salve was on its way, and the lane
		-- executor teleported the bot to the front: Jugg at 109 health, dead in seven seconds.) Round only when
		-- the regen is there and it is above half health and 1.5x what they can do at once.
		elseif me.hpPct > U.knob("kl_safe_hp", 0.5) and me.hp > 1.5 * Fight.BurstNear(ctx).burst and (F.seen or 0) == 0 and ctx.fountain ~= nil
			and U.dist(me.loc, ctx.fountain) > U.knob("kl_heal_turn", 4000) and hasRegen() then
			m.healing = false
			m.laneCareful = GameTime() + 6
		end
	elseif me.hpPct < healFrom and (not F.shouldFight or me.hpPct < U.knob("kl_heal_hard", 0.15)) then
		-- (L3: cores spent 16 to 20% of the lane walking home and back.) With something to heal with in the bag the
		-- bot stays, careful, and uses it; it walks home only without any, or when nearly dead.
		-- (and not with regen either when what is left is less than they can take at once)
		if not hasRegen() or me.hpPct < U.knob("kl_heal_hard", 0.15) or me.hp < 0.8 * Fight.BurstNear(ctx).burst then m.healing = true m.guard = nil
		else m.laneCareful = GameTime() + 3 end
	end
	if m.healing then
		out[#out + 1] = { kind = "heal", score = (F.seen or 0) > 0 and 0.8 or 0.72, src = "core", ttl = 2, why = string.format("hp %.0f%%", me.hpPct * 100) }
	end
	-- Hurt and being hit by creeps or a tower with no hero in sight (arena: Wraith King went from 424 to 14 in seven
	-- seconds under their wave, intent "lane"): out of it.
	if inLane and me.hpPct < U.knob("kl_creep_run_hp", 0.3) and (ctx.fountain == nil or U.dist(me.loc, ctx.fountain) > 2500) then
		local okC, byC = pcall(bot.WasRecentlyDamagedByCreep, bot, 1.0)
		local okT, byT = pcall(bot.WasRecentlyDamagedByTower, bot, 1.0)
		if ((okC and byC == true) or (okT and byT == true)) and (not M.AwayOver(ctx) or me.hpPct < 0.15) then
			out[#out + 1] = { kind = "retreat", score = 0.76, src = "core", ttl = 2, urgent = true, why = "creeps" }
			m.laneCareful = math.max(m.laneCareful or 0, GameTime() + 5)
		end
	end
	-- (L8: Jugg left his creeps 19 times for a danger nobody was there to deal; each time cost a planned last hit.)
	-- In lane only a danger that has held for two seconds.
	local dangerOn = (F.seen or 0) == 0 and ctx.danger > U.knob("kl_danger_back", 1.1)
	if not dangerOn then m.dangerSince = nil elseif m.dangerSince == nil then m.dangerSince = GameTime() end
	if dangerOn and (not inLane or (GameTime() - m.dangerSince >= U.knob("kl_danger_hold", 2) and not M.AwayOver(ctx))) then
		out[#out + 1] = { kind = "retreat", score = 0.6, src = "core", ttl = 1, why = string.format("danger %.1f", ctx.danger) }
	end
	-- fight
	if (F.seen or 0) > 0 and F.target ~= nil then
		local kc = Fight.KillChance(ctx, F.target)
		F.killChance = kc
		if inLane then
			-- in lane a fight is an all-in: only for a kill that is there, or when they come at the bot and it wins
			local tg = F.target
			local hurt = tg.hp ~= nil and tg.maxHp ~= nil and tg.maxHp > 0 and tg.hp / tg.maxHp < U.knob("kl_lane_kill_hp", 0.55)
			-- (L10i: Crystal Maiden called seven kills at 0.72 to 0.99 on Underlord and Skywrath, got none and died
			-- four times.) A support goes for a lane kill only at 0.85 and with a core of its own within 900 of him.
			local okKill = true
			if (ctx.pos or 1) >= 4 then
				okKill = kc >= U.knob("kl_lane_kill_sup", 0.85)
				local with = false
				for _, a in pairs(ctx.W.allies) do
					if a.alive and a.unit ~= bot and (a.pos or 9) <= 3 and a.loc ~= nil and tg.loc ~= nil and U.dist(a.loc, tg.loc) < 900 then with = true end
				end
				okKill = okKill and with
			end
			if kc >= U.knob("kl_lane_kill", 0.7) and F.odds > 0.5 and hurt and okKill then
				out[#out + 1] = { kind = "fight", score = 0.58 + 0.3 * kc, src = "core", ttl = 1.5, target = F.target, why = string.format("kill %.2f", kc) }
			-- (not while a planned last hit is on its way: the answer waits for it)
			elseif F.shouldFight and me.lastHitByHero < 1.0 and F.odds > 0.65 and U.dist(me.loc, tg.loc) < me.range + 250 and m.try == nil then
				out[#out + 1] = { kind = "fight", score = 0.62, src = "core", ttl = 1.2, target = F.target, why = "answer" }
			end
		elseif F.shouldFight or kc > 0.7 then
			local score = U.clamp(0.55 + 0.7 * (F.odds - 0.5), 0.55, 0.9)
			if kc > 0.7 and me.hpPct > 0.5 then score = math.max(score, 0.62 + 0.3 * kc) end      -- a kill that is there
			out[#out + 1] = { kind = "fight", score = score, src = "core", ttl = 1.5, target = F.target,
				why = string.format("odds %.2f %s", F.odds, F.targetWhy or "") }
		end
	end
	-- lane
	if inLane then
		out[#out + 1] = { kind = "lane", score = 0.5, src = "core", ttl = 1, lane = ctx.lane, why = "lane" }
	elseif t < laneEnd(ctx) + 300 then
		out[#out + 1] = { kind = "lane", score = 0.2, src = "core", ttl = 1, lane = ctx.lane, why = "lane late" }
	end
	-- the old base's modes, by their own desires. Not during the lane (review 1: at desire x 0.75 they beat the lane
	-- intent 55 to 148 times per bot before 10:00, and their desire functions have side effects): until the lane
	-- ends only wards and shop walks are asked, capped under the lane's score. kl_lane_only = 1: never.
	local base = m.base
	if base ~= nil and U.knob("kl_lane_only", 0) ~= 1 then
		local gain = U.knob("kl_base_gain", 0.75)
		local best, bestD
		for kind, rec in pairs(base) do
			-- (the team brain answers for the team's modes: pushes, defences, Roshan; kl/team/init.lua T.Owns)
			if not OWNED[kind] and rec.desire ~= nil and not (Team.Owns and Team.Owns[kind]) and (not inLane or LANE_BASE[kind]) then
				local ok, d = pcall(rec.desire)
				if ok and type(d) == "number" and d > 0.01 and (bestD == nil or d > bestD) then best, bestD = kind, d end
			end
		end
		if best ~= nil then
			local score = min(0.9, bestD) * gain
			if inLane then score = min(score, U.knob("kl_lane_base_cap", 0.44)) end
			out[#out + 1] = { kind = "base", score = score, src = "base", ttl = 0.5, data = { kind = best }, why = "base " .. best }
		end
	end
end

local function modeOf(intent)
	if intent.kind == "base" then return intent.data.kind end
	if intent.kind == "push" or intent.kind == "defend" then
		return (intent.kind == "push" and "push_" or "defend_") .. (LANE_NAME[intent.lane or LANE_MID] or "mid")
	end
	return intent.modeKind or M.MODE[intent.kind] or "roam"
end

local function choose(ctx, out)
	local m, P, bot = ctx.mem, ctx.P, ctx.bot
	local w = ctx.role.Weights and ctx.role.Weights(ctx) or nil
	local cur = m.intent
	local best, bestS
	for i = 1, #out do
		local it = out[i]
		local s = it.score or 0
		if w ~= nil and w[it.kind] ~= nil and not it.urgent then s = s * w[it.kind] end
		-- the team's gates (kl/team/init.lua T.Weigh): the person's order, Roshan, a close-out, a siege cap the rest
		if Team.Weigh ~= nil and not it.urgent then
			local okW, mult, cap = pcall(Team.Weigh, ctx, it)
			if okW and type(mult) == "number" then
				s = s * mult
				if type(cap) == "number" and s > cap then s = cap end
			end
		end
		if not P.perfect and not it.urgent then s = s + Rating.Noise(bot, "arb" .. it.kind, 6) * P.readSd * U.knob("kl_arb_noise", 0.035) end
		if cur ~= nil and cur.kind == it.kind and (it.kind ~= "base" or cur.data.kind == it.data.kind) then s = s + U.knob("kl_stick", 0.08) end
		it.final = s
		if bestS == nil or s > bestS then best, bestS = it, s end
	end
	return best
end

local function publish(ctx, intent)
	local bot = ctx.bot
	local pub = bot.klIntentPub
	if pub == nil then pub = {} bot.klIntentPub = pub end
	pub.kind = intent.kind
	pub.loc = intent.loc
	local tg = intent.target
	pub.target = (U.isRec(tg) and tg.pid) or ctx.mem.focus
end

-- What the bot is doing this frame: returns the mode kind to report ("laning", "attack", "push_mid" ...), or nil
-- when the bot is dead. Decides at most once per frame.
function M.Decide(bot)
	local m = U.mem(bot)
	local t = GameTime()
	if m.decAt == t then return m.modeKind end
	m.decAt = t
	if not bot:IsAlive() then
		m.modeKind, m.intent, m.combo, m.healing = nil, nil, nil, false
		if m.try ~= nil and m.ctx ~= nil then m.dropWhy = "dead" pcall(Attack.TryClose, m.ctx, "dropped") end
		Stats.Clock(bot, nil, "dead", m.deadAt and (t - m.deadAt) or 0)
		if m.ctx ~= nil then pcall(Stats.Tick, m.ctx) end          -- (review 4: a dead bot printed its minute line late)
		m.deadAt = t
		return nil
	end
	m.deadAt = nil
	local ctx = M.Context(bot)
	local cur = m.intent
	-- commitments carry on
	if cur ~= nil and (ctx.swingCommitted or m.combo ~= nil or (Cast.Busy(ctx) and not Cast.Channeling(ctx))) then return m.modeKind end
	-- events that make a player look again at once
	local foesN = #ctx.foes
	local event = cur == nil or foesN ~= (m.foesN or 0) or (ctx.me.lastHitByHero < 0.3 and (m.hitSeen or 0) < t - 0.5)
	if ctx.me.lastHitByHero < 0.3 then m.hitSeen = t end
	m.foesN = foesN
	local due = m.nextThink == nil or t >= m.nextThink or t < (m.thinkSet or 0)
	if cur ~= nil and cur.till ~= nil and t >= cur.till then due = true end
	if not (due or event) then return m.modeKind end
	if cur ~= nil and Rating.Lapsed(bot) and not (ctx.me.lastHitByHero < 0.5) then return m.modeKind end
	m.thinkSet = t
	m.nextThink = t + ctx.P.think
	-- once per team tick: the team brain
	local W = ctx.W
	if W.teamAt == nil or t - W.teamAt >= U.knob("kl_team_tick", 0.5) or t < W.teamAt then
		W.teamAt = t
		local okT, errT = pcall(Team.Update, W)
		if not okT then ctx.stats.errors = ctx.stats.errors + 1 m.lastError = tostring(errT) end
		W.plan = Team.Plan and Team.Plan() or nil
	end
	local out = {}
	coreIntents(ctx, out)
	local nCore = #out
	local laneOnly = U.knob("kl_lane_only", 0) == 1
	if not laneOnly then
		local okA, errA = pcall(Team.Assign, ctx, out)
		if not okA then ctx.stats.errors = ctx.stats.errors + 1 m.lastError = tostring(errA) end
		local okR, errR = pcall(ctx.role.Propose, ctx, out)
		if not okR then ctx.stats.errors = ctx.stats.errors + 1 m.lastError = tostring(errR) end
		if ctx.hero.Propose then
			local okH, errH = pcall(ctx.hero.Propose, ctx, out)
			if not okH then ctx.stats.errors = ctx.stats.errors + 1 m.lastError = tostring(errH) end
		end
	end
	-- Lane first: until its lane ends a core (pos 1 to 3) is not pulled off it by a role or team idea (a gank, a
	-- teleport to a fight, a camp): those are capped under the lane's score. Runes for the mid, and anything urgent,
	-- are let through.
	-- The team's calls (fights, "back", pushes) are capped for everyone while the lanes last: in lane each bot's own
	-- read decides when to fight and when to leave.
	if ctx.t < laneEnd(ctx) and U.knob("kl_lane_first", 1) == 1 then
		local cap = U.knob("kl_lane_cap", 0.45)
		for i = nCore + 1, #out do
			local it = out[i]
			-- (prolane) `lanePlay`: a lane move a role makes on purpose (a pull, a camp block, the rune at 6, the mid's
			-- after-push choice); knob kl_lane_play 0 caps those too.
			-- The person's own orders (team/orders.lua) are let through too (kl_order_lane): he asked for it.
			local free = it.urgent or (it.kind == "rune" and ctx.pos == 2) or (ctx.pos >= 4 and it.src ~= "team")
				or (it.lanePlay == true and it.src == "role" and U.knob("kl_lane_play", 1) == 1)
				or (it.order == true and U.knob("kl_order_lane", 1) == 1)
			if not free and (it.score or 0) > cap then
				it.capped = it.score
				it.score = cap
			end
		end
	end
	-- picking up the Aegis, Roshan's drops, a Gem or Rapier and the bot's own items (kl/own/pickup.lua; after the lane cap)
	if Pickup ~= nil then
		local okP, errP = pcall(Pickup.Propose, ctx, out)
		if not okP then ctx.stats.errors = ctx.stats.errors + 1 m.lastError = tostring(errP) end
	end
	local intent = choose(ctx, out)
	-- a change of mind needs a reason: what the bot is doing stands for kl_dwell seconds (a retreat for
	-- kl_retreat_hold) unless the new thing is urgent or clearly better
	if intent ~= nil and cur ~= nil and cur.since ~= nil and not intent.urgent
		and (cur.kind ~= intent.kind or (intent.kind == "base" and cur.data.kind ~= intent.data.kind)) then
		local dwell = cur.kind == "retreat" and U.knob("kl_retreat_hold", 3) or U.knob("kl_dwell", 1.5)
		if t - cur.since < dwell and (intent.final or 0) < (cur.finalAt or cur.final or 0) + U.knob("kl_dwell_gain", 0.2) then
			local same = nil
			for i = 1, #out do
				local it = out[i]
				if it.kind == cur.kind and (it.kind ~= "base" or it.data.kind == cur.data.kind) then same = it break end
			end
			if same == nil then
				-- nobody proposes it any more: it still stands until its dwell is over
				cur.till = t + ctx.P.think
				return m.modeKind
			end
			intent = same
		end
	end
	if intent == nil then
		intent = { kind = "lane", score = 0.1, src = "core", lane = ctx.lane, why = "nothing else" }
	end
	-- a channel or a teleport is only broken to run for its life
	if Cast.Channeling(ctx) and not (intent.kind == "retreat" and intent.urgent) then return m.modeKind end
	intent.till = t + (intent.ttl or 1)
	local changed = cur == nil or cur.kind ~= intent.kind or (intent.kind == "base" and cur.data.kind ~= intent.data.kind)
	if changed then
		intent.since = t
		if intent.kind == "fight" then ctx.stats.fightsJoined = ctx.stats.fightsJoined + 1 end
		intent.finalAt = intent.final
		ctx.stats.switches = (ctx.stats.switches or 0) + 1
		if U.knob("kl_trace_intent", 0) == 1 then
			U.note(bot, string.format("KLI %d %s %.2f %s", ctx.pid, intent.kind, intent.final or intent.score or 0, intent.why or ""))
		end
	else
		intent.since = cur.since
		intent.finalAt = cur.finalAt
	end
	m.intent = intent
	m.modeKind = modeOf(intent)
	publish(ctx, intent)
	return m.modeKind
end

-- Run the current intent. Once per frame (the mode's Think, or the watchdog in AbilityUsageThink).
function M.Act(bot)
	local m = U.mem(bot)
	local t = GameTime()
	if m.actAt == t then return end
	if not bot:IsAlive() then return end
	if m.decAt ~= t then M.Decide(bot) end
	m.actAt = t
	local ctx = M.Context(bot)
	local intent = m.intent
	if intent == nil then return end
	ctx.intent = intent
	ctx.sit = SIT[intent.kind] or (intent.kind == "base" and ((intent.data.kind == "farm" and "farm") or (intent.data.kind:sub(1, 4) == "push" and "push")
		or (intent.data.kind:sub(1, 6) == "defend" and "defend") or "travel")) or "idle"
	if ctx.sit == "defend" then ctx.sit = (#ctx.foes > 0 and ctx.fight.shouldFight) and "fight" or "push" end
	Stats.Tick(ctx)
	Stats.Clock(bot, ctx, intent.kind, ctx.dt)
	if intent.kind == "retreat" and intent.src == "core" and DotaTime() < laneEnd(ctx) then
		M.AwaySpend(ctx, "retreat", ctx.dt)
	end
	Attack.TryStep(ctx)
	if ctx.me.stunned or ctx.me.hexed then m.wdAt, m.wdLoc = nil, nil return end
	-- Watchdog (review 6: Jugg stood still for 56 s in a heal intent and died; review 7: the first version fired 78
	-- times in one game on laners waiting at the wave and walked them off their creeps). Stuck = the bot has
	-- somewhere to go that is more than 200 away (a move its executor ordered in the last two seconds, or the
	-- fountain on a retreat or heal trip), it is free to walk (no stun, root, channel), no enemy creep is close
	-- enough to be blocking it, and it has not moved 60 units in kl_stuck_s seconds. Then: a KLW line, the state
	-- that can hold an executor is cleared, and its own move is issued again. Nothing else.
	do
		local t = GameTime()
		local kind = intent.kind
		local want = nil
		if m.moveLoc ~= nil and m.moveAt ~= nil and t - m.moveAt < 2 and t >= m.moveAt and U.dist(m.moveLoc, ctx.me.loc) > 200 then want = m.moveLoc end
		if want == nil and (kind == "retreat" or kind == "heal") and ctx.fountain ~= nil and U.dist(ctx.me.loc, ctx.fountain) > 1200 then
			want = ctx.fountain
		end
		-- (and not inside a cast point: the 5v5 arena caught the watchdog's move cutting a cast)
		local free = not (ctx.me.rooted or bot:IsChanneling() or ctx.me.disarmed or Attack.LiveSwing(ctx) == true or ctx.me.casting
			or (m.casting ~= nil and t < m.casting.till and m.casting.till - m.casting.at < 2))
		if want ~= nil and free then
			for _, c in ipairs(ctx.creeps.enemy) do
				if U.seen(c) and U.dist(c:GetLocation(), ctx.me.loc) < 150 then free = false break end
			end
		end
		-- (L13a: ten "stuck lane" lines were bots held at the edge of their tower's range with the wave under it,
		-- as the lane rule means them to be. Not stuck.)
		if want ~= nil and free and kind == "lane" then
			local et = ctx.towers.enemy
			if et ~= nil and U.valid(et) and U.dist(et:GetLocation(), ctx.me.loc) < et:GetAttackRange() + U.hull(et) + ctx.me.hull + 450 then free = false end
		end
		if want == nil or not free then
			m.wdAt, m.wdLoc = nil, nil
		elseif m.wdLoc == nil or m.wdAt == nil or U.dist(m.wdLoc, ctx.me.loc) > 60 or t < m.wdAt then
			m.wdAt, m.wdLoc = t, ctx.me.loc
		elseif t - m.wdAt > U.knob("kl_stuck_s", 2) then
			local layer = (m.combo ~= nil and "combo") or (Cast.Busy(ctx) and "cast") or (ctx.swingCommitted and "swing")
				or (m.detourAt ~= nil and t - m.detourAt < 1 and "detour") or ("act:" .. tostring(m.lastActed or "nothing"))
			U.note(bot, string.format("KLW stuck %s %s", kind, layer))
			ctx.stats.stuck = (ctx.stats.stuck or 0) + 1
			m.casting, m.combo, m.castPend = nil, nil, nil
			if m.sw ~= nil and not m.sw.fired and m.try == nil then m.sw.target, m.sw.animAt = nil, nil end
			m.noDetour = t + 8
			m.wdAt, m.wdLoc = t, ctx.me.loc
			-- on the way home the order is the fountain itself (the pathfinder's job), and stays so for a while
			if (kind == "retreat" or kind == "heal") and ctx.fountain ~= nil then
				want = ctx.fountain
				m.directHome = t + 10
			elseif m.stuckAgain ~= nil and t - m.stuckAgain.at < 6 and U.dist(m.stuckAgain.loc, ctx.me.loc) < 150 and ctx.base ~= nil
				and U.knob("kl_stuck_back", 1) == 1 then
				-- (review 15: Sand King "stuck push" 13 times in one minute, Shadow Shaman on a ward for about 50 s:
				-- the same unreachable point ordered again and again.) Stuck twice in the same place: step back toward
				-- our base first, so the next order starts from somewhere else.
				want = U.toward(ctx.me.loc, ctx.base, 400)
			end
			m.stuckAgain = { at = t, loc = ctx.me.loc }
			bot:Action_MoveToLocation(want)
			m.moveLoc, m.moveAt = want, t
			return
		end
	end
	if Cast.Channeling(ctx) then
		if intent.kind == "retreat" and intent.urgent then
			bot:Action_ClearActions(true)
			m.casting = nil
		else
			return
		end
	end
	if m.combo ~= nil then
		if Cast.RunCombo(ctx) then return end
	end
	if Cast.Busy(ctx) then return end
	if ctx.swingCommitted then return end
	local exec = intent.act or Acts[intent.kind]
	if exec == nil then return end
	local did = exec(ctx, intent)
	m.lastActed = ctx.acted or (did and "held" or "nothing")       -- for the watchdog's line: what the executor did
end

-- Is the bot inside something that must not be interrupted (for the old base's item usage)?
function M.Busy(bot)
	local m = U.mem(bot)
	local ctx = m.ctx
	if ctx == nil then return false end
	return Attack.Busy(ctx) or Cast.Busy(ctx) or m.combo ~= nil
end

return M
