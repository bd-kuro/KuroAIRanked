-- Test stand-in for the core's kl/world.lua view functions the roles use.
local U = require(GetScriptDirectory() .. "/kl/util")
local M = {}
function M.Enemies(ctx)
	local out = {}
	for _, v in pairs(ctx.view or {}) do if v.alive then out[#out + 1] = v end end
	return out
end
function M.Enemy(ctx, pid) return (ctx.view or {})[pid] end
function M.MaybeNear(ctx, loc, radius)
	local out = {}
	for _, v in pairs(ctx.view or {}) do
		if v.alive and v.loc ~= nil then
			local d = U.dist(v.loc, loc)
			if v.live then
				if d <= radius then out[#out + 1] = { v, 1 } end
			elseif d <= radius + (v.guessR or 0) then
				out[#out + 1] = { v, v.p or 0.5 }
			end
		end
	end
	return out
end
function M.CanSee(ctx, loc) return IsLocationVisible(loc) end
return M
