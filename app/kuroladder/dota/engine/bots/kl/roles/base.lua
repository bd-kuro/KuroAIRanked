-- KuroLadder engine: the baseline role, used for any position until kl/roles/pos<N>.lua exists (and for any function
-- such a file leaves out). It lanes by position and leaves the rest of the map to the old base's modes, which the
-- brain offers as intents (see brain.lua, "base").
local U = require(GetScriptDirectory() .. "/kl/util")
local R = {}

function R.Propose(ctx, out) end

function R.Lane(ctx)
	local pos = ctx.pos
	local plan = { posture = "farm", lastHit = 1, deny = 0.8, harass = 0.25, equilibrium = "hold", standOff = 0 }
	if pos == 2 then plan.posture, plan.harass = "trade", 0.35
	elseif pos == 3 then plan.posture, plan.harass = "trade", 0.4
	elseif pos >= 4 then
		plan.posture, plan.harass, plan.deny = "trade", 0.6, 1
		-- a support leaves the last hits to the core it lanes with
		for _, a in ipairs(ctx.allies) do
			if a.alive and (a.pos or 9) <= 3 and U.dist(a.loc, ctx.me.loc) < 1400 then
				plan.lastHit, plan.protect = 0, a.pid
				break
			end
		end
	end
	plan.harass = plan.harass * (0.6 + 0.8 * (ctx.P.aggr or 0.5))
	return plan
end

function R.FarmRoute(ctx) return nil end
function R.Weights(ctx) return nil end

function R.Stance(ctx, F)
	local me = ctx.me
	if me.melee then return { line = "front", first = (ctx.pos == 3) and "init" or "follow" } end
	if ctx.pos >= 4 then return { line = "back", first = "save" } end
	return { line = "mid", first = "damage" }
end

return R
