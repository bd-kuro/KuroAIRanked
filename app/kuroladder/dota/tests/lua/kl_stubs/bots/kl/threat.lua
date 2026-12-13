-- TEST FALLBACK ONLY: the shape of core's kl/threat.lua for the roles_core tests until the core's file is on this
-- branch. Depth is core's formula.
local U = require(GetScriptDirectory() .. "/kl/util")
local M = {}
M.TOWER_RANGE = 700
function M.Tower(ctx, tower, loc) return 0 end
function M.At(ctx, loc) return 0 end
function M.Depth(ctx, loc)
	local a, b = ctx.base, ctx.enemyBase
	if a == nil or b == nil then return 0.5 end
	local dx, dy = b.x - a.x, b.y - a.y
	local l2 = dx * dx + dy * dy
	if l2 < 1 then return 0.5 end
	return U.clamp(((loc.x - a.x) * dx + (loc.y - a.y) * dy) / l2, 0, 1)
end
return M
