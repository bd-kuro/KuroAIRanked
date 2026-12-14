-- Test stand-in for the core's kl/fight.lua: KillChance reads the test's number on the enemy record (v.kc).
local M = {}
function M.KillChance(ctx, v) return v.kc or 0 end
function M.Save(ctx) return nil end
return M
