"""Hero / ability / item data tables for the engine (bots/kl/data, INTERFACES.md section 6).

Checks: the generated Lua loads in LuaJIT 2.1 and Lua 5.1, known 7.42a values, every pool hero is there with a
usable bar, the curated layer resolves against the game data, and the generator reproduces the committed files.
"""
import json
import os
import subprocess
import sys
import tempfile

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
DOTA = os.path.dirname(HERE)
REPO = os.path.dirname(os.path.dirname(os.path.dirname(DOTA)))
DATA = os.path.join(DOTA, "engine", "bots", "kl", "data")
JSON_PATH = os.path.join(DOTA, "engine", "herodata.json")
GEN = os.path.join(REPO, "tools", "herodata", "gen_herodata.py")
sys.path.insert(0, os.path.join(REPO, "tools"))

FILES = ("abilities", "heroes", "items", "units")


def _runtimes():
    out = []
    for name in ("luajit21", "lua51"):
        try:
            mod = __import__("lupa." + name, fromlist=["LuaRuntime"])
        except ImportError:
            continue
        out.append((name, mod))
    return out


@pytest.fixture(scope="module")
def lua_tables():
    """{runtime: {file: lua table}} loaded with loadstring, the way the bot VM compiles them."""
    res = {}
    for name, mod in _runtimes():
        rt = mod.LuaRuntime(unpack_returned_tuples=True)
        load = rt.eval("function(s, n) local f, e = loadstring(s, '=' .. n); if not f then error(e) end "
                       "return f() end")
        res[name] = {}
        for fn in FILES:
            src = open(os.path.join(DATA, fn + ".lua"), encoding="utf-8").read()
            res[name][fn] = (rt, load(src, fn))
    return res


@pytest.fixture(scope="module")
def data():
    return json.load(open(JSON_PATH, encoding="utf-8"))


def _arr(t):
    """Lua array or number -> python list/number."""
    if isinstance(t, (int, float, bool, str)) or t is None:
        return t
    n = len(t)
    return [t[i] for i in range(1, n + 1)]


def test_both_runtimes_available():
    names = [n for n, _ in _runtimes()]
    assert "luajit21" in names and "lua51" in names


def test_lua_loads_and_has_version(lua_tables):
    for rt_name, files in lua_tables.items():
        for fn, (rt, t) in files.items():
            assert t["version"] == "7.42a", (rt_name, fn)
            count = rt.eval("function(t) local c = 0 for _ in pairs(t) do c = c + 1 end return c end")(t)
            assert count > 50, (rt_name, fn, count)


def test_lua_is_plain_data(lua_tables):
    """No functions, no nils in arrays (no '#' surprises), numbers per level as arrays."""
    check = """function(t)
      local bad = {}
      local function walk(x, path, depth)
        if depth > 8 then return end
        for k, v in pairs(x) do
          local tv = type(v)
          if tv == "function" or tv == "userdata" then bad[#bad + 1] = path .. "." .. tostring(k) end
          if tv == "table" then
            local n, m = #v, 0
            for kk in pairs(v) do if type(kk) == "number" then m = m + 1 end end
            if v[1] ~= nil and m ~= n then bad[#bad + 1] = path .. "." .. tostring(k) .. " (holes)" end
            walk(v, path .. "." .. tostring(k), depth + 1)
          end
        end
      end
      walk(t, "", 0)
      return #bad, bad[1] or ""
    end"""
    for rt_name, files in lua_tables.items():
        for fn, (rt, t) in files.items():
            n, first = rt.eval(check)(t)
            assert n == 0, (rt_name, fn, first)


# ----------------------------------------------------------------------------------------------- known values
def test_ember_spirit_sleight_and_chains(lua_tables):
    for rt_name, files in lua_tables.items():
        A = files["abilities"][1]
        s = A["ember_spirit_sleight_of_fist"]
        assert _arr(s["radius"]) == [250, 350, 450, 550]
        assert _arr(s["cd"]) == [13, 11, 9, 7]
        assert s["castRange"] == 650 and s["behavior"] == "point"
        assert _arr(s["values"]["bonus_hero_damage"]) == [40, 80, 120, 160]
        c = A["ember_spirit_searing_chains"]
        assert _arr(c["effect"]["root"]) == [1.25, 1.75, 2.25, 2.75]
        assert _arr(c["duration"]) == [1.25, 1.75, 2.25, 2.75]
        assert c["radius"] == 400 and c["maxTargets"] == 2 and c["dmgType"] == "magical"
        assert _arr(c["cd"]) == [13, 12, 11, 10]
        assert c["mods"]["duration"]["talents"]["special_bonus_unique_ember_spirit_2"] == "+0.8"
        tags = _arr(c["tags"])
        assert "root" in tags and "nuke" in tags


def test_sand_king_burrowstrike(lua_tables):
    A = lua_tables["luajit21"]["abilities"][1]
    b = A["sandking_burrowstrike"]
    assert _arr(b["effect"]["stun"]) == [1.2, 1.4, 1.6, 1.8]
    assert _arr(b["damage"]) == [80, 150, 220, 290]
    assert _arr(b["castRange"]) == [550, 625, 700, 775]
    assert _arr(b["cd"]) == [14, 13, 12, 11]
    assert b["width"] == 150 and b["speed"] == 2000 and b["travel"] == "linear"
    assert b["pierce"] is False and b["dmgType"] == "magical"
    assert {"stun", "init", "escape"} <= set(_arr(b["tags"]))


def test_queen_of_pain_blink(lua_tables):
    A = lua_tables["lua51"]["abilities"][1]
    b = A["queenofpain_blink"]
    assert _arr(b["castRange"]) == [1075, 1150, 1225, 1300]
    assert _arr(b["cd"]) == [12, 10, 8, 6]
    assert b["castPoint"] == 0.33 and b["mana"] == 65
    assert _arr(b["effect"]["blink"]) == [1075, 1150, 1225, 1300]
    assert b["team"] == "self" and {"escape", "gapclose"} <= set(_arr(b["tags"]))


def test_dragon_knight_dragon_tail(lua_tables):
    A = lua_tables["luajit21"]["abilities"][1]
    t = A["dragon_knight_dragon_tail"]
    assert _arr(t["effect"]["stun"]) == [1.8, 2.0, 2.2, 2.4]
    assert _arr(t["damage"]) == [60, 90, 120, 150]
    assert t["behavior"] == "target" and "stun" in _arr(t["tags"])


def test_other_known_spells(data):
    A = data["abilities"]
    assert A["lion_voodoo"]["effect"]["hex"] == [2, 2.4, 2.8, 3.2]
    assert A["axe_berserkers_call"]["effect"]["taunt"] == [2.1, 2.4, 2.7, 3.0]
    assert A["bane_fiends_grip"]["effect"]["stun"] == [4.75, 5.25, 5.75]
    assert A["bane_fiends_grip"]["channel"] == [4.75, 5.25, 5.75]
    assert A["juggernaut_omni_slash"]["pierce"] is True
    assert A["pudge_meat_hook"]["pierce"] is True and A["pudge_meat_hook"]["travel"] == "linear"
    assert A["storm_spirit_ball_lightning"]["behavior"] == "point"
    assert A["shadow_shaman_shackles"]["flags"]["channel"] is True
    assert A["queenofpain_scream_of_pain"]["team"] == "enemy"


def test_heroes_attack_numbers(data):
    H = {k: v["engine"] for k, v in data["heroes"].items()}
    e = H["npc_dota_hero_ember_spirit"]
    assert e["melee"] and e["range"] == 150 and e["attackPoint"] == 0.4 and e["bat"] == 1.7
    assert e["projSpeed"] == 0 and e["turn"] == 0.8 and e["attr"] == "agi"
    assert e["baseDmg"] == [30 + 21, 34 + 21]
    q = H["npc_dota_hero_queenofpain"]
    assert not q["melee"] and q["projSpeed"] > 0 and q["range"] > 300
    for hn, h in H.items():
        assert h["attackPoint"] and h["bat"] and h["ms"] and h["turn"], hn
        assert h["melee"] or h["projSpeed"] > 0, hn
        if h["attr"] == "all":
            assert abs(h["baseDmg"][0] - (h["dmgMin"] + 0.45 * (h["str"] + h["agi"] + h["int"]))) < 0.01


# ----------------------------------------------------------------------------------------------- coverage
def test_every_pool_hero_present(lua_tables, data):
    pools = json.load(open(os.path.join(DOTA, "heroes.json"), encoding="utf-8"))
    H = lua_tables["luajit21"]["heroes"][1]
    A = lua_tables["luajit21"]["abilities"][1]
    for hn in pools:
        h = H[hn]
        assert h is not None, hn
        bar = _arr(h["abilities"])
        assert len(bar) >= 4, (hn, bar)
        for an in bar:
            assert A[an] is not None, (hn, an)
        if hn != "npc_dota_hero_invoker":          # Invoker's bar has no ultimate-type ability in the data
            assert any(A[an]["ult"] for an in bar), hn
        assert len(_arr(h["talents"][10])) == 2, hn
        assert data["heroes"][hn]["engine"]["roles"], hn


def test_bar_spells_have_intents(data):
    """Every castable spell on a pool hero's bar carries at least one judgment tag (they drive the bots)."""
    pools = json.load(open(os.path.join(DOTA, "heroes.json"), encoding="utf-8"))
    judgment = {"nuke", "escape", "gapclose", "save", "heal", "buff", "debuff", "summon", "farm", "wave", "vision",
                "init", "steroid", "harass", "dispel", "push"}
    missing = []
    for hn in pools:
        for an in data["heroes"][hn]["engine"]["abilities"]:
            a = data["abilities"][an]
            if a["behavior"] == "passive" or a["flags"]["hidden"]:
                continue
            if a["source"] != "curated" or not (set(a["tags"]) & judgment):
                if not an.endswith(("_stop", "_cancel", "_end", "_release", "_toggle", "_return", "return")):
                    missing.append(an)
    assert missing == [], missing


def test_tag_and_effect_vocabulary(data):
    from herodata import build as B
    allowed = B.JUDGMENT_TAGS | set(B.EFFECT_TAGS.values()) | {"aoe", "channel", "dot", "global"}
    for coll in ("abilities", "items"):
        for an, a in data[coll].items():
            assert set(a["tags"]) <= allowed, (an, set(a["tags"]) - allowed)
            assert set(a["effect"]) <= B.EFFECT_KEYS, an
            assert a["team"] in (None, "enemy", "ally", "both", "self"), an
            assert a["travel"] in ("instant", "tracking", "linear", "delay", "attack"), an
            assert a["behavior"] in ("target", "point", "none", "passive", "toggle", "vector"), an


def test_curated_resolves_against_game_data(data):
    assert data["problems"] == []


def test_items_with_actives(data):
    I = data["items"]
    assert I["item_black_king_bar"]["effect"]["immune"]
    assert I["item_sheepstick"]["effect"]["hex"]
    assert I["item_blink"]["castRange"] == 1200 and I["item_blink"]["team"] == "self"
    assert I["item_force_staff"]["active"] and I["item_force_staff"]["cost"] > 0
    assert I["item_power_treads"]["recipe"]
    actives = [k for k, v in I.items() if v["active"]]
    assert len(actives) > 100
    assert I["item_black_king_bar"]["passive"]["str"] > 0


def test_units(data):
    U = data["units"]
    m = U["npc_dota_creep_goodguys_melee"]
    assert m["hp"] == 550 and m["dmg"] == [19, 23] and m["attackPoint"] == 0.467 and m["melee"]
    r = U["npc_dota_creep_badguys_ranged"]
    assert r["projSpeed"] == 900 and r["range"] == 500
    t = U["npc_dota_goodguys_tower1_top"]
    assert t["range"] == 700 and t["hp"] == 1800
    assert U["npc_dota_roshan"]["hp"] > 3000


# ----------------------------------------------------------------------------------------------- generator
def test_kv_parser():
    from herodata import kv
    txt = ('// c\n"A"\n{\n\t"x"\t"1" // tail\n\t"y" "2 3" [$WIN32]\n\t"b" { "k" "v" }\n\t"b" { "k2" "v2" }\n'
           '\tbare\tword\n}\n#base "other.txt"\n')
    d, dirs = kv.parse("﻿" + txt.replace("\n", "\r\n"))
    assert d["A"]["x"] == "1" and d["A"]["y"] == "2 3" and d["A"]["bare"] == "word"
    assert d["A"]["b"] == {"k": "v", "k2": "v2"}
    assert dirs == ['#base "other.txt"']


def test_curated_parser_rejects_typos():
    from herodata import build as B
    with pytest.raises(ValueError):
        B.parse_curated("x_y | nuke stunn | |")
    with pytest.raises(ValueError):
        B.parse_curated("x_y | nuke | stunned=1 |")
    c = B.parse_curated("@ember_spirit\n~searing_chains | nuke | root=duration | radius=radius\n")
    assert c["ember_spirit_searing_chains"]["effects"] == {"root": "duration"}


def test_generator_reproduces_committed_lua():
    with tempfile.TemporaryDirectory() as tmp:
        j = os.path.join(tmp, "h.json")
        with open(JSON_PATH, encoding="utf-8") as f, open(j, "w", encoding="utf-8") as g:
            g.write(f.read())
        subprocess.check_call([sys.executable, GEN, "--from-json", "--json", j, "--lua-dir", tmp],
                              stdout=subprocess.DEVNULL)
        for fn in FILES:
            a = open(os.path.join(tmp, fn + ".lua"), encoding="utf-8").read()
            b = open(os.path.join(DATA, fn + ".lua"), encoding="utf-8").read()
            assert a == b, fn
