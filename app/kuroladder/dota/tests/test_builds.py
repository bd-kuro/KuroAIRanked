"""Tests for the bots' builds (overlay/bots/kuro/builds.lua and its data). There is no Dota client here: the Lua runs
under lupa against a mock of the bot API.  python -m pytest app/kuroladder/dota/tests/test_builds.py -q
(or python app/kuroladder/dota/tests/test_builds.py -v  to print example builds)"""
import json, os, re, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from dota import setup

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OVERLAY_BOTS = os.path.join(HERE, "overlay", "bots")
UPSTREAM = os.path.join(HERE, "upstream", "bots")
POOL = json.load(open(os.path.join(HERE, "heroes.json"), encoding="utf-8"))
HEROES = [h for h in sorted(POOL) if h not in setup.BLOCKED_HEROES]
SKILLS = (0.1, 0.5, 0.9)


def known_items():
    """Every item name the pinned Open Hyper AI script can buy: the ones it has a component table for, and its basic items."""
    src = open(os.path.join(UPSTREAM, "FunLib", "aba_item.lua"), encoding="utf-8").read()
    src = "\n".join(l for l in src.split("\n") if not l.strip().startswith("--"))
    composite = set(re.findall(r"^Item\[\s*['\"](item_[a-z0-9_]+)['\"]\s*\]\s*=", src, flags=re.M))
    m = re.search(r"Item\['sBasicItems'\]\s*=\s*\{(.*?)\n\}", src, flags=re.S)
    basic = set(re.findall(r"['\"](item_[a-z0-9_]+)['\"]", "\n".join(l.split("--")[0] for l in m.group(1).split("\n"))))
    return composite | basic | {"item_aghanims_shard"}


def runtime(customize="{}", script_dir=OVERLAY_BOTS, seed=12345):
    from lupa import lua51
    lua = lua51.LuaRuntime(unpack_returned_tuples=True)
    lua.execute('''
    local dir, customize, seed = ...
    package.path = '?.lua'
    package.preload["game/Customize/general"] = function() return customize end
    TEAM_RADIANT, TEAM_DIRE = 2, 3
    kuroClock = 0
    local x = seed
    local function r() x = (x * 16807) % 2147483647 return (x - 1) / 2147483646 end
    function GetScriptDirectory() return dir end
    function RandomFloat(a, b) return a + (b - a) * r() end
    function RandomInt(a, b) return a + math.floor(r() * (b - a + 1)) end
    function DotaTime() return kuroClock end
    function NewBot(hero, pid, role)
        local bot = { assignedRole = role }
        function bot:GetUnitName() return hero end
        function bot:GetTeam() return TEAM_RADIANT end
        function bot:GetPlayerID() return pid or 0 end
        function bot:IsAlive() return true end
        return bot
    end
    ''', script_dir, lua.eval(customize), seed)
    return lua


def load_builds(lua):
    return lua.eval("require(GetScriptDirectory() .. '/kuro/builds')")


def data(lua):
    return lua.eval("require(GetScriptDirectory() .. '/kuro/builds_data')")


def tolist(t):
    return [t[i] for i in range(1, len(t) + 1)] if t is not None else None


def test_lua_files_load():
    from lupa import lua51
    runtimes = [lua51]
    try:
        from lupa import luajit21
        runtimes.append(luajit21)
    except ImportError:
        pass
    for rt in runtimes:
        lua = rt.LuaRuntime()
        check = lua.eval("function(s, name) local f, e = loadstring(s, name) return e end")
        for name in ("builds.lua", "builds_data.lua"):
            err = check(open(os.path.join(OVERLAY_BOTS, "kuro", name), encoding="utf-8").read(), name)
            assert err is None, err
        # the data file is one big table: it has to run, not only compile, in the game's Lua (LuaJIT)
        n = lua.eval("function(s) local d = loadstring(s)() local n = 0 for _ in pairs(d.heroes) do n = n + 1 end return n end")(
            open(os.path.join(OVERLAY_BOTS, "kuro", "builds_data.lua"), encoding="utf-8").read())
        assert n > 100
    lua = runtime()
    B, D = load_builds(lua), data(lua)
    assert B is not None and B.Pick is not None and B.Apply is not None and B.Allow is not None
    assert D.heroes is not None and D["items"] is not None and D.rank is not None and D.pub is not None


def test_every_item_name_is_known_to_the_script():
    known = known_items() | {"item_double_branches", "item_double_tango", "item_double_circlet", "item_double_gauntlets"}
    lua = runtime()
    D = data(lua)
    bad, n = set(), 0
    for name in D["items"]:
        if name not in known: bad.add(("items", name))
    for hero in D.heroes:
        for pos in D.heroes[hero]:
            E = D.heroes[hero][pos]
            names = tolist(E.start) + [E.build[i][1] for i in range(1, len(E.build) + 1)] + tolist(E.alts) + tolist(E.sell)
            n += len(names)
            bad |= {(hero, pos, x) for x in names if x not in known}
            assert len(tolist(E.sell)) % 2 == 0
    for cls in D.pub:
        bad |= {("pub", D.pub[cls][i][1]) for i in range(1, len(D.pub[cls]) + 1) if D.pub[cls][i][1] not in known}
    assert not bad, sorted(bad)[:20]
    assert n > 2000
    # the pretend items (two branches at once ...) are only the ones Open Hyper AI's own hero files use
    used = set()
    for f in os.listdir(os.path.join(UPSTREAM, "BotLib")):
        used |= set(re.findall(r"['\"](item_double_[a-z_]+)['\"]", open(os.path.join(UPSTREAM, "BotLib", f), encoding="utf-8", errors="replace").read()))
    assert {"item_double_branches", "item_double_tango", "item_double_circlet", "item_double_gauntlets"} <= used


def test_data_covers_the_pool():
    lua = runtime()
    D = data(lua)
    have = {(h, int(p)) for h in D.heroes for p in D.heroes[h]}
    played = [(h, p + 1) for h in HEROES for p in range(5) if POOL[h]["pos"][p] >= 30]
    missing = [x for x in played if x not in have]
    assert len(missing) <= 0.1 * len(played), missing
    # Heroes the old base cannot play stay banned from its drafts; the engine plays them, so their rows may exist
    # (tools/dota_builds/extra_heroes.py: Dark Willow, Io), and then every position has one.
    for h in setup.BLOCKED_HEROES:
        if D.heroes[h] is not None:
            assert all(D.heroes[h][p] is not None for p in range(1, 6)), h


def pick(lua, B, hero, pos, s, seed, persona=None):
    p = lua.table_from(persona or {})
    return B.Pick(hero, pos, s, p, seed)


def test_pick_for_every_hero_and_role(verbose=False):
    lua = runtime()
    B, D = load_builds(lua), data(lua)
    known = known_items() | {"item_double_branches", "item_double_tango", "item_double_circlet", "item_double_gauntlets"}
    notes = {s: 0 for s in SKILLS}
    bkb = {s: [0, 0] for s in SKILLS}
    count = none = skill_orders = 0
    for hero in HEROES:
        for pos in range(1, 6):
            E = D.heroes[hero][pos] if D.heroes[hero] is not None else None
            for s in SKILLS:
                for seed in range(1, 13):
                    r = pick(lua, B, hero, pos, s, seed * 7717)
                    if E is None:
                        assert r is None
                        none += 1
                        continue
                    assert r is not None, (hero, pos, s, seed)
                    count += 1
                    buy = tolist(r.buy)
                    assert len(buy) >= 6 and all(x in known for x in buy), (hero, pos, buy)
                    big = [x for x in buy if x not in ("item_tango", "item_branches", "item_circlet", "item_gauntlets", "item_slippers", "item_mantle", "item_clarity",
                                                       "item_enchanted_mango", "item_faerie_fire", "item_blood_grenade", "item_bracer", "item_wraith_band",
                                                       "item_null_talisman", "item_magic_stick", "item_boots")]
                    assert len(big) == len(set(big)), (hero, pos, s, seed, buy)
                    if r.skills is not None:
                        skill_orders += 1
                        assert B.ValidOrder(r.skills, E.ult), (hero, pos, tolist(r.skills))
                        assert sorted(tolist(r.skills)) == sorted(tolist(B.Order(E)))
                    again = pick(lua, B, hero, pos, s, seed * 7717)
                    assert tolist(again.buy) == buy and tolist(again.notes) == tolist(r.notes)        # one seed, one build
                    notes[s] += len(tolist(r.notes))
                    top = [E.build[i][1] for i in range(1, len(E.build) + 1)]
                    if pos <= 3 and "item_black_king_bar" in top:
                        bkb[s][1] += 1
                        bkb[s][0] += "item_black_king_bar" in buy
    assert count > 3000 and skill_orders > 0.9 * count
    # worse the further down, and not perfect at the top
    assert notes[0.1] > notes[0.5] > notes[0.9] > 0, notes
    share = {s: bkb[s][0] / bkb[s][1] for s in SKILLS}
    assert share[0.1] < share[0.5] < share[0.9] <= 1.0, share
    if verbose:
        print("builds picked:", count, " hero-roles without data (Open Hyper AI's own build):", none // (len(SKILLS) * 12))
        print("mistakes per build at skill 0.1 / 0.5 / 0.9:", ["%.2f" % (notes[s] / (count / 3)) for s in SKILLS])
        print("cores that have a Black King Bar in the top build and still buy it:", {s: "%.2f" % share[s] for s in SKILLS})
    return notes, share


def test_gradual_not_steps():
    """The average number of mistakes falls steadily with skill: no cliff between two neighbouring skills."""
    lua = runtime()
    B, D = load_builds(lua), data(lua)
    sample = [(h, p) for h in HEROES[::4] for p in range(1, 6) if D.heroes[h] is not None and D.heroes[h][p] is not None]
    avg = []
    for step in range(0, 21):
        s = step / 20
        n = sum(len(tolist(pick(lua, B, h, p, s, 1000 + i * 31).notes)) for h, p in sample for i in range(30))
        avg.append(n / (len(sample) * 30))
    assert avg[0] > 3 * avg[-1]
    assert max(abs(a - b) for a, b in zip(avg, avg[1:])) < 0.35 * avg[0], avg
    return avg


CUSTOMIZE = '''{ KuroSkill = { npc_dota_hero_queenofpain = %d, radiant = 3000, dire = 3000 },
  KuroTraits = { npc_dota_hero_queenofpain = { aggr = 0.5, greed = 0.5, aware = 0.5, team = 0.5 } },
  KuroKnobs = { form_spread = 0%s } }'''

FAKE_J = '''
local names, talents, pos = ...
local J = { Skill = {} }
function J.GetPosition(bot) if pos == 'boom' then error('no position') end return pos end
function J.Skill.GetAbilityList(bot) return names end
function J.Skill.GetTalentList(bot) return talents end
return J
'''


def test_apply_with_a_mock_bot():
    up_ability = [3, 1, 1, 2, 3, 6, 3, 3, 2, 2, 6, 2, 1, 1, 6]               # Open Hyper AI's Queen of Pain
    up_talent = [1, 4, 5, 7, 2, 3, 6, 8]
    lua = runtime(CUSTOMIZE % (5700, ""))
    B, D = load_builds(lua), data(lua)
    E = D.heroes["npc_dota_hero_queenofpain"][2]
    names = lua.table("queenofpain_shadow_strike", "queenofpain_blink", "queenofpain_scream_of_pain", "generic_hidden", "generic_hidden", "queenofpain_sonic_wave")
    tal = lua.table("special_bonus_unique_queen_of_pain_1", "special_bonus_strength_7", "special_bonus_unique_queen_of_pain_4", "special_bonus_attack_damage_35",
                    "special_bonus_unique_queen_of_pain_2", "special_bonus_unique_queen_of_pain_3", "special_bonus_unique_queen_of_pain_6", "special_bonus_unique_queen_of_pain_7")
    J = lua.eval("function(...) " + FAKE_J + " end")(names, tal, 2)
    bot = lua.globals().NewBot("npc_dota_hero_queenofpain", 3, 2)
    base = (lua.table(*up_ability), lua.table(*up_talent), lua.table("item_tango", "item_boots"), lua.table("item_black_king_bar", "item_null_talisman"))
    a, t, b, s = B.Apply(bot, base[0], base[1], base[2], base[3], J)
    buy = tolist(b)
    assert buy[:3] == tolist(E.start)[:3] and "item_kaya_and_sange" in buy
    assert tolist(s)[:2] == ["item_black_king_bar", "item_null_talisman"]                 # Open Hyper AI's own sell pairs stay
    ability = tolist(a)
    assert sorted(ability) == sorted(up_ability) and ability[5] in (6, ability[5])
    assert sorted(tolist(t)) == list(range(1, 9)) and all(tolist(t)[i] in (2 * i + 1, 2 * i + 2) for i in range(4))
    a2, t2, b2, s2 = B.Apply(bot, base[0], base[1], base[2], base[3], J)                    # asked again (a reload): the same build
    assert tolist(b2) == buy and tolist(a2) == ability
    assert bot.kuroBuildNote is not None
    # the hero's abilities are not what the data expects: Open Hyper AI's own skill order, our items
    J2 = lua.eval("function(...) " + FAKE_J + " end")(lua.table("a", "b", "c", "d", "e", "f"), lua.table("t1", "t2", "t3", "t4", "t5", "t6", "t7", "t8"), 2)
    bot2 = lua.globals().NewBot("npc_dota_hero_queenofpain", 4, 2)
    a, t, b, s = B.Apply(bot2, base[0], base[1], base[2], base[3], J2)
    assert tolist(a) == up_ability and tolist(t) == up_talent and "item_kaya_and_sange" in tolist(b)
    # a hero the data does not have, a special game mode, a broken call: nothing (the caller keeps Open Hyper AI's build)
    assert B.Apply(lua.globals().NewBot("npc_dota_hero_nobody", 5, 2), base[0], base[1], base[2], base[3], J) is None
    assert B.Apply(lua.globals().NewBot("npc_dota_hero_queenofpain", 6, 2), base[0], base[1], lua.table("PvN_mage"), base[3], J) is None
    Jboom = lua.eval("function(...) " + FAKE_J + " end")(names, tal, "boom")
    assert B.Apply(lua.globals().NewBot("npc_dota_hero_queenofpain", 7, 2), base[0], base[1], base[2], base[3], Jboom) is None
    assert B.Apply(lua.globals().NewBot("npc_dota_hero_queenofpain", 8, 2), None, None, None, None, None) is None
    # the knob turns it off; no skill table (the layer is off) does too
    off = runtime(CUSTOMIZE % (5700, ", builds = 0"))
    Boff = load_builds(off)
    Joff = off.eval("function(...) " + FAKE_J + " end")(off.table(), off.table(), 2)
    assert Boff.Apply(off.globals().NewBot("npc_dota_hero_queenofpain", 3, 2), off.table(1), off.table(1), off.table("item_tango"), off.table(), Joff) is None
    assert Boff.Allow(off.globals().NewBot("npc_dota_hero_queenofpain", 3, 5), "obs") is True
    plain = runtime("{}")
    Bp = load_builds(plain)
    Jp = plain.eval("function(...) " + FAKE_J + " end")(plain.table(), plain.table(), 2)
    assert Bp.Apply(plain.globals().NewBot("npc_dota_hero_queenofpain", 3, 2), plain.table(1), plain.table(1), plain.table("item_tango"), plain.table(), Jp) is None
    assert Bp.Allow(plain.globals().NewBot("npc_dota_hero_queenofpain", 3, 5), "obs") is True


def test_hook_wraps_the_hero_setup():
    lua = runtime(CUSTOMIZE % (5700, ""))
    f = lua.eval("function(...) local J, names, talents = ... " + setup._BUILD_HOOK + " return J end")
    J = lua.eval('''(function()
        local J = { Skill = {} }
        function J.GetPosition(bot) return 2 end
        function J.Skill.GetAbilityList(bot) return {} end
        function J.Skill.GetTalentList(bot) return {} end
        function J.SetUserHeroInit(a, t, b, s) return a, t, b, s end
        return J end)()''')
    lua.execute("kuroHero = 'npc_dota_hero_queenofpain' function GetBot() if kuroBot == nil or kuroBot:GetUnitName() ~= kuroHero then kuroBot = NewBot(kuroHero, 2, 2) end return kuroBot end")
    f(J)
    base = (lua.table(1, 2, 3), lua.table(1, 3, 5, 7, 2, 4, 6, 8), lua.table("item_tango", "item_boots"), lua.table())
    a, t, b, s = J.SetUserHeroInit(*base)
    assert tolist(a) == [1, 2, 3] and "item_kaya_and_sange" in tolist(b)
    lua.execute("kuroHero = 'npc_dota_hero_nobody'")
    a, t, b, s = J.SetUserHeroInit(*base)
    assert tolist(b) == ["item_tango", "item_boots"]


def test_wards_and_scrolls_by_skill():
    def share(mmr, kind, role, team=0.5):
        lua = runtime('{ KuroSkill = { radiant = %d, dire = %d }, KuroTraits = { npc_dota_hero_lion = { aggr = 0.5, greed = 0.5, aware = 0.5, team = %s } }, KuroKnobs = { form_spread = 0 } }' % (mmr, mmr, team))
        B = load_builds(lua)
        yes = n = 0
        for pid in range(10):
            bot = lua.globals().NewBot("npc_dota_hero_lion", pid, role)
            for w in range(40):
                lua.globals().kuroClock = w * 150 + 10
                n += 1
                first = B.Allow(bot, kind)
                lua.globals().kuroClock = w * 150 + 140
                assert B.Allow(bot, kind) == first                                 # one answer for the whole stretch
                yes += first
        return yes / n
    D = data(runtime())
    for kind, role, curve in (("tp", 1, "tp_core"), ("tp", 5, "tp_support"), ("obs", 5, "obs"), ("sentry", 4, "sentry"), ("dust", 5, "dust")):
        lo, mid, hi = share(600, kind, role), share(3000, kind, role), share(5700, kind, role)
        assert lo <= mid + 0.06 and mid <= hi + 0.06 and hi > 0.9, (kind, lo, mid, hi)
        if kind == "tp":
            want = D.rank[curve][1] + (D.rank[curve][2] - D.rank[curve][1]) * (0.1 - D.rank.x[1]) / (D.rank.x[2] - D.rank.x[1])
            assert abs(lo - want) < 0.1, (kind, lo, want)
    assert share(1500, "obs", 5, team=0.1) < share(1500, "obs", 5, team=0.9)        # a support that does not play for the team wards less


def test_pinned_script_builds_with_the_hooks():
    from lupa import lua51
    try:
        from lupa import luajit21 as rt
    except ImportError:
        rt = lua51
    with tempfile.TemporaryDirectory() as tmp:
        dest = setup.build_pinned(os.path.join(tmp, "bots"))                     # raises if a hook's place in the script is gone
        buy = open(os.path.join(dest, "item_purchase_generic.lua"), encoding="utf-8").read()
        assert buy.count("KuroBuy('") == 4 and buy.startswith("local okKuroBuy")
        jmz = open(os.path.join(dest, "FunLib", "jmz_func.lua"), encoding="utf-8").read()
        assert jmz.count("pcall(KuroB.Apply") == 1 and jmz.rstrip().endswith("return J")
        assert os.path.isfile(os.path.join(dest, "kuro", "builds.lua")) and os.path.isfile(os.path.join(dest, "kuro", "builds_data.lua"))
        check = rt.LuaRuntime().eval("function(s, name) local f, e = loadstring(s, name) return e end")
        for name in ("item_purchase_generic.lua", os.path.join("FunLib", "jmz_func.lua"), os.path.join("kuro", "builds.lua"), os.path.join("kuro", "builds_data.lua")):
            err = check(open(os.path.join(dest, name), encoding="utf-8").read(), name)
            assert err is None, err


def examples(heroes=(("npc_dota_hero_queenofpain", 2), ("npc_dota_hero_dragon_knight", 2), ("npc_dota_hero_sand_king", 2)), skills=(0.15, 0.5, 0.9), seed=4242):
    lua = runtime()
    B, D = load_builds(lua), data(lua)
    out = []
    for hero, pos in heroes:
        E = D.heroes[hero][pos]
        out.append("%s pos %d  (%d games, %s)" % (hero[14:], pos, E.n, E.src))
        for k, s in enumerate(skills):
            r = pick(lua, B, hero, pos, s, seed + 101 * k)                  # a different game for each
            out.append("  skill %.2f items: %s" % (s, ", ".join(x[5:] for x in tolist(r.buy))))
            if r.skills is not None:
                ab = tolist(E.ab)
                out.append("             skills (%s): %s" % (", ".join("%d=%s" % (i + 1, n) for i, n in enumerate(ab)), "".join(str(ab.index(n) + 1) for n in tolist(r.skills))))
                out.append("             talents: %s" % ", ".join(("NOT " if r.talents[i].other else "") + r.talents[i].name for i in range(1, 5) if r.talents is not None and r.talents[i] is not None))
            out.append("             went wrong: %s" % ("; ".join(tolist(r.notes)) or "nothing"))
    return "\n".join(out)


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            if name == "test_pick_for_every_hero_and_role":
                fn(verbose="-v" in sys.argv)
            else:
                r = fn()
                if name == "test_gradual_not_steps" and "-v" in sys.argv:
                    print("mistakes per build, skill 0.00 .. 1.00 in steps of 0.05:", " ".join("%.2f" % x for x in r))
            print("ok", name)
    if "-v" in sys.argv:
        print(examples())
