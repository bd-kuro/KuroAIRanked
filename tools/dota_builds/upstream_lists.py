"""Load every upstream BotLib/hero_*.lua under lupa with a permissive mock of the bot API and write down what Open Hyper AI
itself would buy and skill per role: $KL_BUILDS_DATA/upstream_builds.json
{hero: {pos_N: {buy:[...], sell:[...], ability:[...], talent:[...]}}}"""
import os as _os
DATA = _os.environ.get("KL_BUILDS_DATA", "/home/claude/builds_data") + "/"          # raw downloads and what is worked out from them
CRAWL = _os.environ.get("KL_CRAWL", "/home/claude/crawl") + "/"                     # the earlier replay crawl (by medal)
REPO = _os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
DOTA = _os.path.join(REPO, "app", "kuroladder", "dota")
import json, os, sys, glob, lupa
BOTS = sys.argv[1] if len(sys.argv) > 1 else _os.path.join(DOTA, "upstream", "bots")
MOCK = r'''
local BOTS, HERO, ROLE = ...
local function stub() end
local any
local anymt = {}
anymt.__index = function(t, k) return any end
anymt.__call = function() return any end
anymt.__len = function() return 0 end
anymt.__concat = function() return '' end
anymt.__lt = function() return false end
anymt.__le = function() return false end
anymt.__add = function() return 0 end anymt.__sub = function() return 0 end anymt.__mul = function() return 0 end anymt.__div = function() return 0 end
any = setmetatable({}, anymt)
local captured = {}
local bot = setmetatable({}, { __index = function(t, k)
	if k == 'GetUnitName' then return function() return HERO end end
	if k == 'GetAbilityInSlot' then return function() return nil end end
	if k == 'GetAbilityByName' then return function() return any end end
	return function() return any end
end })
local env = setmetatable({}, { __index = function(t, k) local v = _G[k] if v ~= nil then return v end return any end })
env.GetBot = function() return bot end
env.GetScriptDirectory = function() return BOTS end
env.RandomInt = function(a, b) return a end
env.RandomFloat = function(a, b) return a end
env.print = stub
env.GetTeam = function() return 2 end
env.DotaTime = function() return 0 end
local J = setmetatable({}, { __index = function() return any end })
J.Skill = setmetatable({
	GetTalentList = function() return { 't1', 't2', 't3', 't4', 't5', 't6', 't7', 't8' } end,
	GetAbilityList = function() return { 'a1', 'a2', 'a3', 'a4', 'a5', 'a6', 'a7', 'a8' } end,
	GetRandomBuild = function(t) return t[1] end,
	GetTalentBuild = function(t)
		return { (t['t10'][1] == 0 and 1 or 2), (t['t15'][1] == 0 and 3 or 4), (t['t20'][1] == 0 and 5 or 6), (t['t25'][1] == 0 and 7 or 8),
			(t['t10'][1] == 0 and 2 or 1), (t['t15'][1] == 0 and 4 or 3), (t['t20'][1] == 0 and 6 or 5), (t['t25'][1] == 0 and 8 or 7) }
	end,
	GetSkillList = function() return {} end,
}, { __index = function() return any end })
J.Item = setmetatable({ GetRoleItemsBuyList = function() return ROLE end }, { __index = function() return any end })
J.Role = setmetatable({ IsPvNMode = function() return false end, IsAllShadow = function() return false end }, { __index = function() return any end })
J.GetPosition = function() return tonumber(string.sub(ROLE, 5)) end
J.SetUserHeroInit = function(a, t, b, s) captured.ability, captured.talent, captured.buy, captured.sell = a, t, b, s return a, t, b, s end
env.require = function(name) if string.find(name, 'jmz_func') then return J end return any end
env.dofile = function(name) return any end
local f, err = loadfile(BOTS .. '/BotLib/' .. string.gsub(HERO, 'npc_dota_', '') .. '.lua', 't', env)
if not f then return nil, err end
local ok, e = pcall(f)
if captured.buy == nil then return nil, tostring(e) end
return captured
'''
def tolist(t):
    if t is None: return None
    try:
        return [t[i] if isinstance(t[i], (int, str)) else str(t[i]) for i in range(1, len(t) + 1)]
    except Exception:
        return None
out, errors = {}, {}
for f in sorted(glob.glob(os.path.join(BOTS, "BotLib", "hero_*.lua"))):
    hero = "npc_dota_" + os.path.basename(f)[:-4]
    out[hero] = {}
    for pos in range(1, 6):
        lua = lupa.LuaRuntime(unpack_returned_tuples=True)
        r = lua.execute("return (function(...) " + MOCK + " end)(...)") if False else lua.eval("function(...) " + MOCK + " end")(BOTS, hero, "pos_%d" % pos)
        cap, err = (r if isinstance(r, tuple) else (r, None))
        if cap is None:
            errors[hero] = str(err)[:200]; continue
        out[hero]["pos_%d" % pos] = dict(buy=tolist(cap.buy), sell=tolist(cap.sell), ability=tolist(cap.ability), talent=tolist(cap.talent))
json.dump(out, open(DATA + "upstream_builds.json", "w"), indent=0)
print(len(out), "heroes;", "errors:", errors)
bad = [(h, p) for h, d in out.items() for p, v in d.items() if not v["buy"] or not v["ability"]]
print("missing lists:", bad[:20], len(bad))
import collections
print("ability list lengths:", collections.Counter(len(v["ability"] or []) for d in out.values() for v in d.values()))
print("non-15:", sorted({h for h, d in out.items() for v in d.values() if v["ability"] and len(v["ability"]) != 15}))
print(out["npc_dota_hero_queenofpain"]["pos_2"])
