-- KuroLadder engine: the team brain's baseline. The team's plans (objective, pushes, Roshan, high ground, close-out,
-- the person's orders, the smurf rule) are still made by kuro/skill.lua and reach an engine bot through the old
-- base's mode desires, which brain.lua offers as "base" intents. The team engineer replaces this file with rules
-- on the blackboard and the fight read (INTERFACES.md section 7.3).
local T = {}
function T.Update(W) end
function T.Assign(ctx, out) end
function T.Plan() return nil end
function T.Stance(ctx, F) return nil end
function T.Buyback(ctx) return false end
function T.Order(pid, text) end
return T
