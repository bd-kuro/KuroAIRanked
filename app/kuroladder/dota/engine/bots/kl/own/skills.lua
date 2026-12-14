-- KuroLadder engine, full takeover: spending skill points. The order comes from kuro/builds.lua (real builds, worse
-- the lower the rating); a hero without one levels its ultimate when it can and otherwise its spells in turn.
local U = require(GetScriptDirectory() .. "/kl/util")
local M = {}

local function build(ctx)
	local m = ctx.mem
	if m.build ~= nil then return m.build or nil end
	m.build = false
	local ok, B = pcall(require, GetScriptDirectory() .. "/kuro/builds")
	if ok and type(B) == "table" and B.Pick then
		local okP, r = pcall(B.Pick, ctx.name, ctx.pos, ctx.P.s, ctx.P.persona, U.hash(ctx.name .. tostring(ctx.pid)))
		if okP and type(r) == "table" then
			m.build = r
			-- a build without a skill order the game allows (bad data): written down once per bot, and the hero
			-- layer's order is used instead (Invoker has none on purpose: three orbs, no ultimate)
			if type(r.skills) ~= "table" and ctx.name ~= "npc_dota_hero_invoker" then
				U.note(ctx.bot, "KLK build " .. U.short(ctx.name) .. " no skill order")
			end
		end
	end
	return m.build or nil
end
M.Build = build

local function canLevel(ab)
	if ab == nil then return false end
	local ok, v = pcall(ab.CanAbilityBeUpgraded, ab)
	return ok and v == true
end

-- One skill point per call (the game takes one order at a time). Returns the ability's name or nil.
function M.Think(ctx)
	local bot = ctx.bot
	local okP, pts = pcall(bot.GetAbilityPoints, bot)
	if not okP or type(pts) ~= "number" or pts <= 0 then return nil end
	if not U.every(ctx.mem, "skillup", 0.5) then return nil end
	local b = build(ctx)
	local pick = nil
	if b ~= nil and type(b.skills) == "table" then
		local want = {}
		for _, name in ipairs(b.skills) do
			want[name] = (want[name] or 0) + 1
			local ab = bot:GetAbilityByName(name)
			if ab == nil then
				-- a name the hero does not have (renamed in a patch, or a facet's spell): written down once, and the
				-- build goes on with its next valid spell
				local m = ctx.mem
				m.skillUnknown = m.skillUnknown or {}
				if not m.skillUnknown[name] then
					m.skillUnknown[name] = true
					U.note(bot, "KLK unknown spell " .. tostring(name))
				end
			elseif ab:GetLevel() < want[name] and canLevel(ab) then pick = name break end
		end
	end
	if pick == nil and (b == nil or type(b.skills) ~= "table") then
		-- no ladder build: the hero layer's order (heroes/generic.lua NextSkill), when that branch is merged
		local okH, H = pcall(require, GetScriptDirectory() .. "/kl/heroes/init")
		if okH and type(H) == "table" and type(H.NextSkill) == "function" then
			local okN, name = pcall(H.NextSkill, ctx)
			if okN and type(name) == "string" then pick = name end
		end
	end
	if pick == nil then
		-- talents: the build's choice when it names one that can be taken now, else the first that can
		local named = {}
		if b ~= nil and type(b.talents) == "table" then
			for _, v in pairs(b.talents) do
				if type(v) == "string" then named[v] = true
				elseif type(v) == "table" then for _, n in pairs(v) do if type(n) == "string" then named[n] = true end end end
			end
		end
		local firstTalent, firstSpell
		for slot = 0, 23 do
			local ab = bot:GetAbilityInSlot(slot)
			if ab ~= nil and canLevel(ab) then
				local name = ab:GetName()
				if ab:IsTalent() then
					if named[name] then pick = name break end
					firstTalent = firstTalent or name
				elseif not ab:IsHidden() then
					if ab:IsUltimate() then firstSpell = name elseif firstSpell == nil then firstSpell = name end
				end
			end
		end
		pick = pick or firstSpell or firstTalent
	end
	if pick == nil then return nil end
	bot:ActionImmediate_LevelAbility(pick)
	ctx.stats.skillups = (ctx.stats.skillups or 0) + 1
	return pick
end

return M
