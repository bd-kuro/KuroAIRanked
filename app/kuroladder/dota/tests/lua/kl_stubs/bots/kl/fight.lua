-- TEST FALLBACK ONLY: the shape of core's kl/fight.lua (INTERFACES.md section 4), for the roles_core tests until the
-- core's file is on this branch. The tests patch Read / Power where a rule depends on them; Odds is core's formula.
local U = require(GetScriptDirectory() .. "/kl/util")
local M = {}
local max, min, log = math.max, math.min, math.log

local function armorMult(a) return 1 - 0.06 * a / (1 + 0.06 * math.abs(a)) end

function M.Power(ctx, rec)
	local p = {}
	if rec.enemy then
		local hp = rec.hp or (500 + 90 * (rec.level or 1))
		p.ehp = hp * (0.55 / armorMult(rec.armor or 3) + 0.45 / (1 - min(0.9, rec.magicRes or 0.25)))
		p.dps = (rec.dmg or 60) / max(0.3, rec.aps or 1.5)
		p.burst, p.lock = 120 + 40 * (rec.level or 1), 1
		return p
	end
	if rec == ctx then
		p.ehp = (ctx.me.hp or 600) * 1.4
		p.dps = (ctx.me.dmg or 60) / max(0.3, ctx.me.aps or 1.5)
		p.burst, p.lock = 150 + 40 * (ctx.me.level or 1), 1
		return p
	end
	p.ehp = (rec.hp or 600) * 1.4
	p.dps = 50
	p.burst, p.lock = 100 + 30 * (rec.level or 1), 0.8
	return p
end

local HORIZON = 5
function M.Odds(us, them)
	local dUs = us.dps + us.burst / HORIZON
	local dThem = them.dps + them.burst / HORIZON
	if us.n > 0 then dUs = dUs * (1 - min(0.6, them.lock / (us.n * HORIZON))) end
	if them.n > 0 then dThem = dThem * (1 - min(0.6, us.lock / (them.n * HORIZON))) end
	dUs = dUs + (us.tower or 0)
	dThem = dThem + (them.tower or 0)
	if them.hp <= 0 or dThem <= 0 then return 0.97, 5 end
	if us.hp <= 0 or dUs <= 0 then return 0.03, -5 end
	local lo = U.knob("kl_fight_k", 1.5) * log((us.hp * dUs) / (them.hp * dThem))
	return U.sigmoid(lo), lo
end

function M.Read(ctx, center, radius)
	return { us = { n = 1, hp = 1000, dps = 50, burst = 100, lock = 0, tower = 0, heroes = {} },
		them = { n = 0, hp = 0, dps = 0, burst = 0, lock = 0, tower = 0, heroes = {} }, odds = 1, oddsTrue = 1, ttk = {} }
end

function M.KillChance(ctx, v) return 0 end

return M
