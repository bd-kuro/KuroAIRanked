-- Largo (heroes_d). Positions: 4, 5 (sometimes 3). New hero: every value is read from the 7.42a files; how strong
-- players use him is still settling, so the judgment here is marked GUESS where it goes past the tooltips.
--
-- Catchy Lick (unit 700, allies or enemies, 15-6 s): on an enemy 85-340 magic and a short pull (235-325) toward
--   Largo; on an ally a longer pull (375), a basic dispel and hp regen. Strong use: pull the runner back into the
--   team, pull an ally out of a disable / a chase (dispel), last-hit-and-harass in lane. Weak use: pulling an enemy
--   who is already next to him, pulling an ally INTO the enemy.
-- Frogstomp (point 800, 350 radius, lands after 0.5 s, 20-14 s): 4-7 stomps a second apart, each a 0.1 s ministun,
--   36-72 magic and a 12-30% slow. Strong use: on a held / clumped group, on a channel, behind him on chasers.
--   Weak use: on a hero moving freely (he walks out), on a creep wave in a fight.
-- Croak of Genius (ally hero 800, 25 s): for 15-30 s part of the ally's damage (25-40%) is dealt again over 5 s
--   (GUESS on the exact rule). Strong use: on the core with the most damage, right before the fight.
-- Amphibian Rhapsody (ult, toggle, 800): song mode. A song cast on the beat (every 1 s, 0.4 s grace) adds a stack
--   (armour, cheaper songs). Songs: Fight Song (magic damage on attacks, spell amp), Double Time (move speed, slow
--   resistance: chase and escape), Good Vibrations (heal). Strong use: on in a fight, the right song for the moment,
--   on the beat every time. Weak use: off-beat songs (no stacks), the heal at full hp, staying in song mode after
--   the fight. GUESS: what the beat looks like to the bot is the time since the last song.
-- Combos: Lick the runner -> Frogstomp on him -> Rhapsody with Fight Song; Croak on the carry before.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local Rating = require(GetScriptDirectory() .. "/kl/rating")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local D = require(GetScriptDirectory() .. "/kl/heroes/lib/hlib_heroes_d")
local H = {}
H.name = "npc_dota_hero_largo"

local LICK, STOMP, CROAK, RHAP = "largo_catchy_lick", "largo_frogstomp", "largo_croak_of_genius", "largo_amphibian_rhapsody"
local FIGHT_SONG, DOUBLE, VIBES = "largo_song_fight_song", "largo_song_double_time", "largo_song_good_vibrations"
H.spells = { [LICK] = { manual = true }, [STOMP] = { manual = true }, [CROAK] = { manual = true }, [RHAP] = { manual = true },
	[FIGHT_SONG] = { manual = true }, [DOUBLE] = { manual = true }, [VIBES] = { manual = true } }

local function beat(ctx)
	local b = Cast.Val(ctx, RHAP, "rhythm_interval")
	return b > 0 and b or 1
end

-- which song now: run -> Double Time, team hurt -> Good Vibrations, else Fight Song
function H.Song(ctx, sit)
	if sit == "retreat" or ctx.me.hpPct < 0.3 then return DOUBLE end
	local hurt = 0
	for _, a in ipairs(L.Allies(ctx, 800)) do if (a.hpPct or 1) < 0.6 then hurt = hurt + 1 end end
	if ctx.me.hpPct < 0.6 then hurt = hurt + 1 end
	if hurt >= 2 or (hurt >= 1 and L.Sloppy(ctx, "vibesany", 0.3, 6)) then return VIBES end
	if L.Sloppy(ctx, "vibesfull", 0.5, 6) then return VIBES end              -- the weak Largo heals at full hp
	return FIGHT_SONG
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local t = GameTime()
	local foes = L.Foes(ctx, 1400)
	local singing = L.ToggleOn(ctx, RHAP)

	-- 1. in song mode: a song on the beat (the top Largo within a few hundredths, the weak one sloppy)
	if singing then
		if #foes == 0 and sit ~= "fight" and t - (hm.lastFoe or 0) > 4 then
			return L.O(RHAP, "toggle", "rhapsody off", 0.5, { instant = true })
		end
		if #foes > 0 then hm.lastFoe = t end
		local last = hm.songAt or -99
		-- the bot's timing on the beat: late by |N| x (0.03 s at the top .. 0.5 s at 0); past the 0.4 s grace = no stack
		local late = ctx.P.perfect and 0 or math.abs(Rating.Noise(ctx.bot, "beat", 1)) * (0.03 + 0.47 * (1 - L.S(ctx)))
		local wait = beat(ctx) + late
		if t - last >= wait then
			local song = H.Song(ctx, sit)
			if Cast.Ready(ctx, song) then
				hm.songAt = t
				return L.O(song, "self", "song " .. song:sub(12), 0.75, { instant = true })
			end
		end
	end

	-- 2. save: Lick the ally being caught (pull + dispel)
	if Cast.Ready(ctx, LICK) and (sit == "fight" or sit == "retreat" or sit == "lane") then
		local a = Fight.Save(ctx) or D.AllyInTrouble(ctx, Cast.Range(ctx, LICK) + 50, 0.3)
		if a ~= nil and a.unit ~= nil and a.unit ~= ctx.bot and L.Dist(ctx, a) > 250 and L.Knows(ctx, "licksave", 0.35) then
			return L.O(LICK, "target", "lick save", 0.88, { target = a.unit })
		end
	end
	if #foes == 0 then return nil end

	-- 3. a channel in Frogstomp reach
	if Cast.Ready(ctx, STOMP) then
		for _, v in ipairs(foes) do
			if L.Channeling(v) and not L.Immune(v) and L.Dist(ctx, v) <= Cast.Range(ctx, STOMP) + 150 then
				return L.O(STOMP, "point", "stomp channel", 0.88, { loc = v.loc })
			end
		end
	end

	if sit == "fight" or sit == "gank" then
		local v = F.target
		if v ~= nil and (v.unit == nil or L.Immune(v)) then v = nil end
		-- 4. Rhapsody on when the fight is on and someone is near to sing to
		if Cast.Ready(ctx, RHAP) and not singing and F.shouldFight and #L.Foes(ctx, 900) > 0 then
			hm.songAt = t - beat(ctx)
			return L.O(RHAP, "toggle", "rhapsody on", 0.8, { instant = true })
		end
		-- 5. Croak on our biggest hitter before / as it starts
		if Cast.Ready(ctx, CROAK) then
			local best, bd
			for _, a in ipairs(L.Allies(ctx, Cast.Range(ctx, CROAK) + 100)) do
				local dmg = (a.pos ~= nil and a.pos <= 2) and 3 or 1
				if bd == nil or dmg > bd then best, bd = a, dmg end
			end
			if best ~= nil then return L.O(CROAK, "target", "croak core", 0.72, { target = best.unit }) end
		end
		if v ~= nil then
			-- 6. Lick the runner back (he is far enough for the pull to matter)
			if Cast.Ready(ctx, LICK) and L.Dist(ctx, v) > 350 and Cast.InRange(ctx, LICK, v, 50) then
				return L.O(LICK, "target", "lick pull", 0.78, { target = v.unit })
			end
			-- 7. Frogstomp on a held / slow / clumped target
			if Cast.Ready(ctx, STOMP) and L.Dist(ctx, v) <= Cast.Range(ctx, STOMP) + 100 then
				local loc, n = Cast.BestAoE(ctx, L.Foes(ctx, Cast.Range(ctx, STOMP) + 400), 300, Cast.Range(ctx, STOMP))
				local sure = L.Disabled(v) or L.Rooted(v) or (n ~= nil and n >= 2) or L.Steady(v) > 0.85 or L.Sloppy(ctx, "stompfree", 0.6, 6)
				if sure then return L.O(STOMP, "point", "frogstomp", 0.76, { loc = (n ~= nil and n >= 2) and loc or v.loc }) end
			end
			if Cast.Ready(ctx, LICK) and Cast.InRange(ctx, LICK, v, 0) then return L.O(LICK, "target", "lick", 0.6, { target = v.unit }) end
		end
		return nil
	end

	-- 8. running: Frogstomp on the chaser's path
	if sit == "retreat" then
		local v = foes[1]
		if v ~= nil and Cast.Ready(ctx, STOMP) and L.Dist(ctx, v) < 700 then return L.O(STOMP, "point", "stomp chaser", 0.84, { loc = v.loc }) end
		return nil
	end

	-- 9. lane: Lick harass on the hero with mana spare
	if sit == "lane" and Cast.Ready(ctx, LICK) and me.manaPct > L.Est(ctx, "licklane", 0.6) and ctx.danger < 0.8 and L.Knows(ctx, "lickharass", 0.25) then
		local v = L.Weakest(L.Foes(ctx, Cast.Range(ctx, LICK)))
		if v ~= nil and not L.Immune(v) then return L.O(LICK, "target", "lick harass", 0.5, { target = v.unit, walk = false }) end
	end
	return nil
end

return H
