"""Finding Dota 2, installing the pinned bot script, the live-stats config, the console log line, and the lineup file."""

import hashlib
import os
import re
import secrets
import shutil
import time

from . import SCRIPT_VERSION

HERE = os.path.dirname(os.path.abspath(__file__))
UPSTREAM_BOTS = os.path.join(HERE, "upstream", "bots")      # Open Hyper AI bots/ at the pinned commit (MIT)
OVERLAY = os.path.join(HERE, "overlay")
ENGINE = os.path.join(HERE, "engine")                       # the new engine: engine/bots/kl -> bots/kl (plus its own mode files)
TEMPLATE = os.path.join(HERE, "customize_template.lua")
MARKER = os.path.join("kuro", "KUROLADDER_PIN.txt")
GSI_NAME = "gamestate_integration_kuroladder.cfg"
LOG_NAME = "kuroladder_console.log"
AUTOEXEC_LINE = "con_logfile " + LOG_NAME
# Heroes Open Hyper AI lists as bugged. The engine (bots/kl) plays them with modules of their own (tested in
# test_kl_heroes_all.py and test_kl_hero_<name>.py), so a hero stays blocked (never drafted, banned for the old base)
# only while it has no engine module.
OLD_BASE_BUGGED = ["npc_dota_hero_dark_willow", "npc_dota_hero_wisp", "npc_dota_hero_lone_druid", "npc_dota_hero_muerta"]
BLOCKED_HEROES = [h for h in OLD_BASE_BUGGED
                  if not os.path.isfile(os.path.join(ENGINE, "bots", "kl", "heroes", h[len("npc_dota_hero_"):] + ".lua"))]
# What every game the app starts runs with (Customize.KuroKnobs). Every bot is played by our engine (bots/kl) under
# full takeover (bot_generic.lua's Think; the fail-safe is kl/own/safe.lua, never the old base), illusions and summons
# by its minion layer, and the person's chat and pings are read by the engine's team brain (kl/team/orders.lua).
APP_ENGINE = "kl"
APP_KNOBS = {"engine": 2, "kl_takeover": 1, "kl_minion": 1, "kl_lane_only": 0, "kl_orders_own": 1, "orders": 1, "order_pings": 1}
# Test-game knobs that never go into an app game: trace lines in chat, trace pings, perfect hands, lane-only games.
DEBUG_KNOB = re.compile(r"^(trace|trace_ping|trace_.*|kl_trace.*|kl_perfect|kl_lane_only)$")


def app_knobs(extra=None):
    """The knobs for an app game: APP_KNOBS, plus what the ladder learned (tune.knobs), never a debug knob."""
    out = dict(APP_KNOBS)
    for k, v in (extra or {}).items():
        if k in APP_KNOBS or DEBUG_KNOB.match(str(k)):
            continue
        out[k] = v
    return out


# --------------------------------------------------------------------------- finding Dota
def steam_dirs():
    out = []
    try:
        import winreg
        for root, key in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"), (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam")):
            try:
                with winreg.OpenKey(root, key) as k:
                    for name in ("SteamPath", "InstallPath"):
                        try:
                            out.append(os.path.normpath(winreg.QueryValueEx(k, name)[0]))
                        except OSError:
                            pass
            except OSError:
                pass
    except ImportError:
        pass
    out.append(r"C:\Program Files (x86)\Steam")
    seen, res = set(), []
    for d in out:
        if d.lower() not in seen and os.path.isdir(d):
            seen.add(d.lower()); res.append(d)
    return res


def library_dirs(steam_dir):
    libs = [steam_dir]
    vdf = os.path.join(steam_dir, "steamapps", "libraryfolders.vdf")
    try:
        text = open(vdf, encoding="utf-8", errors="replace").read()
        for m in re.finditer(r'"path"\s*"([^"]+)"', text):
            libs.append(m.group(1).replace("\\\\", "\\"))
    except OSError:
        pass
    return libs


def find_dota(override=""):
    """The 'dota 2 beta' folder, or "" if Dota 2 is not installed."""
    cands = [override] if override else []
    for s in steam_dirs():
        for lib in library_dirs(s):
            cands.append(os.path.join(lib, "steamapps", "common", "dota 2 beta"))
    for c in cands:
        if c and (os.path.isfile(os.path.join(c, "game", "bin", "win64", "dota2.exe")) or os.path.isdir(os.path.join(c, "game", "dota", "cfg"))):
            return os.path.normpath(c)
    return ""


def paths(dota_root):
    g = os.path.join(dota_root, "game", "dota")
    return dict(root=dota_root, game=g, vscripts=os.path.join(g, "scripts", "vscripts"),
                bots=os.path.join(g, "scripts", "vscripts", "bots"),
                customize=os.path.join(g, "scripts", "vscripts", "game", "Customize", "general.lua"),
                cfg=os.path.join(g, "cfg"), gsi_dir=os.path.join(g, "cfg", "gamestate_integration"),
                autoexec=os.path.join(g, "cfg", "autoexec.cfg"),
                logs=[os.path.join(g, LOG_NAME), os.path.join(g, "logs", LOG_NAME), os.path.join(dota_root, "game", LOG_NAME)])


# --------------------------------------------------------------------------- the pinned bot script
# Small additions to Open Hyper AI's own files, put in when the script is installed (so their files stay theirs and a
# new pinned version only needs these anchors checked). Each one hands a decision to kuro/skill.lua, which does
# nothing unless the lineup file gives the bot a skill.
_DESIRE_HOOK = """
-- KuroLadder: how much this bot wants this, by its skill (kuro/skill.lua)
do
	local okKuro, KuroS = pcall(require, GetScriptDirectory()..'/kuro/skill')
	if okKuro and KuroS and GetDesire then
		local kuroBase = GetDesire
		function GetDesire() return KuroS.Desire('%s', GetBot(), kuroBase()) end
	end
end
"""
_ABILITY_HOOK = """
-- KuroLadder: a weaker player has moments where no spell or item gets used (kuro/skill.lua)
do
	local okKuro, KuroS = pcall(require, GetScriptDirectory()..'/kuro/skill')
	if okKuro and KuroS then
		local kuroAbility, kuroItem = AbilityUsageThink, ItemUsageThink
		function AbilityUsageThink() if KuroS.Lapse(GetBot()) then return end return kuroAbility() end
		function ItemUsageThink() if KuroS.Lapse(GetBot()) then return end return kuroItem() end
		-- closing out: teleport to the lane instead of walking there (kuro/skill.lua CloseTP)
		if X and type(X.ConsiderItemDesire) == "table" and X.ConsiderItemDesire["item_tpscroll"] and KuroS.CloseTP then
			local kuroTP = X.ConsiderItemDesire["item_tpscroll"]
			X.ConsiderItemDesire["item_tpscroll"] = function(hItem)
				local a, b, c, d = kuroTP(hItem)
				if type(a) == "number" and a > 0 then return a, b, c, d end
				local okT, loc = pcall(KuroS.CloseTP, GetBot(), X.GetPushTPLocation)
				if okT and loc ~= nil then return BOT_ACTION_DESIRE_HIGH, loc, 'ground', 'kuro_close' end
				return a, b, c, d
			end
		end
	end
end

"""
_LANING_HOOK = """
-- KuroLadder: when a bot stops laning and starts farming the map, by its skill (kuro/skill.lua)
do
	local okKuro, KuroS = pcall(require, GetScriptDirectory()..'/kuro/skill')
	if okKuro and KuroS then
		local kuroLaning = J.IsInLaningPhase
		function J.IsInLaningPhase()
			local t = KuroS.LaneEnd(GetBot())
			if t == nil then return kuroLaning() end
			return DotaTime() < t
		end
	end
end

"""
_KFARM_HOOK = """
-- KuroLadder: a better core's own farming loop (kuro/farm.lua), while it applies
do
	local okKF, KF = pcall(require, GetScriptDirectory()..'/kuro/farm')
	if okKF and KF and GetDesire and Think then
		local kfDesire, kfThink = GetDesire, Think
		function GetDesire()
			local d = kfDesire()
			local ok, k = pcall(KF.Desire, GetBot(), d)
			if ok and k ~= nil then return k end
			return d
		end
		function Think()
			if KF.Active(GetBot()) then
				local ok = pcall(KF.Think, GetBot())
				if ok then return end
			end
			return kfThink()
		end
	end
end
"""
_SUPPORT_HOOK = """
-- KuroLadder: what supports do between fights, by rank: stacking a camp before the minute (kuro/support.lua)
do
	local okKS, KSup = pcall(require, GetScriptDirectory()..'/kuro/support')
	if okKS and type(KSup) == 'table' and GetDesire and Think then
		local ksDesire, ksThink = GetDesire, Think
		function GetDesire()
			local d = ksDesire()
			local ok, k = pcall(KSup.Desire, GetBot(), d)
			if ok and k ~= nil then return k end
			return d
		end
		function Think()
			if KSup.Active(GetBot()) then
				local ok = pcall(KSup.Think, GetBot())
				if ok then return end
			end
			return ksThink()
		end
	end
end
"""
_GANK_HOOK = """
-- KuroLadder: pick-offs after the lanes: two or three collapse on a hero seen alone (kuro/gank.lua)
do
	local okKG, KGank = pcall(require, GetScriptDirectory()..'/kuro/gank')
	if okKG and type(KGank) == 'table' and GetDesire and Think then
		local kgDesire, kgThink = GetDesire, Think
		function GetDesire()
			local d = kgDesire()
			local ok, k = pcall(KGank.Desire, GetBot(), d)
			if ok and k ~= nil then return k end
			return d
		end
		function Think()
			if KGank.Active(GetBot()) then
				local ok = pcall(KGank.Think, GetBot())
				if ok then return end
			end
			return kgThink()
		end
	end
end
"""
_END_HOOK = """
-- KuroLadder: with three or more of them dead late in the game, a bot in their base hits the base towers and the
-- Ancient instead of the next barracks (kuro/skill.lua EndTarget)
do
	local okKE, KuroE = pcall(require, GetScriptDirectory()..'/kuro/skill')
	if okKE and type(KuroE) == 'table' and KuroE.EndTarget and type(____exports.PushThink) == 'function' then
		local kuroPushThink = ____exports.PushThink
		____exports.PushThink = function(bot, lane)
			local ok, u = pcall(KuroE.EndTarget, bot)
			if ok and u ~= nil then
				local okA = pcall(function()
					if GetUnitToUnitDistance(bot, u) > bot:GetAttackRange() + 150 then bot:Action_MoveToLocation(u:GetLocation())
					else bot:Action_AttackUnit(u, true) end
				end)
				if okA then return end
			end
			return kuroPushThink(bot, lane)
		end
	end
end
"""
_WARD_HOOK = """
-- KuroLadder: wards ahead of the team's objective, at its approach (kuro/support.lua WardSpot)
do
	local okKW, KSupW = pcall(require, GetScriptDirectory()..'/kuro/support')
	if okKW and type(KSupW) == 'table' and KSupW.WardSpot then
		for _, name in ipairs({ 'GetClosestObserverWardSpot', 'GetClosestSentryWardSpot' }) do
			local kuroBase = X[name]
			if type(kuroBase) == 'function' then
				X[name] = function(bot, spots)
					local ok, spot = pcall(KSupW.WardSpot, bot, spots)
					if ok and spot ~= nil then return spot end
					return kuroBase(bot, spots)
				end
			end
		end
	end
end

"""
_SMOKE_HOOK = """
-- KuroLadder: Smoke of Deceit by rank: how many a game, when the first one comes, and for a called gank (kuro/support.lua)
do
	local okKS, KSup = pcall(require, GetScriptDirectory()..'/kuro/support')
	if okKS and type(KSup) == 'table' and KSup.Smoke and X and type(X.ConsiderItemDesire) == "table" and X.ConsiderItemDesire["item_smoke_of_deceit"] then
		local kuroSmoke = X.ConsiderItemDesire["item_smoke_of_deceit"]
		X.ConsiderItemDesire["item_smoke_of_deceit"] = function(hItem)
			local a, b, c, d = kuroSmoke(hItem)
			local okU, r1, r2, r3, r4 = pcall(KSup.Smoke, GetBot(), a, b, c, d)
			if okU and r1 ~= nil then return r1, r2, r3, r4 end
			return a, b, c, d
		end
	end
end

"""
_SUPBUY_HOOK = ("local okKuroSup, KuroSupM = pcall(require, GetScriptDirectory()..'/kuro/support')\n"
                "local function KuroSmokeBuy() if okKuroSup and type(KuroSupM) == 'table' and KuroSupM.SmokeBuy then local ok, v = pcall(KuroSupM.SmokeBuy, GetBot()) if ok and v == false then return false end end return true end"
                " -- KuroLadder: smokes by rank\n"
                "local function KuroSupBuy() if okKuroSup and type(KuroSupM) == 'table' and KuroSupM.BuyThink then pcall(KuroSupM.BuyThink, GetBot()) end end"
                " -- KuroLadder: the wards the base script never buys\n")
_ROLE_HOOK = """
-- KuroLadder: the person plays the role they queued as (Customize.KuroHumanRole). Open Hyper AI gives roles by seat
-- (first seat = carry), so the bot holding that role swaps with the person's seat, and every bot then takes the hero
-- written for its role (Customize.Radiant_Heros is listed by role when KuroHumanRole is set).
do
	local kuroRoleDone, kuroThink = false, Think
	local function kuroRoles()
		local want = Customize and tonumber(Customize.KuroHumanRole)
		if not want or want < 1 or want > 5 or GetTeam() ~= TEAM_RADIANT then return true end
		local players = GetTeamPlayers(GetTeam())
		local ra = Role.RoleAssignment['TEAM_RADIANT']
		local seat = nil
		for idx, pid in pairs(players) do
			if not IsPlayerBot(pid) then seat = idx break end
		end
		if seat == nil then return #players >= 5 end            -- nobody has sat down yet: look again
		if ra[seat] ~= want then
			for j = 1, 5 do
				if ra[j] == want and j ~= seat then ra[seat], ra[j] = ra[j], ra[seat] break end
			end
		end
		local picks = Customize.Radiant_Heros
		if type(picks) == 'table' then
			for idx, pid in pairs(players) do
				local hero = picks[ra[idx]]
				if IsPlayerBot(pid) and type(hero) == 'string' and hero ~= 'Random' then sSelectList[idx] = hero end
			end
		end
		if AlignLanesBasedOnRoles then pcall(AlignLanesBasedOnRoles, 'TEAM_RADIANT') end
		return true
	end
	if kuroThink then
		function Think()
			if not kuroRoleDone then
				local ok, done = pcall(kuroRoles)
				if not ok or done then kuroRoleDone = true end
			end
			return kuroThink()
		end
	end
end
"""
_BUILD_HOOK = """
-- KuroLadder: real builds, better the better the bot is (kuro/builds.lua). Nothing changes when it has no answer.
do
	local okKuroB, KuroB = pcall(require, GetScriptDirectory()..'/kuro/builds')
	if okKuroB and type(KuroB) == 'table' and KuroB.Apply and J.SetUserHeroInit then
		local kuroInit = J.SetUserHeroInit
		function J.SetUserHeroInit(nAbilityBuildList, nTalentBuildList, sBuyList, sSellList)
			local a, t, b, s = kuroInit(nAbilityBuildList, nTalentBuildList, sBuyList, sSellList)
			local ok, a2, t2, b2, s2 = pcall(KuroB.Apply, GetBot(), a, t, b, s, J)
			if ok and a2 ~= nil and t2 ~= nil and b2 ~= nil and s2 ~= nil then return a2, t2, b2, s2 end
			return a, t, b, s
		end
	end
end

"""
_BUY_HOOK = ("local okKuroBuy, KuroBuyB = pcall(require, GetScriptDirectory()..'/kuro/builds')\n"
             "local function KuroBuy(kind) if okKuroBuy and type(KuroBuyB) == 'table' and KuroBuyB.Allow then return KuroBuyB.Allow(GetBot(), kind) end return true end"
             " -- KuroLadder: Town Portal Scrolls, wards and dust by skill\n")
_CHAT_HOOK = """
-- KuroLadder: the base script's own chat is replaced (13 Dec 2026, Will: the "support me / buy me a coffee" welcome
-- lines are cringe in every game). No welcome or workshop lines, no robotic "we estimate the probability" lines, and
-- the trash talk is kept human but without slurs. Every language falls back to these.
local KuroChat = {
	welcome_msgs = {}, fretbots_wel_msgs = {}, newer_version = "",
	say_will_lose = "gg", say_will_lose_2 = "gg wp", say_will_win = "we win this", say_will_win_2 = "we got this",
	got_first_blood = { "fb", "first blood", "ez", "nice", "lets go" },
	got_a_kill = { "?", "ez", "too slow", "nice try", "sit", "next", "gg", "unlucky" },
	got_big_kill = { "where's your team?", "who's next", "?", "free" },
	got_big_kill_2 = { "rampage lets go", "?", "unreal" },
	got_big_kill_3 = { "?", "gg", "too easy" },
	kill_streak_ended = { "...", "unlucky", "wp", "my bad" },
	say_end = { "gg", "gg wp", "ggwp end it" },
	no_more_talking = { "busy, later", "focus game", "after the game" },
}
"""
_DEFEND_HOOK = """
-- KuroLadder: a smurf core leaves an outer tower far from him to his team (kuro/skill.lua SmurfDefend)
do
	local okKuro, KuroS = pcall(require, GetScriptDirectory()..'/kuro/skill')
	if okKuro and KuroS and KuroS.SmurfDefend and GetDesire then
		local kuroDef = GetDesire
		function GetDesire() return KuroS.SmurfDefend(GetBot(), %s, kuroDef()) end
	end
end
"""
# The new engine (engine/bots/kl, installed as bots/kl). Every mode file is wrapped last, outside all other hooks:
# for a bot that runs the engine (kl/entry.lua Active: lineup switch, default = heroes with a kl/heroes module) the
# one mode that matches what the engine is doing reports a high desire and the others 0, and that mode's Think runs
# the engine. For every other bot nothing is wrapped at all.
_ENGINE_HOOK = """
-- KuroLadder engine (bots/kl): for a bot that runs it, this mode mirrors what the engine is doing
do
	local okKL, KLE = pcall(require, GetScriptDirectory()..'/kl/entry')
	if okKL and type(KLE) == 'table' and KLE.Active(GetBot()) then
		local klD, klT = GetDesire, Think
		function GetDesire() return KLE.ModeDesire('%(kind)s', GetBot(), klD, klT) end
		if klT ~= nil or %(owned)s then
			function Think() return KLE.ModeThink('%(kind)s', GetBot(), klT) end
		end
	end
end
"""
_ENGINE_ABILITY_HOOK = """
-- KuroLadder engine (bots/kl): an engine bot casts from its own loop; the old base keeps the items the engine has no rule for
do
	local okKL, KLE = pcall(require, GetScriptDirectory()..'/kl/entry')
	if okKL and type(KLE) == 'table' and KLE.Active(GetBot()) then
		local klA, klI = AbilityUsageThink, ItemUsageThink
		function AbilityUsageThink() if KLE.AbilityThink(GetBot()) then return end return klA() end
		function ItemUsageThink() if not KLE.ItemsFree(GetBot()) then return end return klI() end
		-- full takeover (kl/entry.lua OwnsAll): the engine levels up and runs the courier itself
		if KLE.OwnsAll then
			local klL, klC = AbilityLevelUpThink, CourierUsageThink
			if type(klL) == 'function' then function AbilityLevelUpThink() if KLE.OwnsAll(GetBot()) then return end return klL() end end
			if type(klC) == 'function' then function CourierUsageThink() if KLE.OwnsAll(GetBot()) then return end return klC() end end
		end
		if type(BuybackUsageThink) == 'function' and KLE.Buyback then
			local klB = BuybackUsageThink
			function BuybackUsageThink() if KLE.Buyback(GetBot()) then return end return klB() end
		end
		if X and type(X.ConsiderItemDesire) == "table" then
			local klNames = {}
			for klName in pairs(X.ConsiderItemDesire) do klNames[#klNames + 1] = klName end
			for _, klName in ipairs(klNames) do
				local klFn = X.ConsiderItemDesire[klName]
				X.ConsiderItemDesire[klName] = function(hItem)
					if KLE.OwnsItem(GetBot(), klName) then return BOT_ACTION_DESIRE_NONE end
					return klFn(hItem)
				end
			end
		end
	end
end

"""
# (mode file, the engine's name for the mode, anchor as in HOOKS, does the engine own the mode's Think)
ENGINE_MODES = [
    ("mode_laning_generic.lua", "laning", None, True),
    ("mode_attack_generic.lua", "attack", None, True),
    ("mode_retreat_generic.lua", "retreat", "\nreturn X", True),
    ("mode_farm_generic.lua", "farm", None, False),
    ("mode_push_tower_top_generic.lua", "push_top", None, False),
    ("mode_push_tower_mid_generic.lua", "push_mid", None, False),
    ("mode_push_tower_bot_generic.lua", "push_bot", None, False),
    ("mode_defend_tower_top_generic.lua", "defend_top", None, False),
    ("mode_defend_tower_mid_generic.lua", "defend_mid", None, False),
    ("mode_defend_tower_bot_generic.lua", "defend_bot", None, False),
    ("mode_roam_generic.lua", "roam", None, True),
    ("mode_team_roam_generic.lua", "team_roam", "X.GetDesire = GetDesire", False),
    ("mode_roshan_generic.lua", "roshan", None, False),
    ("mode_rune_generic.lua", "rune", None, False),
    ("mode_ward_generic.lua", "ward", None, False),
    ("mode_secret_shop_generic.lua", "secret_shop", None, False),
    ("mode_side_shop_generic.lua", "side_shop", None, False),
    ("mode_assemble_generic.lua", "assemble", None, True),
    ("mode_outpost_generic.lua", "outpost", None, False),
]
ENGINE_HOOKS = [(f, anchor, _ENGINE_HOOK % dict(kind=kind, owned="true" if owned else "false")) for f, kind, anchor, owned in ENGINE_MODES]
ENGINE_HOOKS.append(("ability_item_usage_generic.lua", "X.AbilityLevelUpThink = AbilityLevelUpThink", _ENGINE_ABILITY_HOOK))
# Full takeover: bot_generic.lua's Think runs an engine bot alone (kl/entry.lua TakeoverThink); the old base's
# purchases are switched off for it. Every other bot gets the old base's own bot_generic.lua unchanged below.
_ENGINE_TAKEOVER_HOOK = """-- KuroLadder engine (bots/kl): full takeover. For a bot that runs the engine, Think here is the whole bot.
local klTakeover = false
do
	local okKL, KLE = pcall(require, GetScriptDirectory()..'/kl/entry')
	if okKL and type(KLE) == 'table' and KLE.Takeover and GetBot() ~= nil and KLE.Takeover(GetBot()) then
		function Think() return KLE.TakeoverThink(GetBot()) end
		function MinionThink(hMinionUnit) return KLE.MinionThink(GetBot(), hMinionUnit) end
		klTakeover = true
	end
end
if klTakeover then return end
"""
_ENGINE_PURCHASE_HOOK = """
-- KuroLadder engine (bots/kl): under full takeover the engine buys for its bots (kl/own/shop.lua)
do
	local okKL, KLE = pcall(require, GetScriptDirectory()..'/kl/entry')
	if okKL and type(KLE) == 'table' and KLE.OwnsAll and type(ItemPurchaseThink) == 'function' then
		local klP = ItemPurchaseThink
		function ItemPurchaseThink() if KLE.OwnsAll(GetBot()) then return end return klP() end
	end
end

"""
ENGINE_HOOKS.append(("bot_generic.lua", "", _ENGINE_TAKEOVER_HOOK, "prepend"))
ENGINE_HOOKS.append(("item_purchase_generic.lua", "X.ItemPurchaseThink = ItemPurchaseThink", _ENGINE_PURCHASE_HOOK))

HOOKS = [  # (file, text to put the addition in front of, or None for the end of the file, addition)
    ("mode_farm_generic.lua", None, _DESIRE_HOOK % "farm"),
    ("mode_push_tower_top_generic.lua", None, _DESIRE_HOOK % "push_top"),
    ("mode_push_tower_mid_generic.lua", None, _DESIRE_HOOK % "push_mid"),
    ("mode_push_tower_bot_generic.lua", None, _DESIRE_HOOK % "push_bot"),
    # between waves a better player takes the nearest camp instead of walking to the next lane
    ("mode_farm_generic.lua", "if bEarlyGame and nDeaths < 5 then", "if bEarlyGame and nDeaths < 5 and not KuroCamps(bot) then", "replace"),
    ("mode_farm_generic.lua", None, _KFARM_HOOK),
    ("mode_farm_generic.lua", "", "local okKuroC, KuroCS = pcall(require, GetScriptDirectory()..'/kuro/skill')\nlocal function KuroCamps(b) return okKuroC and KuroCS ~= nil and KuroCS.PreferCamps(b) end -- KuroLadder: camps between waves\n", "prepend"),
    ("hero_selection.lua", None, _ROLE_HOOK),
    ("mode_roam_generic.lua", None, _DESIRE_HOOK % "roam"),
    ("mode_roshan_generic.lua", None, _DESIRE_HOOK % "roshan"),
    ("mode_retreat_generic.lua", "\nreturn X", _DESIRE_HOOK % "retreat"),      # this file ends in "return X": the addition has to go before it
    ("mode_ward_generic.lua", None, _DESIRE_HOOK % "ward"),
    ("mode_team_roam_generic.lua", "X.GetDesire = GetDesire", _DESIRE_HOOK % "fight"),
    ("mode_defend_tower_top_generic.lua", None, _DEFEND_HOOK % "LANE_TOP"),
    ("mode_defend_tower_mid_generic.lua", None, _DEFEND_HOOK % "LANE_MID"),
    ("mode_defend_tower_bot_generic.lua", None, _DEFEND_HOOK % "LANE_BOT"),
    # a weaker player misses last hits: the timed last hit is skipped for a creep that fails its roll
    ("mode_team_roam_generic.lua", "hTargetCreep = X.GetLastHitCreep()", "hTargetCreep = KuroLastHit(X.GetLastHitCreep())", "replace"),
    ("mode_team_roam_generic.lua", "", "local okKuroL, KuroLS = pcall(require, GetScriptDirectory()..'/kuro/skill')\nlocal function KuroLastHit(c) if okKuroL and KuroLS ~= nil and c ~= nil then return KuroLS.TakeLastHit(GetBot(), c) end return c end -- KuroLadder: missed last hits\n", "prepend"),
    ("ability_item_usage_generic.lua", "X.AbilityLevelUpThink = AbilityLevelUpThink", _ABILITY_HOOK),
    (os.path.join("FunLib", "jmz_func.lua"), "return J", _LANING_HOOK),
    # the build: what a bot buys and skills, by how good it is (every hero file hands its build to J.SetUserHeroInit)
    (os.path.join("FunLib", "jmz_func.lua"), "return J", _BUILD_HOOK),
    # weaker players go without a Town Portal Scroll, wards and dust more of the time
    ("item_purchase_generic.lua", 'and botName ~= "npc_dota_hero_meepo" -- don\'t let meepo buy tp', 'and botName ~= "npc_dota_hero_meepo" and KuroBuy(\'tp\')', "replace"),
    ("item_purchase_generic.lua", "if J.GetPosition(bot) == 4 and DotaTime() > 300 and botWorth < 25000", "if J.GetPosition(bot) == 4 and DotaTime() > 300 and botWorth < 25000 and KuroBuy('sentry')", "replace"),
    ("item_purchase_generic.lua", "if J.GetPosition(bot) == 5 and botWorth < 25000", "if J.GetPosition(bot) == 5 and botWorth < 25000 and KuroBuy('obs')", "replace"),
    ("item_purchase_generic.lua", "and buyBootsStatus == true", "and buyBootsStatus == true and KuroBuy('dust')", "replace"),
    ("item_purchase_generic.lua", "", _SUPBUY_HOOK, "prepend"),
    ("item_purchase_generic.lua", "", _BUY_HOOK, "prepend"),
    # supports by rank (kuro/support.lua): stacking, smokes, and the other ward type for each support
    ("mode_farm_generic.lua", None, _SUPPORT_HOOK),
    ("mode_roam_generic.lua", None, _GANK_HOOK),
    (os.path.join("FunLib", "aba_push.lua"), "return ____exports", _END_HOOK),
    (os.path.join("FunLib", "aba_ward_utility.lua"), "\nreturn X", _WARD_HOOK),
    ("ability_item_usage_generic.lua", "X.AbilityLevelUpThink = AbilityLevelUpThink", _SMOKE_HOOK),
    ("item_purchase_generic.lua", "and Item.GetItemCharges(bot, 'item_smoke_of_deceit') == 0", "and Item.GetItemCharges(bot, 'item_smoke_of_deceit') == 0 and KuroSmokeBuy()", "replace"),
    ("item_purchase_generic.lua", "\t-- Smoke of Deceit\n", "\tKuroSupBuy()\n\t-- Smoke of Deceit\n", "replace"),
    # the base script's chat (KuroChat above): no welcome/workshop lines, no position announcements, no slurs
    (os.path.join("FunLib", "localization.lua"), "function X.Get(key)", _CHAT_HOOK),
    (os.path.join("FunLib", "localization.lua"), "    local res = localeSet[key] or Localization['en'][key]", "    local res = KuroChat[key]\n    if res == nil then res = localeSet[key] or Localization['en'][key] end", "replace"),
    ("mode_laning_generic.lua", "bot:ActionImmediate_Chat(Localization.Get('say_play_pos') .. J.GetPosition(bot), false)", "-- (KuroLadder: no \"I will play position\" line)", "replace"),
    ("mode_laning_generic.lua", "bot:ActionImmediate_Chat(Localization.Get('pos_select_closed'), true)", "-- (KuroLadder: no \"position selection closed\" line)", "replace"),
    ("mode_farm_generic.lua", "bot:ActionImmediate_Chat(Localization.Get('say_play_pos')..J.GetPosition(bot), false)", "-- (KuroLadder: no \"I will play position\" line)", "replace"),
    ("mode_farm_generic.lua", "bot:ActionImmediate_Chat(Localization.Get('pos_select_closed'), true)", "-- (KuroLadder: no \"position selection closed\" line)", "replace"),
]
HOOKS += ENGINE_HOOKS          # last: the engine's wrappers sit outside every other hook


def apply_hooks(bots_dir):
    for name, anchor, text, *how in HOOKS:
        path = os.path.join(bots_dir, name)
        src = open(path, encoding="utf-8").read()
        if how and how[0] == "replace":
            if src.count(anchor) != 1:
                raise RuntimeError("bot script changed: %s has %d of '%s'" % (name, src.count(anchor), anchor))
            src = src.replace(anchor, text)
        elif how and how[0] == "prepend":
            src = text + src
        elif anchor is None:
            src = src.rstrip("\n") + "\n" + text
        else:
            i = src.rfind(anchor)
            if i < 0:
                raise RuntimeError("bot script changed: %s has no '%s'" % (name, anchor))
            src = src[:i] + text.lstrip("\n") + src[i:]
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(src)


def _copy_script(dest):
    """Open Hyper AI's bots/ folder with our overlay on top, plus a marker with the script version."""
    shutil.copytree(UPSTREAM_BOTS, dest)
    src = os.path.join(OVERLAY, "bots")
    for base, _, files in os.walk(src):
        rel = os.path.relpath(base, src)
        os.makedirs(os.path.join(dest, rel), exist_ok=True)
        for f in files:
            shutil.copy2(os.path.join(base, f), os.path.join(dest, rel, f))
    src = os.path.join(ENGINE, "bots")
    for base, _, files in os.walk(src):
        rel = os.path.relpath(base, src)
        os.makedirs(os.path.join(dest, rel), exist_ok=True)
        for f in files:
            if f.endswith(".lua"):
                shutil.copy2(os.path.join(base, f), os.path.join(dest, rel, f))
    apply_hooks(dest)
    pin = open(os.path.join(os.path.dirname(UPSTREAM_BOTS), "PINNED.txt"), encoding="utf-8").read().strip()
    with open(os.path.join(dest, MARKER), "w", encoding="utf-8") as f:
        f.write("KuroLadder bot script %s\n%s\nbuild %s\n" % (SCRIPT_VERSION, pin, build_id()))
    return dest


_BUILD_ID = None


def build_id():
    """A fingerprint of what _copy_script installs: the pinned script, our overlay, the engine (bots/kl) and the hooks.
    Written into the marker, so a copy of the same version but other files (a test build, an older engine) is
    replaced too, not only one of another version."""
    global _BUILD_ID
    if _BUILD_ID is None:
        h = hashlib.sha1()
        for root, only_lua in ((UPSTREAM_BOTS, False), (os.path.join(OVERLAY, "bots"), False), (os.path.join(ENGINE, "bots"), True)):
            for base, dirs, files in os.walk(root):
                dirs.sort()
                for f in sorted(files):
                    if only_lua and not f.endswith(".lua"):
                        continue
                    path = os.path.join(base, f)
                    h.update(os.path.relpath(path, HERE).replace("\\", "/").encode("utf-8"))
                    with open(path, "rb") as fh:
                        h.update(fh.read())
        h.update(repr(HOOKS).encode("utf-8"))
        _BUILD_ID = h.hexdigest()[:12]
    return _BUILD_ID


def build_pinned(dest):
    if os.path.isdir(dest):
        shutil.rmtree(dest)
    return _copy_script(dest)


def _marker(p):
    try:
        with open(os.path.join(p["bots"], MARKER), encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def installed_version(p):
    text = _marker(p)
    if text is None:
        return None
    m = re.search(r"script (\S+)", text.split("\n", 1)[0])
    return m.group(1) if m else "unknown"


def installed_build(p):
    m = re.search(r"^build (\S+)", _marker(p) or "", flags=re.M)
    return m.group(1) if m else None


def install_script(p):
    """Put our script (the pinned Open Hyper AI base, our overlay and the engine in bots/kl) in vscripts/bots. A copy
    of ours of another version or build is replaced; a bots folder that isn't ours is moved aside, never deleted.
    The new copy is built beside the old one and swapped in, so a failed install leaves the old folder as it was."""
    have = installed_version(p)
    if have == SCRIPT_VERSION and installed_build(p) == build_id():
        return dict(changed=False, version=have)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    new = p["bots"] + ".kl_new"
    if os.path.isdir(new) and not os.path.islink(new):
        shutil.rmtree(new, ignore_errors=True)
    _copy_script(new)
    backup = old = None
    if os.path.lexists(p["bots"]):
        if have is None or os.path.islink(p["bots"]):
            backup = p["bots"] + "_backup_" + stamp      # not ours (or a link someone made): kept as it is
            dest = backup
        else:
            old = p["bots"] + ".kl_old_" + stamp           # an older copy of our own script
            dest = old
        try:
            os.rename(p["bots"], dest)
        except OSError as e:
            shutil.rmtree(new, ignore_errors=True)
            raise ValueError("Could not replace the bot script in %s (is Dota 2 running? Close it and try again): %s" % (p["bots"], e))
    os.rename(new, p["bots"])
    if old is not None:
        shutil.rmtree(old, ignore_errors=True)
    return dict(changed=True, version=SCRIPT_VERSION, build=build_id(), backup=backup, was=have)


# --------------------------------------------------------------------------- live stats (Game State Integration)
def write_gsi_config(p, port, token):
    os.makedirs(p["gsi_dir"], exist_ok=True)
    text = ('"KuroLadder"\r\n{\r\n\t"uri"\t"http://127.0.0.1:%d/"\r\n\t"timeout"\t"5.0"\r\n\t"buffer"\t"0.5"\r\n'
            '\t"throttle"\t"1.0"\r\n\t"heartbeat"\t"10.0"\r\n\t"auth"\r\n\t{\r\n\t\t"token"\t"%s"\r\n\t}\r\n'
            '\t"data"\r\n\t{\r\n\t\t"provider"\t"1"\r\n\t\t"map"\t"1"\r\n\t\t"player"\t"1"\r\n\t\t"hero"\t"1"\r\n\t}\r\n}\r\n') % (port, token)
    path = os.path.join(p["gsi_dir"], GSI_NAME)
    old = open(path, encoding="utf-8").read() if os.path.isfile(path) else None
    if old != text:
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(text)
    return path


def new_token():
    return secrets.token_hex(16)


# --------------------------------------------------------------------------- console log
def ensure_autoexec(p):
    """Add one line to autoexec.cfg (kept if the user has their own) so Dota copies its console to a file."""
    path = p["autoexec"]
    text = open(path, encoding="utf-8", errors="replace").read() if os.path.isfile(path) else ""
    if AUTOEXEC_LINE in text:
        return False
    add = ("" if text.endswith("\n") or not text else "\r\n") + "// KuroLadder: copy the console to a file so the app can read bot status lines\r\n" + AUTOEXEC_LINE + "\r\n"
    with open(path, "a", encoding="utf-8", newline="") as f:
        f.write(add)
    return True


def find_log(p):
    best = None
    for c in p["logs"]:
        if os.path.isfile(c) and (best is None or os.path.getmtime(c) > os.path.getmtime(best)):
            best = c
    return best or p["logs"][0]


# --------------------------------------------------------------------------- lineup
def _lua_str(s):
    s = re.sub(r"[\r\n\t]", " ", str(s))[:32]
    return "'" + s.replace("\\", "\\\\").replace("'", "\\'") + "'"


def _lua_list(items):
    return "{\n" + "".join("    %s,\n" % _lua_str(i) for i in items) + "}"


def render_lineup(lineup_id, radiant_names, dire_names, radiant_heroes=None, dire_heroes=None, template=TEMPLATE,
                  skill=None, knobs=None, human_role=None, traits=None, seats=None, engine=None):
    """Open Hyper AI's Customize file with our names, picks and id. Heroes: internal names or 'Random'."""
    s = open(template, encoding="utf-8").read()

    def sub(pattern, repl):
        nonlocal s
        new, n = re.subn(pattern, lambda m: repl, s, flags=re.S)
        if n != 1:
            raise ValueError("lineup template changed: %s matched %d times" % (pattern, n))
        s = new
    sub(r"Customize\.Allow_AI_GPT_Response = \w+", "Customize.Allow_AI_GPT_Response = false")
    sub(r"Customize\.Ban = \{.*?\n\}", "Customize.Ban = " + _lua_list(BLOCKED_HEROES))
    sub(r"Customize\.Radiant_Heros = \{.*?\n\}", "Customize.Radiant_Heros = " + _lua_list(radiant_heroes or ["Random"]))
    sub(r"Customize\.Dire_Heros = \{.*?\n\}", "Customize.Dire_Heros = " + _lua_list(dire_heroes or ["Random"]))
    sub(r"Customize\.Radiant_Names = \{.*?\n\}", "Customize.Radiant_Names = " + _lua_list(radiant_names or ["Random"]))
    sub(r"Customize\.Dire_Names = \{.*?\n\}", "Customize.Dire_Names = " + _lua_list(dire_names or ["Random"]))
    extra = "Customize.KuroLineupId = %s\n" % _lua_str(lineup_id)
    if human_role:      # the person's role; Radiant_Heros is then listed by role, 'Random' in theirs (see _ROLE_HOOK)
        extra += "Customize.KuroHumanRole = %d\n" % int(human_role)
    if skill:           # {"npc_dota_hero_x": mmr, ..., "radiant": team average, "dire": team average}
        extra += "Customize.KuroSkill = {\n" + "".join("    [%s] = %d,\n" % (_lua_str(k), int(v)) for k, v in skill.items()) + "}\n"
    if traits:          # {"npc_dota_hero_x": {"aggr": 0..1, "greed": .., "aware": .., "team": ..}}: how each bot leans (kuro/skill.lua)
        extra += "Customize.KuroTraits = {\n" + "".join("    [%s] = { %s },\n" % (_lua_str(k), ", ".join("%s = %.2f" % (n, float(x)) for n, x in sorted(v.items()) if n in ("aggr", "greed", "aware", "team"))) for k, v in traits.items()) + "}\n"
    if seats:           # {"radiant": {role 1..5: {"mmr": .., "aggr": .., ...}}, "dire": {...}}: rating and leanings by team and role.
        # Read before the by-hero tables: a bot whose hero the person took plays another hero, but the same seat.
        def seat(v):
            parts = ["mmr = %d" % int(v["mmr"])] if v.get("mmr") is not None else []
            parts += ["%s = %.2f" % (n, float(v[n])) for n in ("aggr", "greed", "aware", "team") if v.get(n) is not None]
            return "{ " + ", ".join(parts) + " }"
        extra += "Customize.KuroSeats = {\n"
        for side in ("radiant", "dire"):
            rows = seats.get(side) or {}
            extra += "    %s = {\n" % side + "".join("        [%d] = %s,\n" % (int(r), seat(rows[r])) for r in sorted(rows, key=int) if 1 <= int(r) <= 5) + "    },\n"
        extra += "}\n"
    if engine:          # which bots run the new engine (bots/kl): "kl" / "base" for everyone, or by hero / team / default.
        # Absent: a bot runs it when its hero has a kl/heroes module (kl/entry.lua).
        if isinstance(engine, str):
            engine = {"default": engine}
        extra += "Customize.KuroEngine = {\n" + "".join("    [%s] = %s,\n" % (_lua_str(k), _lua_str(v)) for k, v in engine.items() if v in ("kl", "base")) + "}\n"
    if knobs:
        extra += "Customize.KuroKnobs = {\n" + "".join("    [%s] = %s,\n" % (_lua_str(k), float(v)) for k, v in knobs.items()) + "}\n"
    sub(r"\nreturn Customize", "\n" + extra + "\nreturn Customize")
    return "-- Written by KuroLadder for one game. It is replaced before every game.\n" + s


def write_lineup(p, *a, **kw):
    text = render_lineup(*a, **kw)
    os.makedirs(os.path.dirname(p["customize"]), exist_ok=True)
    if os.path.isfile(p["customize"]):
        head = open(p["customize"], encoding="utf-8", errors="replace").read(200)
        if "KuroLadder" not in head:                     # the user's own Customize file: keep a copy once
            bak = p["customize"] + ".user_backup"
            if not os.path.exists(bak):
                shutil.copy2(p["customize"], bak)
    with open(p["customize"], "w", encoding="utf-8", newline="") as f:
        f.write(text)
    return p["customize"]


def prepare(dota_root, port, token):
    """Everything Dota needs before a game. Returns the paths."""
    p = paths(dota_root)
    install_script(p)
    write_gsi_config(p, port, token)
    # (no console-log line: Dota has no con_logfile command; the replay is the result source)
    return p


def launch_url():
    return "steam://run/570//-gamestateintegration/"
