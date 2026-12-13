-- KuroLadder engine: the hero layer's loader. A hero module (kl/heroes/<short>.lua) says what its spells are for,
-- its combos, and any hand-written logic; heroes without one are played from the data tables by heroes/generic.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Generic = require(GetScriptDirectory() .. "/kl/heroes/generic")
local M = {}
local cache = {}

function M.Load(name)
	local e = cache[name]
	if e ~= nil then return e.mod, e.own, e.err end
	local ok, mod = pcall(require, GetScriptDirectory() .. "/kl/heroes/" .. U.short(name))
	local own = ok and type(mod) == "table"
	local err = (not ok) and tostring(mod) or nil
	if not own then mod = { name = name } end
	mod.name = mod.name or name
	cache[name] = { mod = mod, own = own, err = err }
	M.lastError = err or M.lastError
	return mod, own, err
end
-- Does this hero have its own module? (The default rule for which bots run the engine.)
function M.Has(name)
	local _, own = M.Load(name)
	return own
end

-- The spell order for this frame: the hero's own Think, then a combo that is ready, then the generic rules.
function M.Think(ctx, sit)
	local H = ctx.hero
	if H.Think ~= nil then
		local o = H.Think(ctx, sit)
		if o ~= nil then return o end
	end
	local F = ctx.fight
	if H.combos ~= nil and sit == "fight" and Generic.LiveRec(F.target) and F.shouldFight and ctx.mem.combo == nil then
		local v = F.target
		local d = U.dist(ctx.me.loc, v.loc)
		for _, combo in ipairs(H.combos) do
			if d <= (combo.range or 800) and Cast.ComboReady(ctx, combo) and (combo.when == nil or combo.when(ctx, v)) then
				Cast.StartCombo(ctx, combo, v)
				if U.knob("kl_trace_cast", 0) == 1 then U.note(ctx.bot, "KLC combo " .. (combo.name or "?")) end
				return nil
			end
		end
	end
	return Generic.Think(ctx, sit)
end

-- The skill order for this bot ({ [hero level] = name }): the module's H.SkillOrder(ctx), else builds_data / the data
-- tables (heroes/generic.lua section 4). Cached per bot.
function M.SkillOrder(ctx)
	local m = ctx.mem
	if m.skillOrder ~= nil then return m.skillOrder end
	local H = ctx.hero
	local o
	if H ~= nil and type(H.SkillOrder) == "function" then
		local ok, r = pcall(H.SkillOrder, ctx)
		if ok and type(r) == "table" then o = r end
	end
	o = o or Generic.SkillOrder(ctx.name, ctx.pos)
	m.skillOrder = o
	return o
end
-- The ability to level now (nil = none). For the level-up hook (AbilityLevelUpThink) once the engine owns it.
function M.NextSkill(ctx) return Generic.NextSkill(ctx, M.SkillOrder(ctx)) end
-- The item build ({ start, build, src }): the module's H.ItemBuild(ctx), else builds_data / a default by attribute.
function M.Build(ctx)
	local H = ctx.hero
	if H ~= nil and type(H.ItemBuild) == "function" then
		local ok, r = pcall(H.ItemBuild, ctx)
		if ok and type(r) == "table" and type(r.build) == "table" then return r end
	end
	return Generic.Build(ctx.name, ctx.pos)
end

return M
