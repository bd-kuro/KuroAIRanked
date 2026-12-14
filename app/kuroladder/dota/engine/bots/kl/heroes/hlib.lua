-- KuroLadder engine: shared helpers for the hand-written hero modules (heroes1). Nothing here decides for a hero;
-- it answers the questions every hero file asks: who is in reach, is a skill-shot line clear, would this kill,
-- does the bot know this trick at its rating, what is in its build. Judgment lives in the hero files.
--
-- Rating, the same way for every hero (INTERFACES section 8): the core already applies reaction time, aim error,
-- combo gaps and fumbles to every order. On top of that a hero file asks here
--   L.Knows(ctx, key, need)   does the bot use this trick at all (soft edge around `need` on the 0..1 scale)
--   L.Sloppy(ctx, key, p)     a low-rated habit today (a wasted spell, a hook through creeps), held for seconds
--   L.Est(ctx, key, x)        x as this bot estimates it (kill maths, ranges): a held error that shrinks with rating
-- so a top bot uses a spell nearly as a pro would and misjudges rarely, a low bot late, wasted or not at all.
local U = require(GetScriptDirectory() .. "/kl/util")
local Rating = require(GetScriptDirectory() .. "/kl/rating")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = {}
local max, min, abs, sqrt, exp = math.max, math.min, math.abs, math.sqrt, math.exp

-- ------------------------------------------------------------------------------------------- rating
function L.S(ctx) return (ctx.P and ctx.P.s) or 0.5 end
-- Does the bot know / use this trick? 0 below need - 0.15, 1 above need + 0.15, a roll held for 45 s in between.
function L.Knows(ctx, key, need)
	if ctx.P.perfect then return true end
	local s = L.S(ctx)
	local p = U.clamp((s - need) / 0.3 + 0.5, 0, 1)
	return Rating.Roll(ctx.bot, "hk" .. key, p, 45)
end
-- A low-rated habit (p at rating 0, falling to ~0 at the top), held for `hold` seconds.
function L.Sloppy(ctx, key, p, hold)
	if ctx.P.perfect then return false end
	local s = L.S(ctx)
	return Rating.Roll(ctx.bot, "hs" .. key, p * (1 - s) ^ 1.5, hold or 4)
end
-- x as the bot reads it: a multiplicative error from its fight-read noise, held 4 s (sd ~25% at 0, ~5% at the top).
function L.Est(ctx, key, x)
	local P = ctx.P
	if P.perfect then return x end
	local sd = 0.05 + 0.2 * (1 - L.S(ctx))
	return x * exp(Rating.Noise(ctx.bot, "he" .. key, 4) * sd)
end

-- ------------------------------------------------------------------------------------------- trace
function L.Note(ctx, text)
	if U.knob("kl_trace_hero", 0) == 1 then U.note(ctx.bot, "KLH " .. ctx.short .. " " .. text) end
end
-- an order table (the shape Cast.Issue takes)
function L.O(ability, on, why, prio, extra)
	local o = { ability = ability, on = on, why = why, prio = prio or 0.5 }
	if extra ~= nil then for k, v in pairs(extra) do o[k] = v end end
	return o
end
-- per-bot hero memory
function L.Mem(ctx)
	local m = ctx.mem.hero
	if m == nil then m = {} ctx.mem.hero = m end
	return m
end

-- ------------------------------------------------------------------------------------------- units
-- a place from a record, a handle or a plain point
local function locOf(x)
	if x == nil then return nil end
	if type(x) == "userdata" then return x end            -- a Vector in the game
	if not U.isRec(x) and rawget(x, "x") ~= nil and rawget(x, "y") ~= nil then return x end
	return Cast.LocOf(x)
end
L.Loc = locOf
function L.Dist(ctx, x)
	local p = locOf(x)
	if p == nil then return 1e9 end
	return U.dist(ctx.me.loc, p)
end
-- enemy heroes in sight within r (E records with a handle), nearest first
function L.Foes(ctx, r, from)
	local out = {}
	local c = from or ctx.me.loc
	for _, v in ipairs(ctx.foes) do
		if v.live and v.alive ~= false and v.unit ~= nil and v.loc ~= nil and U.dist(c, v.loc) <= r then out[#out + 1] = v end
	end
	table.sort(out, function(a, b) return U.dist2(c, a.loc) < U.dist2(c, b.loc) end)
	return out
end
-- ally hero records within r (not the bot)
function L.Allies(ctx, r, from)
	local out = {}
	local c = from or ctx.me.loc
	for _, a in ipairs(ctx.allies) do
		if a.alive and a.loc ~= nil and a.unit ~= nil and U.dist(c, a.loc) <= r then out[#out + 1] = a end
	end
	return out
end
function L.CountAt(list, loc, r)
	local n = 0
	for i = 1, #list do
		local p = locOf(list[i])
		if p ~= nil and U.dist(p, loc) <= r then n = n + 1 end
	end
	return n
end
-- visible state of an enemy (what a player sees on the unit: stun, hex, root, channel, BKB)
function L.Disabled(v)
	if v == nil then return false end
	if U.isRec(v) and v.stunned then return true end
	local u
	if U.isRec(v) then u = v.unit else u = v end
	if u ~= nil and U.seen(u) then
		local ok1, s = pcall(u.IsStunned, u)
		local ok2, h = pcall(u.IsHexed, u)
		if (ok1 and s) or (ok2 and h) then return true end
	end
	return false
end
function L.Rooted(v)
	local u = v and v.unit
	if u == nil or not U.seen(u) then return false end
	local ok, r = pcall(u.IsRooted, u)
	return ok and r == true
end
function L.Channeling(v)
	local u = v and v.unit
	if u == nil or not U.seen(u) then return false end
	local ok, c = pcall(u.IsChanneling, u)
	return ok and c == true
end
function L.Immune(v)
	if v == nil then return false end
	if v.immune then return true end
	local u = v.unit
	if u ~= nil and U.seen(u) then
		local ok, i = pcall(u.IsMagicImmune, u)
		return ok and i == true
	end
	return false
end
-- how straight the target is moving (1 = steady line or standing, 0 = juking); a player reads this off the model
function L.Steady(v)
	local u = v and v.unit
	if u == nil or not U.seen(u) then return 0.5 end
	local ok, st = pcall(u.GetMovementDirectionStability, u)
	if ok and type(st) == "number" then return U.clamp(st, 0, 1) end
	return 0.7
end
-- hp now as seen (regen added while the record is old)
function L.Hp(v)
	if v == nil then return 0 end
	if v.unit ~= nil and U.seen(v.unit) then return v.unit:GetHealth() end
	return v.hp or 0
end
function L.HpPct(v)
	local hp = L.Hp(v)
	local mx = v.maxHp or (v.unit ~= nil and U.seen(v.unit) and v.unit:GetMaxHealth()) or 1
	return hp / max(1, mx)
end
-- the hero with the lowest hp-to-kill among a list (E records)
function L.Weakest(list)
	local best, bh
	for _, v in ipairs(list) do
		local h = L.Hp(v)
		if bh == nil or h < bh then best, bh = v, h end
	end
	return best
end
-- the core / the support among visible foes: cores have more damage (as seen); position guess when there is one
function L.MostValuable(list, ctx)
	local best, bv
	for _, v in ipairs(list) do
		local val = (v.dmg or 50) / max(0.3, v.aps or 1.6) + (v.level or 1) * 4
		local p = L.PosOf(v, ctx)
		if p ~= nil and p <= 2 then val = val * 1.3 end
		if bv == nil or val > bv then best, bv = v, val end
	end
	return best
end

-- Could this enemy interrupt a cast right now, as far as the bot knows? Its kit (data tables) has a stun / hex /
-- silence / sleep / fear / taunt it could have at its level, and that spell was not seen used recently (v.cds).
-- A bot cannot know more than that (no cooldown reads on enemy handles).
local HeroData = nil
function L.DisableUp(v)
	if v == nil or v.name == nil then return true end
	if HeroData == nil then
		local ok, d = pcall(require, GetScriptDirectory() .. "/kl/data/heroes")
		HeroData = (ok and type(d) == "table") and d or false
	end
	local hd = HeroData and HeroData[v.name]
	if hd == nil or hd.abilities == nil then return true end
	local t = GameTime()
	for _, an in ipairs(hd.abilities) do
		local row = Cast.Data[an]
		local e = row and row.effect
		if e ~= nil and row.behavior ~= "passive" and (e.stun or e.hex or e.silence or e.sleep or e.fear or e.taunt) then
			local lvlOk = (not row.ult) or (v.level or 1) >= 6
			local cooling = v.cds ~= nil and v.cds[an] ~= nil and v.cds[an] > t
			if lvlOk and not cooling then return true end
		end
	end
	return false
end

-- Is this incoming threat (acts.Threatened: { kind, ability, eta, ... }) a disable or a big nuke by the data tables?
-- What a player sees: the projectile's look tells him which spell it is.
function L.ThreatBad(th, minDmg)
	if th == nil or th.ability == nil then return false end
	local ok, name = pcall(th.ability.GetName, th.ability)
	if not ok or type(name) ~= "string" then return false end
	local row = Cast.Data[name] or Cast.ItemData[name]
	if row == nil then return false end
	local e = row.effect or {}
	if e.stun or e.hex or e.root or e.silence or e.sleep or e.fear or e.taunt or e.cyclone then return true end
	local d = row.damage
	if type(d) == "table" then d = d[#d] end
	return type(d) == "number" and d >= (minDmg or 300)
end

-- ------------------------------------------------------------------------------------------- lines and cones
-- distance of p from the segment a-b, and how far along it (0..1)
function L.SegDist(a, b, p)
	local abx, aby = b.x - a.x, b.y - a.y
	local l2 = abx * abx + aby * aby
	local f = l2 > 0 and ((p.x - a.x) * abx + (p.y - a.y) * aby) / l2 or 0
	local fc = U.clamp(f, 0, 1)
	local cx, cy = a.x + abx * fc, a.y + aby * fc
	local dx, dy = p.x - cx, p.y - cy
	return sqrt(dx * dx + dy * dy), f
end
-- Units (handles or records) that stand in a line from a to b of half-width w before the end (except `skip`).
function L.Blockers(a, b, w, units, skip)
	local n, first, firstF = 0, nil, nil
	for i = 1, #units do
		local u = units[i]
		if u ~= skip and not (U.isRec(skip) and skip.unit == u) then
			local p = locOf(u)
			if p ~= nil then
				local d, f = L.SegDist(a, b, p)
				local hull = 24
				if not U.isRec(u) then hull = U.hull(u) end
				if f > 0.02 and f < 0.98 and d <= w + hull then
					n = n + 1
					if firstF == nil or f < firstF then first, firstF = u, f end
				end
			end
		end
	end
	return n, first
end
-- creeps (both sides and neutrals) the bot can see up to 1600: for hooks, arrows and shackles
function L.LineUnits(ctx)
	local m = L.Mem(ctx)
	local t = GameTime()
	if m.lineAt == t and m.lineUnits ~= nil then return m.lineUnits end
	local out = {}
	local bot = ctx.bot
	local okE, e = pcall(bot.GetNearbyLaneCreeps, bot, 1600, true)
	local okA, a = pcall(bot.GetNearbyLaneCreeps, bot, 1600, false)
	local okN, nn = pcall(bot.GetNearbyNeutralCreeps, bot, 1600)
	for _, list in ipairs({ okE and e or ctx.creeps.enemy, okA and a or ctx.creeps.ally, okN and nn or ctx.creeps.neutral }) do
		if type(list) == "table" then
			for i = 1, #list do if U.valid(list[i]) then out[#out + 1] = list[i] end end
		end
	end
	m.lineAt, m.lineUnits = t, out
	return out
end
-- is p inside the cone from `from` toward `to`, half-angle deg, within len?
function L.InCone(from, to, p, deg, len)
	local dx, dy, l = U.dir(from, to)
	local px, py = p.x - from.x, p.y - from.y
	local pl = sqrt(px * px + py * py)
	if pl < 1 then return true end
	if len ~= nil and pl > len then return false end
	local c = (px * dx + py * dy) / pl
	return c >= math.cos(deg * 3.14159265 / 180)
end

-- ------------------------------------------------------------------------------------------- kill maths
-- seconds until the bot can be on a target (walk at its speed to `reach`)
function L.Eta(ctx, v, reach)
	local d = L.Dist(ctx, v) - (reach or ctx.me.range)
	if d <= 0 then return 0 end
	return d / max(100, ctx.me.ms or 300)
end
-- the bot's right-click damage per second on a hero (rough, armour from the record)
function L.Dps(ctx, v)
	local a = (v and v.armor) or 3
	local mult = 1 - 0.06 * a / (1 + 0.06 * abs(a))
	return ctx.me.dmg * mult / max(0.25, ctx.me.aps)
end
-- spells' damage in a list that are ready, on v
function L.SpellDmg(ctx, names, v)
	local d = 0
	for _, n in ipairs(names) do
		if Cast.Ready(ctx, n) then d = d + Cast.Damage(ctx, n, v) end
	end
	return d
end
-- would `dmg` kill v as this bot reads it (regen over `delay`, the bot's estimate error)?
function L.Kills(ctx, key, dmg, v, delay)
	local hp = L.Hp(v) + (v.hpRegen or 2) * (delay or 0.5)
	return L.Est(ctx, key, dmg) >= hp
end

-- ------------------------------------------------------------------------------------------- items
L.BLINKS = { "item_blink", "item_overwhelming_blink", "item_swift_blink", "item_arcane_blink" }
function L.Ready(ctx, name) return Cast.Ready(ctx, name) end
function L.Blink(ctx)
	for _, n in ipairs(L.BLINKS) do if Cast.Ready(ctx, n) then return n end end
	return nil
end
function L.Has(ctx, name)
	return Cast.Handle(ctx, name) ~= nil
end
function L.Scepter(ctx)
	local bot = ctx.bot
	local ok, v = pcall(function() return bot:HasScepter() end)
	if ok and v then return true end
	return L.Has(ctx, "item_ultimate_scepter") or L.Has(ctx, "item_ultimate_scepter_2")
end
function L.Shard(ctx)
	local ok, v = pcall(ctx.bot.HasModifier, ctx.bot, "modifier_item_aghanims_shard")
	return ok and v == true
end

-- The build the bot follows (kuro/builds_data.lua, ours): the item list for its hero and position, as a set.
-- Hero files read it to know what the build is aiming for (a blink initiator, a support with glimmer ...).
local BuildsData = nil
function L.Build(ctx)
	local m = L.Mem(ctx)
	if m.build ~= nil then return m.build end
	if BuildsData == nil then
		local ok, d = pcall(require, GetScriptDirectory() .. "/kuro/builds_data")
		BuildsData = (ok and type(d) == "table") and d or false
	end
	local set = {}
	local h = BuildsData and BuildsData.heroes and BuildsData.heroes[ctx.name]
	if h ~= nil then
		local row = h[ctx.pos or 1]
		if row == nil then for p = 1, 5 do if h[p] ~= nil then row = h[p] break end end end
		if row ~= nil and type(row.build) == "table" then
			for _, e in ipairs(row.build) do
				local name = type(e) == "table" and e[1] or e
				if type(name) == "string" then set[name] = true end
			end
		end
	end
	if next(set) == nil then
		-- no builds_data row for this hero: the generic default build (heroes/generic.lua section 4)
		local okG, G = pcall(require, GetScriptDirectory() .. "/kl/heroes/generic")
		if okG and type(G) == "table" and G.Build then
			for _, name in ipairs(G.Build(ctx.name, ctx.pos).build or {}) do set[name] = true end
		end
	end
	m.build = set
	return set
end
function L.BuildHas(ctx, name) return L.Build(ctx)[name] == true end

-- ------------------------------------------------------------------------------------------- toggles
function L.ToggleOn(ctx, name)
	local ab = Cast.Handle(ctx, name)
	if ab == nil then return false end
	local ok, v = pcall(ab.GetToggleState, ab)
	return ok and v == true
end

-- the point `d` units from the bot along its line to loc
function L.Toward(ctx, loc, d) return U.toward(ctx.me.loc, loc, d) end

-- ------------------------------------------------------------------------------------------- mid heroes (heroes_mid)
-- Helpers the mobile mids (Ember, QoP, Storm, SK, DK) share: where the bot is going, how dangerous a place is, the
-- spell it cast last, and a way to put a travel spell in front of an intent whose executor walks without casting.

-- Did the bot cast `name` since `since`? (the core records every cast it issues in ctx.mem.lastCast)
function L.CastSince(ctx, name, since)
	local lc = ctx.mem.lastCast
	return lc ~= nil and lc.name == name and lc.at >= (since or -1e9), lc and lc.at
end
-- danger at a place as the bot reads it (towers, enemies in sight, guesses about the unseen); 0 when unknown
local ThreatMod = nil
function L.DangerAt(ctx, loc)
	if loc == nil then return 0 end
	if ThreatMod == nil then
		local ok, T = pcall(require, GetScriptDirectory() .. "/kl/threat")
		ThreatMod = (ok and type(T) == "table") and T or false
	end
	if not ThreatMod then return 0 end
	local ok, d = pcall(ThreatMod.At, ctx, loc)
	return (ok and type(d) == "number") and d or 0
end
-- Where the running intent takes the bot: loc, kind (nil when it is not a walk somewhere: lane, fight, retreat)
local GOAL_KINDS = { farm = true, push = true, defend = true, hold = true, group = true, rune = true, gank = true, follow = true,
	stack = true, pull = true, roshan = true, ward = true, shop = true }
function L.Goal(ctx)
	local it = ctx.intent or ctx.mem.intent
	if it == nil then return nil end
	local kind = it.kind
	if kind == "custom" and it.data ~= nil and it.data.wrapped ~= nil then it = it.data.wrapped kind = it.kind end
	if kind == "base" then
		local f = ctx.bot.kuroFarm                          -- the old base's farm loop says where it is going
		if it.data ~= nil and it.data.kind == "farm" and type(f) == "table" and f.loc ~= nil then return f.loc, "farm" end
		return nil
	end
	if not GOAL_KINDS[kind] then return nil end
	local loc = it.loc
	if loc == nil and it.data ~= nil and type(it.data.route) == "table" and it.data.route[1] ~= nil then loc = it.data.route[1].loc end
	if loc == nil and U.isRec(it.target) then loc = it.target.loc end
	if loc == nil and it.target ~= nil and not U.isRec(it.target) and U.valid(it.target) then loc = it.target:GetLocation() end
	return loc, kind
end
-- The intent the bot is about to choose among `out` (score x the role's weights; no noise): for hooks that want
-- to help it along (H.Propose).
function L.Leading(ctx, out)
	local w = ctx.role and ctx.role.Weights and ctx.role.Weights(ctx) or nil
	local best, bs
	for i = 1, #out do
		local it = out[i]
		local s = it.score or 0
		if w ~= nil and w[it.kind] ~= nil and not it.urgent then s = s * w[it.kind] end
		if bs == nil or s > bs then best, bs = it, s end
	end
	return best, bs
end
-- Intents whose executor walks without asking the hero layer for a spell (the gank walk to a target out of sight, a
-- rune). A mobile hero puts its travel spell in front of them: a custom intent that casts `fn(ctx, goal, it)`'s
-- order when there is one and otherwise runs the wrapped intent's own executor.
local WRAP = { gank = "roam", rune = "rune" }
function L.WrapTravel(ctx, out, fn, why)
	local best, bs = L.Leading(ctx, out)
	if best == nil or WRAP[best.kind] == nil or best.urgent then return nil end
	if U.isRec(best.target) and best.target.live then return nil end        -- in sight: the fight executor casts spells
	local goal = best.loc or (U.isRec(best.target) and best.target.loc) or nil
	if goal == nil then return nil end
	local o = fn(ctx, goal, best)
	if o == nil then return nil end
	local wrapped = best
	local it = { kind = "custom", score = math.min(0.95, bs + 0.05), src = "hero", ttl = 0.5, modeKind = WRAP[best.kind],
		data = { wrapped = wrapped }, why = (why or "travel") .. " > " .. (wrapped.why or wrapped.kind),
		act = function(c, me)
			local o2 = fn(c, goal, wrapped)
			if o2 ~= nil then
				local r = Cast.Issue(c, o2)
				if r == "cast" or r == "walk" or r == "wait" then return true end
			end
			if wrapped.act ~= nil then return wrapped.act(c, wrapped) end
			local okA, Acts = pcall(require, GetScriptDirectory() .. "/kl/acts")
			if okA and type(Acts) == "table" and Acts[wrapped.kind] ~= nil then return Acts[wrapped.kind](c, wrapped) end
			return false
		end }
	out[#out + 1] = it
	return it
end
-- the creeps (lane and neutral, enemy side) the bot can see within r of loc
function L.CreepsAt(ctx, loc, r)
	local out = {}
	for _, list in ipairs({ ctx.creeps.enemy, ctx.creeps.neutral or {} }) do
		for i = 1, #list do
			local c = list[i]
			if U.valid(c) and U.dist(c:GetLocation(), loc) <= r then out[#out + 1] = c end
		end
	end
	return out
end
-- The bot's physical hit on a unit (low end of its roll, armour from the unit)
function L.HitDmg(ctx, u, mult)
	local dmg = ctx.me.dmg * (mult or 1)
	local ok, var = pcall(ctx.bot.GetBaseDamageVariance, ctx.bot)
	if ok and type(var) == "number" and var > 0 then dmg = dmg - 0.4 * var end
	return Cast.Resist(u, dmg, "physical")
end
-- A rough read of how much magic damage a hero record brings (seen spells are not tracked per school): its
-- level-based nuke guess, more for int heroes
function L.MagicThreat(v)
	if v == nil then return 0 end
	local hd = L.HeroData and L.HeroData[v.name or ""]
	local attr = hd and hd.attr or "str"
	local base = (attr == "int" and 1.4) or (attr == "all" and 1.1) or 0.8
	return base * (80 + 45 * (v.level or 1))
end
do
	local ok, d = pcall(require, GetScriptDirectory() .. "/kl/data/heroes")
	L.HeroData = (ok and type(d) == "table") and d or {}
end

-- ------------------------------------------------------------------------------------------- positions
-- The position (1..5) a hero plays. A team-mate's record carries it (W.allies[pid].pos from U.position, INTERFACES
-- rev 6); a bare handle of our side goes through U.position. An enemy record has none in the real game (the view
-- does not know their lobby roles), so it is read the way a player reads it: the hero (its usual roles in the data:
-- carry against support) and its level against the other enemies this bot has seen (cores out-level supports).
-- GUESS: the weights. Returns nil only for nil.
function L.PosOf(v, ctx)
	if v == nil then return nil end
	if not U.isRec(v) then
		if type(v) == "userdata" or type(v) == "table" then return U.position(v) end
		return nil
	end
	if v.pos ~= nil then return v.pos end
	if rawget(v, "ally") == true then return v.unit ~= nil and U.position(v.unit) or nil end
	local hd = L.HeroData[v.name or ""]
	local r = hd and hd.roles or {}
	local score = (r.carry or 0) - (r.support or 0)
	if ctx ~= nil and ctx.view ~= nil and v.level ~= nil then
		local sum, n = 0, 0
		for _, w in pairs(ctx.view) do
			if w.alive ~= false and w.level ~= nil then sum, n = sum + w.level, n + 1 end
		end
		if n >= 2 then score = score + 0.6 * (v.level - sum / n) end
	end
	if score >= 1.5 then return 1 end
	if score >= 0.5 then return 2 end
	if score > -0.5 then return 3 end
	if score > -1.5 then return 4 end
	return 5
end

-- ------------------------------------------------------------------------------------------- kept across frames
-- INTERFACES rev 3 point 9: anything a hero file keeps in its memory across frames (a Duel target after the blink,
-- the lifted enemy, the charge target, the grasp anchor) is re-checked before it is used. Returns the thing as it is
-- now, or nil when it cannot be used:
--   enemy record -> this bot's view record for that pid now, only when live, alive, with a place and a handle;
--   ally record  -> the ally record now (ctx.allies), alive, with a place and a unit in sight;
--   unit handle  -> the handle while U.seen (there, alive, in sight, with a place).
function L.Fresh(ctx, x)
	if x == nil then return nil end
	if U.isRec(x) then
		if rawget(x, "enemy") == true then
			local v = (ctx.view ~= nil and x.pid ~= nil and ctx.view[x.pid]) or x
			if v.alive and v.live and v.loc ~= nil and v.unit ~= nil then return v end
			return nil
		end
		local a = x
		for _, b in ipairs(ctx.allies or {}) do if b.pid ~= nil and b.pid == x.pid then a = b break end end
		if a.alive and a.loc ~= nil and a.unit ~= nil and U.seen(a.unit) then return a end
		return nil
	end
	if type(x) == "userdata" or type(x) == "table" then
		if U.seen(x) then return x end
	end
	return nil
end
-- Is a kept target known to be gone for good (dead, or a handle that is no more)? Unseen is not gone.
function L.Gone(ctx, x)
	if x == nil then return true end
	if U.isRec(x) then
		local v = x
		if rawget(x, "enemy") == true and ctx.view ~= nil and x.pid ~= nil and ctx.view[x.pid] ~= nil then v = ctx.view[x.pid] end
		return v.alive == false
	end
	if type(x) ~= "userdata" and type(x) ~= "table" then return true end
	if type(x.IsNull) ~= "function" then return true end     -- not a unit handle at all (rev 4: never IsNull on one)
	if U.seen(x) then return false end
	local okN, null = pcall(x.IsNull, x)
	if okN and null then return true end
	local okS, seen = pcall(x.CanBeSeen, x)                 -- nothing else is asked of a handle out of sight
	if not (okS and seen) then return false end
	local okA, alive = pcall(x.IsAlive, x)
	return okA and alive == false
end
-- The record for a handle when there is one (an enemy hero in this bot's view, an ally hero near), else the handle:
-- what to keep across frames, so that L.Fresh can re-read it by pid later.
function L.RecOf(ctx, x)
	if x == nil or U.isRec(x) then return x end
	for _, v in pairs(ctx.view or {}) do if v.unit ~= nil and v.unit == x then return v end end
	for _, a in ipairs(ctx.allies or {}) do if a.unit ~= nil and a.unit == x then return a end end
	return x
end

return L
