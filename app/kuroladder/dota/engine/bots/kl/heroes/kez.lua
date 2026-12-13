-- Kez (heroes_b). Positions: 1, 2.
--
-- Two weapons, switched by Switch Discipline (innate, 8 s cd). Each Katana spell is paired with a Sai spell: casting one
-- puts its pair on cooldown too (Echo Slash / Falcon Rush, Grappling Claw / Talon Toss, Kazurai Katana / Shodo Sai,
-- Raptor Dance / Raven's Veil). Which weapon is out shows as which four are not hidden.
-- Katana (225 range, slow attack, bleed on hits):
--   Echo Slash (no target, cast point 0.2): slashes forward 800 in the way he faces, hits again after a delay. Strong:
--     facing a line of creeps or the hero he chases; weak: slashes with the target behind him.
--   Grappling Claw (unit or tree 650-950): swings to an enemy (slow + an attack on landing) or to a tree (escape).
--     Strong: the gap-closer onto a target his team can follow, the tree swing out; weak: swings alone into five.
--   Kazurai Katana (active, an attack): impales (0.5 s no move / turn) and bursts the bleed. Strong: once the bleed has
--     stacked, on the target that is trying to leave.
--   Raptor Dance (ult, 1 s uncontrollable cast, invulnerable at the start, basic dispel): radial slashes in 425 for max-hp
--     damage with full lifesteal. Strong: on top of 1-3 heroes, to finish or to heal back mid-fight; weak: alone in
--     the open at the edge of 425 where they walk out during the 1 s.
-- Sai (150 range, fast attack, crits):
--   Falcon Rush (buff): rushes between enemy targets with echo attacks. Strong: once he is on a target with others near.
--   Talon Toss (unit 650-950): damage + 2-2.75 s silence. Strong: on the caster about to cast / channel; weak: on a
--     right-clicker while the caster casts.
--   Shodo Sai (point, parry 1.5 s): parries attacks from that side; a parried hero is stunned and Marked. Strong: when a
--     right-clicker is hitting him; weak: against a caster.
--   Raven's Veil (ult): marks heroes in 1500 (guaranteed crit+stun on his next hit), invisibility, basic dispel. Strong:
--     the escape, or a reset when the Marks win the fight.
-- Combos: Grapple -> Echo Slash -> Raptor Dance (Katana); switch -> Talon Toss the caster -> Falcon Rush (Sai).
-- Roles: pos 1 farms with Echo Slash (Katana) and fights in Sai; pos 2 plays the Grapple kill and Raven's Veil out.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_kez"

local ECHO, CLAW, KATANA, RAPTOR = "kez_echo_slash", "kez_grappling_claw", "kez_kazurai_katana", "kez_raptor_dance"
local RUSH, TALON, SAI, VEIL = "kez_falcon_rush", "kez_talon_toss", "kez_shodo_sai", "kez_ravens_veil"
local SWITCH = "kez_switch_weapons"
H.spells = { [ECHO] = { manual = true }, [CLAW] = { manual = true }, [KATANA] = { manual = true }, [RAPTOR] = { manual = true },
	[RUSH] = { manual = true }, [TALON] = { manual = true }, [SAI] = { manual = true }, [VEIL] = { manual = true },
	[SWITCH] = { manual = true } }
H.items = { bkb = { minHeroes = 2 } }

-- the weapon in hand: "katana" or "sai"
function H.Weapon(ctx)
	local ab = Cast.Handle(ctx, ECHO)
	if ab ~= nil and not ab:IsHidden() then return "katana" end
	return "sai"
end
-- an ability of the other weapon could be cast after a switch (trained, off cooldown, mana): hidden is fine
local function altReady(ctx, name)
	local ab = Cast.Handle(ctx, name)
	if ab == nil or ab:GetLevel() < 1 or ctx.me.silenced then return false end
	if not ab:IsCooldownReady() then return false end
	return ctx.me.mana >= (ab:GetManaCost() or 0)
end
H.AltReady = altReady

local function facing(ctx, loc, deg)
	return U.angleTo(ctx.bot, loc) <= deg
end

-- caster-ish (int / all or a seen channel) for the silence
local function isCaster(v)
	local hd = L.HeroData[v.name or ""]
	return L.Channeling(v) or (hd ~= nil and (hd.attr == "int" or hd.attr == "all"))
end

local function switchTo(ctx, want, why)
	local hm = L.Mem(ctx)
	if H.Weapon(ctx) == want or not Cast.Ready(ctx, SWITCH) then return nil end
	if GameTime() - (hm.switchedAt or -99) < 2.5 then return nil end
	hm.switchedAt = GameTime()
	return L.O(SWITCH, "self", "switch " .. want .. ": " .. why, 0.8, { instant = true })
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1500)
	local w = H.Weapon(ctx)

	-- 1. out: Raven's Veil (switch to Sai for it), Grapple to a tree away from them
	if sit == "retreat" and #L.Foes(ctx, 1000) > 0 and (me.lastHitByHero < 3 or ctx.danger > 0.6) then
		if Cast.Ready(ctx, VEIL) then return L.O(VEIL, "self", "veil out", 0.92, { instant = true }) end
		if w == "katana" and altReady(ctx, VEIL) and L.Knows(ctx, "veilswitch", 0.35) then
			local o = switchTo(ctx, "sai", "veil out")
			if o ~= nil then return o end
		end
		if Cast.Ready(ctx, CLAW) and ctx.safe ~= nil then
			local ok, trees = pcall(ctx.bot.GetNearbyTrees, ctx.bot, Cast.Range(ctx, CLAW))
			if ok and type(trees) == "table" then
				for _, id in ipairs(trees) do
					local p = GetTreeLocation(id)
					if p ~= nil and U.dist(p, ctx.safe) < U.dist(me.loc, ctx.safe) - 300 and U.dist(me.loc, p) > 350 then
						return L.O(CLAW, "tree", "claw tree out", 0.88, { tree = id })
					end
				end
			end
		end
	end

	-- 2. silence the caster who is channeling / casting (Sai); switch for it when it is the job
	for _, v in ipairs(L.Foes(ctx, 1000)) do
		if L.Channeling(v) and not L.Immune(v) then
			if Cast.Ready(ctx, TALON) and L.Dist(ctx, v) <= Cast.Range(ctx, TALON) then
				return L.O(TALON, "target", "talon channel", 0.92, { target = v })
			end
			if Cast.Ready(ctx, CLAW) and L.Dist(ctx, v) <= Cast.Range(ctx, CLAW) then
				return L.O(CLAW, "target", "claw channel", 0.9, { target = v })
			end
		end
	end

	if sit == "fight" or sit == "gank" or (sit == "lane" and F.shouldFight) then
		local v = F.target
		local ok = v ~= nil and v.live and v.unit ~= nil and v.loc ~= nil
		local d = ok and L.Dist(ctx, v) or 1e9
		-- 3. Raptor Dance on top of them (they must still be inside after the 1 s cast)
		if Cast.Ready(ctx, RAPTOR) then
			local r = Cast.Val(ctx, RAPTOR, "radius")
			if r <= 0 then r = 425 end
			local margin = L.Sloppy(ctx, "raptoredge", 0.8, 6) and 0 or 150
			local n = 0
			n = #L.Foes(ctx, r - margin)
			local hurt = me.hpPct < 0.45 and me.lastHitByHero < 2
			if n >= 1 and (F.shouldFight or hurt) and (n >= 2 or hurt or (ok and L.HpPct(v) < 0.5)) then
				return L.O(RAPTOR, "self", "raptor dance " .. n, 0.88)
			end
		end
		if ok and F.shouldFight then
			-- 4. Katana: Grapple in, Echo Slash facing them, impale the leaver
			if Cast.Ready(ctx, CLAW) and d > me.range + 200 and d <= Cast.Range(ctx, CLAW) + 50 then
				local alone = #L.Foes(ctx, 700, v.loc) >= 3 and #L.Allies(ctx, 1200) == 0
				if not alone or L.Sloppy(ctx, "clawalone", 0.6, 8) then return L.O(CLAW, "target", "claw in", 0.8, { target = v }) end
			end
			if Cast.Ready(ctx, ECHO) and d <= 700 and (facing(ctx, v.loc, 25) or L.Sloppy(ctx, "echoback", 0.7, 5)) then
				return L.O(ECHO, "self", "echo slash", 0.75)
			end
			if Cast.Ready(ctx, KATANA) and d <= me.range + 100 and (L.HpPct(v) < 0.5 or (v.ms or 300) > me.ms) then
				return L.O(KATANA, "target", "impale", 0.75, { target = v, attack = true })
			end
			-- 5. Sai: silence the caster, rush, parry a right-clicker on him
			if Cast.Ready(ctx, TALON) and d <= Cast.Range(ctx, TALON) and not L.Immune(v) and (isCaster(v) or d > me.range + 200) then
				return L.O(TALON, "target", "talon toss", 0.75, { target = v })
			end
			if Cast.Ready(ctx, RUSH) and d <= 525 then return L.O(RUSH, "self", "falcon rush", 0.7) end
			if Cast.Ready(ctx, SAI) and me.lastHitByHero < 1 then
				for _, x in ipairs(L.Foes(ctx, 700)) do
					if not isCaster(x) and L.Knows(ctx, "parry", 0.4) then return L.O(SAI, "point", "parry", 0.7, { loc = x.loc }) end
				end
			end
			-- 6. weapon for the moment: Katana to reach (Grapple) or finish (Raptor), Sai to fight in melee
			if w == "sai" and d > 500 and altReady(ctx, CLAW) then
				local o = switchTo(ctx, "katana", "reach") if o ~= nil then return o end
			elseif w == "katana" and d <= 300 and not Cast.Ready(ctx, RAPTOR) and not Cast.Ready(ctx, ECHO) and L.Knows(ctx, "saifight", 0.4) then
				local o = switchTo(ctx, "sai", "melee") if o ~= nil then return o end
			end
		end
	end

	-- 7. farm: Katana and Echo Slash down the line of creeps he faces
	if (sit == "farm" or sit == "push") and #foes == 0 then
		if w == "sai" and L.Knows(ctx, "katanafarm", 0.3) then
			local o = switchTo(ctx, "katana", "farm") if o ~= nil then return o end
		end
		local o = H.Farm(ctx, nil)
		if o ~= nil then return o end
	end
	return nil
end

function H.Farm(ctx, group)
	if not Cast.Ready(ctx, ECHO) or ctx.me.manaPct < 0.35 or #L.Foes(ctx, 1300) > 0 then return nil end
	local units = (group and group.units) or {}
	if #units == 0 then
		for _, c in ipairs(ctx.creeps.enemy) do if U.valid(c) then units[#units + 1] = c end end
		for _, c in ipairs(ctx.creeps.neutral or {}) do if U.valid(c) then units[#units + 1] = c end end
	end
	local n = 0
	for _, c in ipairs(units) do
		local p = L.Loc(c)
		if p ~= nil and U.dist(ctx.me.loc, p) <= 700 and facing(ctx, p, 30) then n = n + 1 end
	end
	if n >= 3 then return L.O(ECHO, "self", "echo farm " .. n, 0.35) end
	return nil
end
return H
