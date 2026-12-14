-- KuroLadder builds. What a bot buys and the order it skills in, by how good it is.
--
-- The best bots (skill about 0.85 and up) follow the most common build of the best players for their hero and role
-- (kuro/builds_data.lua, made from real matches by tools/dota_builds). Further down the ladder the build goes wrong
-- in the ways the builds of real players of that rank do, a little more with every step down, never in jumps:
-- Black King Bar skipped or late, the shard skipped, no Magic Wand, an item that does not belong on the hero in
-- place of the right one, the farming item late, the wrong skill maxed first, a late ultimate, the other talent.
-- Supports lower down buy fewer wards and less dust, and everyone carries a Town Portal Scroll less often.
-- Nobody is perfect: at every skill there is a small chance of one slip.
--
-- Decided once per bot per game, when Open Hyper AI loads the hero (J.SetUserHeroInit). No hero or role in the
-- data, an item name the script does not know, a skill order that does not fit the hero as it is in the game:
-- the bot keeps Open Hyper AI's own build. Knob "builds" = 0 turns all of it off.
local M = {}

local okS, S = pcall(require, GetScriptDirectory() .. '/kuro/skill')
if not okS or type(S) ~= 'table' then S = nil end
local okD, D = pcall(require, GetScriptDirectory() .. '/kuro/builds_data')
if not okD or type(D) ~= 'table' or type(D.heroes) ~= 'table' then D = nil end

local function knob(name, default)
	if S ~= nil and type(S.Knob) == 'function' then
		local ok, v = pcall(S.Knob, name, default)
		if ok and type(v) == 'number' then return v end
	end
	return default
end

local function clamp(v, lo, hi) if v < lo then return lo end if v > hi then return hi end return v end

-- the bot's rating and its form today; not its tilt (the build is chosen before anything has happened)
local function baseSkill(bot)
	if S == nil or type(S.MMR) ~= 'function' then return nil end
	local ok, m = pcall(S.MMR, bot)
	if not ok or type(m) ~= 'number' then return nil end
	local s = m / 6000
	if knob('persona', 1) == 1 then
		local okP, p = pcall(S.Persona, bot)
		if okP and type(p) == 'table' and type(p.form) == 'number' then s = s + p.form end
	end
	return clamp(s, 0, 1)
end

local function persona(bot)
	local p = nil
	if S ~= nil and type(S.Persona) == 'function' and knob('persona', 1) == 1 then
		local ok, v = pcall(S.Persona, bot)
		if ok and type(v) == 'table' then p = v end
	end
	local out = {}
	for _, name in ipairs({ 'aggr', 'greed', 'aware', 'team' }) do
		local v = p ~= nil and tonumber(p[name]) or nil
		out[name] = clamp(v or 0.5, 0, 1)
	end
	return out
end

-- a small generator of its own, so one seed fixes the whole build
local function newRng(seed)
	local x = math.floor(tonumber(seed) or 1) % 2147483647
	if x <= 0 then x = x + 2147483646 end
	for _ = 1, 3 do x = (x * 16807) % 2147483647 end
	return function()
		x = (x * 16807) % 2147483647
		return (x - 1) / 2147483646
	end
end

-- A measured value by rank (builds_data.lua "rank": one number per medal, Herald .. Immortal), read at a skill
-- between the medals, so it moves smoothly.
local function rank(name, s, default)
	local R = D ~= nil and D.rank or nil
	if type(R) ~= 'table' or type(R.x) ~= 'table' or type(R[name]) ~= 'table' then return default end
	local xs, ys = R.x, R[name]
	local n = #xs
	if n < 2 or #ys ~= n then return default end
	if s <= xs[1] then return ys[1] end
	if s >= xs[n] then return ys[n] end
	for i = 2, n do
		if s <= xs[i] then
			local f = (s - xs[i - 1]) / (xs[i] - xs[i - 1])
			return ys[i - 1] + (ys[i] - ys[i - 1]) * f
		end
	end
	return ys[n]
end
M.Rank = rank

local function isPart(whole, part)
	local P = D ~= nil and D.parts or nil
	local t = type(P) == 'table' and P[whole] or nil
	return type(t) == 'table' and t[part] == true
end

local function has(list, name)
	for i = 1, #list do if list[i][1] == name then return i end end
	return nil
end

-- is the entry at j built from an earlier entry, or built into a later one? (then it is not swapped for something else:
-- its parts would be left lying around)
local function tied(list, j)
	for m = 1, #list do
		if m < j and isPart(list[j][1], list[m][1]) then return true end
		if m > j and isPart(list[m][1], list[j][1]) then return true end
	end
	return false
end
local NOT_SWAPPED = { item_travel_boots = true, item_travel_boots_2 = true, item_boots = true }

-- move the entry at i later by k real items (shards and the like are not counted), never past an item it is a part of
local function delay(list, i, k)
	local e = list[i]
	local j = i
	while k > 0 and j < #list do
		local nxt = list[j + 1]
		if isPart(nxt[1], e[1]) then break end
		list[j], list[j + 1] = nxt, e
		j = j + 1
		if nxt[2] ~= 'x' then k = k - 1 end
	end
	return j ~= i
end

-- an item that does not belong: one of the things players of the lower ranks buy on heroes it is not for
local function offItem(list, class, rnd)
	local P = D ~= nil and D.pub or nil
	local pool = type(P) == 'table' and P[class] or nil
	if type(pool) ~= 'table' or #pool == 0 then return nil end
	local total, ok = 0, {}
	for _, e in ipairs(pool) do
		if type(e) == 'table' and type(e[1]) == 'string' and type(e[2]) == 'number' and not has(list, e[1]) then
			local clash = false
			for i = 1, #list do
				if isPart(list[i][1], e[1]) or isPart(e[1], list[i][1]) then clash = true break end
			end
			if not clash then ok[#ok + 1] = e total = total + e[2] end
		end
	end
	if total <= 0 then return nil end
	local r = rnd() * total
	for _, e in ipairs(ok) do
		r = r - e[2]
		if r <= 0 then return e[1] end
	end
	return ok[#ok][1]
end

-- The items. E = the entry for this hero and role; s = skill 0..1; p = leanings; returns the list and what went wrong.
local function pickItems(E, pos, s, p, rnd)
	local notes, list = {}, {}
	for _, e in ipairs(E.build) do
		if type(e) == 'table' and type(e[1]) == 'string' then list[#list + 1] = { e[1], type(e[2]) == 'string' and e[2] or 'c' } end
	end
	if #list < 4 then return nil end
	local class = pos >= 4 and 'support' or 'core'

	-- the items good players choose between from game to game: sometimes the other one (not a mistake)
	if type(E.alts) == 'table' and #E.alts > 0 then
		for i = 1, #list do
			if list[i][2] == 's' and rnd() < 0.3 and not tied(list, i) then
				local a = E.alts[1 + math.floor(rnd() * #E.alts) % #E.alts]
				local fits = type(a) == 'string' and not has(list, a)
				if fits then
					for j = 1, #list do
						if j ~= i and (isPart(list[j][1], a) or isPart(a, list[j][1])) then fits = false break end
					end
				end
				if fits then list[i][1] = a end
			end
		end
	end

	-- no Magic Wand (measured by rank)
	local w = has(list, 'item_magic_wand')
	if w ~= nil and rnd() > rank('wand', s, 1) then
		table.remove(list, w)
		notes[#notes + 1] = 'no wand'
	end

	-- Black King Bar and the other defensive items: skipped, or bought one item late (measured by rank);
	-- the bold skip them more, the careful less
	local i = 1
	while i <= #list do
		local e = list[i]
		if e[2] == 'd' and not e.done then
			e.done = true
			local keep = rank(class == 'core' and 'bkb_keep' or 'save_keep', s, 1)
			keep = clamp(1 - (1 - keep) * (0.6 + 0.8 * p.aggr), 0, 1)
			if rnd() > keep then
				table.remove(list, i)
				notes[#notes + 1] = 'skips ' .. e[1]
				i = i - 1
			elseif rnd() < rank('bkb_late', s, 0) then
				if delay(list, i, rnd() < 0.3 and 2 or 1) then notes[#notes + 1] = 'late ' .. e[1] end
			end
		end
		i = i + 1
	end

	-- the shard: skipped or late (measured by rank)
	local sh = has(list, 'item_aghanims_shard')
	if sh ~= nil then
		if rnd() > rank('shard_keep', s, 1) then
			table.remove(list, sh)
			notes[#notes + 1] = 'no shard'
		elseif rnd() < rank('shard_late', s, 0) then
			if delay(list, sh, 1) then notes[#notes + 1] = 'late shard' end
		end
	end

	-- the farming item after the first fighting item instead of before it (a judgment call, see the report)
	for j = 1, #list do
		if list[j][2] == 'f' then
			if rnd() < knob('build_farm_late', 0.45) * (1 - s) * (1.3 - 0.6 * p.greed) then
				if delay(list, j, 1) then notes[#notes + 1] = 'late ' .. list[j + 1][1] end
			end
			break
		end
	end

	-- a greedy core sometimes adds a Hand of Midas: early if it is good, after its first big item if it is not
	if class == 'core' and not has(list, 'item_hand_of_midas') and rnd() < knob('build_midas', 0.25) * math.max(0, p.greed - 0.6) / 0.4 then
		local firstBig, seen = nil, 0
		for j = 1, #list do
			local k = list[j][2]
			if k == 'c' or k == 'd' or k == 'f' or k == 's' then
				seen = seen + 1
				if seen == (rnd() < s and 1 or 2) then firstBig = j break end
			end
		end
		if firstBig ~= nil then
			table.insert(list, firstBig, { 'item_hand_of_midas', 'f' })
			notes[#notes + 1] = 'midas'
		end
	end

	-- an item that does not belong on the hero in place of a right one (measured by rank): never the first core item
	local cores, off = 0, rank(class == 'core' and 'off_core' or 'off_support', s, 0)
	for j = 1, #list do
		local k = list[j][2]
		if k == 'c' or k == 's' or k == 't' then
			cores = cores + 1
			if cores >= 2 and rnd() < off then
				local swapOk = not tied(list, j) and not NOT_SWAPPED[list[j][1]]
				local o = swapOk and offItem(list, class, rnd) or nil
				if o ~= nil then
					notes[#notes + 1] = o .. ' for ' .. list[j][1]
					list[j] = { o, 'o' }
				end
			end
		end
	end

	-- two items in the wrong order
	if rnd() < knob('build_order', 0.5) * (1 - s) then
		local c = {}
		for j = 1, #list - 1 do
			local a, b = list[j], list[j + 1]
			if (a[2] == 'c' or a[2] == 's') and (b[2] == 'c' or b[2] == 's' or b[2] == 'd') and not tied(list, j) and not tied(list, j + 1) then c[#c + 1] = j end
		end
		if #c > 0 then
			local j = c[1 + math.floor(rnd() * #c) % #c]
			list[j], list[j + 1] = list[j + 1], list[j]
			notes[#notes + 1] = list[j][1] .. ' before ' .. list[j + 1][1]
		end
	end

	-- nobody is perfect: at every skill, a small chance of one slip. One item bought an item late, or a questionable
	-- pick in place of a situational or late item: for a good bot one of the hero's rarer real choices, lower down
	-- something that does not belong at all.
	if rnd() < knob('build_slip', 0.12) then
		if rnd() < 0.6 then
			local c = {}
			for j = 2, #list - 1 do
				local k = list[j][2]
				if k == 'c' or k == 'd' or k == 's' then c[#c + 1] = j end
			end
			if #c > 0 then
				local j = c[1 + math.floor(rnd() * #c) % #c]
				local name = list[j][1]
				if delay(list, j, 1) then notes[#notes + 1] = 'slip: late ' .. name end
			end
		else
			local c = {}
			for j = 3, #list do
				local k = list[j][2]
				if k == 's' or k == 't' then c[#c + 1] = j end
			end
			if #c > 0 then
				local j = c[1 + math.floor(rnd() * #c) % #c]
				local swapOk = not tied(list, j) and not NOT_SWAPPED[list[j][1]]
				local o = nil
				if swapOk and type(E.alts) == 'table' and #E.alts > 0 and s >= 0.6 then
					local a = E.alts[1 + math.floor(rnd() * #E.alts) % #E.alts]
					if type(a) == 'string' and not has(list, a) then
						o = a
						for m = 1, #list do
							if isPart(list[m][1], a) or isPart(a, list[m][1]) then o = nil break end
						end
					end
				elseif swapOk and s < 0.6 then
					o = offItem(list, class, rnd)
				end
				if o ~= nil then
					notes[#notes + 1] = 'slip: ' .. o .. ' for ' .. list[j][1]
					list[j] = { o, 'o' }
				end
			end
		end
	end

	-- put together, leaving out anything the script has no name for
	local known = D.items
	local buy = {}
	if type(E.start) == 'table' then
		for _, n in ipairs(E.start) do
			if type(n) == 'string' and type(known) == 'table' and known[n] == true then buy[#buy + 1] = n end
		end
	end
	local real = 0
	for _, e in ipairs(list) do
		if type(known) == 'table' and known[e[1]] == true then
			buy[#buy + 1] = e[1]
			real = real + 1
		end
	end
	if real < 4 then return nil end
	return buy, notes
end

-- Is this a skill order the game allows? order = the fifteen ability points in the order taken (names), ult = the
-- ultimate. Point k is spent at hero level LV[k]; level j of a basic ability needs hero level 2j-1, of the ultimate 6j.
local LV = { 1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 13, 14, 16, 18 }
-- (A few ultimates open earlier: Meepo's Divided We Stand at 3 / 10 / 17. A row may also carry its own `ultLv`.)
local ULT_LV = { meepo_divided_we_stand = { 3, 10, 17 } }
M.ULT_LV = ULT_LV
local function validOrder(order, ult, ultLv)
	if #order ~= 15 then return false end
	ultLv = (type(ultLv) == 'table' and ultLv) or ULT_LV[ult] or { 6, 12, 18 }
	local have = {}
	for k = 1, 15 do
		local n = order[k]
		local j = (have[n] or 0) + 1
		have[n] = j
		if n == ult then
			if j > 3 or LV[k] < (ultLv[j] or 6 * j) then return false end
		else
			if j > 4 or LV[k] < 2 * j - 1 then return false end
		end
	end
	return true
end
M.ValidOrder = validOrder

local function copy(t) local o = {} for i = 1, #t do o[i] = t[i] end return o end

-- The data's skill order as fifteen ability names: E.ab = the four abilities (the ultimate last), E.order = fifteen
-- digits 1..4 naming them. Nothing when it is missing or not an order the game allows.
function M.Order(E)
	if type(E) ~= 'table' or type(E.ab) ~= 'table' or #E.ab ~= 4 or type(E.order) ~= 'string' or #E.order ~= 15 or E.ab[4] ~= E.ult then return nil end
	local out = {}
	for k = 1, 15 do
		local n = E.ab[tonumber(string.sub(E.order, k, k)) or 0]
		if type(n) ~= 'string' then return nil end
		out[k] = n
	end
	if not validOrder(out, E.ult, E.ultLv) then return nil end
	return out
end

-- The skill order and talents. Returns the order (names), the talent per tier (nil = Open Hyper AI's own choice)
-- and what went wrong.
local function pickSkills(E, s, rnd)
	local notes = {}
	local order, ult = nil, E.ult
	local top = M.Order(E)
	if top ~= nil then
		order = top
		-- maxes the wrong skill first: the two skills it maxes first change places
		if rnd() < rank('skill_wrong_max', s, 0) then
			local count, first, second = {}, nil, nil
			for k = 1, 15 do
				local n = order[k]
				if n ~= ult then
					count[n] = (count[n] or 0) + 1
					if count[n] == 4 then
						if first == nil then first = n elseif second == nil then second = n end
					end
				end
			end
			if first ~= nil and second ~= nil then
				local t = copy(order)
				for k = 1, 15 do
					if t[k] == first then t[k] = second elseif t[k] == second then t[k] = first end
				end
				if validOrder(t, ult) then order = t notes[#notes + 1] = 'maxes ' .. second .. ' first' end
			end
		end
		-- a point or two out of order
		if rnd() < rank('skill_swap', s, 0) then
			for _ = 1, 8 do                                             -- a few tries: not every swap is allowed by the game
				local k = 2 + math.floor(rnd() * 9) % 9                 -- between the points taken at levels 2 .. 11
				local t = copy(order)
				t[k], t[k + 1] = t[k + 1], t[k]
				if t[k] ~= t[k + 1] and t[k] ~= ult and t[k + 1] ~= ult and validOrder(t, ult) then
					order = t
					notes[#notes + 1] = 'skill points swapped at ' .. k
					break
				end
			end
		end
		-- the ultimate a level late
		if rnd() < rank('skill_late_ult', s, 0) then
			for k = 1, 14 do
				if order[k] == ult then
					local t = copy(order)
					t[k], t[k + 1] = t[k + 1], t[k]
					if t[k] ~= ult and validOrder(t, ult) then order = t notes[#notes + 1] = 'ultimate a level late' end
					break
				end
			end
		end
	end
	local talents = nil
	if type(E.talents) == 'table' then
		talents = {}
		for tier = 1, 4 do
			local n = E.talents[tier]
			if type(n) == 'string' then
				talents[tier] = { name = n, other = false }
				if rnd() < rank('talent_other', s, 0) then
					talents[tier].other = true
					notes[#notes + 1] = 'other talent at tier ' .. tier
				end
			end
		end
	end
	return order, talents, notes
end

-- Everything that does not need the game: the build for a hero in a role at a skill. Used by Apply and by the tests.
function M.Pick(hero, pos, s, p, seed)
	if D == nil then return nil end
	local H = D.heroes[hero]
	if type(H) ~= 'table' then return nil end
	local E = H[pos]
	if type(E) ~= 'table' or type(E.build) ~= 'table' then return nil end
	p = type(p) == 'table' and p or {}
	local pp = {}
	for _, name in ipairs({ 'aggr', 'greed', 'aware', 'team' }) do pp[name] = clamp(tonumber(p[name]) or 0.5, 0, 1) end
	s = clamp(tonumber(s) or 0.5, 0, 1)
	local rnd = newRng((tonumber(seed) or 1) + pos * 7919)
	local buy, notes = pickItems(E, pos, s, pp, rnd)
	if buy == nil then return nil end
	local order, talents, snotes = pickSkills(E, s, newRng((tonumber(seed) or 1) * 3 + pos * 104729))
	local sell = {}
	if type(E.sell) == 'table' and #E.sell % 2 == 0 then
		for _, n in ipairs(E.sell) do
			if type(n) ~= 'string' or D.items[n] ~= true then sell = {} break end
			sell[#sell + 1] = n
		end
	end
	for _, n in ipairs(snotes or {}) do notes[#notes + 1] = n end
	return { buy = buy, sell = sell, skills = order, talents = talents, notes = notes, n = E.n, src = E.src }
end

local function countOf(list)
	local c = {}
	for _, v in ipairs(list) do c[v] = (c[v] or 0) + 1 end
	return c
end

-- The data's skill order (names) as Open Hyper AI's numbers for this hero as it is in the game right now. Only when
-- every name is one of the hero's abilities and the result spends exactly the points Open Hyper AI's own order does.
local function abilityNumbers(order, names, base)
	if type(order) ~= 'table' or type(names) ~= 'table' or type(base) ~= 'table' or #order ~= #base then return nil end
	local idx = {}
	for i, n in pairs(names) do
		if type(n) == 'string' and n ~= 'generic_hidden' and idx[n] == nil then idx[n] = i end
	end
	local out = {}
	for k = 1, #order do
		local i = idx[order[k]]
		if i == nil then return nil end
		out[k] = i
	end
	local a, b = countOf(out), countOf(base)
	for k, v in pairs(a) do if b[k] ~= v then return nil end end
	for k, v in pairs(b) do if a[k] ~= v then return nil end end
	return out
end

-- Talents: Open Hyper AI's list is the four it takes (one of 1/2, 3/4, 5/6, 7/8), then the other four.
-- talents[tier] = { name = the talent the data names, other = true when this bot takes the other one of the pair }.
local function talentNumbers(talents, names, base)
	if type(talents) ~= 'table' or type(names) ~= 'table' or type(base) ~= 'table' or #base ~= 8 or #names ~= 8 then return nil end
	local seen = {}
	for i = 1, 8 do
		local v = base[i]
		if type(v) ~= 'number' or v < 1 or v > 8 or v ~= math.floor(v) or seen[v] then return nil end
		seen[v] = true
	end
	local out = {}
	for tier = 1, 4 do
		local lo, hi = tier * 2 - 1, tier * 2
		local pick = base[tier]
		if pick ~= lo and pick ~= hi then return nil end
		local T = talents[tier]
		if type(T) == 'table' and type(T.name) == 'string' then
			local found = nil
			if names[lo] == T.name then found = lo elseif names[hi] == T.name then found = hi end
			if found ~= nil then
				if T.other then pick = (found == lo) and hi or lo else pick = found end
			end
		end
		out[tier] = pick
		out[4 + tier] = (pick == lo) and hi or lo
	end
	return out
end

local function apply(bot, nAbility, nTalent, sBuy, sSell, J)
	if D == nil or S == nil or knob('builds', 1) ~= 1 then return nil end
	if type(sBuy) ~= 'table' or type(J) ~= 'table' then return nil end
	if type(sBuy[1]) == 'string' and string.find(sBuy[1], 'PvN_', 1, true) then return nil end       -- a special game mode: not ours
	local s = baseSkill(bot)
	if s == nil then return nil end
	local hero = bot:GetUnitName()
	local pos = tonumber(J.GetPosition(bot))
	if pos == nil or pos < 1 or pos > 5 then return nil end
	bot.kuroBuilds = bot.kuroBuilds or {}
	local c = bot.kuroBuilds[pos]
	if c == false then return nil end
	if c == nil then
		if bot.kuroBuildSeed == nil then bot.kuroBuildSeed = RandomInt(1, 2000000000) end
		local r = M.Pick(hero, pos, s, persona(bot), bot.kuroBuildSeed)
		if r == nil then
			bot.kuroBuilds[pos] = false
			return nil
		end
		c = { buy = r.buy, notes = r.notes }
		c.sell = {}
		if type(sSell) == 'table' then
			for _, n in ipairs(sSell) do c.sell[#c.sell + 1] = n end
		end
		for _, n in ipairs(r.sell) do c.sell[#c.sell + 1] = n end
		if r.skills ~= nil and type(nAbility) == 'table' then
			local okN, names = pcall(J.Skill.GetAbilityList, bot)
			if okN then c.ability = abilityNumbers(r.skills, names, nAbility) end
		end
		if r.talents ~= nil and type(nTalent) == 'table' then
			local okT, names = pcall(J.Skill.GetTalentList, bot)
			if okT then c.talent = talentNumbers(r.talents, names, nTalent) end
		end
		bot.kuroBuilds[pos] = c
		bot.kuroBuildNote = table.concat(c.notes or {}, '; ')
	end
	return c.ability or nAbility, c.talent or nTalent, c.buy, c.sell
end

-- From J.SetUserHeroInit (see setup.py). Returns nothing when the bot keeps Open Hyper AI's own build.
function M.Apply(bot, nAbility, nTalent, sBuy, sSell, J)
	local ok, a, t, b, s = pcall(apply, bot, nAbility, nTalent, sBuy, sSell, J)
	if ok and type(a) == 'table' and type(t) == 'table' and type(b) == 'table' and type(s) == 'table' and #b >= 4 then return a, t, b, s end
	return nil
end

-- Town Portal Scrolls, wards and dust (item_purchase_generic.lua asks before it buys one). A player lower down the
-- ladder goes without for stretches: each stretch of the game (two and a half minutes) is one in which this bot
-- thinks of buying the thing, or one in which it does not. How many, by rank, is measured; a support that does
-- not play for the team buys fewer wards still.
local SALT = { tp = 11, obs = 23, sentry = 37, dust = 51 }
local function allow(bot, kind)
	if D == nil or S == nil or knob('builds', 1) ~= 1 or SALT[kind] == nil then return true end
	local s = bot.kuroBuildS
	if s == nil then
		s = baseSkill(bot)
		if s == nil then return true end
		bot.kuroBuildS = s
	end
	local pos = tonumber(bot.assignedRole) or 1
	local name = kind
	if kind == 'tp' then name = pos >= 4 and 'tp_support' or 'tp_core' end
	local share = rank(name, s, 1)
	if kind ~= 'tp' then
		local p = persona(bot)
		share = share * (0.8 + 0.4 * p.team)
	end
	if share >= 1 then return true end
	local idx = math.floor(DotaTime() / knob('build_window', 150))
	local x = ((idx + 11) * (bot:GetPlayerID() + 7) * 48271 + SALT[kind] * 69621) % 2147483647
	x = (x * 16807) % 2147483647
	return (x % 10007) / 10007 < share
end
function M.Allow(bot, kind)
	local ok, v = pcall(allow, bot, kind)
	if ok and v == false then return false end
	return true
end

return M
