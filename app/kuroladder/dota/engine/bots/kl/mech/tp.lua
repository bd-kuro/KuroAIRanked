-- KuroLadder engine: Town Portal Scroll. The engine uses it for what it owns (back to its lane, to a fight or a
-- tower its intent sends it to); while the bot is on one of the old base's modes, the old base's own rule runs.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local M = {}

M.NAMES = { "item_tpscroll", "item_travel_boots", "item_travel_boots_2" }

function M.Ready(ctx)
	for _, n in ipairs(M.NAMES) do
		if Cast.Ready(ctx, n) ~= nil then return n end
	end
	return nil
end

-- Is it safe to stand still for three seconds here?
function M.SafeToChannel(ctx)
	for _, v in ipairs(ctx.foes) do
		if v.live and v.loc and U.dist(v.loc, ctx.me.loc) < (v.range or 150) + 900 then return false end
	end
	return ctx.me.lastHitByHero > 3
end

-- Teleport to (the building nearest) loc. Returns the Cast.Issue result.
function M.Use(ctx, loc, why)
	local name = M.Ready(ctx)
	if name == nil or loc == nil then return nil end
	if U.dist(ctx.me.loc, loc) < U.knob("kl_tp_min", 3500) then return nil end
	if not M.SafeToChannel(ctx) then return nil end
	local res = Cast.Issue(ctx, { ability = name, on = "point", loc = loc, why = "tp " .. (why or ""), hold = 3.1, walk = false, instant = true })
	if res == "cast" then
		ctx.stats.tps = ctx.stats.tps + 1
		ctx.mem.casting.channel = true
		U.note(ctx.bot, "KLT tp " .. (why or ""))
	end
	return res
end

return M
