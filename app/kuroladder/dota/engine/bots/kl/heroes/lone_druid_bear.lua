-- Spirit Bear (heroes_d), for the case where the game runs the bear as its own bot (GetBot() == the bear, unit name
-- npc_dota_hero_lone_druid_bear; the old base worked that way). ctx here is the BEAR's own ctx. The judgment is the
-- same as lone_druid.lua's H.Bear (see there): hit the focus, root it through Entangle's marks, Fetch, Roar off the
-- Druid, Return when lost or low, and never leave the leash (1100 from the Druid without scepter: past it the bear
-- cannot attack).
-- GUESSES: the bear's rating is its Druid's (the lineup has no seat for it; the core must give it the Druid's
-- profile); Return / Roar / Fetch names from the 7.42a data (lone_druid_spirit_bear_return, lone_druid_savage_roar_bear,
-- lone_druid_spirit_bear_fetch). Items are the core's (the bear carries the build's items).
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_lone_druid_bear"

local B_RETURN, B_ROAR, B_FETCH = "lone_druid_spirit_bear_return", "lone_druid_savage_roar_bear", "lone_druid_spirit_bear_fetch"
H.spells = { [B_RETURN] = { manual = true }, [B_ROAR] = { manual = true }, [B_FETCH] = { manual = true } }
local LEASH = 1100

-- the Druid (handle) of this bear
function H.Druid(ctx)
	local ok, list = pcall(GetUnitList, UNIT_LIST_ALLIED_HEROES)
	if not ok or type(list) ~= "table" then return nil end
	for _, u in ipairs(list) do
		if U.valid(u) and u:GetUnitName() == "npc_dota_hero_lone_druid" and u:GetPlayerID() == ctx.pid then return u end
	end
	return nil
end
local function leash(ctx)
	if L.Scepter(ctx) then return 1e9 end
	return LEASH
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local druid = H.Druid(ctx)
	local dloc = druid and druid:GetLocation() or nil
	-- 1. Return: lost (far past the leash) or low among enemies, nobody right on it to cancel the channel
	if Cast.Ready(ctx, B_RETURN) and dloc ~= nil and #L.Foes(ctx, 250) == 0 then
		local d = U.dist(me.loc, dloc)
		if (d > leash(ctx) + 600 and sit ~= "fight") or (me.hpPct < 0.25 and #L.Foes(ctx, 700) > 0) then
			return L.O(B_RETURN, "self", "bear return", 0.88)
		end
	end
	local foes = L.Foes(ctx, 900)
	if #foes == 0 then return nil end
	-- 2. Roar: heroes on the Druid while he is low, or on the low bear
	if Cast.Ready(ctx, B_ROAR) then
		local dl = druid and druid:GetHealth() / math.max(1, druid:GetMaxHealth()) or 1
		local onDruid = dloc ~= nil and #L.Foes(ctx, 330, dloc) > 0 and U.dist(me.loc, dloc) < 300 and dl < 0.5
		if onDruid or (#L.Foes(ctx, 330) >= 1 and me.hpPct < 0.3) then return L.O(B_ROAR, "self", "bear roar", 0.86, { instant = true }) end
	end
	-- 3. Fetch the focus next to it (inside the leash)
	if (sit == "fight" or sit == "gank") and Cast.Ready(ctx, B_FETCH) then
		local v = F.target
		if v ~= nil and v.unit ~= nil and not L.Immune(v) and L.Dist(ctx, v) <= 250 and (dloc == nil or U.dist(v.loc, dloc) <= leash(ctx)) then
			return L.O(B_FETCH, "target", "bear fetch", 0.8, { target = v.unit })
		end
	end
	return nil
end

-- Stay on the leash: a walk back toward the Druid when it has drifted past it (the core's intents do not know it).
function H.Propose(ctx, out)
	local druid = H.Druid(ctx)
	if druid == nil then return end
	local dloc = druid:GetLocation()
	local d = U.dist(ctx.me.loc, dloc)
	if d <= leash(ctx) - 150 then return end
	if not L.Knows(ctx, "bearleash", 0.2) and d < leash(ctx) + 800 then return end
	local to = U.toward(dloc, ctx.me.loc, 300)
	out[#out + 1] = { kind = "custom", score = 0.8, src = "hero", ttl = 1.0, why = "bear leash", modeKind = "roam",
		act = function(c) return c.act.move(to, "bear leash") end }
end

return H
