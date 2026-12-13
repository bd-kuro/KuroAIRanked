-- Naga Siren (heroes_d). Positions: 1 (sometimes 4).
--
-- Mirror Image (no target, 0.4 s cast, 40-25 s): 3 illusions for 26 s (25-40% damage, take 350%) after 0.5 s of
--   invulnerability. Strong use: farming (images clear other camps / waves), pushing, the fight, and the DODGE of a
--   stun or nuke in flight (the 0.5 s invulnerable). Weak use: casting images into the enemy creep wave in lane,
--   never sending them anywhere.
-- Ensnare (unit 500-575, 21-12 s): roots 2.75-5 s (no blinks, no moves). Strong use: on the runner, on a blinker /
--   a hero with a mobility spell, as the start of the kill; Reel In after. Weak use: on a hero already stunned.
-- Rip Tide (passive): her hits (and the images') take armour around.
-- Reel In (no target, 1600): pulls the heroes she ensnared toward her. Strong use: drag the netted hero into her team
--   / away from his. Weak use: pulling him into a tower of theirs.
-- Song of the Siren (ult, 0.? s cast, 900-1400): every enemy in range sleeps 7 s (no damage wakes them; she cannot
--   act during it but the song can be cancelled). Strong use: the SAVE when a fight turns (team out), stopping a
--   dive on high ground, or a setup: song, team in place, cancel and stun. Weak use: singing then letting the team
--   hit sleepers that do not take damage, singing late (allies dead).
-- Combos: Mirror Image -> Ensnare -> Reel In -> hits; Song to save / to reset a fight.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local D = require(GetScriptDirectory() .. "/kl/heroes/lib/hlib_heroes_d")
local H = {}
H.name = "npc_dota_hero_naga_siren"

local IMAGE, NET, REEL, SONG, CANCEL = "naga_siren_mirror_image", "naga_siren_ensnare", "naga_siren_reel_in", "naga_siren_song_of_the_siren",
	"naga_siren_song_of_the_siren_cancel"
H.spells = { [IMAGE] = { manual = true }, [NET] = { manual = true }, [REEL] = { manual = true }, [SONG] = { manual = true },
	[CANCEL] = { manual = true } }
H.items = { bkb = { minHeroes = 2 }, item_manta = { mode = "dodge" } }

local function songR(ctx)
	local r = Cast.Radius(ctx, SONG)
	return r > 0 and r or 900
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local t = GameTime()
	local lc = ctx.mem.lastCast
	if lc ~= nil and lc.name == SONG and lc.at ~= hm.songSeen then hm.songSeen, hm.songAt = lc.at, lc.at end
	if lc ~= nil and lc.name == NET and lc.at ~= hm.netSeen then
		hm.netSeen = lc.at
		local c = ctx.mem.casting
		hm.netPid, hm.netAt = c and U.isRec(c.target) and c.target.pid or nil, lc.at
	end
	local foes = L.Foes(ctx, 1500)

	-- 1. singing: cancel once the team has stepped away (save) or is in place on them (setup, a strong Naga)
	if hm.songAt ~= nil and t - hm.songAt < 7 then
		if Cast.Ready(ctx, CANCEL) and t - hm.songAt > 3 then
			local allyNear = 0
			for _, a in ipairs(L.Allies(ctx, 1600)) do if #L.Foes(ctx, 500, a.loc) > 0 then allyNear = allyNear + 1 end end
			if allyNear >= 2 and L.Knows(ctx, "songsetup", 0.6) then return L.O(CANCEL, "self", "song setup", 0.85, { instant = true }) end
		end
		return nil
	end

	-- 2. Song as the save: the fight is lost and 2+ of them are on us / an ally is about to die among them
	if Cast.Ready(ctx, SONG) and (sit == "fight" or sit == "retreat") then
		local n = #L.Foes(ctx, songR(ctx) - 100)
		local lost = F.odds < L.Est(ctx, "songodds", 0.32) and n >= 2
		local dying = false
		for _, a in ipairs(L.Allies(ctx, songR(ctx) - 100)) do if (a.hpPct or 1) < 0.25 and #L.Foes(ctx, 500, a.loc) > 0 then dying = true end end
		if lost or (dying and n >= 2) or (me.hpPct < 0.2 and n >= 1 and me.lastHitByHero < 1) then
			return L.O(SONG, "self", "song save " .. n, 0.94)
		end
	end
	if #foes == 0 then
		if sit == "farm" or sit == "push" then return H.Farm(ctx, nil) end
		return nil
	end

	-- 3. Reel In the ensnared hero toward her (and her team), not when his team is closer to her
	if Cast.Ready(ctx, REEL) and hm.netAt ~= nil and t - hm.netAt < 2.5 and t - hm.netAt > 0.4 and (sit == "fight" or sit == "gank") then
		local v = hm.netPid and ctx.view and ctx.view[hm.netPid]
		if v ~= nil and v.live and v.loc ~= nil and L.Rooted(v) and #L.Foes(ctx, 900) <= #L.Allies(ctx, 900) + 1 and L.Knows(ctx, "reel", 0.35) then
			return L.O(REEL, "self", "reel in", 0.82, { instant = true })
		end
	end

	if sit == "fight" or sit == "gank" or sit == "retreat" then
		local v = (sit == "retreat") and foes[1] or F.target
		if v ~= nil and (v.unit == nil or L.Immune(v)) then v = nil end
		-- 4. Ensnare: the runner / the focus (not one already held: a weak Naga nets the stunned)
		if Cast.Ready(ctx, NET) and v ~= nil and Cast.InRange(ctx, NET, v, sit == "retreat" and 0 or 150) then
			local held = L.Disabled(v) or L.Rooted(v)
			if not held or L.Sloppy(ctx, "netheld", 0.6, 5) then return L.O(NET, "target", sit == "retreat" and "net chaser" or "ensnare", 0.82, { target = v.unit }) end
		end
		-- 5. images in the fight
		if Cast.Ready(ctx, IMAGE) and sit ~= "retreat" and #L.Foes(ctx, 900) > 0 and F.shouldFight then return L.O(IMAGE, "self", "images fight", 0.7) end
		if Cast.Ready(ctx, IMAGE) and sit == "retreat" and #L.Foes(ctx, 700) > 0 and L.Knows(ctx, "imagejuke", 0.4) then return L.O(IMAGE, "self", "images juke", 0.8) end
		return nil
	end
	return nil
end

-- Farm: images whenever up (they farm the nearest camps / waves the core sends them to)
function H.Farm(ctx, group)
	if not Cast.Ready(ctx, IMAGE) or #L.Foes(ctx, 1400) > 0 or ctx.me.manaPct < 0.25 then return nil end
	if not L.Knows(ctx, "imagefarm", 0.25) then return nil end
	return L.O(IMAGE, "self", "images farm", 0.4)
end

-- Dodge: Mirror Image's 0.5 s invulnerability takes a disable / big nuke in flight
function H.Dodge(ctx, th)
	if th.eta == nil or th.eta < 0.42 or th.eta > 0.9 or not Cast.Ready(ctx, IMAGE) or not L.ThreatBad(th, 300) then return nil end
	if not L.Knows(ctx, "imagedodge", 0.55) then return nil end
	return L.O(IMAGE, "self", "images dodge", 0.95, { instant = true })
end

-- Images: fight her focus, farm near her, run with her; in lane they stand back.
function H.Minion(ctx, unit)
	return D.Basic(ctx, unit, { key = "naga", need = 0.3, leash = 1500, lane = "follow" })
end

return H
