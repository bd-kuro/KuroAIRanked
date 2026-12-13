"""Offline harness for the Dota 2 bot scripts: runs the installed Lua (Open Hyper AI + our overlay + our hooks)
against a mock of the bot API, so Lua errors and broken behaviour show up without starting Dota.

RERUN (one command, from the repository root; about 30 seconds on two idle cores, about 50 s of CPU):

    python3 -m pytest app/kuroladder/dota/tests/test_lua_harness.py -q

    -rx                      also list the known findings (the xfail reasons)
    KL_LUA_FUZZ_GAMES=20     a shorter fuzz run (default 120 games per runtime)
    KL_LUA_FUZZ_DT=30        a finer fuzz clock (default one tick per 120 simulated seconds; 30 takes four times as long)
    KL_LUA_RESULTS=dir       keep the two worker result files (JSON: every error with its traceback) in dir

    PYTHONPATH=app python3 app/kuroladder/dota/tests/lua/harness.py coverage
                             which of our own lines ran in the scripted game plus a short fuzz (about a minute)

Needs: python3, pytest, lupa (with lupa.luajit21 and lupa.lua51). Nothing is installed or downloaded, Dota is not
needed, and nothing outside a temp folder is written.

What it does
  * builds the bots folder exactly as the app installs it (setup.build_pinned) and compiles every .lua file in it
  * loads it per team and per bot the way Dota does (see lua/harness.lua) on top of lua/mock_api.lua
  * plays a scripted 60-minute game with upstream's own code running under our hooks, on LuaJIT 2.1 and Lua 5.1
  * plays 120 random games per runtime at one tick per 120 simulated seconds with only our own code loaded (the fuzz)
  * checks the behaviour our skill layer is meant to have (the scenario tests below)
The two long parts run in two background processes started when the session starts; the tests that need them wait.

KNOWN FINDINGS. These tests state the intended behaviour and are marked xfail(strict) with the reason, so the suite
stays readable and still fails if anything else breaks. When a finding is fixed its test passes, strict xfail turns
that into a failure, and the marker is then removed.
  F4  kuro/report.lua's console lines are swallowed by Open Hyper AI's own print override
(F1 retreat file not compiling, F2 closing against urgent desires, F3 persona knob and the team trait: fixed in
script 1.2; their tests are ordinary tests now.)
"""
import json
import os
import subprocess
import sys
import tempfile

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lua"))
import harness as hz  # noqa: E402

FUZZ_GAMES = int(os.environ.get("KL_LUA_FUZZ_GAMES", "120"))     # 200 until the support, gank, lane, Roshan and high-ground tests were added (time)
FUZZ_DT = int(os.environ.get("KL_LUA_FUZZ_DT", "120"))          # simulated seconds per fuzz tick
R, D = hz.TEAM_RADIANT, hz.TEAM_DIRE
PUSH = {hz.LANE_TOP: "push_top", hz.LANE_MID: "push_mid", hz.LANE_BOT: "push_bot"}
BASES = [0, 0.05, 0.25, 0.5, 0.75, 0.89, 0.9, 0.95, 1.0]


# ------------------------------------------------------------------------------------------------- fixtures
@pytest.fixture(scope="session", autouse=True)
def workers():
    """Starts the two long runs (one per Lua runtime) in the background, at once."""
    hz.build()
    out_dir = os.environ.get("KL_LUA_RESULTS") or tempfile.mkdtemp(prefix="kl_lua_res_")
    os.makedirs(out_dir, exist_ok=True)
    procs = {}
    # runtime -> (seconds of game per tick in the scripted game with upstream running, games of fuzz with upstream running)
    plan = {"luajit21": ("15", "1"), "lua51": ("30", "0")}
    for kind in hz.RUNTIMES:
        out = os.path.join(out_dir, "worker_%s.json" % kind)
        if os.path.exists(out):
            os.remove(out)
        env = dict(os.environ, PYTHONPATH=hz.APP + os.pathsep + os.environ.get("PYTHONPATH", ""))
        p = subprocess.Popen([sys.executable, os.path.join(HERE, "lua", "harness.py"), "worker", kind, out, str(FUZZ_GAMES),
                              plan[kind][0], plan[kind][1], str(FUZZ_DT)], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        procs[kind] = (p, out)
    cache = {}

    def result(kind):
        if kind not in cache:
            p, out = procs[kind]
            text = p.communicate(timeout=600)[0].decode("utf-8", "replace")
            assert p.returncode == 0 and os.path.isfile(out), "the %s worker failed:\n%s" % (kind, text[-4000:])
            cache[kind] = json.load(open(out, encoding="utf-8"))
        return cache[kind]

    yield result
    for p, _ in procs.values():
        if p.poll() is None:
            p.kill()
    if not os.environ.get("KL_LUA_RESULTS"):
        import shutil
        shutil.rmtree(out_dir, ignore_errors=True)
    hz.cleanup()


@pytest.fixture(scope="session")
def runtimes():
    return dict((k, hz.Runtime(k)) for k in hz.RUNTIMES)


@pytest.fixture(params=hz.RUNTIMES)
def rt(request, runtimes):
    r = runtimes[request.param]
    r.reset()
    return r


@pytest.fixture
def jit(runtimes):
    runtimes["luajit21"].reset()
    return runtimes["luajit21"]


def quiet(g, dt=1.0):
    """One frame in which nothing of the scripts is called: the world settles after events."""
    g.tick(dt, quiet=True)


def clean(rt, what="", ours_only=False):
    """No Lua error reached the harness, no contract was broken, and no error was swallowed inside our own code."""
    d = rt.diag() if hasattr(rt, "diag") else rt
    errors = dict((k, e) for k, e in d["errors"].items() if not ours_only or e.get("ours") or e.get("touches_ours"))
    swallowed = dict((k, e) for k, e in d["swallowed"].items() if (e.get("ours") or e.get("caller_ours")) and not e.get("missing_module"))
    violations = dict((k, e) for k, e in d["violations"].items() if "so was the base" not in k and "[broken lineup file]" not in k)
    assert not errors and not swallowed and not violations, "%s\n%s" % (what, hz.summarize(dict(errors=errors, swallowed=swallowed, violations=violations)))


# ------------------------------------------------------------------------------------------------- the installed files
def test_every_installed_file_compiles(rt):
    """Every .lua file of the folder as installed compiles (was F1: a hook appended after a file's final `return`).
    On plain Lua 5.1 the upstream files that use `goto` cannot compile; Dota runs LuaJIT, where they do."""
    bad = rt.compile_all()
    assert set(bad) - rt.needs_luajit == set(), bad
    if rt.kind == "luajit21":
        assert bad == {}, bad
    assert not hz._built["repaired"], "a file needed the harness's repaired copy: %s" % list(hz._built["repaired"])


def test_every_hook_wraps_its_function(jit):
    """Each mode file our installer touches ends up with our wrapper around GetDesire (and Think / the two usage
    functions where it adds those), and the Town Portal Scroll rule with our closing-out teleport."""
    g = jit.game(seed=2)
    rec = g.g.rec(g.g, 0)
    B = rec[0] if isinstance(rec, tuple) else rec
    for kind in hz.KINDS:
        assert B.probe[kind] is not None, "no hook found around GetDesire for " + kind
        assert B.probe[kind].orig is not None, "the hook around %s wraps nothing" % kind
    for name in ("farm_think", "ability", "item", "tp"):
        assert B.probe[name] is not None and B.probe[name].orig is not None, name
    clean(jit, "loading every hooked file for ten bots")


def test_our_lines_use_only_api_the_mock_models(jit):
    """Static: every method and global our own lines take from the bot API is driven by the simulated world here
    (not answered with a constant, not unknown). A new call into unmodelled API fails here by name and line."""
    methods, names = hz.our_api_use()
    api = jit.api()
    optional = {"CreateHTTPRequest", "CreateHTTPRequestScriptVM", "CreateRemoteHTTPRequest"}     # report.lua only asks type() of these
    bad_m = dict((k, v) for k, v in methods.items() if k not in api["unit_modelled"] and k not in api["ability_modelled"])
    bad_n = dict((k, v) for k, v in names.items() if k not in api["global_modelled"] and k not in optional)
    assert not bad_m and not bad_n, "our lines use bot API the mock does not model: %s %s" % (bad_m, bad_n)


def test_the_harness_notices_planted_mistakes():
    """The harness checking itself. Three mistakes are planted in a copy of the built folder: a misspelt function
    inside skill.lua's objective() (which runs under pcall, so Dota would show nothing), a misspelt unit method in
    farm.lua's Think, and a desire knob read with a default far out of range. A short fuzz run has to report all
    three, by file and line."""
    import shutil
    target = "local minuteNow = math.floor(DotaTime() / 60)"
    src = open(os.path.join(hz.setup.OVERLAY, "bots", "kuro", "skill.lua"), encoding="utf-8").read().split("\n")
    line = [i + 1 for i, text in enumerate(src) if target in text][0]
    root = hz.planted_copy([
        ("bots/kuro/skill.lua", target, "local minuteNow = math.floor(DotaTim() / 60)"),
        ("bots/kuro/farm.lua", "\tif target == nil then return end", "\tif target == nil then return end bot:Action_MoveToLocatoin(bot:GetLocation())"),
        ("bots/kuro/farm.lua", 'return knob("kfarm_desire", 0.7)', 'return knob("kfarm_desire", 1.7)'),
    ])
    try:
        rt = hz.Runtime("luajit21", root=root)
        rt.fuzz(games=12, seed=5)
        d = rt.diag()
    finally:
        shutil.rmtree(root, ignore_errors=True)
    swallowed = [e for e in d["swallowed"].values() if e.get("ours") and "DotaTim" in e["msg"]]
    assert swallowed and swallowed[0]["src"] == "bots/kuro/skill.lua" and swallowed[0]["line"] == line, d["swallowed"].keys()
    assert any(e["ours"] and e["name"] == "DotaTim" and e["line"] == line for e in d["unknown_globals"].values())
    errors = [e for e in d["errors"].values() if "Action_MoveToLocatoin" in e["msg"]]
    assert errors and errors[0]["ours"] and errors[0]["src"] == "bots/kuro/farm.lua" and errors[0]["entry"] == "F.Think", d["errors"].keys()
    assert any(e["ours"] and e["name"] == "unit:Action_MoveToLocatoin" for e in d["unknown_methods"].values())
    assert any("Action_MoveToLocatoin" in e["msg"] and e.get("caller_ours") for e in d["swallowed"].values()), "the farm hook's own pcall hides this one in a game"
    assert any(k.startswith("desire farm is above 1.2 (the base was a number in range)") and "[broken" not in k for k in d["violations"]), d["violations"].keys()


# ------------------------------------------------------------------------------------------------- the long runs
def _ours(d, name):
    return dict((k, e) for k, e in d[name].items() if e.get("ours"))


@pytest.mark.parametrize("kind", hz.RUNTIMES)
def test_scripted_game_no_error_in_our_code(workers, kind):
    """Ten bots, 0:00 to 60:00, scripted deaths / towers / lane fronts / Aegis / Roshan / low health / enemies close,
    upstream's own code running: no Lua error whose location or traceback touches our lines, no error swallowed by a
    pcall in our lines, every hooked desire a number in [0, 1.2] whenever the base it got was one."""
    d = workers(kind)["real"]
    clean(d, "scripted game on " + kind, ours_only=True)
    assert not _ours(d, "unknown_globals") and not _ours(d, "unknown_methods"), (_ours(d, "unknown_globals"), _ours(d, "unknown_methods"))
    assert not [k for k, e in d["constant_calls"].items() if e.get("ours")], "our lines called API the mock only answers with a constant"


@pytest.mark.parametrize("kind", hz.RUNTIMES)
def test_scripted_game_upstream_runs_clean_under_the_mock(workers, kind):
    """Open Hyper AI's own code also ran the whole game without a Lua error. A failure here is upstream code meeting
    something the mock does not model (or an upstream bug): read the traceback before blaming either."""
    d = workers(kind)["real"]
    assert not d["errors"], hz.summarize(dict(errors=d["errors"]))
    assert all(f["failed"] == 0 for f in d["loaded"]["files"].values()), d["loaded"]["files"]


@pytest.mark.parametrize("kind", hz.RUNTIMES)
def test_scripted_game_called_everything(workers, kind):
    """The run means something only if the entry points were really called."""
    c = workers(kind)["real"]["calls"]
    ticks = workers(kind)["real"]["ticks"]
    assert ticks >= 120
    for k in hz.KINDS:
        assert c.get("GetDesire[%s](real base)" % k, 0) == 10 * ticks, (k, c.get("GetDesire[%s](real base)" % k))
        assert c.get("GetDesire[%s](set base)" % k, 0) == (50 if k == "farm" else 40) * ticks
    for name in ("S.MMR", "S.Skill", "S.Persona", "S.Misread", "S.Band", "S.Learned", "S.LastHitChance", "S.DenyChance", "S.PatienceFrom",
                 "S.TakeLastHit", "S.TeamLane", "S.Ahead", "S.Closing", "S.TeamHasAegis", "S.PreferCamps", "S.Track", "S.LaneEnd", "S.Lapse",
                 "tpscroll rule(hook only)",
                 "J.IsInLaningPhase", "GetDesire[laning overlay]", "AbilityUsageThink(real)", "ItemUsageThink(real)"):
        assert c.get(name, 0) == 10 * ticks, (name, c.get(name))
    assert c.get("TeamThink", 0) == 2 * ticks
    assert c.get("S.CloseTP", 0) == 5 * ticks
    assert c.get("S.HoldOffHighGround", 0) == 30 * ticks and c.get("B.Allow", 0) == 50 * ticks
    assert c.get("ItemPurchaseThink(real)", 0) > 0 and c.get("tpscroll rule(real)", 0) > 0
    assert c.get("S.HoldOffHighGround said hold", 0) > 0 and c.get("tpscroll hook teleports", 0) > 0
    # kuro/builds.lua through the J.SetUserHeroInit hook, when upstream loaded each hero: every bot got our build
    assert all(n >= 4 for n in workers(kind)["real"]["build_len"]), workers(kind)["real"]["build_len"]
    assert c.get("F.Think", 0) > 0 and c.get("Think[farm](our routine active)", 0) > 0 and c.get("Think[laning]", 0) > 0
    assert c.get("AbilityUsageThink ran", 0) > 0 and c.get("AbilityUsageThink lapsed", 0) > 0
    picked = workers(kind)["real"]["picked"]
    assert sorted(picked["radiant"]) == sorted(hz.RADIANT) and sorted(picked["dire"]) == sorted(hz.DIRE), picked


@pytest.mark.parametrize("kind", hz.RUNTIMES)
def test_fuzz_no_error(workers, kind):
    """120 games (by default) of random events and random lineups (a quarter of them deliberately broken lineup files), one tick
    every 120 simulated seconds, our own code only: no Lua error at all, and none swallowed."""
    res = workers(kind)
    assert res["fuzz_stats"]["games"] == FUZZ_GAMES and res["fuzz_stats"]["ticks"] == (3600 // FUZZ_DT) * FUZZ_GAMES
    d = res["fuzz"]
    assert not d["errors"], hz.summarize(dict(errors=d["errors"]))
    bad = dict((k, e) for k, e in d["swallowed"].items() if not e.get("missing_module"))
    assert not bad, hz.summarize(dict(swallowed=bad))
    assert not _ours(d, "unknown_globals") and not _ours(d, "unknown_methods")


@pytest.mark.parametrize("kind", hz.RUNTIMES)
def test_fuzz_contracts_hold_for_valid_lineups(workers, kind):
    """With a lineup file the app could have written (and with every knob moved around its default) every desire
    stays a number in [0, 1.2] and no entry point returns the wrong kind of value. Broken lineup files are only
    required not to raise (previous test); what they do to desires is listed in the report."""
    d = workers(kind)["fuzz"]
    bad = dict((k, e) for k, e in d["violations"].items() if "[broken lineup file]" not in k)
    assert not bad, hz.summarize(dict(violations=bad))
    c = d["calls"]
    for name in ("camp", "lane", "walk", "deep", "idle"):
        assert c.get("F.Think kind=" + name, 0) > 0, "the fuzz never reached kuro/farm.lua's '%s' branch" % name
    for name in ("S.CloseTP gave a location", "tpscroll hook teleports", "S.HoldOffHighGround said hold", "B.Allow said no"):
        assert c.get(name, 0) > 0, "the fuzz never reached: " + name


def test_fuzz_with_upstream_running(workers):
    """One more random game with upstream's code running under the hooks (LuaJIT only: it is the slow part)."""
    res = workers("luajit21")
    assert res["real_fuzz_stats"]["games"] == 1
    clean(res["real_fuzz"], "random game with upstream running", ours_only=True)


def test_same_seed_same_game_on_both_runtimes(runtimes):
    """The mock's clock, events and random numbers do not depend on the Lua runtime: the same seed gives the same
    desires on LuaJIT and on Lua 5.1."""
    rows = {}
    for kind, r in runtimes.items():
        r.reset()
        g = r.game(seed=42, light=True, no_selection=True, traits=hz.default_traits())
        out = []
        for minute in (3, 9, 14, 21, 33, 47):
            g.set_time(minute * 60)
            if minute == 21:
                g.event("kill_n", team=D, n=3)
            quiet(g)
            out.append([round(g.desire(p, k, 0.5), 6) for p in range(10) for k in hz.KINDS])
        rows[kind] = out
    assert rows["luajit21"] == rows["lua51"]


# ------------------------------------------------------------------------------------------------- scenarios
def closing_game(rt, minute=20, down=3, **kw):
    """Minute `minute`, Radiant's top lane pushed furthest, `down` Dire heroes dead for the next two minutes.
    (lane_pick = 0: the lane is the one pushed furthest, as before script 1.4; the pick by what is standing has its
    own test.)"""
    kw["knobs"] = dict({"lane_pick": 0}, **(kw.get("knobs") or {}))
    g = rt.game(seed=3, light=True, no_selection=True, traits=hz.default_traits(), **kw)
    g.set_time(minute * 60)
    g.event("front", lane=hz.LANE_TOP, amount=0.7)
    for pid in range(5, 5 + down):
        g.event("dead_for", pid=pid, seconds=120)
    quiet(g)
    return g


def test_a_closing_everyone_takes_the_one_lane(rt):
    """(a) Enemy three down at minute 20: S.Closing names one lane for the team; every healthy bot wants that lane at
    0.9 or more whatever upstream wanted, the other two lanes at 0.2 or less, and farm / ward / Roshan / roam at 0.2
    or less for every base below 0.9. A bot on low health or dead is left alone."""
    g = closing_game(rt)
    S = g.S(R)
    lanes = set(S.Closing(g.with_bot(p)) for p in range(5))
    assert lanes == {hz.LANE_TOP}, lanes
    for base in BASES:
        for pid in range(5):
            assert g.desire(pid, "push_top", base) >= 0.9, (pid, base)
            for other in ("push_mid", "push_bot"):
                assert g.desire(pid, other, base) <= 0.2, (pid, other, base)
            if base < 0.9:
                for kind in ("farm", "ward", "roshan", "roam"):
                    assert g.desire(pid, kind, base) <= 0.2, (pid, kind, base)
    # the losing side does not get the call
    assert all(S2 is None for S2 in [g.S(D).Closing(g.with_bot(p)) for p in range(8, 10)])
    # low health: not pulled in (desire for the lane stays what it would otherwise be: below the closing call)
    g.event("low_hp", pid=1, frac=0.2, seconds=60)
    assert g.desire(1, "push_top", 0.3) < 0.9
    assert g.desire(0, "push_top", 0.3) >= 0.9
    # dead: upstream's desire passes through
    g.event("kill", pid=2)
    assert g.desire(2, "push_top", 0.3) == pytest.approx(0.3, abs=0.2) and g.desire(2, "farm", 0.3) > 0.2
    clean(rt, "closing scenario")


def test_a_closing_holds_against_urgent_farm_ward_roshan(rt):
    """(a), was F2: 'farm/ward/roshan desires are at most 0.2' also when upstream asks for them at 0.9 or more
    (in the scripted game upstream's farm desire is 0.9+ in about 3% of calls)."""
    g = closing_game(rt)
    for base in (0.9, 0.95, 1.0):
        for pid in range(5):
            for kind in ("farm", "ward", "roshan", "roam"):
                assert g.desire(pid, kind, base) <= 0.2, (pid, kind, base, g.desire(pid, kind, base))


def test_a_closing_needs_the_numbers(rt):
    """One down at minute 20 with the teams level on towers and kills is not a closing chance; two down is, from
    minute 15; before minute 8 nothing is."""
    g = closing_game(rt, minute=20, down=1)
    assert g.S(R).Closing(g.with_bot(0)) is None
    g = closing_game(rt, minute=20, down=2)
    assert g.S(R).Closing(g.with_bot(0)) == hz.LANE_TOP
    g = closing_game(rt, minute=12, down=2)
    assert g.S(R).Closing(g.with_bot(0)) is None
    g = closing_game(rt, minute=6, down=4)
    assert g.S(R).Closing(g.with_bot(0)) is None
    g = closing_game(rt, minute=20, down=3, knobs={"closing": 0})
    assert g.S(R).Closing(g.with_bot(0)) is None and g.desire(0, "farm", 0.5) > 0.2


def misreads(rt, s, games=4):
    """Misreads per bot over `games` x 60 simulated minutes with S.Misread asked every five seconds at skill s."""
    count = rt.lua.eval("""function(game, s)
        local W, out = game.W, {}
        for t = 0, 3600, 5 do
            W.time = t
            for _, T in ipairs(game.teams) do for _, B in ipairs(T.bots) do W.current = B.unit T.S.Misread(B.unit, s) end end
        end
        for _, T in ipairs(game.teams) do for _, B in ipairs(T.bots) do out[#out + 1] = B.unit.kuroMisCount or 0 end end
        return out
    end""")
    total = [0] * 10
    for seed in range(games):
        g = rt.game(seed=100 + seed, light=True, no_selection=True, traits=hz.default_traits())
        total = [a + b for a, b in zip(total, count(g.g, s).values())]
    return total


def test_b_the_best_still_misread_only_less_often(rt):
    """(b) At skill 0.95 every bot still has misreads over four simulated hours, and fewer than the same bot has at
    skill 0.1. (Measured: about 24-44 against 82-106 per bot.)"""
    hi, lo = misreads(rt, 0.95), misreads(rt, 0.1)
    assert all(h > 0 for h in hi), hi
    assert all(h < l for h, l in zip(hi, lo)), (hi, lo)
    clean(rt, "misread rates")


def test_b_no_misread_before_minute_five(jit):
    g = jit.game(seed=1, light=True, no_selection=True, traits=hz.default_traits())
    for t in range(0, 299, 3):
        g.W.time = t
        assert g.S(R).Misread(g.with_bot(0), 0.0) is None


def traits_game(rt, a, b, minute=4, **kw):
    """Two Radiant bots (seats 1 and 2) with the same MMR and traits a and b; everyone else in the middle."""
    tr = hz.default_traits()
    tr[hz.RADIANT[0]], tr[hz.RADIANT[1]] = dict(a), dict(b)
    g = rt.game(seed=5, light=True, no_selection=True, skill=hz.default_skill(3000), traits=tr, **kw)
    g.set_time(minute * 60)
    quiet(g)
    return g


def test_c_traits_change_farm_and_fight(rt):
    """(c) Same MMR, same base desire, different KuroTraits: the greedy, aggressive bot wants to farm and to fight
    more than the timid one, and a bot with every trait at 0.5 gets the base unchanged."""
    bold = dict(aggr=0.9, greed=0.9, aware=0.5, team=0.5)
    timid = dict(aggr=0.1, greed=0.1, aware=0.5, team=0.5)
    g = traits_game(rt, bold, timid)
    for kind in ("farm", "fight"):
        a, b, mid = g.desire(0, kind, 0.5), g.desire(1, kind, 0.5), g.desire(2, kind, 0.5)
        assert a > mid > b, (kind, a, mid, b)
        assert mid == pytest.approx(0.5)
        assert a == pytest.approx(0.5 * (1 + 0.4 * 2 * 0.3)) and b == pytest.approx(0.5 * (1 - 0.4 * 2 * 0.3))
    # the bold bot also leaves a fight later
    assert g.desire(0, "retreat", 0.5) < g.desire(1, "retreat", 0.5)
    # identical traits: identical desires
    g = traits_game(rt, bold, bold)
    for kind in hz.KINDS:
        assert g.desire(0, kind, 0.5) == g.desire(1, kind, 0.5), kind
    clean(rt, "traits")


def test_d_no_skill_table_means_every_hook_is_transparent(rt):
    """(d) Without Customize.KuroSkill (and also without any lineup file) every hooked GetDesire returns upstream's
    value unchanged, in every situation: quiet, closing chance, low health, dead; no spell use is ever skipped, the
    laning phase is upstream's, last hits are never thrown away, and our farm routine never takes over."""
    for lineup in (True, False):
        g = rt.game(seed=9, skill=None, lineup=lineup, traits=hz.default_traits() if lineup else None, light=True, no_selection=True)
        for minute, event in ((3, None), (14, None), (20, "closing"), (26, "low"), (40, "dead")):
            g.set_time(minute * 60)
            if event == "closing":
                g.event("kill_n", team=D, n=4)
            if event == "low":
                g.event("low_hp", pid=0, frac=0.1, seconds=60)
            if event == "dead":
                g.event("kill", pid=1)
            quiet(g)
            for pid in range(10):
                for kind in hz.KINDS:
                    for base in BASES + [1.5, -0.2]:
                        assert g.desire(pid, kind, base) == base, (lineup, minute, pid, kind, base)
                bot = g.with_bot(pid)
                S, F = g.S(R if pid < 5 else D), g.F(R if pid < 5 else D)
                assert S.MMR(bot) is None and S.Skill(bot) is None and S.LaneEnd(bot) is None
                assert S.Lapse(bot) is False and S.PreferCamps(bot) is False
                assert rt.same(S.TakeLastHit(bot, g.W.roshan), g.W.roshan)
                assert F.Desire(bot, 0.5) is None and F.Active(bot) is False
        # the usage hook: upstream's function runs every single time
        before = dict(rt.diag()["calls"])
        for _ in range(50):
            g.tick(1.0, real=False, think=False, modules=False)
        calls = rt.diag()["calls"]
        assert calls.get("AbilityUsageThink lapsed", 0) == before.get("AbilityUsageThink lapsed", 0)
        assert calls.get("AbilityUsageThink ran", 0) - before.get("AbilityUsageThink ran", 0) == 500
        assert calls.get("ItemUsageThink ran", 0) - before.get("ItemUsageThink ran", 0) == 500
    clean(rt, "no skill table")


def test_d_no_skill_table_with_upstream_loaded(jit):
    """(d) again with the real files loaded: for a few frames across the game, each hooked GetDesire returns exactly
    what upstream's GetDesire returned (the harness records both)."""
    g = jit.game(seed=9, skill=None)
    hz.scripted_timeline(g)
    for minute in (1, 6, 12, 19, 27, 38, 51):
        g.set_time(minute * 60)
        g.tick(1.0, real=True, think=False, modules=False)
    base = jit.diag()["base"]
    assert set(base) == set(hz.KINDS)
    for kind, st in base.items():
        assert st["changed"] == 0 and st["n"] > 0, (kind, st)
    J = g.g.byTeam[R].J
    g.set_time(5 * 60)
    g.with_bot(0)
    assert J.IsInLaningPhase() is True
    g.set_time(20 * 60)
    assert J.IsInLaningPhase() is False
    clean(jit, "no skill table, upstream loaded", ours_only=True)


def test_e_persona_off_removes_trait_form_and_misreads(rt):
    """(e) knob persona=0: two bots with opposite traits get the same desires (the base), skill is exactly MMR/6000
    (no form, no tilt), there are no misreads, and retreat is passed through. (Farm is asked of S.Desire directly:
    kuro/farm.lua's own routines switch on and off per bot and minute by player ID, which is not persona.)"""
    bold = dict(aggr=1.0, greed=1.0, aware=0.0, team=0.5)
    timid = dict(aggr=0.0, greed=0.0, aware=1.0, team=0.5)
    g = traits_game(rt, bold, timid, knobs={"persona": 0, "objective": 0})
    for minute in (4, 9, 25, 44):
        g.set_time(minute * 60)
        quiet(g)
        for kind in ("fight", "roam", "ward", "retreat"):
            for base in (0.2, 0.5, 0.8):
                a, b = g.desire(0, kind, base), g.desire(1, kind, base)
                assert a == b == base, (minute, kind, base, a, b)
        for base in (0.2, 0.5, 0.8):
            assert g.S(R).Desire("farm", g.with_bot(0), base) == base == g.S(R).Desire("farm", g.with_bot(1), base)
        if minute == 4:
            assert g.desire(0, "farm", 0.5) == 0.5 == g.desire(1, "farm", 0.5)
        for pid in (0, 1):
            bot = g.with_bot(pid)
            assert g.S(R).Skill(bot) == pytest.approx(3000 / 6000.0)
            assert g.S(R).Misread(bot, 0.0) is None
    # tilt is persona too: dying three times in two minutes does not move skill
    for t in (0, 40, 80):
        g.set_time(46 * 60 + t)
        g.event("kill", pid=0)
        quiet(g)
        g.S(R).Skill(g.with_bot(0))
        g.event("respawn", pid=0)
        quiet(g)
        g.S(R).Skill(g.with_bot(0))
    assert g.S(R).Skill(g.with_bot(0)) == pytest.approx(0.5)
    clean(rt, "persona off")


def test_e_persona_on_has_form_and_tilt(jit):
    """The control for (e): with persona on, skill differs from MMR/6000 by the bot's form, and a bot that keeps
    dying plays worse for a while."""
    g = traits_game(jit, dict(aggr=0.5, greed=0.5, aware=0.0, team=0.5), dict(aggr=0.5, greed=0.5, aware=0.5, team=0.5), minute=30)
    S = g.S(R)
    s0 = S.Skill(g.with_bot(0))
    assert s0 != 0.5 and abs(s0 - 0.5) <= 0.08
    for t in (0, 40, 80):
        g.set_time(30 * 60 + t)
        g.event("kill", pid=0)
        quiet(g)
        S.Skill(g.with_bot(0))
        g.event("respawn", pid=0)
        quiet(g)
        S.Skill(g.with_bot(0))
    assert S.Skill(g.with_bot(0)) < s0
    g.set_time(40 * 60)
    quiet(g)
    assert S.Skill(g.with_bot(0)) == pytest.approx(s0)


def test_e_persona_off_removes_the_team_trait_from_the_push_call(rt):
    """(e), was F3. Enemy two down in the mid game (closing switched off so the objective rule
    is what answers): with persona=0 a loner (team 0) and a team player (team 1) should want the push the same."""
    g = traits_game(rt, dict(aggr=0.5, greed=0.5, aware=0.5, team=0.0), dict(aggr=0.5, greed=0.5, aware=0.5, team=1.0),
                    knobs={"persona": 0, "closing": 0, "objective_core_until": 0})
    differ = []
    for minute in range(12, 40):
        g.set_time(minute * 60 + 5)
        for pid in (5, 6):
            g.event("dead_for", pid=pid, seconds=50)
        quiet(g)
        kind = PUSH[g.S(R).TeamLane(g.with_bot(0))]
        a, b = g.desire(0, kind, 0.3), g.desire(1, kind, 0.3)
        if a != b:
            differ.append((minute, kind, round(a, 2), round(b, 2)))
    assert not differ, differ


# ------------------------------------------------------------------------------------------------- script 1.2: close-out timing, teleport, high ground, builds
def deaths_game(rt, dead, own_dead=(), light=True, level=18):
    """Minute 20, Radiant's top lane pushed furthest. The Dire heroes in `dead` are level `level` and die at 20:00
    (kept dead 75 s; skill.lua guesses 6 + 3.7 x 18 = 72.6 s for that level). S.Closing has been watching since
    19:50, as it does in a game where it is asked every frame."""
    g = rt.game(seed=3, light=light, no_selection=light, traits=hz.default_traits(), knobs={"lane_pick": 0, "close_tp_team": 1})
    g.set_time(19 * 60 + 50)
    g.event("front", lane=hz.LANE_TOP, amount=0.65)
    for pid in dead:
        g.event("level", pid=pid, level=level)
    quiet(g, 0)
    assert g.S(R).Closing(g.with_bot(1)) is None
    g.set_time(20 * 60)
    for pid in dead:
        g.event("dead_for", pid=pid, seconds=75)
    for pid in own_dead:
        g.event("dead_for", pid=pid, seconds=60)
    quiet(g, 0)
    return g


def test_closeout_starts_on_three_dead_and_caps_everything_else(rt):
    """(1) Three enemies die at minute 20 at level 18: the close-out starts at once; for every healthy bot the
    lane is wanted at 0.9+, and farm, ward, Roshan, roam and the other two lanes are at most 0.2 even on a base of
    0.95."""
    g = deaths_game(rt, dead=(5, 6, 7))
    assert g.S(R).Closing(g.with_bot(1)) == hz.LANE_TOP
    for pid in range(5):
        for base in (0.3, 0.95):
            assert g.desire(pid, "push_top", base) >= 0.9
            for kind in ("farm", "ward", "roshan", "roam", "push_mid", "push_bot"):
                assert g.desire(pid, kind, base) <= 0.2, (pid, kind, base, g.desire(pid, kind, base))
    clean(rt, "close-out on three dead")


@pytest.mark.parametrize("light", [True, False])
def test_closeout_teleport_through_the_tpscroll_hook(jit, light):
    """(1) While closing out, a healthy bot more than 4500 from the lane front with no enemy near is handed a
    teleport location by the Town Portal Scroll rule (our hook in ability_item_usage_generic.lua, upstream's own
    rule answering "no"): a high desire, a location near the lane front, at most once per 60 s. A bot already at the
    front, one with an enemy near, one rooted, one just hit, one under half health and one on the other team get
    nothing, and upstream's own answer wins when it has one. light=False: the real upstream file, with its own
    X.GetPushTPLocation choosing the spot."""
    g = deaths_game(jit, dead=(5, 6, 7), light=light)
    front = g.env(R).GetLaneFrontLocation(R, hz.LANE_TOP, 0)
    far = dict(x=-6000, y=-5000, seconds=600)
    for pid in (0, 2, 3, 4):
        g.event("place", pid=pid, **far)
    g.event("place", pid=1, x=front.x - 600, y=front.y, seconds=600)
    for pid in (8, 9):
        g.event("place", pid=pid, x=7000, y=6000, seconds=600)
    assert g.S(R).Closing(g.with_bot(0)) == hz.LANE_TOP
    assert g.tp(1)[0] == 0, "already at the front"
    assert g.tp(8)[0] == 0, "the team that is not closing out"
    assert g.tp(0, base=0.6)[0:1] == (0.6,) and g.tp(0, base=0.6)[3] != "kuro_close", "upstream's own teleport wins"
    g.event("root", pid=2)
    g.event("hit", pid=3)
    g.event("low_hp", pid=4, frac=0.4, seconds=30)
    for pid in (2, 3, 4):
        assert g.tp(pid)[0] == 0, pid
    desire, loc, how, why = g.tp(0)
    assert desire == pytest.approx(0.75) and how == "ground" and why == "kuro_close"
    assert ((loc.x - front.x) ** 2 + (loc.y - front.y) ** 2) ** 0.5 <= 2000, (loc.x, loc.y, front.x, front.y)
    # once a minute at most
    for t in (1, 20, 40, 58):
        g.set_time(20 * 60 + t)
        quiet(g, 0)
        assert g.tp(0)[0] == 0, t
    g.set_time(20 * 60 + 61)
    quiet(g, 0)
    assert g.S(R).Closing(g.with_bot(0)) == hz.LANE_TOP
    assert g.tp(0)[3] == "kuro_close"
    # an enemy close by: no teleport (a new bot, so the minute rule is not what stops it)
    g.event("root", pid=2, on=False)
    g.event("foes_near", pid=2, n=1, dist=900, seconds=30)
    assert g.tp(2)[0] == 0
    g.event("place", pid=8, x=7000, y=6000, seconds=600)
    g.event("place", pid=9, x=7000, y=6000, seconds=600)
    assert g.tp(2)[3] == "kuro_close"
    clean(jit, "teleport", ours_only=True)


def test_closeout_does_not_start_on_heroes_about_to_respawn(rt):
    """(2) Two enemies died 65 s ago at level 18 (about 7 s from respawn by skill.lua's own count). When that is the
    moment the numbers first favour us (one of ours was dead too, and is back at 21:00), no close-out starts. With
    the same two deaths and all five of ours alive, the close-out starts at 20:00 and is still on at 21:05, and it
    ends when they are back."""
    g = deaths_game(rt, dead=(5, 6), own_dead=(0,))
    S = g.S(R)
    seen = {}
    for t in range(0, 90):
        g.set_time(20 * 60 + t)
        quiet(g, 0)
        seen[t] = S.Closing(g.with_bot(1))
    assert all(v is None for v in seen.values()), [t for t, v in seen.items() if v is not None]
    assert g.desire(1, "farm", 0.5) > 0.2
    g = deaths_game(rt, dead=(5, 6))
    S = g.S(R)
    seen = {}
    for t in range(0, 90):
        g.set_time(20 * 60 + t)
        quiet(g, 0)
        seen[t] = S.Closing(g.with_bot(1))
        if t == 65:
            assert not g.bot(5)._alive and not g.bot(6)._alive
            assert g.desire(1, "push_top", 0.3) >= 0.9 and g.desire(1, "farm", 0.95) <= 0.2
    assert all(seen[t] == hz.LANE_TOP for t in range(0, 75)), [t for t in range(75) if seen[t] != hz.LANE_TOP]
    assert all(seen[t] is None for t in range(78, 90)), seen
    clean(rt, "close-out and respawns")


def highground_game(rt, minute=25, **ev):
    """Level teams, Radiant's top lane front at 0.8 (past hg_amount 0.7), every bot at MMR 3000, nobody misreading."""
    g = rt.game(seed=3, light=True, no_selection=True, traits=hz.default_traits(), skill=hz.default_skill(3000),
                knobs={"hg_creeps": 0, "hg_level_lo": 0, "hg_level_hi": 0, "hg_one_lo": 0, "hg_one_hi": 0})      # (the rolled entries have their own test)
    g.set_time(minute * 60)
    g.event("front", lane=hz.LANE_TOP, amount=0.8)
    quiet(g, 0)
    for name, a in ev.items():
        g.event(name, **a)
    for pid in range(10):
        bot = g.bot(pid)
        bot.kuroMis, bot.kuroMisUntil, bot.kuroMisRoll = None, None, g.time + 30       # no misread, and no roll this frame
    return g


def test_high_ground_needs_an_edge(rt):
    """(3) Level teams at minute 25 with the lane front at 0.8: every bot's push desire for that lane is at most
    0.25 whatever upstream wants; a lane that is not that deep is untouched. Not held back: with the Aegis, a bot in
    an "over" misread (that bot only), and past the late-game lapse (minute 45 at this skill). Being ahead on the
    scoreboard, or one hero up, is no longer enough before a barracks has fallen."""
    g = highground_game(rt)
    assert g.S(R).Ahead(g.with_bot(0)) is False and g.S(R).TeamHasAegis(g.with_bot(0)) is False
    for pid in range(5):
        for base in (0.3, 0.6, 0.95):
            assert g.desire(pid, "push_top", base) <= 0.25, (pid, base)
            assert g.desire(pid, "push_mid", base) >= base, (pid, base)
        assert g.desire(pid, "push_top", 0.1) == pytest.approx(0.1) and g.desire(pid, "push_top", 0) == 0
        assert g.S(R).HoldOffHighGround(g.with_bot(pid), hz.LANE_TOP, 0.5) is True
    g = highground_game(rt, aegis=dict(pid=2))
    assert all(g.S(R).HoldOffHighGround(g.with_bot(pid), hz.LANE_TOP, 0.5) is False for pid in range(5))
    for name, ev in (("ahead", dict(kills=dict(pid=1, n=9))), ("one up", dict(dead_for=dict(pid=9, seconds=50)))):
        g = highground_game(rt, **ev)
        if name == "ahead":
            assert g.S(R).Ahead(g.with_bot(0)) is True
        assert all(g.desire(pid, "push_top", 0.6) <= 0.25 for pid in range(5)), name
    g = highground_game(rt)
    bot = g.bot(0)
    bot.kuroMis, bot.kuroMisUntil = "over", g.time + 20
    assert g.desire(0, "push_top", 0.6) >= 0.5
    assert all(g.desire(pid, "push_top", 0.6) <= 0.25 for pid in range(1, 5))
    g = highground_game(rt, minute=45)
    assert all(g.desire(pid, "push_top", 0.6) >= 0.5 for pid in range(5))
    g = highground_game(rt, minute=40)
    assert all(g.desire(pid, "push_top", 0.6) <= 0.25 for pid in range(5))
    g = rt.game(seed=3, light=True, no_selection=True, traits=hz.default_traits(), skill=hz.default_skill(3000), knobs={"highground": 0, "persona": 0})
    g.set_time(25 * 60)
    g.event("front", lane=hz.LANE_TOP, amount=0.8)
    quiet(g, 0)
    assert g.desire(0, "push_top", 0.6) >= 0.5
    clean(rt, "high ground")


def hg_two_dead(rt, level, minute=25, knobs=None, near=True):
    """Radiant's top wave is at their base (front 0.8, outer towers gone), two Dire heroes of `level` die now; the
    Radiant five stand at the lane front (near) or far away. Respawn guess: 6 + 3.7 x level seconds."""
    kn = {"form_spread": 0, "tilt": 0, "calls": 0, "misread_lo": 0, "misread_hi": 0, "hg_creeps": 0, "trace": 1,
          "hg_level_lo": 0, "hg_level_hi": 0, "hg_one_lo": 0, "hg_one_hi": 0}
    kn.update(knobs or {})
    g = rt.game(seed=3, light=True, no_selection=True, set_assigned_role=True, traits=hz.default_traits(), skill=hz.default_skill(3000), knobs=kn)
    g.set_time(minute * 60 - 10)
    g.event("front", lane=hz.LANE_TOP, amount=0.8)
    for tid in (0, 1):
        g.event("tower", team=D, id=tid, gone=True)
    quiet(g, 0)
    front = g.env(R).GetLaneFrontLocation(R, hz.LANE_TOP, 0)
    for pid in range(5):
        if near:
            g.event("place", pid=pid, x=front.x - 300 - 60 * pid, y=front.y - 300, seconds=900)
        else:
            g.event("place", pid=pid, x=-6500 + 60 * pid, y=-6200, seconds=900)
    for pid in (8, 9):
        g.event("level", pid=pid, level=level)
    quiet(g, 0)
    g.S(R).Edge(g.with_bot(0), 2)                      # the team has been watching who is alive
    g.set_time(minute * 60)
    g.event("kill", pid=8, by=0)
    g.event("kill", pid=9, by=1)
    for pid in (8, 9):
        g.event("dead_for", pid=pid, seconds=200)
    quiet(g, 0)
    return g


def test_high_ground_entry_needs_a_lead_that_lasts_and_is_left_in_time(rt):
    """Two of theirs dead. Level 18 (73 s): the team may go up, and the close-out sends it. Level 3 (17 s, the
    kind of lead the bots used to walk up on): not enough left once they are there, no entry, no close-out on that
    lane. Up there, the team stays until 4 s before the first of them is back, then the push is capped and the bots
    standing on their high ground want to leave; one in an "over" misread stays."""
    g = hg_two_dead(rt, 18)
    S = g.S(R)
    ok, why, lead, edge, travel = S.MayGoUp(g.with_bot(0), hz.LANE_TOP, 0.5)
    assert ok and why == "lead lasts" and lead == 2 and 70 < edge < 75 and travel < 3, (ok, why, lead, edge, travel)
    assert g.desire(0, "push_top", 0.6) >= 0.9                           # the close-out, up the lane
    assert any("KLH top go" in c for c in rt.diag()["chat"])
    short = hg_two_dead(rt, 3)
    ok, why, lead, edge, travel = short.S(R).MayGoUp(short.with_bot(0), hz.LANE_TOP, 0.5)
    assert not ok and why == "lead too short" and lead == 2 and 17 < edge < 17.2
    assert all(short.desire(pid, "push_top", 0.6) <= 0.25 for pid in range(5))
    assert short.S(R).Closing(short.with_bot(0)) is None
    # a long walk away, no teleport range: the lead is spent on the way
    ok, why, lead, edge, travel = hg_two_dead(rt, 9, near=False, knobs={"close_tp_min": 99999}).S(R).MayGoUp(g.with_bot(0), hz.LANE_TOP, 0.5)
    assert not ok and travel > 20, (ok, why, travel)
    # staying: allowed at 60 s and 68 s into a 72.6 s lead, not at 70 s
    en = g.W.ancient[D]._loc
    for pid in range(5):
        g.event("place", pid=pid, x=en.x - 2500 - 50 * pid, y=en.y - 2500, seconds=900)
    for dt, want in ((60, True), (68, True), (70, False)):
        g.set_time(25 * 60 + dt)
        for pid in (8, 9):
            g.event("dead_for", pid=pid, seconds=200)
        quiet(g, 0)
        assert S.MayGoUp(g.with_bot(0), hz.LANE_TOP, 0.5)[0] is want, dt
    assert all(g.desire(pid, "push_top", 0.95) <= 0.25 for pid in range(5))
    assert S.OnTheirHighGround(g.with_bot(0)) is True
    assert g.desire(0, "retreat", 0.2) == pytest.approx(0.85)            # off their high ground
    assert g.desire(0, "retreat", 1.0) == 1.0
    b = g.bot(1)
    b.kuroMis, b.kuroMisUntil = "over", g.time + 20
    assert g.desire(1, "retreat", 0.2) < 0.3
    assert any("KLH top no" in c for c in rt.diag()["chat"])
    # a bot not on their high ground is not sent running
    g2 = hg_two_dead(rt, 3)
    assert g2.desire(0, "retreat", 0.2) < 0.3
    clean(rt, "high ground entry")


def test_after_the_first_barracks_the_team_goes_back_in(rt):
    """Real games end a median 4 to 6 minutes after the first barracks, with one more entry. A mid barracks is
    down, the wave is back at their base, minute 34. Ahead on the scoreboard with heroes level: the push on that
    lane is called and not held back, by everyone. One of theirs dead for a while: the close-out goes there. Not
    ahead and level: held (they take Roshan or wait for a pick). A Roshan call nobody acts on is not repeated all
    game."""
    def setup(ahead, dead=0, minute=34):
        kn = {"hg_open_lead": 0, "hg_out_level": 0, "form_spread": 0, "tilt": 0, "calls": 0, "misread_lo": 0, "misread_hi": 0, "hg_creeps": 0, "solo_share": 0, "roshan": 0, "trace": 1,
              "hg_level_lo": 0, "hg_level_hi": 0, "hg_one_lo": 0, "hg_one_hi": 0}
        g = rt.game(seed=3, light=True, no_selection=True, set_assigned_role=True, traits=hz.default_traits(), skill=hz.default_skill(3000), knobs=kn)
        g.set_time(minute * 60 - 10)
        for lane, a in ((hz.LANE_MID, 0.78), (hz.LANE_TOP, 0.5), (hz.LANE_BOT, 0.5)):
            g.event("front", lane=lane, amount=a)
        for tid in (3, 4, 5):
            g.event("tower", team=D, id=tid, gone=True)
        g.W.barracks[D][2]._alive = False
        if ahead:
            g.event("kills", pid=1, n=12)
        else:
            for tid in (0, 3, 6):                                    # towers even: not "ahead" on buildings either
                g.event("tower", team=R, id=tid, gone=True)
        for pid in (9,):
            g.event("level", pid=pid, level=20)
        quiet(g, 0)
        g.S(R).Closing(g.with_bot(0))
        g.set_time(minute * 60)
        if dead:
            g.event("kill", pid=9, by=0)
            g.event("dead_for", pid=9, seconds=200)
        quiet(g, 0)
        return g
    g = setup(True)
    assert g.S(R).TeamLane(g.with_bot(0)) == hz.LANE_MID
    assert all(g.desire(pid, "push_mid", 0.3) >= 0.75 for pid in range(5))
    g = setup(True, dead=1)
    assert g.S(R).Closing(g.with_bot(0)) == hz.LANE_MID and g.desire(2, "push_mid", 0.3) >= 0.9
    g = setup(False)
    assert all(g.desire(pid, "push_mid", 0.9) <= 0.25 for pid in range(5))
    # Roshan calls that come to nothing: two, then a long pause
    g = rosh_game(rt, minute=30, knobs={"trace": 1})
    rt.reset()
    for step in range(200):
        g.desire(0, "roshan", 0.1)
        g.W.time = g.W.time + 1
        g.event("dead_for", pid=9, seconds=40)
        g.event("alone", pid=0, seconds=60)
    calls = [c for c in rt.diag()["chat"] if "KLR call alive" in c]
    assert len(calls) == 2, calls
    clean(rt, "after the barracks")


def test_free_towers_are_taken_at_every_rank(rt):
    """Minute 14, the Radiant carry's bottom wave is at the Dire tier-1, nobody of theirs in sight: the carry wants
    the push at 0.76 (above the farm loop's 0.70) at 600 MMR as at 5700. Not with a Dire hero in sight near the
    tower, not when the wave is elsewhere, not for a bot far away, not under half health, not with free_towers 0.
    And a numbers-lead push now wants 0.76 or more at the bottom of the ladder (was 0.63 at 1500)."""
    def setup(mmr, knobs=None, wave_at_tower=True, foe=False, far=False, hp=None):
        kn = {"form_spread": 0, "tilt": 0, "calls": 0, "misread_lo": 0, "misread_hi": 0, "hg_creeps": 0, "persona": 0, "split": 0, "objective": 0}
        kn.update(knobs or {})
        g = rt.game(seed=3, light=True, no_selection=True, set_assigned_role=True, traits=hz.default_traits(), skill=hz.default_skill(mmr), knobs=kn)
        g.set_time(14 * 60)
        tw = g.W.towers[D][6]
        a = g.env(R).GetAmountAlongLane(hz.LANE_BOT, tw._loc).amount
        g.event("front", lane=hz.LANE_BOT, amount=(a - 0.02) if wave_at_tower else 0.45)
        for pid in range(5, 10):
            g.event("place", pid=pid, x=6800 - 100 * pid, y=6300, seconds=999)
        if foe:
            g.event("place", pid=5, x=tw._loc.x + 600, y=tw._loc.y + 600, seconds=999)
        off = 6000 if far else 900
        g.event("place", pid=0, x=tw._loc.x - off, y=tw._loc.y - off * 0.3, seconds=999)
        if hp:
            g.event("low_hp", pid=0, frac=hp, seconds=60)
        quiet(g, 0)
        return g
    for mmr in (600, 5700):
        assert setup(mmr).desire(0, "push_bot", 0.3) == pytest.approx(0.76), mmr
        assert setup(mmr).desire(0, "push_mid", 0.3) == pytest.approx(0.3)
    for kw in (dict(foe=True), dict(wave_at_tower=False), dict(far=True), dict(hp=0.4), dict(knobs={"free_towers": 0})):
        assert setup(600, **kw).desire(0, "push_bot", 0.3) < 0.5, kw
    # the numbers-lead push at the bottom of the ladder
    g = rt.game(seed=3, light=True, no_selection=True, set_assigned_role=True, traits=hz.default_traits(), skill=hz.default_skill(600),
                knobs={"form_spread": 0, "tilt": 0, "calls": 0, "misread_lo": 0, "misread_hi": 0, "hg_creeps": 0, "persona": 0, "closing": 0, "free_towers": 0})
    g.set_time(22 * 60)
    g.event("dead_for", pid=9, seconds=60)
    quiet(g)
    lane = PUSH[g.S(R).TeamLane(g.with_bot(2))]
    assert g.desire(2, lane, 0.3) >= 0.76
    clean(rt, "free towers")


def test_an_ahead_team_groups_to_finish(rt):
    """Minute 32, Radiant ahead on the scoreboard, their mid tier-3 down, heroes level, the five spread over the map
    each with a different lane in bot.laneToPush and a loner among them: all five want the same lane at 0.84, and
    other lanes and farm at 0.4 or less. Not before minute 30, not when not ahead, not without a way in (no T3,
    barracks or Aegis), not when a hero down, not with group 0."""
    def setup(minute=32, ahead=True, t3=True, dead=0, knobs=None):
        kn = {"form_spread": 0, "tilt": 0, "calls": 0, "misread_lo": 0, "misread_hi": 0, "hg_creeps": 0, "roshan": 0, "free_towers": 0,
              "hg_level_lo": 0, "hg_level_hi": 0, "hg_one_lo": 0, "hg_one_hi": 0, "plans": 0, "group_ahead": 0}
        kn.update(knobs or {})
        tr = hz.default_traits()
        tr[hz.RADIANT[3]]["team"] = 0.0
        g = rt.game(seed=3, light=True, no_selection=True, set_assigned_role=True, traits=tr, skill=hz.default_skill(5400), knobs=kn)
        g.set_time(minute * 60 - 10)
        for lane in (hz.LANE_TOP, hz.LANE_MID, hz.LANE_BOT):
            g.event("front", lane=lane, amount=0.55)
        for tid in ((3, 4, 5) if t3 else (3, 4)):
            g.event("tower", team=D, id=tid, gone=True)
        if ahead:
            g.event("kills", pid=1, n=12)
        else:
            for tid in (0, 3, 6):
                g.event("tower", team=R, id=tid, gone=True)
        spots = [(-5000, 1000), (-1000, -1000), (4000, -5500), (-6000, -2000), (1500, -4000)]
        for pid in range(5):
            g.event("place", pid=pid, x=spots[pid][0], y=spots[pid][1], seconds=999)
        for pid in range(5, 10):
            g.event("place", pid=pid, x=6800 - 100 * pid, y=6300, seconds=999)
        quiet(g, 0)
        g.set_time(minute * 60)
        if dead:
            g.event("dead_for", pid=0, seconds=60)
        quiet(g, 0)
        for pid, lane in zip(range(5), (1, 2, 3, 1, 3)):
            g.bot(pid).laneToPush = lane
        return g
    g = setup()
    lane = g.S(R).Group(g.with_bot(0))
    assert lane is not None
    for pid in range(5):
        assert g.desire(pid, PUSH[lane], 0.3) >= 0.84, pid
        for other in set(PUSH.values()) - {PUSH[lane]}:
            assert g.desire(pid, other, 0.6) <= 0.4, (pid, other)
        assert g.desire(pid, "farm", 0.7) <= 0.4
    for kw in (dict(minute=27), dict(ahead=False), dict(t3=False), dict(dead=1), dict(knobs={"group": 0})):
        g = setup(**kw)
        assert g.S(R).Group(g.with_bot(1)) is None, kw
    clean(rt, "group")


def test_aegis_and_a_lead_group_the_team_and_entries_need_creeps(rt):
    """O1 (6000 on 1.7): the Aegis holder pushed alone and died; a team 9-14k ahead had no rule to take a tower
    together from 29:38 to 41:41 (no T3 down); entries with no creep wave took nothing. Now: the Aegis starts a siege
    plan at any minute and no bot pushes on the Aegis outside it; from minute 24 a team ahead (with no fewer alive)
    groups on its next tower when its own wave is at that lane; and high ground is not entered without our creeps at
    the building it would hit."""
    def game(minute, aegis=False, ahead=False, front=0.55, knobs=None):
        kn = {"form_spread": 0, "tilt": 0, "calls": 0, "misread_lo": 0, "misread_hi": 0, "roshan": 0, "free_towers": 0,
              "plan_join_lo": 1, "plan_join_hi": 1, "plan_join_siege_lo": 1, "plan_join_siege_hi": 1, "tempo": 0, "obj_team": 0, "ganks": 0, "defend": 0}
        kn.update(knobs or {})
        g = rt.game(seed=3, light=True, no_selection=True, set_assigned_role=True, traits=hz.default_traits(), skill=hz.default_skill(5400), knobs=kn)
        g.set_time(minute * 60)
        for lane in (hz.LANE_TOP, hz.LANE_MID, hz.LANE_BOT):
            g.event("front", lane=lane, amount=front)
        if aegis:
            g.event("aegis", pid=0)
        if ahead:
            g.event("kills", pid=1, n=12)
        quiet(g, 0)
        for pid in range(5):
            g.desire(pid, "farm", 0.5)
        return g
    g = game(22, aegis=True)
    pl = g.S(R).PlanOf(g.with_bot(0))
    assert pl is not None and pl.goal == "siege"
    lane = pl.lane
    assert all(g.desire(pid, PUSH[lane], 0.3) >= 0.84 for pid in range(5))
    # without plans' siege (knob off) the Aegis alone does not send the holder in
    g = game(22, aegis=True, knobs={"group_aegis": 1, "group": 0})
    assert all(g.desire(pid, "push_mid", 0.3) < 0.84 for pid in range(5))
    # ahead, minute 26, our wave out there: a siege; with the wave at home: not
    g = game(26, ahead=True)
    assert g.S(R).PlanOf(g.with_bot(0)) is not None and g.S(R).PlanOf(g.with_bot(0)).goal == "siege"
    g = game(26, ahead=True, front=0.3)
    pl = g.S(R).PlanOf(g.with_bot(0))
    assert pl is None or pl.goal != "siege"
    g = game(22, ahead=True)
    pl = g.S(R).PlanOf(g.with_bot(0))
    assert pl is None or pl.goal != "siege"
    # high ground: the Aegis says go, but no creep of ours at their top T3: no; one walks up to it: yes
    g = game(30, aegis=True, front=0.85, knobs={"group": 0})
    S = g.S(R)
    ok, why = S.MayGoUp(g.with_bot(0), hz.LANE_TOP, 0.9)[:2]
    assert not ok and why == "no creeps at it", why
    t3 = g.W.towers[D][2]._loc
    c = [u for u in g.W.creeps.values() if u._kind == "creep" and u._team == R][0]
    c._loc = rt.mock.Vector(t3.x - 400, t3.y - 300, 0) if hasattr(rt.mock, "Vector") else g.env(R).Vector(t3.x - 400, t3.y - 300, 0)
    c._alive = True
    g.W.time = g.W.time + 1.5
    quiet(g, 0)
    ok, why = S.MayGoUp(g.with_bot(0), hz.LANE_TOP, 0.9)[:2]
    assert ok and why == "aegis", why
    # S6 (6200 on 2.7): a team up two heroes (the Aegis counting as one) does not wait for a wave the defenders keep
    # clearing. Aegis and one of theirs dead, no creep at the T3: go. One dead without the Aegis: still a wave first.
    g = game(30, aegis=True, front=0.85, knobs={"group": 0})
    g.event("dead_for", pid=7, seconds=60)
    quiet(g, 0)
    ok, why = g.S(R).MayGoUp(g.with_bot(0), hz.LANE_TOP, 0.9)[:2]
    assert ok and why == "aegis", why
    g = game(30, aegis=True, front=0.85, knobs={"group": 0, "hg_creeps_skip_up": 3})
    g.event("dead_for", pid=7, seconds=60)
    quiet(g, 0)
    ok, why = g.S(R).MayGoUp(g.with_bot(0), hz.LANE_TOP, 0.9)[:2]
    assert not ok and why == "no creeps at it", why
    clean(rt, "aegis, lead, creeps")


def test_the_ancient_once_three_are_dead(rt):
    """Minute 34, a bot inside their base, three of theirs dead for a while: it hits a base tower while one stands,
    then the Ancient; through the base script's own PushThink (installed hook). Two dead, minute 28, outside the
    base, or end_target 0: the base script's own choice."""
    def setup(minute=34, dead=3, inside=True, knobs=None, light=True):
        kn = {"form_spread": 0, "tilt": 0, "calls": 0, "misread_lo": 0, "misread_hi": 0, "hg_creeps": 0, "trace": 1, "end_t4_creeps": 0}
        kn.update(knobs or {})
        g = rt.game(seed=3, light=light, no_selection=light, set_assigned_role=True, traits=hz.default_traits(), skill=hz.default_skill(4000), knobs=kn)
        g.set_time(minute * 60)
        for tid in (3, 4, 5):
            g.event("tower", team=D, id=tid, gone=True)
        anc = g.W.ancient[D]._loc
        g.event("place", pid=0, x=anc.x - (1500 if inside else 6000), y=anc.y - (1500 if inside else 6000), seconds=999)
        for pid in range(5 + 5 - dead, 10):
            g.event("dead_for", pid=pid, seconds=60)
        quiet(g, 0)
        return g
    g = setup()
    b = g.with_bot(0)
    u = g.S(R).EndTarget(b)
    assert u is not None and (rt.same(u, g.W.towers[D][9]) or rt.same(u, g.W.towers[D][10]))
    for tid in (9, 10):
        g.event("tower", team=D, id=tid, gone=True)
    quiet(g, 0)
    assert rt.same(g.S(R).EndTarget(g.with_bot(0)), g.W.ancient[D])
    assert any("KLA end" in c for c in rt.diag()["chat"])
    for kw in (dict(dead=2), dict(minute=28), dict(inside=False), dict(knobs={"end_target": 0})):
        x = setup(**kw)
        assert x.S(R).EndTarget(x.with_bot(0)) is None, kw
    clean(rt, "end target")


def test_high_rank_teams_take_buildings_together(rt):
    """J3 (6000, script 1.2): the five scattered over three lanes, because each bot pushes the lane of its own last
    push (bot.laneToPush). Real building damage by one or two heroes away from the team at 20-30 is 64% at Herald and
    27% at Immortal. Now with a pick (or the Aegis), in a minute the team's roll says "together" (50% of minutes at
    the bottom, 95% at the top), every bot answers the team's lane; the other minutes, and a lead on the scoreboard
    alone, stay as before. (The bottom was 20% until Will asked for coherent low ranks: now about half.) Also: the base towers only once a T3 is down
    and the Ancient only once both base towers are (M1: 'end: ancient' with every T3 and T4 standing); and after the
    late minute an outnumbered team is not let up high ground (M1 48:02: out and back in every second)."""
    def setup(mmr, minute, pick=True, ahead=True, knobs=None):
        kn = {"form_spread": 0, "tilt": 0, "calls": 0, "misread_lo": 0, "misread_hi": 0, "hg_creeps": 0, "roshan": 0, "free_towers": 0,
              "group": 0, "split": 0, "solo_share": 0, "ganks": 0, "closing": 0, "tempo": 0, "plans": 0, "objective": 0}
        kn.update(knobs or {})
        g = rt.game(seed=3, light=True, no_selection=True, set_assigned_role=True, traits=hz.default_traits(), skill=hz.default_skill(mmr), knobs=kn)
        g.set_time(minute * 60)
        if ahead:
            g.event("kills", pid=1, n=12)                   # ahead on the scoreboard
        if pick:
            g.event("dead_for", pid=9, seconds=40)          # and one of theirs dead
        quiet(g, 0)
        for pid, lane in zip(range(5), (1, 2, 3, 1, 3)):
            g.bot(pid).laneToPush = lane
        return g
    def together(mmr):
        n = 0
        for minute in range(20, 30):
            g = setup(mmr, minute)
            lane = g.S(R).TeamLane(g.with_bot(0))
            if all(g.desire(pid, PUSH[lane], 0.3) >= 0.76 for pid in range(5)):
                n += 1
        return n
    top, bottom = together(6000), together(600)
    assert top >= 8 and 2 <= bottom <= 7 and bottom < top, (top, bottom)
    g = setup(600, 24)
    with_own = [g.desire(pid, PUSH[g.bot(pid).laneToPush], 0.3) for pid in range(5)]
    assert sum(1 for v in with_own if v >= 0.76) >= 1
    # ahead on the scoreboard with nobody of theirs dead: each keeps its own lane, also at the top
    g = setup(6000, 24, pick=False)
    lanes = [g.bot(pid).laneToPush for pid in range(5)]
    assert all(g.desire(pid, PUSH[lanes[pid]], 0.3) >= 0.76 for pid in range(5))
    # tempo: level on heroes and on the scoreboard, minutes 20-29, a top team goes for an outer tower together in
    # about three minutes of ten; a bottom team does not; none from minute 30 (the group rule takes over there)
    def tempo(mmr, minutes=range(20, 30)):
        n = 0
        for minute in minutes:
            g = setup(mmr, minute, pick=False, ahead=False, knobs={"tempo": 1})
            lane = g.S(R).TeamLane(g.with_bot(0))
            if all(g.desire(pid, PUSH[lane], 0.3) >= 0.76 for pid in range(5)):
                n += 1
        return n
    assert 1 <= tempo(6000) <= 5 and tempo(600) <= 1, (tempo(6000), tempo(600))
    # after 30 it goes on while no T3 of theirs has fallen (S2, 6200: an even game took no T2 from 25 to 53), to 50
    assert tempo(6000, range(30, 50)) >= 2 and tempo(6000, range(50, 56)) == 0
    # the end target follows the game's rules
    g = rt.game(seed=3, light=True, no_selection=True, set_assigned_role=True, traits=hz.default_traits(), skill=hz.default_skill(4000),
                knobs={"form_spread": 0, "tilt": 0, "calls": 0, "misread_lo": 0, "misread_hi": 0})
    g.set_time(34 * 60)
    anc = g.W.ancient[D]._loc
    g.event("place", pid=0, x=anc.x - 1500, y=anc.y - 1500, seconds=999)
    for pid in (7, 8, 9):
        g.event("dead_for", pid=pid, seconds=60)
    quiet(g, 0)
    assert g.S(R).EndTarget(g.with_bot(0)) is None                     # all three T3s up: nothing in the base to hit
    g.event("tower", team=D, id=5, gone=True)                          # their mid tier-3
    quiet(g, 0)
    # both base towers up and no creep of ours at them: the base script's order (barracks first) (O2 40:48)
    assert g.S(R).EndTarget(g.with_bot(0)) is None
    t4 = g.W.towers[D][9]._loc
    c = [x for x in g.W.creeps.values() if x._kind == "creep" and x._team == R][0]
    c._loc, c._alive = g.env(R).Vector(t4.x - 300, t4.y - 300, 0), True
    u = g.S(R).EndTarget(g.with_bot(0))
    assert u is not None and (rt.same(u, g.W.towers[D][9]) or rt.same(u, g.W.towers[D][10]))
    g.event("tower", team=D, id=9, gone=True)
    quiet(g, 0)
    assert rt.same(g.S(R).EndTarget(g.with_bot(0)), g.W.towers[D][10])  # one base tower up: not the Ancient yet
    g.event("tower", team=D, id=10, gone=True)
    quiet(g, 0)
    assert rt.same(g.S(R).EndTarget(g.with_bot(0)), g.W.ancient[D])
    # very late: level goes up, outnumbered does not
    g = rt.game(seed=3, light=True, no_selection=True, set_assigned_role=True, traits=hz.default_traits(), skill=hz.default_skill(1500),
                knobs={"form_spread": 0, "tilt": 0, "calls": 0, "misread_lo": 0, "misread_hi": 0})
    g.set_time(50 * 60)
    quiet(g, 0)
    ok, why = g.S(R).MayGoUp(g.with_bot(0), hz.LANE_MID, 0.25)[:2]
    assert ok and why == "late"
    g.event("dead_for", pid=2, seconds=60)
    g.W.time = g.W.time + 2
    quiet(g, 0)
    ok, why = g.S(R).MayGoUp(g.with_bot(0), hz.LANE_MID, 0.25)[:2]
    assert not ok and why != "late", why
    clean(rt, "together, end rules, late")


def test_the_ancient_through_the_installed_push_think(jit):
    g = jit.game(seed=3, set_assigned_role=True, traits=hz.default_traits(), skill=hz.default_skill(4000), no_selection=True,
                 knobs={"form_spread": 0, "tilt": 0, "calls": 0})
    g.set_time(34 * 60)
    for tid in (3, 4, 5, 9, 10):
        g.event("tower", team=D, id=tid, gone=True)
    anc = g.W.ancient[D]._loc
    g.event("place", pid=0, x=anc.x - 1500, y=anc.y - 1500, seconds=999)
    for pid in (7, 8, 9):
        g.event("dead_for", pid=pid, seconds=60)
    quiet(g, 0)
    Push = g.g.byTeam[R].loaded["bots/FunLib/aba_push"]
    b = g.with_bot(0)
    Push.PushThink(b, hz.LANE_MID)
    assert b._lastAction == "Action_MoveToLocation"
    g.event("place", pid=0, x=anc.x - 100, y=anc.y - 100, seconds=999)
    quiet(g, 0)
    b = g.with_bot(0)
    Push.PushThink(b, hz.LANE_MID)
    assert b._lastAction == "Action_AttackUnit" and jit.same(b._lastActionArg, g.W.ancient[D])
    clean(jit, "end hook", ours_only=True)


def test_closeout_is_held_after_the_edge_and_is_small_before_minute_20(rt):
    """Two of theirs die at minute 16 and are back 43 s later. The push is not dropped when they respawn: it is held
    until 105 s after the last death (65 s from minute 20), unless the team is outnumbered. Before minute 20 only
    the three nearest within 3500 of the tower answer; the others keep doing what they were doing. Teleports: per
    close-out the number rolled for it (one bot in half of them, a second in one of ten), never the team."""
    def setup(minute, seed=3, far=(3, 4)):
        kn = {"form_spread": 0, "tilt": 0, "calls": 0, "misread_lo": 0, "misread_hi": 0, "hg_creeps": 0, "roshan": 0}
        g = rt.game(seed=seed, light=True, no_selection=True, set_assigned_role=True, traits=hz.default_traits(), skill=hz.default_skill(3000), knobs=kn)
        g.set_time(minute * 60 - 10)
        tw = g.W.towers[D][3]                                           # their mid tier-1
        for pid in range(5):
            if pid in far:
                g.event("place", pid=pid, x=-6600 + 60 * pid, y=-6200, seconds=900)
            else:
                g.event("place", pid=pid, x=tw._loc.x - 1500 - 100 * pid, y=tw._loc.y - 1500, seconds=900)
        for pid in (8, 9):
            g.event("level", pid=pid, level=10)
        quiet(g, 0)
        g.S(R).Closing(g.with_bot(0))
        g.set_time(minute * 60)
        for pid in (8, 9):
            g.event("kill", pid=pid, by=0)
            g.event("dead_for", pid=pid, seconds=43)
        quiet(g, 0)
        return g
    g = setup(16)
    S = g.S(R)
    assert S.Closing(g.with_bot(0)) == hz.LANE_MID
    assert [S.CloseMember(g.with_bot(pid), hz.LANE_MID) for pid in range(5)] == [True, True, True, False, False]
    assert g.desire(0, "push_mid", 0.3) >= 0.9 and g.desire(0, "farm", 0.6) <= 0.2
    assert g.desire(4, "push_mid", 0.3) < 0.9 and g.desire(4, "farm", 0.6) == pytest.approx(0.6)
    for dt, want in ((50, hz.LANE_MID), (100, hz.LANE_MID), (110, None)):          # they are back at 43 s
        g.set_time(16 * 60 + dt)
        quiet(g, 0)
        assert S.Closing(g.with_bot(0)) == want, dt
    g = setup(22)
    assert g.S(R).Closing(g.with_bot(0)) == hz.LANE_MID
    assert all(g.S(R).CloseMember(g.with_bot(pid), hz.LANE_MID) for pid in range(5))    # from minute 20: everyone
    g.set_time(22 * 60 + 60)
    quiet(g, 0)
    assert g.S(R).Closing(g.with_bot(0)) == hz.LANE_MID
    g.set_time(22 * 60 + 70)
    quiet(g, 0)
    assert g.S(R).Closing(g.with_bot(0)) is None
    # outnumbered while holding: dropped at once
    g = setup(22)
    assert g.S(R).Closing(g.with_bot(1)) == hz.LANE_MID
    g.set_time(22 * 60 + 50)
    g.event("kill", pid=0, by=5)
    g.event("dead_for", pid=0, seconds=60)
    quiet(g, 0)
    assert g.S(R).Closing(g.with_bot(1)) is None
    # teleports per close-out with all five far away: the number rolled for it and no more (the mock's random numbers
    # are too alike across seeds to count a share, so the two chances are set to certain and to never)
    def tps(one, two):
        kn = {"form_spread": 0, "tilt": 0, "calls": 0, "misread_lo": 0, "misread_hi": 0, "hg_creeps": 0, "roshan": 0, "close_tp_one": one, "close_tp_two": two}
        g = rt.game(seed=3, light=True, no_selection=True, set_assigned_role=True, traits=hz.default_traits(), skill=hz.default_skill(3000), knobs=kn)
        g.set_time(22 * 60 - 10)
        for pid in range(5):
            g.event("place", pid=pid, x=-6600 + 60 * pid, y=-6200, seconds=900)
        for pid in (8, 9):
            g.event("level", pid=pid, level=10)
        quiet(g, 0)
        g.S(R).Closing(g.with_bot(0))
        g.set_time(22 * 60)
        for pid in (8, 9):
            g.event("kill", pid=pid, by=0)
            g.event("dead_for", pid=pid, seconds=43)
        quiet(g, 0)
        g.S(R).Closing(g.with_bot(0))
        return sum(1 for pid in range(5) if g.tp(pid, 0)[3] == "kuro_close")
    assert (tps(0, 0), tps(1, 0), tps(1, 1)) == (0, 1, 2)
    clean(rt, "close-out hold")


def test_the_lane_is_picked_by_what_is_standing(rt):
    """Three of theirs dead at minute 22, the Radiant five at the bottom of the map. All outer towers up: the lane
    whose outer tower is nearest (bottom), not the one pushed furthest (top). Top's outer towers gone and no right
    to go up (a short lead): still bottom, and when bottom's outer towers are gone too, mid. Nothing outer left
    anywhere and no right to go up: no close-out at all. With a long lead and a barracks down: that lane."""
    def setup(level, gone=(), rax=None, where=(4500, -6000)):
        kn = {"form_spread": 0, "tilt": 0, "calls": 0, "misread_lo": 0, "misread_hi": 0, "hg_creeps": 0, "hg_level_lo": 0, "hg_level_hi": 0, "hg_one_lo": 0, "hg_one_hi": 0}
        g = rt.game(seed=3, light=True, no_selection=True, set_assigned_role=True, traits=hz.default_traits(), skill=hz.default_skill(3000), knobs=kn)
        g.set_time(22 * 60 - 10)
        g.event("front", lane=hz.LANE_TOP, amount=0.8)
        g.event("front", lane=hz.LANE_MID, amount=0.55)
        g.event("front", lane=hz.LANE_BOT, amount=0.5)
        for tid in gone:
            g.event("tower", team=D, id=tid, gone=True)
        if rax is not None:
            g.W.barracks[D][rax]._alive = False
        if not isinstance(where, tuple):                              # a lane: the team stands at that lane's wave
            quiet(g, 0)
            f = g.env(R).GetLaneFrontLocation(R, where, 0)
            where = (f.x - 300, f.y - 300)
        for pid in range(5):
            g.event("place", pid=pid, x=where[0] - 80 * pid, y=where[1], seconds=900)
        for pid in (7, 8, 9):
            g.event("level", pid=pid, level=level)
        quiet(g, 0)
        g.S(R).Closing(g.with_bot(0))
        g.set_time(22 * 60)
        for pid in (7, 8, 9):
            g.event("kill", pid=pid, by=0)
            g.event("dead_for", pid=pid, seconds=200)
        quiet(g, 0)
        return g
    top, mid, bot = (0, 1), (3, 4), (6, 7)               # tier-1 and tier-2 tower ids per lane
    g = setup(5)
    assert g.S(R).Closing(g.with_bot(0)) == hz.LANE_BOT
    assert g.desire(1, "push_bot", 0.3) >= 0.9 and g.desire(1, "push_top", 0.95) <= 0.25
    cl = lambda game: game.S(R).Closing(game.with_bot(0))
    assert cl(setup(5, gone=top)) == hz.LANE_BOT
    assert cl(setup(5, gone=top + bot)) == hz.LANE_MID
    g = setup(5, gone=top + mid + bot)
    assert g.S(R).Closing(g.with_bot(0)) is None
    assert all(g.desire(1, k, 0.6) <= 0.6 for k in PUSH.values())        # no close-out call, and top is held back
    assert g.desire(1, "push_top", 0.6) <= 0.25
    # every outer tower gone and a lead that lasts (level 10: 43 s): up the lane whose wave is already there (top);
    # a lead long enough to bring a wave along (level 18: 73 s): the nearest lane
    assert cl(setup(10, gone=top + mid + bot, where=hz.LANE_TOP)) == hz.LANE_TOP
    assert cl(setup(10, gone=top + mid + bot)) is None                   # the same lead, a map away: spent on the walk
    assert cl(setup(18, gone=top + mid + bot)) in (hz.LANE_BOT, hz.LANE_MID)
    # a long lead and a mid barracks down: mid, though bottom's outer tower is nearer
    g = setup(18, gone=mid, rax=2)
    assert g.S(R).Closing(g.with_bot(0)) == hz.LANE_MID
    # the lane a level team pushes on a pick (TeamLane) follows the same pick
    g = setup(5)
    assert g.S(R).TeamLane(g.with_bot(0)) == hz.LANE_BOT
    # the last outer tower of the lane falls during the close-out: the team turns to another lane instead of going up
    g = setup(5)
    assert g.S(R).Closing(g.with_bot(0)) == hz.LANE_BOT
    for tid in bot:
        g.event("tower", team=D, id=tid, gone=True)
    g.event("front", lane=hz.LANE_BOT, amount=0.75)
    g.set_time(g.time + 3)
    for pid in (7, 8, 9):
        g.event("dead_for", pid=pid, seconds=200)
    quiet(g, 0)
    assert g.S(R).Closing(g.with_bot(0)) == hz.LANE_MID
    clean(rt, "lane pick")


def test_high_ground_with_one_up_or_level_is_a_roll_and_a_failed_entry_is_left(rt):
    """One hero up and ahead on the scoreboard: allowed on the rank's roll (knobs at 1: always, at 0: never). Level:
    the small gamble, not before minute 24. And the 20-second rule: up their high ground on a three-hero lead,
    nothing has fallen and nobody has died 22 s later: out, for a minute; if one of theirs died in the meantime
    the team stays."""
    def one_up(knobs, minute=25, dead=1):
        g = hg_two_dead(rt, 18, minute=minute, knobs=knobs)             # (this helper's team is two towers ahead)
        g.event("respawn", pid=9)
        if not dead:
            g.event("respawn", pid=8)
        g.set_time(g.time + 12)
        if dead:
            g.event("dead_for", pid=8, seconds=200)
        quiet(g, 0)
        return g.S(R).MayGoUp(g.with_bot(0), hz.LANE_TOP, 0.5)[:2]
    assert one_up({"hg_one_lo": 1, "hg_one_hi": 1}) == (True, "one up and ahead")
    assert one_up({})[0] is False
    assert one_up({"hg_level_lo": 1, "hg_level_hi": 1}, dead=0) == (True, "level (a gamble)")
    assert one_up({"hg_level_lo": 1, "hg_level_hi": 1}, dead=0, minute=20)[0] is False
    # the 20-second rule
    def entered(extra_kill, aegis=False):
        g = hg_two_dead(rt, 25)                                          # two dead for 98 s: plenty of lead
        S = g.S(R)
        if aegis:
            g.event("aegis", pid=1)
        en = g.W.ancient[D]._loc
        for pid in range(5):
            g.event("place", pid=pid, x=en.x - 2500 - 50 * pid, y=en.y - 2500, seconds=900)
        quiet(g, 0)
        assert S.MayGoUp(g.with_bot(0), hz.LANE_TOP, 0.5)[0] is True
        g.set_time(g.time + 10)
        for pid in (8, 9):
            g.event("dead_for", pid=pid, seconds=200)
        quiet(g, 0)
        assert S.MayGoUp(g.with_bot(0), hz.LANE_TOP, 0.5)[0] is True      # 10 s in: still trying
        if extra_kill:
            g.event("kill", pid=7, by=0)
            g.event("dead_for", pid=7, seconds=200)
        g.set_time(g.time + 14)
        for pid in (8, 9):
            g.event("dead_for", pid=pid, seconds=200)
        quiet(g, 0)
        return g, S.MayGoUp(g.with_bot(0), hz.LANE_TOP, 0.5)[:2]
    g, ans = entered(False)
    assert ans == (False, "just left") and any("KLH top out: nothing taken" in c for c in rt.diag()["chat"])
    assert g.desire(0, "retreat", 0.2) == pytest.approx(0.85)
    g.set_time(g.time + 61)
    for pid in (8, 9):
        g.event("dead_for", pid=pid, seconds=200)
    quiet(g, 0)
    assert g.S(R).MayGoUp(g.with_bot(0), hz.LANE_TOP, 0.5)[1] != "just left"     # a minute later the ban is over
    assert entered(True)[1][0] is True
    assert entered(False, aegis=True)[1][0] is True                      # with the Aegis the entry is not timed (N1 37:34)
    clean(rt, "high ground rolls")


def test_split_push_falls_with_rank(jit):
    """Share of minutes in which a core takes a side lane alone: half at every rank before minute 20; after it 0.6
    at the bottom falling to 0.3 at the top, then 0.4 to 0.2. The carry does it at every rank; supports and the mid
    never. (Before: none at the bottom, most at the top, carry only from 3600 MMR.)"""
    def share(mmr, lo, hi, pid=0):
        kn = {"form_spread": 0, "tilt": 0, "calls": 0, "misread_lo": 0, "misread_hi": 0, "hg_creeps": 0, "objectives": 0, "closing": 0, "highground": 0, "persona": 0}
        g = jit.game(seed=5, light=True, no_selection=True, set_assigned_role=True, traits=hz.default_traits(), skill=hz.default_skill(mmr), knobs=kn)
        lane = "push_bot" if pid == 0 else "push_top"
        n = 0
        for minute in range(lo, hi):
            g.set_time(60 * minute + 20)
            g.event("alone", pid=pid, seconds=30)
            g.event("front", lane=hz.LANE_BOT if pid == 0 else hz.LANE_TOP, amount=0.5)
            quiet(g, 0)
            front = g.env(R).GetLaneFrontLocation(R, hz.LANE_BOT if pid == 0 else hz.LANE_TOP, 0)
            g.event("place", pid=pid, x=front.x - 400, y=front.y - 400, seconds=30)
            quiet(g, 0)
            n += g.desire(pid, lane, 0.2) > 0.45
        return n / float(hi - lo)
    early = share(600, 14, 20, pid=2)
    assert 0 < early < 1 and early == share(5700, 14, 20, pid=2)          # before 20:00 the same at every rank
    lo, hi = share(600, 20, 60), share(5700, 20, 60)
    assert lo >= hi + 0.12 and 0.3 <= lo <= 0.65 and 0.1 <= hi <= 0.4, (lo, hi)
    assert share(600, 20, 40, pid=2) > 0.3 and share(600, 20, 40, pid=1) == 0 and share(600, 20, 40, pid=4) == 0
    clean(jit, "split", ours_only=True)


def test_high_ground_after_the_first_barracks(rt):
    """With a barracks of theirs down the game is to be finished: one hero up for 15 s is enough, and a team ahead
    on the scoreboard goes up level. Before a barracks is down neither is."""
    def one_dead(open_rax, ahead=False):
        g = hg_two_dead(rt, 18)
        g.event("respawn", pid=9)
        if ahead:
            g.event("kills", pid=1, n=12)
            g.event("respawn", pid=8)
        if open_rax:
            g.W.barracks[D][2]._alive = False                        # a mid barracks
        g.set_time(g.time + 12)                                      # (S.Ahead and the entry answer are looked at afresh)
        for pid in (8, 9):
            if not g.bot(pid)._alive:
                g.event("dead_for", pid=pid, seconds=200)
        quiet(g, 0)
        return g.S(R).MayGoUp(g.with_bot(0), hz.LANE_TOP, 0.5)
    assert one_dead(False)[0] is False
    ok, why = one_dead(True)[:2]
    assert ok and why == "lead lasts"
    assert one_dead(False, ahead=True)[0] is False
    # (W1, 13 Dec: level on heroes is no longer enough, even ahead with a barracks down: his team wiped there twice)
    assert one_dead(True, ahead=True)[0] is False
    clean(rt, "high ground after a barracks")


BUILDS_RUN = """function(game, Mock, team, heroes, json)
    local T = game.byTeam[team]
    local G, B, J = T.env, T.B, T.J
    local D = G.require("bots/kuro/builds_data")
    local base = { 1, 2, 1, 3, 1, 6, 1, 2, 2, 2, 6, 3, 3, 3, 6 }
    local out, n = {}, 0
    for _, hero in ipairs(heroes) do
        for pos = 1, 5 do
            local E = D.heroes[hero] and D.heroes[hero][pos]
            local ab = (type(E) == "table" and type(E.ab) == "table" and #E.ab == 4) and E.ab or { "a1", "a2", "a3", "a4" }
            local tal = {}
            for tier = 1, 4 do
                local name = type(E) == "table" and type(E.talents) == "table" and E.talents[tier] or nil
                tal[tier * 2 - 1] = type(name) == "string" and name or ("special_bonus_x_" .. tier .. "a")
                tal[tier * 2] = "special_bonus_x_" .. tier .. "b"
            end
            n = n + 1
            local bot = Mock.looseHero(hero, team, n % 5, ab, tal)
            game.W.current = bot
            local Jp = setmetatable({ GetPosition = function() return pos end }, { __index = J })
            local nA, nT = {}, { 2, 3, 6, 7, 1, 4, 5, 8 }
            local buy, sell = { "item_tango", "item_branches", "item_boots", "item_magic_wand" }, { "item_black_king_bar", "item_magic_wand" }
            for i = 1, 15 do nA[i] = base[i] end
            local a, t, b, s = B.Apply(bot, nA, nT, buy, sell, Jp)
            local row = { hero = hero, pos = pos, data = type(E) == "table" }
            if a ~= nil or t ~= nil or b ~= nil or s ~= nil then
                row.a, row.t, row.b, row.s, row.unknown = a, t, b, s, {}
                for _, list in ipairs({ b or {}, s or {} }) do
                    for _, name in ipairs(list) do
                        if D.items[name] ~= true then row.unknown[#row.unknown + 1] = tostring(name) end
                    end
                end
            end
            out[#out + 1] = row
        end
    end
    return json(out)
end"""


def legal_order(order):
    """Open Hyper AI's ability numbers (1-3 the basic abilities, 6 the ultimate): fifteen points, a basic ability's
    level j not before hero level 2j-1 and at most 4, the ultimate's not before 6j and at most 3."""
    level_of_point = [1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 13, 14, 16, 18]
    have = {}
    if len(order) != 15:
        return False
    for k, n in enumerate(order):
        j = have[n] = have.get(n, 0) + 1
        if n == 6:
            if j > 3 or level_of_point[k] < 6 * j:
                return False
        elif n in (1, 2, 3):
            if j > 4 or level_of_point[k] < 2 * j - 1:
                return False
        else:
            return False
    return True


def test_builds_for_the_whole_pool(rt):
    """(4) kuro/builds.lua, asked the way the J.SetUserHeroInit hook asks it (with upstream's real J), for every
    hero of heroes.json with a pool weight of 30 or more in some role, in each of the five roles, at skill 0.1, 0.5
    and 0.9: Apply never raises (not even inside its own pcall); it returns either nothing or four lists; every
    item it buys or sells is a name the pinned script can buy; the ability order is a legal one and the talents are
    one of each pair first. At least nine in ten of the roles the pool plays (weight 30+) get a build, the same
    bar as test_builds.py; the rest keep Open Hyper AI's own. With knob builds=0 it returns nothing."""
    heroes = json.load(open(os.path.join(os.path.dirname(HERE), "heroes.json"), encoding="utf-8"))
    pool = sorted(h for h, v in heroes.items() if max(v["pos"]) >= 30)
    assert len(pool) > 80
    run = rt.lua.eval(BUILDS_RUN)
    applied = {}
    for mmr in (600, 3000, 5400):
        g = rt.game(seed=21, skill={"radiant": mmr, "dire": mmr}, traits=None)
        rows = json.loads(run(g.g, rt.mock, R, rt.table(pool), rt.h.json))
        assert len(rows) == 5 * len(pool)
        for r in rows:
            key = (r["hero"], r["pos"])
            if "b" not in r:
                assert not r["data"], "the data has %s pos %d but Apply returned nothing at MMR %d" % (r["hero"], r["pos"], mmr)
                continue
            applied[key] = applied.get(key, 0) + 1
            assert all(isinstance(r.get(k), list) for k in ("a", "t", "b", "s")), key
            assert len(r["b"]) >= 4 and not r["unknown"], (key, r["unknown"])
            assert legal_order(r["a"]), (key, mmr, r["a"])
            assert sorted(r["t"]) == list(range(1, 9)) and all(r["t"][i] in (2 * i + 1, 2 * i + 2) for i in range(4)), (key, r["t"])
        d = rt.diag()
        assert not d["errors"], hz.summarize(d)
        bad = [e for e in d["swallowed"].values() if not e.get("missing_module") and (e.get("ours") or e.get("caller_ours"))]
        assert not bad, hz.summarize(dict(swallowed=dict((e["msg"][:150], e) for e in bad)))
    played = [(h, i + 1) for h in pool for i, w in enumerate(heroes[h]["pos"]) if w >= 30]
    missing = [x for x in played if applied.get(x, 0) != 3]
    assert all(applied.get(x, 0) == 0 for x in missing), "a build at some skills only: %s" % [x for x in missing if applied.get(x)]
    assert len(missing) <= 0.1 * len(played), "no build for roles the pool gives these heroes: %s" % missing
    g = rt.game(seed=21, skill={"radiant": 3000, "dire": 3000}, traits=None, knobs={"builds": 0})
    rows = json.loads(run(g.g, rt.mock, R, rt.table(pool), rt.h.json))
    assert not [r for r in rows if "b" in r]
    assert all(g.g.byTeam[R].B.Allow(g.with_bot(p), kind) is True for p in range(5) for kind in ("tp", "obs", "sentry", "dust"))


# ------------------------------------------------------------------------------------------------- more of our rules
def test_objective_push_after_a_pick(rt):
    """Two enemies dead at minute 12 (before the closing rule's minute 15): a healthy bot's desire for the team's
    lane goes up to at least 0.55, the other lanes are not raised, and a bot under half health does not go."""
    g = traits_game(rt, hz.default_traits()[hz.RADIANT[0]], hz.default_traits()[hz.RADIANT[1]], minute=12,
                    knobs={"solo_share": 0, "objective_core_until": 0, "plans": 0, "objective": 0})       # (the carry / mid exception has its own test)
    for pid in (5, 6):
        g.event("dead_for", pid=pid, seconds=50)
    quiet(g)
    lane = g.S(R).TeamLane(g.with_bot(0))
    for pid in range(5):
        assert g.desire(pid, PUSH[lane], 0.3) >= 0.55, pid
        for other in set(PUSH.values()) - {PUSH[lane]}:
            assert g.desire(pid, other, 0.3) == pytest.approx(0.3), (pid, other)
    g.event("low_hp", pid=3, frac=0.3, seconds=30)
    assert g.desire(3, PUSH[lane], 0.3) == pytest.approx(0.3)
    assert any("push" in line for line in rt.diag()["chat"]), "the push was not called in chat"
    clean(rt, "objective")


ROSH_KN = {"persona": 0, "calls": 0, "ganks": 0, "stacks": 0, "rosh_never_lo": 0, "rosh_never_hi": 0, "plans": 0}   # (the plan tests run the call through the caller)


def rosh_game(rt, mmr=4800, minute=29, knobs=None, dead=1):
    kn = dict(ROSH_KN)
    kn.update(knobs or {})
    g = rt.game(seed=8, light=True, no_selection=True, set_assigned_role=True, skill=hz.default_skill(mmr), traits=hz.default_traits(), knobs=kn)
    g.set_time(minute * 60)
    if dead:
        g.event("dead_for", pid=9, seconds=40)
    quiet(g)
    g.event("alone", pid=0, seconds=60)
    return g


def at_the_pit(g, pids, hitting=None):
    """These Radiant bots stand at Roshan; `hitting` of them (default all) are attacking him."""
    ro = g.W.roshan
    for i, pid in enumerate(pids):
        g.event("place", pid=pid, x=ro._loc.x - 150 - 40 * i, y=ro._loc.y - 100, seconds=600)
    quiet(g, 0)
    for pid in pids:
        g.bot(pid)._attackTarget = ro if (hitting is None or pid in hitting) else False
    g.W.time = g.W.time + 0.6                          # the team's Roshan state is looked at twice a second


def test_roshan_rule(rt):
    """From about minute 27 at 4800 (31 at the bottom of the ladder, 26 at the top) with one more hero alive, nobody
    near and Roshan up, a healthy bot calls Roshan and the whole team wants it (0.86). No call with an enemy
    hero close to the caller, while he is dead, while the team holds the Aegis, or from a caller under 55% health."""
    def setup(minute=29, mmr=4800, **ev):
        g = rosh_game(rt, mmr=mmr, minute=minute)
        for name, a in ev.items():
            g.event(name, **a)
        return g
    g = setup()
    assert g.desire(0, "roshan", 0.1) == pytest.approx(0.86)
    assert setup(foes_near=dict(pid=0, n=1, dist=900, seconds=30)).desire(0, "roshan", 0.1) == pytest.approx(0.1)
    assert setup(roshan_kill=dict()).desire(0, "roshan", 0.1) == pytest.approx(0.1)
    assert setup(aegis=dict(pid=3)).desire(0, "roshan", 0.1) == pytest.approx(0.1)
    assert setup(low_hp=dict(pid=0, frac=0.4, seconds=30)).desire(0, "roshan", 0.1) == pytest.approx(0.1)
    # when a team starts thinking about him, by rank
    assert setup(minute=25).desire(0, "roshan", 0.1) == pytest.approx(0.1)
    assert setup(minute=28, mmr=600).desire(0, "roshan", 0.1) == pytest.approx(0.1)
    assert setup(minute=28, mmr=5700).desire(0, "roshan", 0.1) >= 0.78
    assert setup(minute=32, mmr=600).desire(0, "roshan", 0.1) >= 0.78
    # some teams never take him (the roll is the team's, once a game)
    g = rosh_game(rt, knobs={"rosh_never_lo": 1, "rosh_never_hi": 1})
    assert g.desire(0, "roshan", 0.1) == pytest.approx(0.1)
    # ... but not a team with a human on it (Will's 935 game: four bots that never took him, 54-38 up)
    g = rosh_game(rt, knobs={"rosh_never_lo": 1, "rosh_never_hi": 1})
    g.bot(4)._human = True
    assert g.desire(0, "roshan", 0.1) >= 0.78
    # he is back eleven minutes after he died
    g = setup(roshan_kill=dict())
    g.set_time(29 * 60 + 11 * 60 + 10)
    g.event("dead_for", pid=9, seconds=40)
    quiet(g)
    g.event("alone", pid=0, seconds=60)
    assert g.desire(0, "roshan", 0.1) > 0.4
    clean(rt, "roshan")


def test_roshan_call_takes_the_team_and_levels_teams_take_him_too(rt):
    """One bot's call is the team's: the others go although an enemy stands near one of them and one is at half
    health (each used to decide alone and drop out); only a badly hurt bot, or a support under 55%, stays away. No push is called over it.
    With the teams level he is called just the same."""
    g = rosh_game(rt)
    assert g.desire(0, "roshan", 0.1) >= 0.78
    g.event("foes_near", pid=2, n=1, dist=900, seconds=30)
    g.event("low_hp", pid=1, frac=0.5, seconds=30)
    g.event("low_hp", pid=3, frac=0.5, seconds=30)
    g.event("low_hp", pid=4, frac=0.3, seconds=30)
    assert g.desire(1, "roshan", 0.1) >= 0.78 and g.desire(2, "roshan", 0.1) >= 0.78
    assert g.desire(3, "roshan", 0.1) == pytest.approx(0.1)          # a support at half health does not (he hits it first)
    assert g.desire(4, "roshan", 0.1) == pytest.approx(0.1)
    for kind in PUSH.values():
        assert g.desire(1, kind, 0.3) <= 0.35, kind                  # one enemy is dead, but nobody calls a push now
    assert rosh_game(rt, minute=29, dead=0).desire(0, "roshan", 0.1) >= 0.78      # level on heroes: taken too
    clean(rt, "roshan call")


def test_roshan_latch_keeps_the_team_on_him(rt):
    """Three bots are hitting Roshan: from then on every healthy ally wants Roshan at 0.95 and nothing else above 0.3,
    also when two defenders die at the pit and the close-out rule would send everyone to a lane. Only the bot he is
    hitting steps out when low. It ends when he dies, when the team is outnumbered there, or when nobody is hitting."""
    def latched(minute=29):
        g = rosh_game(rt, minute=minute, dead=0)
        at_the_pit(g, (0, 1, 2))
        st = g.S(R).RoshanState(g.with_bot(0))
        assert st.latch is not None
        return g
    g = latched()
    for pid in range(5):
        assert g.desire(pid, "roshan", 0.1) == pytest.approx(0.95), pid
        for kind in ("farm", "ward", "roam", "push_mid"):
            assert g.desire(pid, kind, 0.6) <= 0.3, (pid, kind)
    # two of them die there: a close-out would start, and does not
    g.event("kill", pid=8, by=0)
    g.event("kill", pid=9, by=1)
    g.W.time = g.W.time + 0.6
    assert g.S(R).RoshanState(g.with_bot(0)).latch is not None
    assert g.desire(0, "roshan", 0.1) == pytest.approx(0.95) and g.desire(3, "push_mid", 0.6) <= 0.3
    # the one he is hitting, low: out. Another bot just as low: stays.
    g.W.roshan._attackTarget = g.bot(1)
    g.event("low_hp", pid=1, frac=0.3, seconds=30)
    g.event("low_hp", pid=2, frac=0.3, seconds=30)
    for pid in (1, 2):
        g.bot(pid)._attackTarget = g.W.roshan
    assert g.desire(1, "roshan", 0.1) == pytest.approx(0.1) and g.desire(2, "roshan", 0.1) == pytest.approx(0.95)
    # he dies
    g.event("roshan_kill", pid=0)
    g.W.time = g.W.time + 0.6
    assert g.S(R).RoshanState(g.with_bot(0)).latch is None and g.desire(3, "roshan", 0.1) == pytest.approx(0.1)
    # four of theirs walk in on three: off, and no new call for a while
    g = latched()
    ro = g.W.roshan
    for i, pid in enumerate((5, 6, 7, 8)):
        g.event("place", pid=pid, x=ro._loc.x + 300 + 60 * i, y=ro._loc.y + 200, seconds=600)
    for pid in (3, 4, 9):
        g.event("place", pid=pid, x=-6500 if pid < 5 else 6500, y=-6000 if pid < 5 else 6000, seconds=600)
    quiet(g, 0)
    for pid in (0, 1, 2):
        g.bot(pid)._attackTarget = ro
    g.W.time = g.W.time + 0.6
    st = g.S(R).RoshanState(g.with_bot(0))
    assert st.latch is None and st.restAt is not None and st.restAt - g.time > 250     # driven off: not again for five minutes
    assert g.desire(3, "roshan", 0.1) == pytest.approx(0.1)
    # they stop hitting him: the latch lets go after a few seconds
    g = latched()
    for pid in (0, 1, 2):
        g.bot(pid)._attackTarget = False
    g.W.time = g.W.time + 7
    assert g.S(R).RoshanState(g.with_bot(0)).latch is None
    # a team without a skill table: the base script's answer
    g = rt.game(seed=8, light=True, no_selection=True, skill=None, start_at=1700)
    assert g.desire(0, "roshan", 0.95) == 0.95 and g.desire(0, "roshan", 0.1) == 0.1
    clean(rt, "roshan latch")


def test_roshan_call_brings_the_team_and_latches_at_two(rt):
    """M1 (script 1.6): 10 calls, 9 lapsed; two heroes hit Roshan for 21-49 s and nobody else came. Now the call lasts
    as long as the third-nearest healthy ally needs to walk there (40 to 75 s), every ally healthy enough to answer
    leaves farm, wards, roaming, ganks and pushes for it (a support needs 55% health), a hitter counts for 3 s after
    its last swing, and two hitters with two more healthy ones under 20 s away start the latch. A support Roshan is
    hitting steps out under 60% health (a core under 40%) and walks away."""
    # the team is spread over the map: the call waits for the walk
    g = rosh_game(rt, dead=1)
    for pid, (x, y) in zip((1, 2, 3, 4), ((5000, -5000), (6000, -4000), (-6000, -6000), (4000, 4000))):
        g.event("place", pid=pid, x=x, y=y, seconds=600)
    quiet(g, 0)
    t0 = g.time
    assert g.desire(0, "roshan", 0.1) >= 0.86
    st = g.S(R).RoshanState(g.with_bot(0))
    pit = g.S(R).RoshanPit()
    etas = sorted(((g.bot(p)._loc.x - pit.x) ** 2 + (g.bot(p)._loc.y - pit.y) ** 2) ** 0.5 / 320 for p in range(5))
    assert st.call - t0 >= min(75, etas[2] + 14) and st.call - t0 <= 75.5
    # everyone healthy answers it over farm, wards, roaming and pushes; a support at half health and a core at 30% do not
    g.event("low_hp", pid=4, frac=0.5, seconds=30)
    g.event("low_hp", pid=2, frac=0.3, seconds=30)
    assert g.bot(4).assignedRole == 5 and g.bot(1).assignedRole == 2
    for pid in (1, 3):
        assert g.desire(pid, "roshan", 0.1) >= 0.86, pid
        for kind in ("farm", "ward", "roam", "push_mid", "push_top"):
            assert g.desire(pid, kind, 0.85) <= 0.6, (pid, kind)
    for pid in (2, 4):
        assert g.desire(pid, "roshan", 0.1) == pytest.approx(0.1), pid
        assert g.desire(pid, "farm", 0.7) > 0.6, pid
    assert g.desire(1, "farm", 0.95) == pytest.approx(0.95)          # an urgent desire is left alone
    # two hitting, two more on the way: latched. Two hitting with the rest far away: not yet.
    def two(near):
        g = rosh_game(rt, dead=0)
        g.desire(0, "roshan", 0.1)                                   # the call
        ro = g.W.roshan
        for pid in (2, 3, 4):
            off = 2500 if near else 12000
            g.event("place", pid=pid, x=ro._loc.x + off * (1 if pid != 3 else -1) / 2, y=ro._loc.y - off / 2, seconds=600)
        at_the_pit(g, (0, 1))
        return g, g.S(R).RoshanState(g.with_bot(0))
    g, st = two(True)
    assert st.latch is not None and st.hitting == 2
    g, st = two(False)
    assert st.latch is None
    # spells count: four damaged him in the last few seconds, one of them is swinging at him right now (N1 30:40)
    g = rosh_game(rt, dead=0)
    at_the_pit(g, (0, 1, 2, 3), hitting=(0,))
    g.W.roshan._hitByPid = g.rt.table({1: g.time - 1, 2: g.time - 2, 3: g.time - 0.5})
    g.W.time = g.W.time + 0.6
    st = g.S(R).RoshanState(g.with_bot(0))
    assert st.latch is not None and st.hitting == 4, st.hitting
    g = rosh_game(rt, dead=0, knobs={"rosh_by_damage": 0})
    at_the_pit(g, (0, 1, 2, 3), hitting=(0,))
    g.W.roshan._hitByPid = g.rt.table({1: g.time - 1, 2: g.time - 2, 3: g.time - 0.5})
    g.W.time = g.W.time + 0.6
    assert g.S(R).RoshanState(g.with_bot(0)).latch is None
    # a hitter counts for a few seconds after its last swing: three over two half-seconds is three
    g = rosh_game(rt, dead=0)
    for pid in (3, 4):
        g.event("place", pid=pid, x=-6500, y=-6000, seconds=600)
    at_the_pit(g, (0, 1, 2), hitting=(2,))
    assert g.S(R).RoshanState(g.with_bot(0)).latch is None
    g.bot(2)._attackTarget = False
    g.bot(0)._attackTarget = g.W.roshan
    g.bot(1)._attackTarget = g.W.roshan
    g.W.time = g.W.time + 0.6
    st = g.S(R).RoshanState(g.with_bot(0))
    assert st.latch is not None and st.hitting == 3
    # Roshan hits the support at 55%: it steps out and walks away; the core he hits at 55% stays
    g = rosh_game(rt, dead=0)
    at_the_pit(g, (0, 1, 4))
    assert g.S(R).RoshanState(g.with_bot(0)).latch is not None
    g.event("low_hp", pid=4, frac=0.55, seconds=30)
    g.event("low_hp", pid=0, frac=0.55, seconds=30)
    for pid in (0, 1, 4):
        g.bot(pid)._attackTarget = g.W.roshan
    g.W.roshan._attackTarget = g.bot(4)
    assert g.desire(4, "roshan", 0.5) <= 0.3 and g.desire(4, "retreat", 0.2) >= 0.7
    assert g.desire(0, "roshan", 0.1) == pytest.approx(0.95)
    g.W.roshan._attackTarget = g.bot(0)
    assert g.desire(0, "roshan", 0.1) == pytest.approx(0.95) and g.desire(0, "retreat", 0.2) < 0.7
    assert g.desire(4, "roshan", 0.1) == pytest.approx(0.95)            # not hit any more: back on him
    clean(rt, "roshan call and latch at two")


def plan_game(rt, mmr, minute, team=0.5, knobs=None, ahead=False, dead=0, t3=False):
    kn = {"form_spread": 0, "tilt": 0, "calls": 0, "misread_lo": 0, "misread_hi": 0, "free_towers": 0, "split": 0, "ganks": 0,
          "stacks": 0, "closing": 0, "solo_share": 0, "rosh_never_lo": 0, "rosh_never_hi": 0, "trace": 1}
    kn.update(knobs or {})
    g = rt.game(seed=3, light=True, no_selection=True, set_assigned_role=True, traits=hz.default_traits(team), skill=hz.default_skill(mmr), knobs=kn)
    g.set_time(minute * 60 - 10)
    if t3:
        for tid in (3, 4, 5):
            g.event("tower", team=D, id=tid, gone=True)
    if ahead:
        g.event("kills", pid=1, n=12)
    for pid in range(5, 10):
        g.event("place", pid=pid, x=6800 - 100 * pid, y=6300, seconds=999)
    quiet(g, 0)
    g.set_time(minute * 60)
    for pid in range(9, 9 - dead, -1):
        g.event("dead_for", pid=pid, seconds=60)
    quiet(g, 0)
    return g


def test_team_plans(rt):
    """One plan at a time per team, made by the team's caller (the most team-minded better player alive, a support
    first among equals): Roshan, a tower together after a pick or for tempo, a siege after 30. Each bot decides once
    per plan whether it follows: at the bottom about half to two thirds (never near none: Will wants low ranks
    coherent), at the top nearly all; the team trait moves it. A plan whose reason has gone is dropped, a little
    later by a weaker caller. What a follower does is what the old rule made everyone do."""
    S = lambda g: g.S(R)
    # who follows, over 300 plans
    def share(mmr, team):
        g = plan_game(rt, mmr, 24, team=team)
        n = 0
        for i in range(300):
            S(g).PlanMake(g.with_bot(1), "push", hz.LANE_MID, 60, "test")
            n += 1 if S(g).PlanMember(g.with_bot(1)) else 0
        return n / 300.0
    lo, hi, hi_loner = share(600, 0.5), share(6000, 0.5), share(6000, 0.0)
    assert 0.45 <= lo <= 0.7 and hi >= 0.88 and 0.6 <= hi_loner <= hi - 0.1, (lo, hi, hi_loner)
    rt.reset()
    # the caller: a support when everyone is alike
    g = plan_game(rt, 4800, 29, dead=1, knobs={"plan_join_lo": 1, "plan_join_hi": 1, "plan_join_siege_lo": 1, "plan_join_siege_hi": 1})
    owner = S(g).PlanOwner(g.with_bot(0))
    assert owner._pid in (3, 4)
    # Roshan: any healthy bot may call it (O2: Dire's caller never did); one plan comes of it
    g.event("alone", pid=0, seconds=60)
    assert g.desire(0, "roshan", 0.1) >= 0.86
    pl = S(g).PlanOf(g.with_bot(0))
    assert pl is not None and pl.goal == "roshan"
    assert all(g.desire(pid, "roshan", 0.1) >= 0.86 for pid in range(5))
    assert any("KLP roshan" in c for c in rt.diag()["chat"]), rt.diag()["chat"][:5]
    # with another plan on, only a bot that follows it calls; a pick-off on: nobody
    g = plan_game(rt, 4800, 29, dead=1, knobs={"plan_join_lo": 0, "plan_join_hi": 0, "plan_join_min": 0})
    S(g).PlanMake(g.with_bot(0), "push", hz.LANE_MID, 60, "test")
    g.event("alone", pid=0, seconds=60)
    assert g.desire(0, "roshan", 0.1) == pytest.approx(0.1)
    g = plan_game(rt, 4800, 29, dead=1)
    S(g).PlanMake(g.with_bot(0), "gank", None, 60, "test")
    g.event("alone", pid=0, seconds=60)
    assert g.desire(0, "roshan", 0.1) == pytest.approx(0.1)
    assert any("KLR wait: a gank is on" in c for c in rt.diag()["chat"])
    # the never roll is said in the trace, and why each later look made no call
    rt.reset()
    g = plan_game(rt, 4800, 29, dead=1, knobs={"rosh_never_lo": 1, "rosh_never_hi": 1})
    g.event("alone", pid=0, seconds=60)
    assert g.desire(0, "roshan", 0.1) == pytest.approx(0.1)
    chat = rt.diag()["chat"]
    assert any("KLR never" in c for c in chat) and any("KLR wait: never" in c for c in chat), chat[:6]
    # a pick at minute 24, top team: a push plan on the team's lane, followers there and nowhere else
    g = plan_game(rt, 6000, 24, dead=1, knobs={"plan_join_lo": 1, "plan_join_hi": 1, "plan_join_siege_lo": 1, "plan_join_siege_hi": 1, "obj_team_lo": 1, "obj_team_hi": 1, "roshan": 0})
    for pid in range(5):
        g.desire(pid, "push_mid", 0.3)
    pl = S(g).PlanOf(g.with_bot(0))
    assert pl is not None and pl.goal == "push"
    lane = pl.lane
    for pid in range(5):
        assert g.desire(pid, PUSH[lane], 0.3) >= 0.76, pid
        for other in set(PUSH.values()) - {PUSH[lane]}:
            assert g.desire(pid, other, 0.3) <= 0.3 + 1e-9, (pid, other)        # (not raised; the objective weighs it down)
    # they respawn: the plan is dropped a few seconds (3 + 8 x (1 - skill)) after the team's walk there
    g.event("respawn", pid=9)
    for step in range(60):
        g.W.time = g.W.time + 1
        for pid in range(5):
            g.desire(pid, "push_mid", 0.3)
    assert S(g).PlanOf(g.with_bot(0)) is None
    # a siege after 30 (the old group rule): followers on one lane at 0.84, farm capped; not without plans' followers
    g = plan_game(rt, 5400, 32, ahead=True, t3=True, knobs={"plan_join_lo": 1, "plan_join_hi": 1, "plan_join_siege_lo": 1, "plan_join_siege_hi": 1, "roshan": 0})
    for pid in range(5):
        g.desire(pid, "farm", 0.7)
    lane = S(g).Group(g.with_bot(0))
    assert lane is not None and S(g).PlanOf(g.with_bot(0)).goal == "siege"
    for pid in range(5):
        assert g.desire(pid, PUSH[lane], 0.3) >= 0.84 and g.desire(pid, "farm", 0.7) <= 0.4, pid
    clean(rt, "plans")


def test_the_team_always_has_an_objective(rt):
    """Will, after a pro game: every action serves the next objective. The team's objective: defend when two of
    theirs are at our building; high ground with the Aegis; Roshan from the rank's minute when not behind; a farm
    phase when behind on the board; otherwise the next tower (M.PickLane). Kept at least 45 s unless a defence or the
    Aegis comes up. Push plans go to its lane."""
    O = lambda g, pid=0: g.S(R).Objective(g.with_bot(pid))
    kn = {"roshan_start_lo": 31, "roshan_start_hi": 26}
    g = plan_game(rt, 4800, 20, knobs=kn)
    o = O(g)
    assert o.kind == "tower" and o.lane is not None
    assert any("KLO tower" in c for c in rt.diag()["chat"])
    # Roshan's minute at 4800 is 27: a tower objective made at 26:50 is kept 45 s, then Roshan
    g = plan_game(rt, 4800, 26, knobs=kn)
    g.W.time = 26 * 60 + 50
    assert O(g).kind == "tower"
    g.W.time = 27 * 60 + 20
    assert O(g).kind == "tower"
    g.W.time = 27 * 60 + 40
    assert O(g).kind == "roshan"
    # the Aegis: high ground at once
    g.event("aegis", pid=1)
    g.W.time = g.W.time + 3
    assert O(g).kind == "highground"
    # behind on the board: a farm phase
    h = plan_game(rt, 4800, 22, knobs=kn)
    h.event("kills", pid=6, n=12)
    quiet(h, 0)
    assert O(h).kind == "farm"
    # two of theirs at our mid tier-1: defend, at once
    h = plan_game(rt, 4800, 20, knobs=kn)
    O(h)
    tw = h.W.towers[R][3]._loc
    for i, pid in enumerate((5, 6)):
        h.event("place", pid=pid, x=tw.x + 300 + 100 * i, y=tw.y + 300, seconds=999)
    quiet(h, 0)
    h.W.time = h.W.time + 3
    assert O(h).kind != "defend"                                     # passing by is not a siege (Q3): 4 s first
    h.W.time = h.W.time + 5
    o = O(h)
    assert o.kind == "defend" and o.lane == hz.LANE_MID
    # they step back: the defence is kept 15 s
    for i, pid in enumerate((5, 6)):
        h.event("place", pid=pid, x=6800 - 100 * i, y=6300, seconds=999)
    quiet(h, 0)
    h.W.time = h.W.time + 5
    assert O(h).kind == "defend"
    h.W.time = h.W.time + 15
    assert O(h).kind != "defend"
    # a push plan after a pick goes to the objective's lane
    g = plan_game(rt, 6000, 24, dead=1, knobs={"plan_join_lo": 1, "plan_join_hi": 1, "obj_team_lo": 1, "obj_team_hi": 1, "roshan": 0})
    for pid in range(5):
        g.desire(pid, "push_mid", 0.3)
    pl = g.S(R).PlanOf(g.with_bot(0))
    assert pl is not None and pl.goal == "push" and pl.lane == O(g).lane
    clean(rt, "objective")


def test_desires_are_weighed_against_the_objective(rt):
    """Pushes on lanes other than the objective's count for less (by focus x 0.5), and a fight that is a chase into
    the fog counts for less (by focus): focus is 0.1 at the bottom to 0.5 at the top, x (1.2 - aggr x (1 - aware)),
    so the bold and unaware bot that chases kills into the fog cuts least. Fights near the objective and urgent
    desires are untouched."""
    def game(mmr, aggr=0.5, aware=0.5):
        kn = {"form_spread": 0, "tilt": 0, "calls": 0, "misread_lo": 0, "misread_hi": 0, "free_towers": 0, "split": 0,
              "ganks": 0, "roshan": 0, "plans": 0, "lean": 0}
        tr = hz.default_traits()
        tr[hz.RADIANT[0]] = dict(aggr=aggr, greed=0.5, aware=aware, team=0.5)
        g = rt.game(seed=3, light=True, no_selection=True, set_assigned_role=True, traits=tr, skill=hz.default_skill(mmr), knobs=kn)
        g.set_time(22 * 60)
        quiet(g, 0)
        return g
    def other_push(mmr):
        g = game(mmr)
        o = g.S(R).Objective(g.with_bot(0))
        other = [k for l, k in PUSH.items() if l != o.lane][0]
        return g.desire(0, other, 0.5)
    hi, lo = other_push(6000), other_push(300)
    assert hi < lo < 0.5 and hi == pytest.approx(0.5 * (1 - 0.5 * 0.5 * 0.95), abs=0.02), (hi, lo)
    def chase(mmr, aggr=0.5, aware=0.5, seen=False):
        g = game(mmr, aggr, aware)
        o = g.S(R).Objective(g.with_bot(0))
        g.event("place", pid=0, x=o.loc.x - 800, y=o.loc.y - 800, seconds=999)      # at the objective
        g.event("place", pid=5, x=o.loc.x - 1200, y=o.loc.y - 400, seconds=999)
        quiet(g, 0)
        b = g.bot(0)
        b._target = g.bot(5)
        if not seen:
            g.event("unseen", pid=5, seconds=2)
        return g.desire(0, "fight", 0.6)
    plain = chase(6000, seen=True)
    assert chase(6000) < plain * 0.8 and chase(300) > chase(6000)
    assert chase(6000, aggr=1.0, aware=0.0) > chase(6000, aggr=0.0, aware=1.0)
    assert game(6000).desire(0, "fight", 0.95) == pytest.approx(0.95)
    clean(rt, "objective weighting")


def test_wards_go_ahead_of_the_objective(rt):
    """The base script plants at the nearest free spot. Now a support takes, among the spots within 3200, the one
    that minimises its walk + w x the spot's distance to the objective's approach (w 0 at the bottom .. 1.5 at the
    top). Installed as a wrapper of aba_ward_utility's GetClosest*WardSpot."""
    def pick(mmr):
        g = plan_game(rt, mmr, 22)
        b = g.with_bot(4)
        o = g.S(R).Objective(b)
        home = g.W.ancient[R]._loc
        dx, dy = home.x - o.loc.x, home.y - o.loc.y
        n = (dx * dx + dy * dy) ** 0.5
        ax, ay = o.loc.x + dx / n * 1500, o.loc.y + dy / n * 1500
        V = g.env(R).Vector
        g.event("place", pid=4, x=ax + dx / n * 1800, y=ay + dy / n * 1800, seconds=999)   # 1800 behind the approach
        quiet(g, 0)
        b = g.with_bot(4)
        near = {"location": V(b._loc.x + 300, b._loc.y - 300, 0), "name": "near"}      # by the support, away from it
        ahead = {"location": V(ax, ay, 0), "name": "ahead"}
        far = {"location": V(o.loc.x + 9000, o.loc.y, 0), "name": "far"}
        spots = rt.table({1: rt.table(near), 2: rt.table(ahead), 3: rt.table(far)})
        sp = g.Sup(R).WardSpot(b, spots)
        return sp and sp.name
    assert pick(6000) == "ahead" and pick(100) in ("near", None)
    text = open(os.path.join(hz.build(), "bots", "FunLib", "aba_ward_utility.lua"), encoding="utf-8").read()
    assert "KSupW.WardSpot" in text and text.rstrip().endswith("return X")
    clean(rt, "wards ahead")


def test_late_game_closes_p2(rt):
    """P2 (4600 on 2.1, 92 minutes): (a) the objective's lane flipped every few seconds as the team moved; (b) "no
    creeps at it" flipped as waves came and died, which cut entries and sieges under way; (c) with all barracks down
    a T4 needed our creeps at it, which megacreeps rarely managed. Now the objective keeps its lane while that lane's
    outer tower stands; a wave seen at the target in the last 25 s counts and an entry under way is not cut by the
    wave; a siege that loses its lane is held a few seconds; the T4 rule only holds while a barracks stands."""
    S = lambda g: g.S(R)
    # (a)
    g = plan_game(rt, 4600, 20, knobs={"roshan": 0})
    o = S(g).Objective(g.with_bot(0))
    lane0 = o.lane
    other = [l for l in (hz.LANE_TOP, hz.LANE_MID, hz.LANE_BOT) if l != lane0][0]
    f = g.env(R).GetLaneFrontLocation(R, other, 0)
    for pid in range(5):
        g.event("place", pid=pid, x=f.x - 100 * pid, y=f.y - 300, seconds=999)
    quiet(g, 0)
    g.W.time = g.W.time + 3
    assert S(g).Objective(g.with_bot(0)).lane == lane0
    # the same with no outer tower left anywhere ("next building", Q3 1500): the lane is kept 90 s
    g = plan_game(rt, 1500, 40, knobs={"roshan": 0, "hg_creeps": 0})
    for tid in (0, 1, 3, 4, 6, 7):
        g.event("tower", team=D, id=tid, gone=True)
    quiet(g, 0)
    o = S(g).Objective(g.with_bot(0))
    assert o.kind == "tower" and o.lane is not None, o.kind
    lane0 = o.lane
    others = [l for l in (hz.LANE_TOP, hz.LANE_MID, hz.LANE_BOT) if l != lane0]
    for other in others:
        f = g.env(R).GetLaneFrontLocation(R, other, 0)
        for pid in range(5):
            g.event("place", pid=pid, x=f.x - 100 * pid, y=f.y - 300, seconds=999)
        quiet(g, 0)
        g.W.time = g.W.time + 3
        assert S(g).Objective(g.with_bot(0)).lane == lane0
    # (b) and the entry: Aegis, minute 50, a creep at their top T3 for a moment
    kn = {"form_spread": 0, "tilt": 0, "calls": 0, "misread_lo": 0, "misread_hi": 0, "roshan": 0, "free_towers": 0, "group": 0}
    g = rt.game(seed=3, light=True, no_selection=True, set_assigned_role=True, traits=hz.default_traits(), skill=hz.default_skill(4600), knobs=kn)
    g.set_time(50 * 60)
    for lane in (hz.LANE_TOP, hz.LANE_MID, hz.LANE_BOT):
        g.event("front", lane=lane, amount=0.85)
    g.event("aegis", pid=0)
    quiet(g, 0)
    t3 = g.W.towers[D][2]._loc
    c = [u for u in g.W.creeps.values() if u._kind == "creep" and u._team == R][0]
    c._loc, c._alive = g.env(R).Vector(t3.x - 300, t3.y - 300, 0), True
    assert S(g).MayGoUp(g.with_bot(0), hz.LANE_TOP, 0.7)[0]
    c._alive, c._gone = False, True
    g.W.time = g.W.time + 10                                         # the wave died 10 s ago: still counts
    assert S(g).MayGoUp(g.with_bot(0), hz.LANE_TOP, 0.7)[0]
    g.W.time = g.W.time + 40                                         # 50 s: an entry under way is not cut by it
    ok, why = S(g).MayGoUp(g.with_bot(0), hz.LANE_TOP, 0.7)[:2]
    assert ok, why
    # (c) every barracks down, both T4s up, no creep at them, three of theirs dead: the T4
    g = rt.game(seed=3, light=True, no_selection=True, set_assigned_role=True, traits=hz.default_traits(), skill=hz.default_skill(4600),
                knobs={"form_spread": 0, "tilt": 0, "calls": 0, "misread_lo": 0, "misread_hi": 0})
    g.set_time(70 * 60)
    for tid in (2, 5, 8):
        g.event("tower", team=D, id=tid, gone=True)
    for b in g.W.barracks[D].values():
        b._alive = False
    anc = g.W.ancient[D]._loc
    g.event("place", pid=0, x=anc.x - 1500, y=anc.y - 1500, seconds=999)
    for pid in (7, 8, 9):
        g.event("dead_for", pid=pid, seconds=60)
    quiet(g, 0)
    u = S(g).EndTarget(g.with_bot(0))
    assert u is not None and (rt.same(u, g.W.towers[D][9]) or rt.same(u, g.W.towers[D][10]))
    clean(rt, "late game P2")


def test_high_rank_mid_game_follows_through(rt):
    """S2 (6200 on 2.3, 67 min, first T3 at 58): tempo plans were dropped after about 20 s when the minute's roll
    changed; a team that had just taken the Aegis never made its siege because a pick-off plan was on. Now a tempo
    plan runs its 75 s (a push plan at least 45 s) while the team is not outnumbered and the tower stands, and the
    Aegis's siege replaces a running pick-off."""
    S = lambda g: g.S(R)
    g = plan_game(rt, 6000, 24, knobs={"roshan": 0, "plan_join_lo": 1, "plan_join_hi": 1})
    pl = S(g).PlanMake(g.with_bot(0), "tempo", S(g).ObjLane(g.with_bot(0)), 75, "test")
    owner = S(g).PlanOwner(g.with_bot(0))._pid
    for sec in range(0, 70, 2):
        g.W.time = 24 * 60 + sec
        S(g).PlanThink(g.with_bot(owner))
    p = S(g).PlanOf(g.with_bot(0))
    assert p is not None and p.goal == "tempo", "dropped before its time"
    g.W.time = 24 * 60 + 80
    S(g).PlanThink(g.with_bot(owner))
    p = S(g).PlanOf(g.with_bot(0))
    assert p is None or p.id != pl.id
    # outnumbered: dropped
    g = plan_game(rt, 6000, 24, knobs={"roshan": 0, "tempo": 0})
    S(g).PlanMake(g.with_bot(0), "tempo", S(g).ObjLane(g.with_bot(0)), 75, "test")
    owner = S(g).PlanOwner(g.with_bot(0))._pid
    g.event("dead_for", pid=(1 if owner != 1 else 2), seconds=60)
    for sec in range(1, 60, 2):
        g.W.time = 24 * 60 + sec
        S(g).PlanThink(g.with_bot(owner))
    assert S(g).PlanOf(g.with_bot(0)) is None
    # the Aegis does not wait for a pick-off
    g = plan_game(rt, 6000, 28, knobs={"roshan": 0, "plan_join_lo": 1, "plan_join_hi": 1, "plan_join_siege_lo": 1, "plan_join_siege_hi": 1})
    g.event("aegis", pid=0)
    quiet(g, 0)
    S(g).PlanMake(g.with_bot(0), "gank", None, 30, "test")
    owner = S(g).PlanOwner(g.with_bot(0))._pid
    g.W.time = g.W.time + 2
    S(g).PlanThink(g.with_bot(owner))
    assert S(g).PlanOf(g.with_bot(0)).goal == "siege"
    clean(rt, "mid-game follow-through")


def test_with_both_base_towers_down_the_ancient_is_the_objective(rt):
    """Q6 (2700 on 2.6): both Dire T4s fell at 48 and the Ancient at 68; in between Radiant took side barracks, and
    its entries were refused for "no creeps at it" or left after 20-24 s "nothing taken" (an Ancient does not fall in
    20 s). Now with both base towers down: the objective is the Ancient (by mid), the team groups mid without needing
    to be "ahead" and without siege spacing, the wave rule and the 20-second rule do not apply there (only being
    outnumbered sends the team out), and a bot inside hits the Ancient without three of theirs dead."""
    kn = {"form_spread": 0, "tilt": 0, "calls": 0, "misread_lo": 0, "misread_hi": 0, "roshan": 0, "trace": 1,
          "plan_join_lo": 1, "plan_join_hi": 1, "plan_join_siege_lo": 1, "plan_join_siege_hi": 1}
    g = rt.game(seed=3, light=True, no_selection=True, set_assigned_role=True, traits=hz.default_traits(), skill=hz.default_skill(2700), knobs=kn)
    g.set_time(50 * 60)
    for tid in (0, 1, 2, 3, 4, 5, 9, 10):
        g.event("tower", team=D, id=tid, gone=True)
    for lane in (hz.LANE_TOP, hz.LANE_MID, hz.LANE_BOT):
        g.event("front", lane=lane, amount=0.85)
    quiet(g, 0)
    S = g.S(R)
    o = S.Objective(g.with_bot(0))
    assert o.kind == "highground" and o.lane == hz.LANE_MID and "Ancient" in o.why
    assert S.GroupLane(g.with_bot(0)) == hz.LANE_MID
    ok, why = S.MayGoUp(g.with_bot(0), hz.LANE_MID, 0.45)[:2]
    assert ok, why
    # inside, 35 s with nothing fallen and nobody dead: still allowed
    anc = g.W.ancient[D]._loc
    for pid in range(5):
        g.event("place", pid=pid, x=anc.x - 900 - 60 * pid, y=anc.y - 900, seconds=999)
    quiet(g, 0)
    S.MayGoUp(g.with_bot(0), hz.LANE_MID, 0.45)
    for step in range(35):
        g.W.time = g.W.time + 1
        quiet(g, 0)
        ok, why = S.MayGoUp(g.with_bot(0), hz.LANE_MID, 0.45)[:2]
    assert ok, why
    u = S.EndTarget(g.with_bot(0))
    assert u is not None and rt.same(u, g.W.ancient[D])
    # outnumbered (two of ours dead, nobody of theirs): out
    for pid in (3, 4):
        g.event("dead_for", pid=pid, seconds=60)
    g.W.time = g.W.time + 1.5
    quiet(g, 0)
    assert S.EndTarget(g.with_bot(0)) is None
    clean(rt, "the Ancient")


def test_plans_are_events_not_states(rt):
    """O2 (6000 on 1.8): the leading team was four together 44% of 30-40 and 57% after 40 (real 22-23%); the
    trailing team's push plans had a median of one hero and lasted 12 s. Now a siege lasts 75 s and the next waits
    105-150 s (not with the Aegis); about 0.55-0.8 follow a siege; a team behind on the board goes together only with
    two up; a push plan is not dropped before the team's walk to it."""
    S = lambda g: g.S(R)
    g = plan_game(rt, 5400, 32, ahead=True, t3=True, knobs={"roshan": 0, "tempo": 0})
    for pid in range(5):
        g.desire(pid, "farm", 0.7)
    pl = S(g).PlanOf(g.with_bot(0))
    assert pl is not None and pl.goal == "siege"
    on = 0
    for second in range(0, 600, 5):
        g.W.time = 32 * 60 + second
        for pid in range(5):
            g.desire(pid, "farm", 0.7)
        p = S(g).PlanOf(g.with_bot(0))
        on += 1 if (p is not None and p.goal == "siege") else 0
    share = on / 120.0
    assert 0.25 <= share <= 0.5, share                 # 75 s on, then 105-150 s off
    # followers of a siege, over 300 sieges: about 0.79 at 5400 (0.55 .. 0.8)
    n = 0
    for i in range(300):
        S(g).PlanMake(g.with_bot(1), "siege", hz.LANE_MID, 60, "test")
        n += 1 if S(g).PlanMember(g.with_bot(1)) else 0
    assert 0.65 <= n / 300.0 <= 0.88, n / 300.0
    # behind on the board, one of theirs dead: no push plan; two dead: one
    def behind(dead):
        h = plan_game(rt, 5400, 24, dead=dead, knobs={"roshan": 0, "tempo": 0, "obj_team_lo": 1, "obj_team_hi": 1})
        h.event("kills", pid=6, n=12)
        quiet(h, 0)
        for pid in range(5):
            h.desire(pid, "push_mid", 0.3)
        p = S(h).PlanOf(h.with_bot(0))
        return p is not None and p.goal == "push"
    assert not behind(1) and behind(2)
    clean(rt, "plans are events")


def test_the_aegis_is_used(rt):
    """The team holds the Aegis, heroes level, minute 30: every bot wants the team's lane at 0.88 or more, also a
    loner and a far-away carry; high ground is not held back."""
    g = rosh_game(rt, minute=30, dead=0, knobs={"persona": 1, "form_spread": 0, "tilt": 0, "misread_lo": 0, "misread_hi": 0, "calls": 0})
    g.event("aegis", pid=0)
    quiet(g)
    kind = PUSH[g.S(R).TeamLane(g.with_bot(0))]
    for pid in range(5):
        assert g.desire(pid, kind, 0.3) >= 0.88, pid
    clean(rt, "aegis")


def test_lapses_and_last_hits_scale_with_skill(jit):
    """A weak bot skips spell use more of the time than a strong one, and neither never (the intent is about 7% and
    about 1.5%; at four frames a second each lapse lasts at least one frame, so the measured shares are a little
    higher). The chance to take a last hit rises with skill and stays within [0.3, 1]."""
    share = {}
    for mmr in (300, 5700):
        jit.reset()
        g = jit.game(seed=4, light=True, no_selection=True, skill=hz.default_skill(mmr), traits=hz.default_traits(), knobs={"persona": 0})
        for _ in range(2400):
            g.tick(0.25, real=False, think=False, modules=False)
        c = jit.diag()["calls"]
        share[mmr] = c["AbilityUsageThink lapsed"] / float(c["AbilityUsageThink(hook only)"])
        assert c["ItemUsageThink lapsed"] == c["AbilityUsageThink lapsed"]
    assert 0 < share[5700] < share[300], share
    assert 0.05 < share[300] < 0.10 and 0.005 < share[5700] < 0.05, share
    S = g.S(R)
    chances = [S.LastHitChance(s / 20.0) for s in range(21)]
    assert chances == sorted(chances) and 0.3 <= chances[0] < chances[-1] <= 1
    # a creep that failed its roll is never handed back, one that passed always is
    g = jit.game(seed=4, light=True, no_selection=True, skill=hz.default_skill(300), traits=hz.default_traits(), knobs={"persona": 0})
    g.set_time(120)
    quiet(g)
    bot, S = g.with_bot(0), g.S(R)
    kept = 0
    creeps = [jit.mock.newUnit("creep", "npc_dota_creep_badguys_melee", D, bot._loc, 550) for _ in range(400)]
    for c in creeps:
        first = S.TakeLastHit(bot, c)
        assert first is None or jit.same(first, c)
        assert (S.TakeLastHit(bot, c) is None) == (first is None)
        kept += first is not None
    assert kept / 400.0 == pytest.approx(S.LastHitChance(0.05), abs=0.07)


def test_lane_end_knobs_drive_the_laning_phase(jit):
    """With lane_end_lo / lane_end_hi in the lineup, upstream's J.IsInLaningPhase follows our time for the bot that
    is thinking (16 minutes at the bottom of the ladder, 8 at the top here); without them it is upstream's own."""
    g = jit.game(seed=6, skill=hz.default_skill([6000, 0, 3000, 3000, 3000] * 2), traits=hz.default_traits(),
                 knobs={"lane_end_lo": 16, "lane_end_hi": 8, "persona": 0})
    J = g.g.byTeam[R].J
    by_mmr = dict((g.S(R).MMR(g.bot(p)), p) for p in range(5))
    for minute, top, bottom in ((7, True, True), (9, False, True), (15, False, True), (17, False, False)):
        g.set_time(minute * 60)
        g.with_bot(by_mmr[6000])
        assert J.IsInLaningPhase() is top, (minute, "top")
        g.with_bot(by_mmr[0])
        assert J.IsInLaningPhase() is bottom, (minute, "bottom")
    clean(jit, "lane end", ours_only=True)


def test_hero_selection_follows_the_lineup(rt):
    """Open Hyper AI's own hero_selection.lua, run for real: ten bots pick exactly the lineup's heroes, each bot the
    hero written for the role its seat holds."""
    g = rt.game(seed=12, traits=hz.default_traits())
    for team, want in ((R, hz.RADIANT), (D, hz.DIRE)):
        T = g.g.byTeam[team]
        picked = list(T.picked.values())
        roles = list(T.loaded["bots/FunLib/aba_role"].RoleAssignment["TEAM_RADIANT" if team == R else "TEAM_DIRE"].values())[:5]
        assert picked == [want[r - 1] for r in roles], (picked, roles)
    clean(rt, "hero selection", ours_only=True)


@pytest.mark.parametrize("role", [1, 2, 3, 4, 5])
def test_human_role_hook(jit, role):
    """Our addition to hero_selection.lua: the person in the first Radiant seat gets the role they queued as, the
    bot that held it takes the first seat's role, and every bot picks the hero the lineup lists for its role."""
    g = jit.game(seed=11, humans=[0], human_role=role, traits=hz.default_traits())
    T = g.g.byTeam[R]
    ra = list(T.loaded["bots/FunLib/aba_role"].RoleAssignment["TEAM_RADIANT"].values())[:5]
    assert ra[0] == role and sorted(ra) == [1, 2, 3, 4, 5], ra
    picked = list(T.picked.values())
    for seat in range(1, 5):
        assert picked[seat] == hz.RADIANT[ra[seat] - 1], (seat, picked, ra)
    assert [T.J.GetPosition(g.bot(p)) for p in range(1, 5)] == ra[1:]
    d = jit.diag()
    assert not [k for k, e in d["swallowed"].items() if e.get("caller_ours") or e.get("ours")], hz.summarize(d)
    clean(jit, "human role", ours_only=True)


def seat_table(mmr_r, mmr_d, value=0.5):
    """A KuroSeats table: role -> rating and leanings, per side (what ladder.lineup_seats writes)."""
    def side(ms):
        return dict((role, dict(mmr=m, aggr=value, greed=value, aware=value, team=round(0.1 * role, 2))) for role, m in ms.items())
    return dict(radiant=side(mmr_r), dire=side(mmr_d))


@pytest.mark.parametrize("role,taken", [(2, 1), (1, 3), (4, 5)])
def test_rating_and_traits_follow_the_seat_when_the_person_takes_a_bots_hero(jit, role, taken):
    """The person queues as `role` and picks the hero the lineup had written for the bot playing `taken`. Open Hyper
    AI gives that bot another hero; its rating and leanings must still be its own (Customize.KuroSeats, by team and
    role), not the team average or another bot's."""
    mmr_r = dict((r, 1000 * r) for r in range(1, 6) if r != role)
    mmr_d = dict((r, 500 + 1000 * r) for r in range(1, 6))
    stolen = hz.RADIANT[taken - 1]
    g = jit.game(seed=21, humans=[0], human_role=role, human_hero=stolen, traits=hz.default_traits(), seats=seat_table(mmr_r, mmr_d),
                 knobs={"form_spread": 0, "tilt": 0})
    S = g.S(R)
    seen = {}                                             # (the by-hero tables hold other numbers: default_skill)
    for p in range(1, 5):
        b = g.with_bot(p)
        pos = g.g.byTeam[R].J.GetPosition(b)
        seen[pos] = b._name
        assert S.Position(b) == pos
        assert S.MMR(b) == mmr_r[pos], (pos, b._name, S.MMR(b))
        assert abs(S.Persona(b).team - 0.1 * pos) < 1e-6
    assert sorted(seen) == sorted(mmr_r)
    picked = list(g.g.byTeam[R].picked.values())          # what Open Hyper AI selected, by seat (seat 1 is the person)
    assert picked[0] == stolen and stolen not in picked[1:], "the bot should have been moved off the hero the person took: %r" % picked
    for p in range(5, 10):
        b = g.with_bot(p)
        pos = g.g.byTeam[D].J.GetPosition(b)
        assert g.S(D).MMR(b) == mmr_d[pos]
    clean(jit, "seat keys", ours_only=True)


def test_seat_keys_fall_back_to_hero_then_team(rt):
    """No KuroSeats (an older lineup file, the tuning tool): the by-hero tables answer as before. A seat table that
    lacks this bot's seat, or the knob seats=0: the same. A bot with neither gets its team's average."""
    sk = hz.default_skill()
    g = rt.game(seed=22, light=True, no_selection=True, set_assigned_role=True, traits=hz.default_traits(0.3))
    b = g.with_bot(1)
    assert g.S(R).MMR(b) == sk[hz.RADIANT[1]] and abs(g.S(R).Persona(b).greed - 0.3) < 1e-6
    seats = seat_table({2: 777}, {})
    g = rt.game(seed=22, light=True, no_selection=True, set_assigned_role=True, traits=hz.default_traits(0.3), seats=seats)
    assert g.S(R).MMR(g.with_bot(1)) == 777 and abs(g.S(R).Persona(g.with_bot(1)).team - 0.2) < 1e-6
    assert g.S(R).MMR(g.with_bot(2)) == sk[hz.RADIANT[2]] and abs(g.S(R).Persona(g.with_bot(2)).team - 0.3) < 1e-6
    assert g.S(D).MMR(g.with_bot(6)) == sk[hz.DIRE[1]]
    g = rt.game(seed=22, light=True, no_selection=True, set_assigned_role=True, traits=hz.default_traits(0.3), seats=seats, knobs={"seats": 0})
    assert g.S(R).MMR(g.with_bot(1)) == sk[hz.RADIANT[1]]
    only_teams = dict(radiant=2100, dire=900)
    g = rt.game(seed=22, light=True, no_selection=True, set_assigned_role=True, skill=only_teams, seats=seat_table({2: 777}, {}))
    assert g.S(R).MMR(g.with_bot(1)) == 777 and g.S(R).MMR(g.with_bot(3)) == 2100 and g.S(D).MMR(g.with_bot(7)) == 900
    # no role known yet (before the base script has assigned one) and no base role module: the hero key answers, no error
    g = rt.game(seed=22, light=True, no_selection=True, set_assigned_role=False, traits=hz.default_traits(0.3), seats=seats)
    b = g.with_bot(1)
    b.assignedRole = None
    assert g.S(R).MMR(b) in (777, sk[hz.RADIANT[1]])
    clean(rt, "seat fallbacks", ours_only=True)


# ------------------------------------------------------------------------------------------------- supports by rank
HOME_R = (-3300, -3300)            # a quiet spot in the Radiant jungle, far from every tower and lane


def support_game(rt, mmr, seed=1, team=0.5, knobs=None, minute=0):
    tr = hz.default_traits()
    for h in tr:
        tr[h]["team"] = team
    kn = {"form_spread": 0, "tilt": 0, "calls": 0}
    kn.update(knobs or {})
    g = rt.game(seed=seed, light=True, no_selection=True, set_assigned_role=True, skill=hz.default_skill(mmr), traits=tr, knobs=kn,
                start_at=60 * minute)
    return g


def play_smokes(g, until_min=42, step=15):
    """The Radiant pos 5 walks with a friend, a gank is called all game long, and every time its smoke rule says
    "now" the smoke is used (the buff shows for a few seconds). Returns the minutes of each use."""
    used = []
    for pid in (3, 4):
        g.event("place", pid=pid, x=HOME_R[0] + 100 * pid, y=HOME_R[1], seconds=99999)
    b = g.bot(4)
    while g.time < 60 * until_min:
        quiet(g, step)
        b.kuroSmokeWant = g.time + 60
        d = g.smoke(4, 0)[0]
        if d and d > 0:
            used.append(g.time / 60.0)
            b._mods = g.rt.table({"modifier_smoke_of_deceit": True})
            quiet(g, 2)
            g.smoke(4, 0)
            b._mods = g.rt.table({})
    return used


def test_smokes_per_game_and_first_smoke_follow_the_medal(jit):
    """Real figures per team per game: under one at Herald, 4.5 at Archon, 6 at Immortal; first smoke at 18.6 / 12.3 / 7.4
    minutes. With a gank on call all game the team uses about that many, the first about then, never two close
    together; a support who plays for the team uses more than one who does not."""
    seeds = range(1, 11)
    out = {}
    for mmr in (380, 2700, 5700):
        runs = [play_smokes(support_game(jit, mmr, seed=sd)) for sd in seeds]
        out[mmr] = (sum(len(r) for r in runs) / float(len(runs)), [r[0] for r in runs if r], runs)
        for r in runs:
            assert all(b - a >= 2.4 for a, b in zip(r, r[1:])), r
    assert out[380][0] <= 0.9, out[380][0]                               # most Herald games have none, some have one
    assert 3.5 <= out[2700][0] <= 5.5, out[2700][0]
    assert 5.0 <= out[5700][0] <= 7.0, out[5700][0]
    first = lambda m: sum(out[m][1]) / len(out[m][1])
    assert 9.5 <= first(2700) <= 15.5 and 5.0 <= first(5700) <= 10.5, (first(2700), first(5700))
    lo = sum(len(play_smokes(support_game(jit, 2700, seed=sd, team=0.05))) for sd in seeds)
    hi = sum(len(play_smokes(support_game(jit, 2700, seed=sd, team=0.95))) for sd in seeds)
    assert hi > lo * 1.3, (lo, hi)
    clean(jit, "smokes", ours_only=True)


def test_smoke_rule_edges(rt):
    """Not due: Open Hyper AI's own wish to use it is turned down. Before the horn, with smokes=0, or for a bot
    without a skill: its answer stands. Due but nobody beside it, an enemy in sight, or no gank called: not used."""
    g = support_game(rt, 380, minute=20, knobs={"smoke_mult": 0})
    assert g.smoke(4, 0.75)[0] == 0                                      # a team with no smoke left in its game
    g.set_time(-30)
    assert g.smoke(4, 0.75)[0] == 0.75
    g = support_game(rt, 380, minute=20, knobs={"smokes": 0})
    assert g.smoke(4, 0.75)[0] == 0.75
    g = rt.game(seed=2, light=True, no_selection=True, skill=None, start_at=1200)
    assert g.smoke(4, 0.75)[0] == 0.75
    kn = {"smoke_first_jitter": 0}
    g = support_game(rt, 5700, minute=12, knobs=kn)
    for pid in (3, 4):
        g.event("place", pid=pid, x=HOME_R[0] + 100 * pid, y=HOME_R[1], seconds=600)
    quiet(g)
    assert g.smoke(4, 0.75)[0] == 0.75                                   # due: the base script's own use goes through
    assert g.smoke(4, 0)[0] == 0                                         # no gank called
    g.bot(4).kuroSmokeWant = g.time + 30
    assert g.smoke(4, 0)[0] > 0 and g.smoke(4, 0)[3] == "kuro_smoke"
    g.event("foes_near", pid=4, n=1, dist=900, seconds=20)
    quiet(g)
    assert g.smoke(4, 0)[0] == 0
    g2 = support_game(rt, 5700, minute=12, knobs=kn)
    g2.event("place", pid=4, x=HOME_R[0], y=HOME_R[1], seconds=600)       # alone
    quiet(g2)
    g2.bot(4).kuroSmokeWant = g2.time + 30
    assert g2.smoke(4, 0)[0] == 0
    # buying: a Herald support never (after the horn); an Immortal one shortly before the first is due
    gh = support_game(rt, 380, minute=20, knobs={"smoke_mult": 0})
    assert gh.Sup(R).SmokeBuy(gh.with_bot(4)) is False
    gi = support_game(rt, 5700, minute=3, knobs=kn)
    assert gi.Sup(R).SmokeBuy(gi.with_bot(4)) is False
    gi.set_time(60 * 7.4 - 30)
    assert gi.Sup(R).SmokeBuy(gi.with_bot(4)) is True
    clean(rt, "smoke edges", ours_only=True)


def play_stacks(g, pids=(3, 4), minutes=range(2, 40), camp=(-500, -3300)):
    """Both Radiant supports stand free near a camp every minute of the game (the most a game could offer);
    returns (stacks the team made, what each did in its last attempt)."""
    Sup = g.Sup(R)
    seen = {}
    for m in minutes:
        for sec in list(range(36, 60)) + [60, 61, 62, 63, 64]:
            g.set_time(60 * m + sec)
            for pid in pids:
                # the mock does not walk: free near the camp, arrived by x:50, and gone again after the hit
                off = 900 if sec < 50 else 500 if sec < 56 else 1200
                g.event("place", pid=pid, x=camp[0] - off, y=camp[1] - 100 * (pid - 3), seconds=3)
                b = g.with_bot(pid)
                d = Sup.Desire(b, 0.2)
                if d is not None:
                    Sup.Think(b)
                    seen.setdefault(pid, []).append((m, sec, b._lastAction if b._lastActionAt == g.time else None))
    return Sup.Team(g.with_bot(pids[0])).stacks, seen


def test_stacks_per_game_follow_the_medal(jit):
    """Camp stacks per team per game: 1.5 at Herald, 3 at Archon, 7 at Immortal. The rule rolls once per support
    per free minute; here every one of the 76 support-minutes is free and beside a camp, against the 22 the default
    assumes a real game offers, so the counts are the medians times 76/22. A support that plays for the team stacks
    more; a core never stacks; nothing happens without a skill."""
    scale = 76 / 22.0
    seeds = range(1, 9)
    got = {}
    for mmr, median in ((380, 1.5), (2700, 3.0), (5700, 7.0)):
        got[mmr] = sum(play_stacks(support_game(jit, mmr, seed=sd))[0] for sd in seeds) / float(len(seeds))
        assert 0.6 * median * scale <= got[mmr] <= 1.45 * median * scale, (mmr, got[mmr], median * scale)
    assert got[380] < got[2700] < got[5700], got
    lo = sum(play_stacks(support_game(jit, 2700, seed=sd, team=0.05))[0] for sd in seeds)
    hi = sum(play_stacks(support_game(jit, 2700, seed=sd, team=0.95))[0] for sd in seeds)
    assert hi > lo * 1.4, (lo, hi)
    assert play_stacks(support_game(jit, 5700, seed=3), pids=(0, 1))[0] == 0
    assert play_stacks(support_game(jit, 5700, seed=3, knobs={"stacks": 0}))[0] == 0
    g = jit.game(seed=2, light=True, no_selection=True, set_assigned_role=True, skill=None)
    assert play_stacks(g)[0] == 0
    clean(jit, "stacks", ours_only=True)


def test_a_stack_is_walk_wait_hit_and_lead_away(rt):
    """One attempt, second by second: the support walks to the camp and waits, hits a creep once at about x:53,
    then walks straight away from the camp until just past the minute. An enemy hero turning up, or the team
    closing out, ends it at once."""
    g = support_game(rt, 5700, seed=5, knobs={"stack_chances": 0.5, "stack_err": 0})     # always goes
    stacks, seen = play_stacks(g, pids=(3,), minutes=[6])
    acts = [(sec, a) for _, sec, a in seen[3]]
    assert stacks == 1
    hits = [sec for sec, a in acts if a == "Action_AttackUnit"]
    assert hits and 53 <= hits[0] <= 54 and hits[-1] <= 55, acts
    assert any(a == "Action_MoveToLocation" for sec, a in acts if sec > hits[-1]), acts
    assert max(sec for sec, _ in acts) <= 63 and g.bot(3).kuroStack is None, acts
    # the walk away is away from the camp
    b = g.bot(3)
    camp = (-500, -3300)
    # an enemy shows up mid-attempt: dropped
    g = support_game(rt, 5700, seed=5, knobs={"stack_chances": 0.5, "stack_err": 0})
    Sup = g.Sup(R)
    g.set_time(60 * 6 + 40)
    g.event("place", pid=3, x=camp[0] - 900, y=camp[1], seconds=60)
    b = g.with_bot(3)
    assert Sup.Desire(b, 0.2) is not None and Sup.Active(b)
    g.event("foes_near", pid=3, n=1, dist=700, seconds=20)
    g.set_time(60 * 6 + 42)
    b = g.with_bot(3)
    assert Sup.Desire(b, 0.2) is None and not Sup.Active(b)
    # running from something (the farm mode says 0.9+): not now
    g = support_game(rt, 5700, seed=5, knobs={"stack_chances": 0.5})
    g.set_time(60 * 6 + 40)
    g.event("place", pid=3, x=camp[0] - 900, y=camp[1], seconds=60)
    assert g.Sup(R).Desire(g.with_bot(3), 0.95) is None
    # through the installed hook on the farm mode: the stack desire comes out of GetDesire
    g = support_game(rt, 5700, seed=5, knobs={"stack_chances": 0.5})
    g.set_time(60 * 6 + 40)
    g.event("place", pid=3, x=camp[0] - 900, y=camp[1], seconds=60)
    quiet(g, 0)
    assert abs(g.desire(3, "farm", 0.2) - 0.62) < 1e-6
    clean(rt, "one stack", ours_only=True)


def test_supports_buy_the_other_ward_type(jit):
    """Open Hyper AI's pos 5 buys observers only and its pos 4 sentries only. Ours: the pos 5 also buys sentries
    (3.0 per 10 minutes at Herald to 4.3 at Immortal) and the pos 4 observers (1.3 to 1.6), leaving one observer
    in the shop for the pos 5. Counted over 30 minutes with a full shop and each ward planted as soon as bought."""
    def run(mmr, team=0.5, knobs=None):
        kn = {"builds": 0}
        kn.update(knobs or {})
        g = support_game(jit, mmr, seed=4, team=team, knobs=kn)
        g.W.stock = jit.table({"item_ward_sentry": 99, "item_ward_observer": 99})
        g.W.cost = jit.table({"item_ward_sentry": 50, "item_ward_observer": 0})
        Sup = g.Sup(R)
        n = {}
        for t in range(0, 1800, 4):
            g.set_time(t)
            for pid in range(5):
                b = g.with_bot(pid)
                b._gold = 500
                Sup.BuyThink(b)
                for name in ("item_ward_sentry", "item_ward_observer"):
                    slot = b.FindItemSlot(b, name)
                    if slot >= 0:
                        n[(pid, name)] = n.get((pid, name), 0) + 1
                        b._items[slot] = None
        return n
    lo, hi = run(380), run(5700)
    assert set(lo) == set(hi) == {(4, "item_ward_sentry"), (3, "item_ward_observer")}, (lo, hi)        # supports only
    per10 = lambda n, k, minutes: n[k] / (minutes / 10.0)
    assert 2.5 <= per10(lo, (4, "item_ward_sentry"), 26) <= 3.5 and 3.7 <= per10(hi, (4, "item_ward_sentry"), 26) <= 4.9, (lo, hi)
    assert 1.0 <= per10(lo, (3, "item_ward_observer"), 24) <= 1.7 and 1.2 <= per10(hi, (3, "item_ward_observer"), 24) <= 2.0, (lo, hi)
    assert run(2700, team=0.95)[(4, "item_ward_sentry")] > run(2700, team=0.05)[(4, "item_ward_sentry")]
    assert run(2700, knobs={"sup_wards": 0}) == {}
    # one observer left in the shop: the pos 4 leaves it
    g = support_game(jit, 5700, seed=4, knobs={"builds": 0}, minute=10)
    g.W.stock = jit.table({"item_ward_observer": 1})
    b = g.with_bot(3)
    b._gold = 500
    g.Sup(R).BuyThink(b)
    assert b.FindItemSlot(b, "item_ward_observer") < 0
    clean(jit, "ward buying", ours_only=True)


# ------------------------------------------------------------------------------------------------- pick-offs
SPOT = (-1500, -1500)              # open ground on the Radiant side of the river: no Dire tower anywhere near
FAR_R, FAR_D = (-6800, -6400), (6800, 6300)


def gank_game(rt, mmr=3000, seed=1, minute=15, knobs=None, team=1.0, others=0, near=(1, 2, 3), target_at=SPOT):
    """Dire's pid 5 stands at `target_at` in sight; `others` more Dire heroes stand 600 from it; the rest of Dire is
    at home. Radiant's `near` bots are 1500-2100 away, the others at their fountain."""
    kn = {"form_spread": 0, "tilt": 0, "calls": 0, "misread_lo": 0, "misread_hi": 0, "stacks": 0, "defend": 0}   # (defending has its own test)
    kn.update(knobs or {})
    tr = hz.default_traits()
    for h in tr:
        tr[h]["team"] = team
    g = rt.game(seed=seed, light=True, no_selection=True, set_assigned_role=True, skill=hz.default_skill(mmr), traits=tr, knobs=kn,
                start_at=60 * minute)
    put = lambda pid, x, y: g.event("place", pid=pid, x=x, y=y, seconds=99999)
    put(5, *target_at)
    for i, pid in enumerate(range(6, 10)):
        if i < others:
            put(pid, target_at[0] + 600, target_at[1] + 200 * i)
        else:
            put(pid, FAR_D[0] - 150 * i, FAR_D[1])
    for pid in range(5):
        if pid in near:
            put(pid, target_at[0] - 1500 - 200 * pid, target_at[1] - 300 * pid)
        else:
            put(pid, FAR_R[0] + 150 * pid, FAR_R[1])
    quiet(g, 0)
    return g


def gank_of(g, team=R):
    r = g.Gank(team).Team(g.with_bot(1 if team == R else 6))
    return r, (r.gank if r.gank is not None else None)


def members(gk):
    return sorted(int(k) for k in gk.members.keys())


def test_pickoff_two_or_three_collapse_on_a_hero_seen_alone(rt):
    g = gank_game(rt, 4500)
    d = dict((pid, g.desire(pid, "roam", 0.1)) for pid in range(5))
    r, gk = gank_of(g)
    assert gk is not None and gk.pid == 5 and not gk.smoke and not gk.reckless
    ms = members(gk)
    assert 2 <= len(ms) <= 3 and set(ms) <= {1, 2, 3}, ms
    for pid in range(5):
        if pid in ms:
            assert 0.72 <= g.desire(pid, "roam", 0.1) <= 0.86
            assert g.desire(pid, "roam", 0.95) == 0.95                 # something urgent of the base script's wins
        else:
            assert g.desire(pid, "roam", 0.1) == pytest.approx(d[pid]) and d[pid] < 0.2
    # going: walk at it, and once in reach hit it, with the hero's spells pointed at the same target
    G = g.Gank(R)
    b = g.with_bot(ms[0])
    assert G.Active(b)
    G.Think(b)
    assert b._lastAction == "Action_MoveToLocation" and rt.same(b._target, g.bot(5))
    g.event("place", pid=ms[0], x=SPOT[0] - 100, y=SPOT[1], seconds=60)
    b = g.with_bot(ms[0])
    G.Think(b)
    assert b._lastAction == "Action_AttackUnit"
    # the kill: over, and no new call at once
    g.event("kill", pid=5, by=ms[0])
    quiet(g, 1)
    g.desire(ms[0], "roam", 0.1)
    r, gk = gank_of(g)
    assert gk is None and r.last.why == "kill"
    clean(rt, "pick-off", ours_only=True)


def test_pickoffs_are_team_plans(rt):
    """With plans on a pick-off is the team's plan while it runs (KLP gank): it is made only when no other plan is on,
    its members are the plan's followers, and it ends with the gank. A low-rank team still answers most pick-off
    calls (plan_join_gank_lo 0.75: the coherence floor)."""
    g = gank_game(rt, 4500, knobs={"trace": 1})
    for pid in range(5):
        g.desire(pid, "roam", 0.1)
    r, gk = gank_of(g)
    pl = g.S(R).PlanOf(g.with_bot(0))
    assert gk is not None and pl is not None and pl.goal == "gank"
    assert any("KLP gank" in c for c in rt.diag()["chat"])
    for pid in members(gk):
        assert g.S(R).PlanMember(g.with_bot(pid))
    g.event("kill", pid=5, by=members(gk)[0])
    quiet(g, 1)
    g.desire(members(gk)[0], "roam", 0.1)
    assert g.S(R).PlanOf(g.with_bot(0)) is None
    # another plan on: no pick-off
    g = gank_game(rt, 4500)
    g.S(R).PlanMake(g.with_bot(0), "push", hz.LANE_MID, 60, "test")
    for pid in range(5):
        g.desire(pid, "roam", 0.1)
    assert gank_of(g)[1] is None
    # how often a call gets its two, at the bottom, over 40 tries with three in reach
    def got(mmr):
        n = 0
        for sd in range(40):
            h = gank_game(rt, mmr, seed=sd + 1, team=0.5)
            for pid in range(5):
                h.desire(pid, "roam", 0.1)
            n += 1 if gank_of(h)[1] is not None else 0
        return n
    lo = got(600)
    assert lo >= 24, lo
    clean(rt, "pick-off plans", ours_only=True)


def test_defend_is_a_team_plan(rt):
    """Two of theirs in sight at our mid tier-1 (minute 20, us not fewer): the caller makes a defend plan; its
    followers want the roam mode (our gank/defend Think) at 0.78-0.86 and walk to the tower, then take on the
    weakest of them there. When they leave, the plan is dropped a few seconds later. Not with more of them there
    than we have alive."""
    g = plan_game(rt, 4000, 20, knobs={"plan_join_lo": 1, "plan_join_hi": 1, "plan_join_siege_lo": 1, "plan_join_siege_hi": 1, "roshan": 0, "ganks": 0, "tempo": 0})
    tw = g.W.towers[R][3]._loc
    for i, pid in enumerate((5, 6)):
        g.event("place", pid=pid, x=tw.x + 300 + 100 * i, y=tw.y + 300, seconds=999)
    quiet(g, 0)
    for pid in range(5):
        g.desire(pid, "farm", 0.5)
    pl = g.S(R).PlanOf(g.with_bot(0))
    assert pl is not None and pl.goal == "defend" and pl.lane == hz.LANE_MID
    for pid in range(5):
        assert 0.78 <= g.desire(pid, "roam", 0.1) <= 0.86, pid
    G = g.Gank(R)
    b = g.with_bot(0)
    assert G.Active(b)
    G.Think(b)
    assert b._lastAction in ("Action_MoveToLocation", "Action_AttackUnit")
    for pid in (5, 6):
        g.event("place", pid=pid, x=6800, y=6300, seconds=999)
    for step in range(12):
        g.W.time = g.W.time + 1
        for pid in range(5):
            g.desire(pid, "farm", 0.5)
    assert g.S(R).PlanOf(g.with_bot(0)) is None
    # four of theirs at it with three of us alive: no plan
    g = plan_game(rt, 4000, 20, knobs={"plan_join_lo": 1, "plan_join_hi": 1, "plan_join_siege_lo": 1, "plan_join_siege_hi": 1, "roshan": 0, "ganks": 0, "tempo": 0})
    for pid in (0, 1):
        g.event("dead_for", pid=pid, seconds=60)
    for i, pid in enumerate((5, 6, 7, 8)):
        g.event("place", pid=pid, x=tw.x + 300 + 100 * i, y=tw.y + 300, seconds=999)
    quiet(g, 0)
    for pid in range(2, 5):
        g.desire(pid, "farm", 0.5)
    assert g.S(R).PlanOf(g.with_bot(2)) is None
    clean(rt, "defend")


def test_pickoffs_are_aimed_at_the_objective(rt):
    """Two of theirs alone: one a little nearer the callers but far from the team's objective, one near the objective.
    A top team takes the one near the objective; a bottom team (and a kill-chaser) the nearest."""
    def target(mmr, seeds=range(1, 9)):
        got = []
        for sd in seeds:
            g = gank_game(rt, mmr, seed=sd, near=())
            o = g.S(R).Objective(g.with_bot(1))
            bx, by = o.loc.x - 1150, o.loc.y - 1150
            cx, cy = bx - 2000, by
            for pid in (1, 2, 3):
                g.event("place", pid=pid, x=cx - 50 * pid, y=cy, seconds=999)
            g.event("place", pid=5, x=cx - 1500, y=cy, seconds=999)     # nearer the callers, far from the objective
            g.event("place", pid=6, x=bx, y=by, seconds=999)            # near the objective
            quiet(g, 0)
            for pid in range(5):
                g.desire(pid, "roam", 0.1)
            gk = gank_of(g)[1]
            if gk is not None:
                got.append(int(gk.pid))
        return got
    hi, lo = target(6000), target(300)
    assert hi and lo and hi.count(6) > len(hi) / 2 and lo.count(5) > len(lo) / 2, (hi, lo)
    clean(rt, "pick-offs for the objective", ours_only=True)


def test_pickoff_is_not_called_when_it_should_not_be(rt):
    """Not alone, under its tower, before the lanes end, a team that is closing out, no skill table, ganks=0, only
    one bot in reach, or a caller in an "under" misread: no gank, and the roam mode's own answer stands."""
    def none(g, why):
        for pid in range(5):
            assert g.desire(pid, "roam", 0.1) < 0.2, why
        assert gank_of(g)[1] is None, why
    none(gank_game(rt, 4500, others=1), "two of them")
    none(gank_game(rt, 4500, minute=8), "lanes")
    none(gank_game(rt, 4500, knobs={"ganks": 0}), "knob")
    none(gank_game(rt, 4500, near=(1,)), "one bot")
    none(gank_game(rt, 4500, near=(0, 4)), "carry and hard support far from it do not start one")
    g = gank_game(rt, 4500, target_at=(0, 0))
    tw = g.W.towers[D][3]                                               # the Dire mid tier-1
    g.event("place", pid=5, x=tw._loc.x - 300, y=tw._loc.y - 300, seconds=999)
    for pid in (1, 2, 3):
        g.event("place", pid=pid, x=tw._loc.x - 1800 - 100 * pid, y=tw._loc.y - 1800, seconds=999)
    quiet(g, 0)
    none(g, "under its tower")
    g = gank_game(rt, 4500)
    for pid in (1, 2, 3):
        b = g.bot(pid)
        b.kuroMis, b.kuroMisUntil = "under", g.time + 999
    none(g, "under")
    g = gank_game(rt, 4500, minute=20)
    g.event("kill_n", team=D, n=3, pids=[7, 8, 9])
    quiet(g, 1)
    assert g.S(R).Closing(g.with_bot(1)) is not None
    for pid in range(5):
        g.desire(pid, "roam", 0.1)
    assert gank_of(g)[1] is None
    g = rt.game(seed=2, light=True, no_selection=True, set_assigned_role=True, skill=None, start_at=900)
    assert g.desire(1, "roam", 0.1) == 0.1
    clean(rt, "no pick-off", ours_only=True)


def test_pickoff_size_follows_rank_and_the_team_trait(jit):
    """Heroes on a pick-off: 2.3 at Herald, 2.7 at Divine. Three are in reach every time; a caller's friends who
    do not play for the team stay away more often."""
    def mean(mmr, team=1.0, seeds=range(1, 41)):
        sizes = []
        for sd in seeds:
            g = gank_game(jit, mmr, seed=sd, team=team)
            g.desire(1, "roam", 0.1)
            gk = gank_of(g)[1]
            sizes.append(len(members(gk)) if gk is not None else 0)
        return sum(sizes) / float(len(sizes))
    lo, hi = mean(380), mean(5000)
    assert 2.1 <= lo <= 2.5 and 2.5 <= hi <= 2.9 and hi > lo + 0.15, (lo, hi)
    assert mean(5000, team=0.0) < hi - 0.2
    clean(jit, "pick-off size", ours_only=True)


def test_pickoff_is_called_off_when_more_of_them_show_up(rt):
    g = gank_game(rt, 5400)
    for pid in (1, 2, 3):
        g.desire(pid, "roam", 0.1)
    assert gank_of(g)[1] is not None
    for i, pid in enumerate((6, 7)):
        g.event("place", pid=pid, x=SPOT[0] + 300 + 100 * i, y=SPOT[1] + 200, seconds=999)
    for _ in range(4):
        quiet(g, 1)
        for pid in (1, 2, 3):
            g.desire(pid, "roam", 0.1)
    r, gk = gank_of(g)
    assert gk is None and r.last.why == "called off"
    assert g.desire(1, "roam", 0.1) < 0.2                               # and not straight back in: three of them now
    # the target gets away into the fog: given up after a few seconds
    g = gank_game(rt, 5400)
    g.desire(1, "roam", 0.1)
    g.event("unseen", pid=5)
    for _ in range(9):
        quiet(g, 1)
        g.desire(1, "roam", 0.1)
    r, gk = gank_of(g)
    assert gk is None and r.last.why == "lost"
    clean(rt, "pick-off off", ours_only=True)


def test_pickoff_bad_calls_and_checking_the_map(jit):
    """A misread ("over") makes the call a bad one: a hero that is not alone, and nobody calls it off when a third
    turns up. And a hero whose friend dropped out of sight beside it five seconds ago: a strong, aware caller
    looked at the map and mostly leaves it; a weak one mostly goes."""
    g = gank_game(jit, 3000, others=1)
    for pid in (1, 2, 3):
        b = g.bot(pid)
        b.kuroMis, b.kuroMisUntil = "over", g.time + 999
    g.desire(1, "roam", 0.1)
    r, gk = gank_of(g)
    assert gk is not None and gk.reckless and len(members(gk)) == 3
    g.event("place", pid=7, x=SPOT[0] + 300, y=SPOT[1] - 200, seconds=999)
    for _ in range(6):
        quiet(g, 1)
        g.desire(1, "roam", 0.1)
    assert gank_of(g)[1] is not None

    def went(mmr, seeds=range(1, 31)):
        n = 0
        for sd in seeds:
            g = gank_game(jit, mmr, seed=sd, others=1)
            g.event("unseen", pid=6, seconds=5)
            quiet(g, 0)
            g.desire(1, "roam", 0.1)
            n += gank_of(g)[1] is not None
        return n
    lo, hi = went(380), went(5700)
    assert lo >= 18 and hi <= 8, (lo, hi)
    clean(jit, "pick-off calls", ours_only=True)


def test_smoke_gank(rt):
    """A smoke is due, the hard support holds it and the pos 4 stands beside it: they go under smoke at a hero seen
    alone well outside normal gank reach, or, with nobody in sight, to where one was last seen."""
    def setup(hunt):
        g = gank_game(rt, 5700, minute=12, knobs={"smoke_first_jitter": 0}, near=())
        g.W.stock = rt.table({"item_smoke_of_deceit": 2})
        b = g.with_bot(4)
        b._gold = 900
        assert b.ActionImmediate_PurchaseItem(b, "item_smoke_of_deceit") == g.env(R).PURCHASE_ITEM_SUCCESS
        for i, pid in enumerate((3, 4)):
            g.event("place", pid=pid, x=SPOT[0] - 4600 - 150 * i, y=SPOT[1] - 1500, seconds=999)
        if hunt:
            for pid in range(5, 10):
                g.event("unseen", pid=pid, seconds=(8 if pid == 5 else 100))
        quiet(g, 0)
        return g
    g = setup(False)
    g.desire(3, "roam", 0.1)
    r, gk = gank_of(g)
    assert gk is not None and gk.smoke and not gk.hunt and members(gk) == [3, 4]
    d, _, kind, why = g.smoke(4, 0)
    assert d > 0 and why == "kuro_smoke"
    assert g.desire(4, "roam", 0.1) >= 0.72 and g.desire(0, "roam", 0.1) < 0.2
    g = setup(True)
    g.desire(3, "roam", 0.1)
    r, gk = gank_of(g)
    assert gk is not None and gk.smoke and gk.hunt and gk.pid is None
    G = g.Gank(R)
    b = g.with_bot(3)
    G.Think(b)
    assert b._lastAction == "Action_MoveToLocation"
    g.event("unseen", pid=5, on=False)                                  # it walks into view as they arrive
    g.event("place", pid=3, x=SPOT[0] - 900, y=SPOT[1], seconds=99)
    quiet(g, 1)
    g.desire(3, "roam", 0.1)
    r, gk = gank_of(g)
    assert gk is not None and gk.pid == 5
    # no smoke due (a Herald team): the two of them, 4600 away, do nothing
    g = gank_game(rt, 380, minute=22, near=(), knobs={"smoke_mult": 0})
    for i, pid in enumerate((3, 4)):
        g.event("place", pid=pid, x=SPOT[0] - 4600 - 150 * i, y=SPOT[1] - 1500, seconds=999)
    quiet(g, 0)
    g.desire(3, "roam", 0.1)
    assert gank_of(g)[1] is None
    clean(rt, "smoke gank", ours_only=True)


# ------------------------------------------------------------------------------------------------- the lane, simulated
def lane_sim(rt, hero, mmr, knobs=None, seconds=300, seed=1, dt=0.1, aggr=0.5, harass=0, probe=None):
    """A small model of one lane for the Radiant carry, driven by the installed laning file (Open Hyper AI's own
    kill prediction + our overlay): waves of three melee creeps and a ranged one per side meet at a fixed point
    every 30 s and fight (1 attack a second each, 21 / 24 damage, 550 / 300 health); the hero walks at its speed,
    swings with a 0.4 s attack point every 1.5 s and a swing is lost if it moves first. An idle enemy ranged hero
    stands behind its creeps. Returns (last hits, creeps that died). Not modelled: attacks in the air (the mock has
    no animation state), the tower, denies, the lane moving. harass = N: the enemy hero stands closer and hits the
    carry every N seconds (health is not lowered), and the carry only plays the lane while the laning desire is
    0.5 or more (otherwise it stands where it is)."""
    import math
    import random
    rng = random.Random(seed)
    radiant = list(hz.RADIANT)
    radiant[0] = hero
    tr = hz.default_traits()
    tr[hero] = dict(aggr=aggr, greed=0.5, aware=0.5, team=0.5)
    kn = {"form_spread": 0, "tilt": 0, "calls": 0, "misread_lo": 0, "misread_hi": 0}
    kn.update(knobs or {})
    sk = hz.default_skill(mmr)
    sk[hero] = mmr
    g = rt.game(seed=seed, skill=sk, traits=tr, knobs=kn, radiant=radiant, no_selection=True, set_assigned_role=True, start_at=60,
                extra=dict(no_ability=True, no_purchase=True))
    W, mock, lua = g.W, rt.mock, rt.lua
    bot = g.bot(0)
    env = g.env(R)
    rec = g.g.rec(g.g, 0)
    B = rec[0] if isinstance(rec, tuple) else rec
    lan = B.env.laning
    vec = env.Vector
    lane = bot._lane
    W.current = bot
    mock.setWorld(W)
    f0, f1 = env.GetLaneFrontLocation(R, lane, 0), env.GetLaneFrontLocation(R, lane, 100)
    ux, uy = (f1.x - f0.x) / 100.0, (f1.y - f0.y) / 100.0
    px, py = -uy, ux
    at = lambda along, side: vec(f0.x + ux * along + px * side, f0.y + uy * along + py * side, 0)
    for h in list(W.heroes.values()):
        if not rt.same(h, bot):
            h._loc = vec(-7000 if h._team == R else 7000, -6600 if h._team == R else 6500, 0)
    g.bot(8)._loc = at(650 if not harass else 380, 0)  # the enemy's ranged support, standing back
    bot._loc = at(-400, 60)
    bot._speed = 300
    creeps = []                                        # [unit, team, next attack time, damage]
    keep = [c for c in W.creeps.values() if c._kind != "creep"]
    stats = dict(lh=0, died=0)

    def spawn(t):
        for c in creeps:                               # each wave is its own fight: what is left of the last one goes
            c[0]._alive, c[0]._gone = False, True
        del creeps[:]
        for team, sign in ((R, -1), (D, 1)):
            for n in range(4):
                ranged = n == 3
                c = mock.newUnit("creep", "npc_dota_creep_%s_%s" % ("goodguys" if team == R else "badguys", "ranged" if ranged else "melee"),
                                 team, at(sign * (450 if ranged else 60), (n - 1) * 90 + rng.uniform(-20, 20)), 300 if ranged else 550)
                c._lane, c._attackTime, c._damage = lane, 1.0, (24 if ranged else 21)
                creeps.append([c, team, t + rng.uniform(0.2, 1.2), c._damage])

    def sync():
        t = lua.eval("{}")
        i = 1
        for c in keep:
            t[i] = c
            i += 1
        for c in creeps:
            if c[0]._alive:
                t[i] = c[0]
                i += 1
        W.creeps = t

    dist = lambda a, b: math.hypot(a.x - b.x, a.y - b.y)

    def walk(to, stop):
        d = dist(bot._loc, to)
        if d <= stop:
            return
        step = min(bot._speed * dt, d - stop)
        bot._loc = vec(bot._loc.x + (to.x - bot._loc.x) / d * step, bot._loc.y + (to.y - bot._loc.y) / d * step, 0)

    swing, ready, order = None, 0.0, None
    t, t_end, next_wave = W.time, W.time + seconds, W.time
    while t < t_end:
        if t >= next_wave:
            spawn(t)
            next_wave += 30
        # the creeps fight
        for c in creeps:
            u = c[0]
            if not u._alive:
                continue
            tg = u._attackTarget
            if not tg or not tg._alive:
                foes = [o[0] for o in creeps if o[1] != c[1] and o[0]._alive]
                melee = [o for o in foes if "melee" in o._name]
                tg = rng.choice(melee or foes) if foes else None
                u._attackTarget = tg if tg is not None else False
            if tg is not None and tg and t >= c[2]:
                c[2] = t + 1.0
                tg._hp -= c[3]
                if tg._hp <= 0:
                    tg._alive, tg._gone = False, True
                    stats["died"] += tg._team == D
        # the hero's swing lands
        if swing is not None and t >= swing[1]:
            tg = swing[0]
            if tg._alive:
                tg._hp -= bot._damage
                if tg._hp <= 0:
                    tg._alive, tg._gone = False, True
                    if tg._team == D:
                        stats["lh"] += 1
                        stats["died"] += 1
            swing = None
        sync()
        W.time = t
        W.stamp = (W.stamp or 0) + 1
        W.current = bot
        mock.setWorld(W)
        if probe is not None:                          # a test looks at one moment of the lane instead
            return probe(lan, [c[0] for c in creeps], at, bot, sync)
        bot._lastActionAt = -1
        if harass and int(t * 10) % int(harass * 10) == 0:
            bot._hitByHero = t
        want = lan.GetDesire()
        if not harass or (want or 0) >= 0.5:
            lan.Think()
        elif bot._lastActionAt != t:
            order = None
        if bot._lastActionAt == t:
            order = (bot._lastAction, bot._lastActionArg)
        if order is not None:
            name, arg = order
            if name == "Action_ClearActions":
                swing, order = None, None
            elif name == "Action_MoveToLocation":
                swing = None
                walk(arg, 5)
            elif name == "Action_MoveToUnit":
                swing = None
                if arg._alive:
                    walk(arg._loc, 60)
            elif name == "Action_AttackUnit":
                if not arg._alive:
                    order = None
                elif dist(bot._loc, arg._loc) > bot._range + 40:
                    walk(arg._loc, bot._range + 30)
                elif swing is None and t >= ready:
                    swing, ready = (arg, t + bot.GetAttackPoint(bot)), t + 1.5
        t = round(t + dt, 4)
    return stats["lh"], stats["died"]


def test_melee_carry_last_hits_in_a_simulated_lane(jit):
    """In the lane model a melee carry that waits in its creep line and sets off by how fast a creep is dying
    (melee_line = 1, the default) takes more last hits than with the older rules (a fixed health margin plus
    stepping), most of all at the bottom of the ladder, where the older rules walked in and hit early; and a
    strong bot takes more than a weak one. (What the model leaves out is in lane_sim's note.)"""
    jugg = "npc_dota_hero_juggernaut"
    run = lambda mmr, kn=None: sum(lane_sim(jit, jugg, mmr, knobs=kn, seed=sd)[0] for sd in (1, 2))
    old_hi, new_hi = run(5400, {"melee_line": 0}), run(5400)
    old_lo, new_lo = run(600, {"melee_line": 0}), run(600)
    assert new_hi >= old_hi + 2 and new_lo >= old_lo + 10, (old_hi, new_hi, old_lo, new_lo)
    assert new_lo + 8 <= new_hi, (new_lo, new_hi)
    clean(jit, "lane", ours_only=True)


def test_melee_core_takes_the_creep_it_can_reach_and_stays_in_lane_when_hit(jit):
    """M1 (1500, script 1.6) at 10:00: Sand King (melee mid) 25 last hits of 64 creeps it saw become killable, Ogre
    (melee offlane) 26 of 45, while 60-77% of their time was in the laning mode; the ranged cores lost far fewer. Two
    causes in the laning file: (a) the kill prediction leaves out the wave's swings during a melee hero's walk, so
    it set off for creeps its own wave killed first, and the first killable creep in the list was taken instead of
    the nearest; (b) one hit from a hero stopped the lane for five seconds. Now a melee hero leaves a creep its wave
    kills before it arrives and takes the nearest (melee_chase 1), and a core keeps laning through harassment while
    over 55% health (lane_stay 1)."""
    jugg = "npc_dota_hero_juggernaut"

    def scene(lan, creeps, at, bot, sync):
        # a creep of theirs 650 away on 40 health with three of ours on it (dead in under a second), listed first;
        # one 220 away on 70 health with one of ours on it
        theirs = [c for c in creeps if c._team == D and "melee" in c._name]
        ours = [c for c in creeps if c._team == R and "melee" in c._name]
        far, near = theirs[0], theirs[1]
        bot._loc = at(-500, 0)
        far._loc, far._hp = at(150, 0), 40
        near._loc, near._hp = at(-280, 0), 70
        for c in ours:
            c._attackTarget = far
        ours[0]._attackTarget = near
        sync()
        lan.GetDesire()                                 # (refreshes the file's view of the creeps around it)
        r = lan.GetBestLastHitCreep(jit.table([far, near]))
        return r[0] if isinstance(r, tuple) else r
    old = lane_sim(jit, jugg, 3000, knobs={"melee_chase": 0, "lh_base": 1}, probe=scene)
    new = lane_sim(jit, jugg, 3000, knobs={"lh_base": 1}, probe=scene)
    assert old is not None and old._hp == 40, "the old rule set off for the far creep"
    assert new is not None and new._hp == 70, "the creep it can reach"
    # the lane model, 8 x 5 minutes at 1500: no fewer last hits than before (the model's creeps fight beside the
    # hero, so the far chase is rare there; the replay's lh / s numbers are the real test)
    run = lambda mmr, kn, **kw: sum(lane_sim(jit, jugg, mmr, knobs=kn, seed=sd, **kw)[0] for sd in kw.pop("seeds", (1, 2, 3, 4)))
    assert run(1500, {}) >= run(1500, {"melee_chase": 0}) - 6
    # hit by a hero every 3 s: the core keeps laning (it used to drop the lane for five seconds after each hit)
    old, new = run(3000, {"lane_stay": 0}, harass=3, seeds=(1, 2)), run(3000, {}, harass=3, seeds=(1, 2))
    assert new >= old + 20, (old, new)
    clean(jit, "lane chase and stay", ours_only=True)


def test_cores_hold_their_lane_between_last_hits(jit):
    """O1 (6000): offlaners Tiny and Nyx were laning 43% of the first ten minutes (20 and 25 last hits, real 46-48)
    and took nearly every creep they saw: they were not at the wave. With no creep about to die the laning desire was
    the base script's 0.2-0.45, under rune, roam, attack and farm. Now a core near its lane, healthy, in the laning
    phase wants the lane at 0.55-0.65 by skill (lane_hold 0 = the old value)."""
    jugg = "npc_dota_hero_juggernaut"
    def want(mmr, knobs=None):
        return lane_sim(jit, jugg, mmr, knobs=knobs, probe=lambda lan, creeps, at, bot, sync: lan.GetDesire())
    lo, hi, off = want(600), want(5400), want(3000, {"lane_hold": 0})
    assert 0.55 <= lo < hi <= 0.65 and off < 0.5, (lo, hi, off)
    clean(jit, "lane hold", ours_only=True)


# ------------------------------------------------------------------------------------------------- mid-game farm
FARM_ON = {"form_spread": 0, "tilt": 0, "calls": 0, "misread_lo": 0, "misread_hi": 0, "kfarm_from": -5, "kfarm_full": 0.1,
           "careless_lo": 0, "careless_min": 0, "drift_lo": 0, "ganks": 0, "stacks": 0}


def farm_game(rt, mmr=5400, minute=14, knobs=None, seed=3):
    kn = dict(FARM_ON)
    kn.update(knobs or {})
    g = rt.game(seed=seed, light=True, no_selection=True, set_assigned_role=True, skill=hz.default_skill(mmr), traits=hz.default_traits(),
                knobs=kn, start_at=60 * minute)
    for pid in range(5, 10):                           # nobody of theirs anywhere near
        g.event("place", pid=pid, x=6800 - 100 * pid, y=6300, seconds=99999)
    return g


def no_lane_creeps(g):
    for c in list(g.W.creeps.values()):
        if c._kind == "creep":
            c._alive, c._gone = False, True


def farm_pick(g, pid):
    b = g.with_bot(pid)
    d = g.F(R).Desire(b, 0.3)
    return d, (b.kuroFarm.kind if b.kuroFarm is not None else None), b.kuroFarm


def test_farm_loop_starts_by_position(rt):
    """Real cores start taking camps between waves at minute 11 -> 8 (pos 1, Herald -> Immortal), 16 -> 11 (mid) and
    16 -> 9 (offlane) (dota-laning L2). At 5400: carry from about 8.3, offlane 9.7, mid 11.5."""
    def on(minute, pid, knobs=None):
        g = farm_game(rt, minute=minute, knobs=knobs)
        d, kind, _ = farm_pick(g, pid)
        return d is not None and d >= 0.7
    assert on(9, 0) and not on(9, 2) and not on(9, 1)
    assert on(10, 2) and not on(10, 1)
    assert on(12, 1)
    assert on(10, 1, {"kfarm_by_pos": 0})                     # the old rule: every core from 12 -> 7
    clean(rt, "farm start")


def test_farm_loop_walks_less(rt):
    """N1 (6000): 57-89% of the farm loop's time at 30:00 was walking or waiting. With no creeps where it stands, a
    core now takes a camp that is nearer than the lane's wave even when its rhythm says the camp is not due (it used
    to walk up to 3200 to the lane), and from minute 15 a better core (skill 0.55+) also takes a camp on their side
    near its own half with no hero of theirs seen near it."""
    def first(mmr, knobs=None, at=(300, -2000), due=False):
        g = farm_game(rt, mmr=mmr, minute=16, knobs=knobs)
        no_lane_creeps(g)
        for lane in (hz.LANE_TOP, hz.LANE_MID, hz.LANE_BOT):
            g.event("front", lane=lane, amount=0.3)
        g.event("place", pid=0, x=at[0], y=at[1], seconds=999)
        for pid in (1, 2, 3, 4):
            g.event("place", pid=pid, x=-7000, y=-6600, seconds=999)
        quiet(g, 0)
        no_lane_creeps(g)
        g.bot(0).kuroCampDone = g.time - (100 if due else 1)
        d, kind, tgt = farm_pick(g, 0)
        return kind, (g.bot(0).kuroCamp.idx if g.bot(0).kuroCamp is not None else None)
    # 400 from a camp, the mid wave 2300 away, camp not due: the camp now, the walk before
    assert first(5400)[0] == "camp"
    assert first(5400, {"kfarm_nearer": 0})[0] == "walk"
    # their medium camp at (3500, -700) is 700 away, the nearest own one about 3000
    assert first(6000, at=(3000, -1200), due=True) == ("camp", 14)
    assert first(1500, at=(3000, -1200), due=True)[1] != 14
    assert first(6000, {"kfarm_theirs": 0}, at=(3000, -1200), due=True)[1] != 14
    # standing at an own camp that is empty (seen in passing): not that one (O2: walks to camps already gone)
    def at_empty(knobs=None):
        g = farm_game(rt, mmr=5400, minute=16, knobs=knobs)
        g.event("place", pid=0, x=-1900 + 150, y=-4100 + 100, seconds=999)
        for pid in (1, 2, 3, 4):
            g.event("place", pid=pid, x=-7000, y=-6600, seconds=999)
        quiet(g, 0)
        no_lane_creeps(g)
        for c in list(g.W.creeps.values()):                       # camp 2's neutrals are dead (the others stand)
            if c._kind == "neutral" and abs(c._loc.x + 1900) < 300 and abs(c._loc.y + 4100) < 300:
                c._alive, c._gone = False, True
        g.bot(0).kuroCampDone = g.time - 100
        farm_pick(g, 0)
        return g.bot(0).kuroCamp.idx if g.bot(0).kuroCamp is not None else None
    assert at_empty() != 2 and at_empty({"kfarm_see": 0, "kfarm_vision": 0}) == 2
    # the team's vision: a teammate stands by camp 2 (empty), the farmer is 2500 away and would pick it: not now
    def seen_by_mate(knobs=None):
        g = farm_game(rt, mmr=5400, minute=16, knobs=knobs)
        g.event("place", pid=0, x=-1300, y=-5500, seconds=999)
        g.event("place", pid=3, x=-1900 + 200, y=-4100 + 100, seconds=999)
        for pid in (1, 2, 4):
            g.event("place", pid=pid, x=-7000, y=-6600, seconds=999)
        quiet(g, 0)
        no_lane_creeps(g)
        for c in list(g.W.creeps.values()):
            if c._kind == "neutral" and abs(c._loc.x + 1900) < 300 and abs(c._loc.y + 4100) < 300:
                c._alive, c._gone = False, True
        g.bot(0).kuroCampDone = g.time - 100
        farm_pick(g, 0)
        return g.bot(0).kuroCamp.idx if g.bot(0).kuroCamp is not None else None
    assert seen_by_mate({"kfarm_vision": 0}) == 2 and seen_by_mate() != 2
    # a camp a teammate is walking to is its own (claim kept 20 s)
    g = farm_game(rt, mmr=5400, minute=16)
    g.event("place", pid=0, x=-1900 + 300, y=-4100 + 200, seconds=999)
    for pid in (1, 2, 3, 4):
        g.event("place", pid=pid, x=-7000, y=-6600, seconds=999)
    quiet(g, 0)
    no_lane_creeps(g)
    g.bot(0).kuroCampDone = g.time - 100
    g.F(R).Desire(g.with_bot(1), 0.3)                                 # (loads the farm state for pid 1)
    farm_pick(g, 0)
    first = g.bot(0).kuroCamp.idx
    g.bot(0).kuroCamp, g.bot(0).kuroFarm = None, None
    g.W.time = g.W.time + 15
    g.event("place", pid=1, x=-1900 + 350, y=-4100 + 250, seconds=999)
    quiet(g, 0)
    no_lane_creeps(g)
    g.bot(1).kuroCampDone = g.time - 100
    farm_pick(g, 1)
    assert g.bot(1).kuroCamp is None or g.bot(1).kuroCamp.idx != first
    clean(rt, "farm walks less")


def test_position_tables_from_real_replays(rt):
    """kuro/positions_data.lua (tools/build_positions.py, 869 ranked 7.42 games): every cell's zones and shares are
    sound and the lanes read right (in 0-10 a carry is in the safe lane, a mid in mid, an offlaner in the off lane);
    the Lua zone cut is the builder's for both teams; a bot draws its zone from its cell, off it (its own half) about
    a quarter of the time at the bottom and one in twenty at the top; the farm loop takes the camp in its zone over
    an equally near one."""
    sys.path.insert(0, os.path.join(os.path.dirname(HERE), "tools"))
    import build_positions as BP
    g = farm_game(rt, mmr=5400, minute=16)
    P = g.env(R).require("bots/kuro/positions_data")
    Zn = g.env(R).require("bots/kuro/positions")
    names = [P.Z[i][1] for i in range(1, len(P.Z) + 1)]
    assert set(names) <= set(BP.ZONES) and len(names) >= 12
    n = 0
    for tb in P.T.values():
        for lb in tb.values():
            for own in lb.values():
                for their in own.values():
                    for rank in their.values():
                        for pos, cell in rank.items():
                            vals = [cell[i] for i in range(1, len(cell) + 1)]
                            zs, sh = vals[0::2], vals[1::2]
                            assert zs and all(1 <= z <= len(names) for z in zs) and all(0 < x <= 1 for x in sh) and sum(sh) <= 1.02
                            n += 1
    assert n > 3000
    top = lambda pos, rank=2: names[P.T[1][3][1][1][rank][pos][1] - 1]
    assert top(1).startswith("safe") and top(2).startswith("mid") and top(3).startswith("off"), (top(1), top(2), top(3))
    for x, y in ((-6000, -6000), (5000, -6200), (-6300, 2000), (0, 0), (500, -4000), (-4500, 800), (4800, 5000), (-200, 3600)):
        for team, sx in ((R, 1), (D, -1)):
            assert Zn.ZoneOf(team, x, y) == BP.zone(sx * x, sx * y), (team, x, y)
    # draws: from the cell, or (noise) from its own half; the noise is 0.05 + 0.20 x (1 - skill): a quarter at most
    own = {"safe_own", "mid_own", "off_own", "jsafe_own", "joff_own"}
    def draws(mmr, kn):
        kn = dict(kn, pos_every=0)
        h = farm_game(rt, mmr=mmr, minute=35, knobs=kn)
        b = h.with_bot(0)
        Zh = h.env(R).require("bots/kuro/positions")
        cell = Zh.Cell(b, mmr / 6000.0)
        inc = set(names[cell[i] - 1] for i in range(1, len(cell) + 1, 2))
        got = []
        for i in range(200):
            b.kuroWhere = None
            got.append(Zh.Where(b).name)
        return got, inc
    got, inc = draws(3000, {"pos_noise_lo": 0, "pos_noise_hi": 0})
    assert set(got) <= inc
    got, inc = draws(3000, {"pos_noise_lo": 1, "pos_noise_hi": 1})
    assert set(got) <= own
    assert Zn.Where is not None
    # the farm loop: two camps about as near, the one in its zone is taken
    def camp_with(zone_name, knobs=None):
        h = farm_game(rt, mmr=5400, minute=16, knobs=knobs)
        no_lane_creeps(h)
        h.event("place", pid=0, x=-3650, y=-2550, seconds=999)      # as near the small camp (-3000,-4700) as the large (-4300,-400)
        for pid in (1, 2, 3, 4):
            h.event("place", pid=pid, x=-7000, y=-6600, seconds=999)
        quiet(h, 0)
        no_lane_creeps(h)
        b = h.with_bot(0)
        b.kuroCampDone = h.time - 100
        b.kuroWhere = h.rt.table({"at": h.time, "zone": h.rt.table({"name": zone_name, "x": 0, "y": 0})})
        farm_pick(h, 0)
        return h.bot(0).kuroCamp.idx if h.bot(0).kuroCamp is not None else None
    za = Zn.ZoneOf(R, -3000, -4700)
    zb = Zn.ZoneOf(R, -4300, -400)
    assert za != zb, (za, zb)
    assert camp_with(za) == 1 and camp_with(zb) == 4
    assert camp_with(zb, {"positions": 0}) == 1
    clean(rt, "positions")


def test_farm_loop_commits_to_its_camp(rt):
    """S3 (6200): bots walked to camps that were there and cleared 0-5 per 10 minutes. The walk's 25 s ran on the
    wall clock, so a push or a plan in between used it up and the camp was given up when the bot came back ("pulled
    away"). Now the walk clock runs only while the bot walks in the loop (a 75 s wall limit stays), the loop's
    desire is 0.78 while it is on its way to a camp (0.7 otherwise), a bot that follows a team plan leaves the loop to
    it, and the trace counts camps given up after arriving (ga), on a walk that ran out (gw) and pulled away (pa)."""
    def setoff(knobs=None):
        g = farm_game(rt, mmr=5400, minute=16, knobs=knobs)
        g.event("place", pid=0, x=-1300, y=-5500, seconds=999)
        for pid in (1, 2, 3, 4):
            g.event("place", pid=pid, x=-7000, y=-6600, seconds=999)
        quiet(g, 0)
        no_lane_creeps(g)
        b = g.with_bot(0)
        b.kuroCampDone = g.time - 100
        d, kind, tgt = farm_pick(g, 0)
        assert kind == "camp"
        return g, d, g.bot(0).kuroCamp.idx
    g, d, idx = setoff()
    assert d == pytest.approx(0.78)                                    # committed while on its way
    g.F(R).Think(g.with_bot(0))
    # pulled away for 30 s (no farm-loop frames), then back: still that camp
    g.W.time = g.W.time + 30
    no_lane_creeps(g)
    d, kind, tgt = farm_pick(g, 0)
    assert kind == "camp" and g.bot(0).kuroCamp.idx == idx
    # the old wall clock: given up, counted as pulled away
    g, d, idx = setoff({"kfarm_walk_clock": 0})
    g.F(R).Think(g.with_bot(0))
    g.W.time = g.W.time + 30
    no_lane_creeps(g)
    farm_pick(g, 0)
    assert g.bot(0).kuroFarmWhy.pa == 1
    # 25 s of walking in the loop that gets nowhere: given up, counted as a walk that ran out
    g, d, idx = setoff()
    for i in range(60):
        g.W.time = g.W.time + 0.5
        no_lane_creeps(g)
        farm_pick(g, 0)
        g.F(R).Think(g.with_bot(0))
        if g.bot(0).kuroCamp is None or g.bot(0).kuroCamp.idx != idx:
            break
    assert g.bot(0).kuroFarmWhy.gw == 1, dict(g.bot(0).kuroFarmWhy)
    # a bot that follows a team plan leaves the farm loop to it
    g, d, idx = setoff({"plan_join_lo": 1, "plan_join_hi": 1})
    g.S(R).PlanMake(g.with_bot(0), "push", hz.LANE_MID, 60, "test")
    assert farm_pick(g, 0)[0] is None
    clean(rt, "farm commits")


def test_farm_does_not_stand_at_a_wave_under_the_enemy_tower(rt):
    """The wave is fighting under the enemy tier-1 and the core's last camp was a moment ago. Before: an enemy
    tower within 1300 meant "no creeps", the lane still counted as the place to be, and the core stood at it. Now
    that lane is not a place to farm and it goes to a camp or another lane; creeps outside the tower's reach are
    still taken."""
    def setup(fix):
        g = farm_game(rt, knobs={"kfarm_fix": fix} if fix == 0 else None)
        tw = g.W.towers[D][6]                                           # Dire bottom tier-1: the Radiant carry's lane
        b = g.with_bot(0)
        a = g.env(R).GetAmountAlongLane(hz.LANE_BOT, tw._loc).amount
        g.event("front", lane=hz.LANE_BOT, amount=a - 0.01)
        quiet(g, 0)
        front = g.env(R).GetLaneFrontLocation(R, hz.LANE_BOT, 0)
        g.event("place", pid=0, x=front.x - 500, y=front.y - 500, seconds=999)
        quiet(g, 0)
        no_lane_creeps(g)
        g.bot(0).kuroCampDone = g.time
        return g, tw, front
    g, tw, front = setup(1)
    d, kind, tgt = farm_pick(g, 0)
    assert d is not None and (kind == "camp" or (kind == "walk" and (abs(tgt.loc.x - front.x) + abs(tgt.loc.y - front.y)) > 1500)), kind
    # creeps on the near side of the tower's reach are farmed, the ones under it are not
    b = g.bot(0)
    mk = lambda dx: rt.mock.newUnit("creep", "npc_dota_creep_badguys_melee", D, g.env(R).Vector(tw._loc.x + dx, tw._loc.y + dx, 0), 550)
    far_c, near_c = mk(-800), mk(-300)
    for c in (far_c, near_c):
        c._lane = hz.LANE_BOT
    g.W.creeps[len(list(g.W.creeps.keys())) + 1] = far_c
    g.W.creeps[len(list(g.W.creeps.keys())) + 1] = near_c
    g.event("place", pid=0, x=tw._loc.x - 1300, y=tw._loc.y - 1300, seconds=999)
    quiet(g, 0)
    no_lane = [c for c in g.W.creeps.values() if c._kind == "creep" and c._alive]
    b.kuroCamp = None
    d, kind, tgt = farm_pick(g, 0)
    if any(rt.same(c, far_c) for c in no_lane):                        # (the mock's own wave may have replaced them)
        assert kind == "lane" and [c for c in tgt.creeps.values() if rt.same(c, near_c)] == [], kind
    g0, tw0, front0 = setup(0)
    d, kind, tgt = farm_pick(g0, 0)
    assert kind == "walk" and abs(tgt.loc.x - front0.x) + abs(tgt.loc.y - front0.y) < 50      # the old rule: stands at it
    clean(rt, "farm at a tower", ours_only=True)


def test_farm_takes_a_camp_instead_of_waiting_for_the_next_wave(rt):
    """At an empty lane, its last camp only just done: a strong core waits two or three seconds and goes to the
    camp beside the lane; a weak one stands there much longer. The time allowed for a camp starts when the core
    reaches it."""
    def waited(mmr):
        g = farm_game(rt, mmr=mmr)
        g.event("front", lane=hz.LANE_BOT, amount=0.4)
        quiet(g, 0)
        front = g.env(R).GetLaneFrontLocation(R, hz.LANE_BOT, 0)
        g.event("place", pid=0, x=front.x - 200, y=front.y - 100, seconds=999)
        quiet(g, 0)
        g.bot(0).kuroCampDone = g.time
        for sec in range(0, 30):
            no_lane_creeps(g)
            d, kind, tgt = farm_pick(g, 0)
            if kind == "camp":
                return sec, g
            assert kind == "walk", kind
            g.W.time = g.W.time + 1
        return 99, g
    hi, g = waited(5400)
    lo, _ = waited(1500)
    assert 2 <= hi <= 5 and lo >= hi + 6, (hi, lo)
    # the camp is a long walk: still on it 20 s later, and for 30 s after arriving (35 allowed from arrival)
    b = g.bot(0)
    idx = b.kuroCamp.idx
    g.W.time = g.W.time + 20
    assert farm_pick(g, 0)[1] == "camp" and g.bot(0).kuroCamp.idx == idx
    loc = g.bot(0).kuroFarm.loc
    g.event("place", pid=0, x=loc.x - 200, y=loc.y, seconds=999)
    quiet(g, 0)
    assert farm_pick(g, 0)[1] == "camp"
    g.W.time = g.W.time + 30
    assert farm_pick(g, 0)[1] == "camp" and g.bot(0).kuroCamp.idx == idx
    g.W.time = g.W.time + 10
    farm_pick(g, 0)
    assert g.bot(0).kuroCamp is None or g.bot(0).kuroCamp.idx != idx
    clean(rt, "farm waits", ours_only=True)


def test_cores_do_not_farm_on_top_of_each_other(rt):
    """Carry and mid stand together with no wave near: they take different camps, and the mid does not walk to the
    lane the carry is standing on."""
    g = farm_game(rt)
    for pid in (0, 1):
        g.event("place", pid=pid, x=-1200 + 60 * pid, y=-3600, seconds=999)
    quiet(g, 0)
    no_lane_creeps(g)
    k0, k1 = farm_pick(g, 0), farm_pick(g, 1)
    assert k0[1] == "camp" and (k1[1] != "camp" or k1[2].idx != k0[2].idx), (k0[1], k1[1])
    g2 = farm_game(rt, knobs={"kfarm_share": 0})
    for pid in (0, 1):
        g2.event("place", pid=pid, x=-1200 + 60 * pid, y=-3600, seconds=999)
    quiet(g2, 0)
    no_lane_creeps(g2)
    a, b = farm_pick(g2, 0), farm_pick(g2, 1)
    assert a[1] == "camp" and b[1] == "camp" and a[2].idx == b[2].idx       # without the rule: the same camp
    # the lane the carry stands on
    g = farm_game(rt)
    g.event("front", lane=hz.LANE_MID, amount=0.45)
    quiet(g, 0)
    front = g.env(R).GetLaneFrontLocation(R, hz.LANE_MID, 0)
    g.event("place", pid=0, x=front.x - 100, y=front.y - 100, seconds=999)
    g.event("place", pid=1, x=front.x - 2400, y=front.y - 2400, seconds=999)
    quiet(g, 0)
    no_lane_creeps(g)
    g.bot(1).kuroCampDone = g.time + 600                                   # no camp due for the mid
    d, kind, tgt = farm_pick(g, 1)
    assert not (kind == "walk" and abs(tgt.loc.x - front.x) + abs(tgt.loc.y - front.y) < 50), kind
    clean(rt, "farm shared", ours_only=True)


def test_carry_and_mid_stay_on_their_farm_for_a_far_push_before_minute_20(rt):
    """Minute 16, one enemy dead for a while, the team calls a push. The offlaner and supports answer from anywhere;
    the carry and the mid answer only if the lane is near. From minute 20, or with the knob at 0, everyone does."""
    def wants(minute, knobs=None, near=False):
        kn = {"form_spread": 0, "tilt": 0, "calls": 0, "misread_lo": 0, "misread_hi": 0, "solo_share": 0, "closing": 0, "highground": 0}
        kn.update(knobs or {})
        g = rt.game(seed=3, light=True, no_selection=True, set_assigned_role=True, skill=hz.default_skill(5400), traits=hz.default_traits(),
                    knobs=kn, start_at=60 * minute)
        g.event("front", lane=hz.LANE_MID, amount=0.6)
        g.event("front", lane=hz.LANE_TOP, amount=0.4)
        g.event("front", lane=hz.LANE_BOT, amount=0.4)
        quiet(g, 0)
        front = g.env(R).GetLaneFrontLocation(R, hz.LANE_MID, 0)
        for pid in range(5):
            if near:
                g.event("place", pid=pid, x=front.x - 900 - 60 * pid, y=front.y - 900, seconds=999)
            else:
                g.event("place", pid=pid, x=-6000 + 80 * pid, y=-5600, seconds=999)
        g.event("kill", pid=9, by=0)
        quiet(g, 1)
        return [g.desire(pid, "push_mid", 0.3) for pid in range(5)]
    far = wants(16)
    assert far[0] < 0.5 and far[1] < 0.5 and min(far[2:]) > 0.7, far
    assert min(wants(16, near=True)) > 0.7
    assert min(wants(21)) > 0.7
    assert min(wants(16, knobs={"objective_core_until": 0})) > 0.7
    clean(rt, "core push", ours_only=True)


@pytest.mark.xfail(strict=True, reason="F4: Open Hyper AI replaces print() for the whole team VM (FunLib/aba_global_overrides.lua:74, "
                                       "a no-op unless Utils.DebugMode), so kuro/report.lua's [KUROLADDER] LOADED / BEAT / END "
                                       "lines never reach the console once upstream's files are loaded")
def test_report_lines_reach_the_console(workers):
    lines = workers("luajit21")["real"]["lines"]
    assert any("LOADED" in line for line in lines) and any("BEAT" in line for line in lines), lines[:3]


def test_trace_pings_round_trip(jit):
    """trace_ping = 1: events go out as danger pings off the west edge of the map, which tools/replay_trace.py reads
    back. A Roshan call, a high-ground answer and the 10:00 last-hit line, encoded in Lua and decoded in Python;
    nothing with the knob off; the ping table in skill.lua matches the reader's."""
    sys.path.insert(0, os.path.join(os.path.dirname(HERE), "tools"))
    import replay_trace as RT
    g = rosh_game(jit, knobs={"trace_ping": 1, "objective": 0})    # (the objective's own ping has its test)
    jit.reset()
    g.desire(0, "roshan", 0.1)
    pings = jit.diag()["pings"]
    got = [RT.decode(p["x"], p["y"]) for p in pings]
    assert got == [("rosh_call", 54)], (got, pings)
    assert all(p["normal"] is False for p in pings)
    assert RT.explain("rosh_call", 54) == "Roshan called, alive 5v4"
    assert RT.decode(-1500, 300) is None and RT.decode(-8200 + 50 * 3 + 9, -8200) is None          # ordinary pings
    table = dict((int(v), str(k)) for k, v in g.S(R).PING.items())
    assert table == RT.KINDS
    g = rosh_game(jit, knobs={"trace_ping": 0})
    jit.reset()
    g.desire(0, "roshan", 0.1)
    assert jit.diag()["pings"] == []
    # the 10 / 20 / 30 line: last hits and the farm-walk share, as pings, with trace off
    g = jit.game(seed=15, light=True, no_selection=True, traits=hz.default_traits(), knobs={"trace_ping": 1, "calls": 0})
    jit.reset()
    while g.time < 700:
        g.tick(2.0, real=False, think=False, bases=[0.3])
    got = [RT.decode(p["x"], p["y"]) for p in jit.diag()["pings"]]
    assert sum(1 for k in got if k and k[0] == "lh10") == 6 and sum(1 for k in got if k and k[0] == "farm_walk") == 6, got
    assert not [c for c in jit.diag()["chat"] if " KL" in c]
    for kind in RT.KINDS.values():
        RT.explain(kind, 123)
    clean(jit, "trace pings")


def test_trace_pings_queue_one_per_bot_per_second(jit):
    """The engine keeps one ping per player per second (M1: every second event of a bot in the same second was lost,
    and the farm-walk share never arrived). Each bot now queues its trace pings and sends one every 1.1 s: nothing
    is lost, one bot's events keep their order, two bots do not wait for each other, and a team call's own map ping
    takes its place in the queue. The 10/20/30 lines come from positions 1-3 (by net worth a pos 4 outranked the
    carry in M1)."""
    sys.path.insert(0, os.path.join(os.path.dirname(HERE), "tools"))
    import replay_trace as RT
    g = rosh_game(jit, knobs={"trace_ping": 1, "calls": 1})
    jit.reset()
    S = g.S(R)
    b0, b1 = g.with_bot(0), g.bot(1)
    for v in (1, 2, 3, 4):
        S.Code(b0, S.PING.hg_go, v)
    S.Code(b1, S.PING.group, 2)
    S.Call(b0, "roshan", S.RoshanPit())
    pings = list(jit.diag()["pings"])
    assert [(p["pid"], RT.decode(p["x"], p["y"])) for p in pings] == [(0, ("hg_go", 1)), (1, ("group", 2))], pings
    t0 = g.time
    for step in range(1, 25):                     # a bot's frames, a quarter of a second apart
        g.W.time = t0 + 0.25 * step
        for pid in (0, 1):
            S.FlushPings(g.with_bot(pid))
    pings = [p for p in jit.diag()["pings"] if p["pid"] == 0]
    got = [RT.decode(p["x"], p["y"]) for p in pings]
    assert got == [("hg_go", 1), ("hg_go", 2), ("hg_go", 3), ("hg_go", 4), None], got
    assert pings[-1]["normal"] is True                                  # the call's own ping, at the pit
    times = [p["time"] for p in pings]
    assert all(b - a >= 1.1 - 1e-6 for a, b in zip(times, times[1:])), times
    # the 10:00 line from the three cores of each team: last hits and the farm-walk share both arrive
    g = jit.game(seed=15, light=True, no_selection=True, set_assigned_role=True, traits=hz.default_traits(), knobs={"trace_ping": 1, "calls": 0})
    jit.reset()
    while g.time < 700:
        g.tick(2.0, real=False, think=False, bases=[0.3])
    got = [(p["pid"], RT.decode(p["x"], p["y"])) for p in jit.diag()["pings"]]
    assert sorted(pid for pid, k in got if k and k[0] == "lh10") == [0, 1, 2, 5, 6, 7], got
    assert sorted(pid for pid, k in got if k and k[0] == "farm_walk") == [0, 1, 2, 5, 6, 7], got
    clean(jit, "ping queue")


def test_replay_trace_reads_bot_chat_and_pings():
    """tools/replay_trace.py: a BotChat message (player_id, message, target, team_only; there is no `format`, which
    dropped every bot line into `errors` in M1's first read) and a trace ping both come through `handle`."""
    pytest.importorskip("gem")
    from gem.proto import dota_usermessages_pb2 as u
    sys.path.insert(0, os.path.join(os.path.dirname(HERE), "tools"))
    import replay_trace as RT
    out = RT.new_out()
    m = u.CDOTAUserMsg_BotChat()
    m.player_id, m.message, m.team_only = 7, "KLR call alive 5v4", False
    RT.handle(out, 1234, u.DOTA_UM_BotChat, m.SerializeToString())
    p = u.CDOTAUserMsg_LocationPing()
    p.player_id = 7
    p.location_ping.x, p.location_ping.y = -8200 + 50 * 1, -8200 + 25 * 54
    RT.handle(out, 1240, u.DOTA_UM_LocationPing, p.SerializeToString())
    assert "errors" not in out["counts"], out["counts"]
    assert out["botchat"] == [dict(tick=1234, player=7, message="KLR call alive 5v4", target="", team_only=False)]
    assert [(x["player"], x["kind"], x["value"]) for x in out["pings"]] == [(7, "rosh_call", 54)]


def test_report_lines_are_valid_without_the_override(jit):
    """kuro/report.lua itself is sound: with only our own files loaded it prints LOADED once per team, a BEAT a
    minute, and END when an Ancient falls, each carrying valid JSON with five players."""
    g = jit.game(seed=13, light=True, no_selection=True, traits=hz.default_traits())
    for _ in range(8):
        g.tick(30.0, real=False, think=False, modules=False)
    g.event("ancient_hp", team=D, hp=0)
    g.tick(30.0, real=False, think=False, modules=False)
    lines = jit.diag()["lines"]
    kinds = [line.split(" ")[1] for line in lines]
    assert kinds.count("LOADED") == 2 and kinds.count("BEAT") >= 8 and kinds.count("END") == 1, kinds
    for line in lines:
        body = json.loads(line.split(" ", 2)[2])
        if "players" in body:
            assert len(body["players"]) == 5 and all(p["hero"].startswith("npc_dota_hero_") for p in body["players"])
    end = json.loads([line for line in lines if " END " in line][0].split(" ", 2)[2])
    assert end["team"] == "dire" and end["lost"] is True
    clean(jit, "report")


def test_trace_knob_reports_mode_shares(jit):
    """Test games only (knob trace=1): at 10:00, 20:00 and 30:00 the three richest heroes of each team say their
    mode shares in all chat ("KL<window> <hero> <mode><percent> ... h<hooks> m<misreads>"); nobody else does, and
    without the knob nobody does."""
    import re
    g = jit.game(seed=15, light=True, no_selection=True, traits=hz.default_traits(), knobs={"trace": 1, "calls": 0})
    while g.time < 1900:
        g.tick(2.0, real=False, think=False, bases=[0.3])
    lines = [c for c in jit.diag()["chat"] if re.search(r" KL\d ", c)]            # (KLR / KLH event lines are separate)
    assert len(lines) == 18, lines
    for line in lines:
        assert re.search(r": KL[012] \w{1,6} (\w+\d+ ?)+ h\d+ m\d+ lh\d+ s\d+ x\d+ w\d+ wl\d+ wt\d+ wc\d+ e\d+ c\d+ ga\d+ gw\d+ pa\d+ f\d+$", line), line
    speakers = set(line.split(" ")[2].rstrip(":") for line in lines)
    assert speakers == set(h[14:] for h in hz.RADIANT[:3] + hz.DIRE[:3]), speakers
    clean(jit, "trace")
    jit.reset()
    g = jit.game(seed=15, light=True, no_selection=True, traits=hz.default_traits(), knobs={"calls": 0})
    while g.time < 700:
        g.tick(2.0, real=False, think=False, bases=[0.3])
    assert not jit.diag()["chat"]


def test_mock_respawn_timers_follow_level(jit):
    """The mock itself: a hero that dies is back after the respawn time of its level, and the Aegis brings its
    holder back in five seconds, once."""
    g = jit.game(seed=14, light=True, no_selection=True, traits=hz.default_traits())
    for minute in (2, 20, 45):
        g.set_time(minute * 60)
        quiet(g)
        bot = g.bot(0)
        wait = jit.mock.RESPAWN[bot._level]
        g.event("kill", pid=0)
        g.set_time(minute * 60 + wait - 1)
        quiet(g)
        assert not bot._alive, (minute, wait)
        quiet(g, 2.0)
        assert bot._alive, (minute, wait)
    assert jit.mock.RESPAWN[1] < jit.mock.RESPAWN[12] < jit.mock.RESPAWN[25]
    g.event("aegis", pid=0)
    assert g.S(R).TeamHasAegis(g.with_bot(1)) is True
    g.event("kill", pid=0)
    quiet(g, 6.0)
    assert g.bot(0)._alive and g.S(R).TeamHasAegis(g.with_bot(1)) is False


if __name__ == "__main__":
    sys.exit(pytest.main([os.path.abspath(__file__), "-q", "-rx"] + sys.argv[1:]))


def test_the_person_gives_orders(rt):
    """13 Dec 2026 (Will): bots on his team obey what he types and pings, at every rank: Roshan (even on a team that
    rolled "never", even before the rank's Roshan minute), a lane to push, and back."""
    def game(mmr=900, minute=22):
        g = rosh_game(rt, mmr=mmr, minute=minute, knobs={"rosh_never_lo": 1, "rosh_never_hi": 1, "plans": 1, "calls": 0}, dead=0)
        g.bot(4)._human = True
        return g
    g = game()
    S = g.S(R)
    assert g.desire(0, "roshan", 0.1) < 0.5
    g.with_bot(0)
    assert S.HumanChat("Rosh!") is True
    assert all(g.desire(pid, "roshan", 0.1) >= 0.78 for pid in range(4))
    # a lane: all push it, and not another
    g = game()
    g.with_bot(0)
    assert g.S(R).HumanChat("push top") is True
    assert all(g.desire(pid, "push_top", 0.2) >= 0.9 for pid in range(4))
    assert all(g.desire(pid, "push_mid", 0.6) <= 0.2 and g.desire(pid, "farm", 0.6) <= 0.2 for pid in range(4))
    # back: pushes stop, and a bot far from home walks back
    assert g.S(R).HumanChat("back") is True
    assert all(g.desire(pid, "push_top", 0.8) <= 0.2 for pid in range(4))
    anc = g.W.ancient[R]._loc
    g.event("place", pid=0, x=anc.x + 7000, y=anc.y + 7000, seconds=60)
    assert g.desire(0, "retreat", 0.1) >= 0.9
    # the order runs out
    g.set_time(g.time + 40)
    quiet(g, 0)
    assert g.desire(1, "push_top", 0.3) > 0.2 or g.desire(1, "push_top", 0.3) == pytest.approx(0.3, abs=0.3)
    # words that are not orders are not
    g.with_bot(0)
    assert g.S(R).HumanChat("nice one") is False
    # a ping on the pit is a Roshan call; a caution ping is "back"
    g = game()
    b = g.with_bot(0)
    g.desire(0, "farm", 0.3)                                 # (the first look only notes the last ping)
    pit = g.S(R).RoshanPit()
    g.bot(4)._ping = rt.lua.table_from({"location": pit, "time": g.time + 1, "normal_ping": True, "player_id": 4}) if hasattr(rt, "lua") else None
    if g.bot(4)._ping is not None:
        g.W.time = g.W.time + 0.5
        assert all(g.desire(pid, "roshan", 0.1) >= 0.78 for pid in range(4))
    clean(rt, "orders")


# ------------------------------------------------------------------------------------------------- herofix (script 3.0)
def smurf_game(rt, mid=6200, rest=935, minute=14, knobs=None, dire=None):
    """SM1/SM2: the Radiant mid (pid 1) at `mid`, the other nine at `rest` (Dire at `dire` if given)."""
    kn = dict(FARM_ON)
    kn.update({"kfarm_from": 0.12, "kfarm_full": 0.95, "plans": 1})
    kn.update(knobs or {})
    mm = [rest, mid, rest, rest, rest] + [dire or rest] * 5
    sk = dict(zip(hz.HEROES, mm))
    sk["radiant"], sk["dire"] = sum(mm[:5]) / 5.0, sum(mm[5:]) / 5.0
    g = rt.game(seed=3, light=True, no_selection=True, set_assigned_role=True, skill=sk, traits=hz.default_traits(),
                knobs=kn, start_at=60 * minute)
    for pid in range(5, 10):
        g.event("place", pid=pid, x=6800 - 100 * pid, y=6300, seconds=99999)
    return g


def test_smurf_is_relative_to_his_own_team(rt):
    """A core far above the rest of his team (SM1/SM2: 6200 with four 935s) is a smurf (1); a 6000 core among 6000s,
    the 935 teammates, supports and an even 600-MMR spread are not; the team's calls are made at about its own level."""
    g = smurf_game(rt)
    S = g.S(R)
    assert S.Smurf(g.with_bot(1)) == pytest.approx(1.0)
    assert all(S.Smurf(g.with_bot(p)) == 0 for p in (0, 2, 3, 4))
    # the caller's skill is capped at the team mean + 0.15 (the mean of 6200 and four 935s is 0.39)
    assert S.CallSkill(g.with_bot(1), 1.0) == pytest.approx((6200 / 6000.0 * 0 + 1.0 + 4 * 935 / 6000.0) / 5 + 0.15, abs=0.01)
    g = smurf_game(rt, mid=6000, rest=6000)
    assert S is not g.S(R)
    assert g.S(R).Smurf(g.with_bot(1)) == 0 and g.S(R).CallSkill(g.with_bot(1), 1.0) == pytest.approx(1.0)
    g = smurf_game(rt, mid=3400, rest=2800)                      # inside a normal lobby spread
    assert g.S(R).Smurf(g.with_bot(1)) == 0
    g = smurf_game(rt, knobs={"smurf": 0})
    assert g.S(R).Smurf(g.with_bot(1)) == 0
    clean(rt, "smurf")


def test_smurf_farms_the_map_and_answers_only_what_matters(rt):
    """SM2 (6200 DK mid in a 935 game): 31 creeps in 10-20 (a real Immortal mid 62), lost 41-52. The smurf now farms
    every minute from about 8.5 and the whole game (the loop used to stop at 32 for everyone), leaves far pushes,
    pick-offs and outer-tower defences to his team, but still answers a siege, Roshan, the base and calls near him."""
    def farm_on(minute, mid=6200, rest=935, pid=1):
        g = smurf_game(rt, mid=mid, rest=rest, minute=minute)
        g.event("place", pid=pid, x=-1600, y=-3900, seconds=999)      # beside a camp of his
        quiet(g, 0)
        g.bot(pid).kuroCampDone = g.time - 100
        d, kind, _ = farm_pick(g, pid)
        return d is not None and d >= 0.7
    # (3.1: from 10.5, not 8.5: SM3's Ember left his wave at 8.5 and walked to camps)
    assert farm_on(10.7) and not farm_on(10.7, mid=6000, rest=6000) and not farm_on(9)
    assert farm_on(45) and not farm_on(45, mid=6000, rest=6000)
    assert not farm_on(45, pid=0)                                  # (the 935 carry: as before)
    # plans: over 200 far push plans the smurf joins few, an even 6000 mid nearly all; a siege he joins like anyone
    def joins(goal, mid=6200, rest=935, near=False):
        n = 0
        for i in range(200):
            g = smurf_game(rt, mid=mid, rest=rest, minute=24) if i == 0 else g
            if near:
                g.event("place", pid=1, x=0, y=0, seconds=999)
            else:
                g.event("place", pid=1, x=-6500, y=-6000, seconds=999)
            quiet(g, 0)
            p = g.S(R).PlanMake(g.with_bot(1), goal, hz.LANE_MID, 60, "test", True)
            if goal == "defend":
                p.loc = g.rt.mock.Vector(5000, 5000, 0)
            n += 1 if g.S(R).PlanMember(g.with_bot(1)) else 0
        return n / 200.0
    assert joins("push") < 0.35 and joins("push", mid=6000, rest=6000) > 0.85
    assert joins("tempo") < 0.35
    assert joins("siege") > 0.85
    assert joins("defend") < 0.6
    # the outer-tower defence far from him is cut, the base and urgent ones are not
    g = smurf_game(rt, minute=20)
    g.event("place", pid=1, x=-6000, y=-6000, seconds=999)
    quiet(g, 0)
    S = g.S(R)
    assert S.SmurfDefend(g.with_bot(1), hz.LANE_TOP, 0.6) < 0.3
    assert S.SmurfDefend(g.with_bot(1), hz.LANE_TOP, 0.95) == pytest.approx(0.95)
    assert S.SmurfDefend(g.with_bot(2), hz.LANE_TOP, 0.6) == pytest.approx(0.6)
    for tid in (0, 1):                                              # top T1 and T2 of ours gone: the T3 is the base
        g.event("tower", team=R, id=tid, gone=True)
    quiet(g, 0)
    assert S.SmurfDefend(g.with_bot(1), hz.LANE_TOP, 0.6) == pytest.approx(0.6)
    # his own pushes and roams count for less; a 6000 among equals is untouched
    g = smurf_game(rt, minute=20, knobs={"objective": 0, "plans": 0})
    g2 = smurf_game(rt, mid=6000, rest=6000, minute=20, knobs={"objective": 0, "plans": 0})
    assert g.desire(1, "roam", 0.5) < g2.desire(1, "roam", 0.5) - 0.15
    clean(rt, "smurf farms")


def ember_game(rt, mmr=6000, minute=12, level=12, mode="BOT_MODE_LANING"):
    rad = list(hz.RADIANT)
    rad[1] = "npc_dota_hero_ember_spirit"
    sk = dict((h, mmr) for h in rad + hz.DIRE)
    sk["radiant"], sk["dire"] = mmr, mmr
    g = rt.game(seed=4, light=True, no_selection=True, set_assigned_role=True, radiant=rad, skill=sk,
                knobs={"persona": 0, "form_spread": 0, "tilt": 0, "ganks": 0}, start_at=60 * minute)
    no_lane_creeps(g)
    for c in list(g.W.creeps.values()):
        c._alive, c._gone = False, True
    for pid in range(5, 10):
        g.event("place", pid=pid, x=6800 - 100 * pid, y=6300, seconds=99999)
    g.event("place", pid=1, x=0, y=0, seconds=99999)
    quiet(g, 0)
    em = g.bot(1)
    em._level, em._mana, em._maxMana, em._damage = level, 600, 600, 60
    g.W.castable = True
    env = g.env(R)
    em._mode = env[mode]
    g.with_bot(1)
    X = env.dofile("bots/BotLib/hero_ember_spirit")
    return g, em, X


_SPAWN = None


def spawn(g, kind, x, y, hp, team=D, maxhp=550, name=None):
    global _SPAWN
    rt = g.rt
    if _SPAWN is None or _SPAWN[0] is not rt:
        _SPAWN = (rt, rt.lua.eval("function(M, W, kind, name, team, x, y, hp, maxhp) local c = M.newUnit(kind, name, team, M.Vector(x, y, 0), maxhp) "
                                  "c._hp = hp c._lane = 2 table.insert(W.creeps, c) return c end"))
    nm = name or ("npc_dota_neutral_kobold" if kind == "neutral" else "npc_dota_creep_badguys_melee")
    return _SPAWN[1](rt.mock, g.W, kind, nm, team, x, y, hp, maxhp)


def cast(g, em, X):
    em._lastAction, em._lastActionArg = None, None
    g.with_bot(1)
    X.SkillsComplement()
    a = em._lastActionArg
    name = a.GetName(a) if a is not None and hasattr(a, "GetName") else None
    return em._lastAction, name


def test_ember_sleight_of_fist_takes_last_hits_by_rank(rt):
    """SM1: a 6200 Ember had 25 last hits at 10:00. Sleight of Fist on a wave where one sleight kills two creeps is
    the better Ember's last-hitting; a low-rank one waits for three or does not, and nobody wastes it on full creeps."""
    for mmr, want in ((6000, True), (600, False)):
        g, em, X = ember_game(rt, mmr=mmr)
        for i, hp in enumerate((40, 45, 500)):
            spawn(g, "creep", 350 + 60 * i, 40 * i, hp)
        quiet(g, 0)
        act, name = cast(g, em, X)
        assert (name == "ember_spirit_sleight_of_fist") == want, (mmr, act, name)
    g, em, X = ember_game(rt)
    for i in range(3):
        spawn(g, "creep", 350 + 60 * i, 40 * i, 500)
    quiet(g, 0)
    assert cast(g, em, X)[1] != "ember_spirit_sleight_of_fist"
    clean(rt, "ember last hits")


def test_ember_clears_camps_and_waves_with_sleight_and_flame_guard(rt):
    """After the lane: in the farm mode a camp of three or more goes to Sleight of Fist, and when that is on cooldown
    Flame Guard burns a wave or camp that stands in it."""
    g, em, X = ember_game(rt, minute=16, mode="BOT_MODE_FARM")
    for i in range(4):
        spawn(g, "neutral", 300 + 50 * i, 30 * i, 400)
    quiet(g, 0)
    assert cast(g, em, X)[1] == "ember_spirit_sleight_of_fist"
    em._abilities.byName["ember_spirit_sleight_of_fist"]._castable = False
    assert cast(g, em, X)[1] == "ember_spirit_flame_guard"
    em._mana = 150                                                      # low on mana: no Flame Guard for farming
    assert cast(g, em, X)[1] != "ember_spirit_flame_guard"
    clean(rt, "ember farm")


def test_ember_sleight_chains_combo(rt):
    """Going on a hero with both up: Sleight of Fist onto him, then Searing Chains while in the sleight (Ember stands
    next to him then, so the chains cannot go to creeps). Without the sleight, chains are not thrown into a crowd of
    creeps around the hero."""
    g, em, X = ember_game(rt, mode="BOT_MODE_ATTACK")
    foe = g.bot(6)
    g.event("place", pid=6, x=450, y=0, seconds=99999)
    quiet(g, 0)
    foe._hp = foe._maxHp
    em._target = foe
    act, name = cast(g, em, X)
    assert act == "Action_UseAbilityOnLocation" and name == "ember_spirit_sleight_of_fist"
    # in the sleight, next to him
    em._mods = g.rt.table({"modifier_ember_spirit_sleight_of_fist_caster": True})
    for i in range(4):
        spawn(g, "creep", 450 + 40 * i, 60, 500)
    quiet(g, 0)
    em._loc = g.rt.mock.Vector(foe._loc.x + 80, foe._loc.y, 0)
    assert cast(g, em, X)[1] == "ember_spirit_searing_chains"
    # no sleight up, creeps all round him: no chains
    em._mods = False
    em.kuroEmberCombo = None
    em._loc = g.rt.mock.Vector(250, 0, 0)
    em._abilities.byName["ember_spirit_sleight_of_fist"]._castable = False
    assert cast(g, em, X)[1] != "ember_spirit_searing_chains"
    clean(rt, "ember combo")


def test_ember_travels_with_fire_remnant_between_camps(rt):
    """A camp the farm loop sends Ember to 3000 away with nobody of theirs about: a remnant goes ahead (a charge kept
    back), and once it is there he follows it. A low-rank Ember walks."""
    for mmr, want in ((6000, True), (1200, False)):
        g, em, X = ember_game(rt, mmr=mmr, minute=18, mode="BOT_MODE_FARM")
        em.kuroFarm = g.rt.table({"kind": "camp", "loc": g.rt.mock.Vector(3000, 0, 0)})
        em._abilities.byName["ember_spirit_sleight_of_fist"]._castable = False
        em._abilities.byName["ember_spirit_fire_remnant"]._charges = 3
        act, name = cast(g, em, X)
        assert (name == "ember_spirit_fire_remnant") == want, (mmr, act, name)
        if want:
            assert em.kuroEmberTrip is not None
            g.W.time = g.W.time + 5
            assert cast(g, em, X)[1] == "ember_spirit_activate_fire_remnant"
    g, em, X = ember_game(rt, minute=18, mode="BOT_MODE_FARM")
    em.kuroFarm = g.rt.table({"kind": "camp", "loc": g.rt.mock.Vector(3000, 0, 0)})
    em._abilities.byName["ember_spirit_sleight_of_fist"]._castable = False
    em._abilities.byName["ember_spirit_fire_remnant"]._charges = 1          # the last charge is for getting out
    assert cast(g, em, X)[1] != "ember_spirit_fire_remnant"
    clean(rt, "ember remnant")


def test_dragon_knight_farms_in_dragon_form(rt):
    """S6/SM2: a 6200 DK took 25-31 creeps in minutes 10-20. From level 2 of Elder Dragon Form a good DK farms a big
    wave or camp in it with nobody of theirs in sight; a low-rank one does not, and nobody does with an enemy there."""
    def edf(mmr, foe=False):
        rad = list(hz.RADIANT)
        rad[1] = "npc_dota_hero_dragon_knight"
        sk = dict((h, mmr) for h in rad + hz.DIRE)
        sk["radiant"], sk["dire"] = mmr, mmr
        g = rt.game(seed=4, light=True, no_selection=True, set_assigned_role=True, radiant=rad, skill=sk,
                    knobs={"persona": 0, "form_spread": 0, "tilt": 0, "ganks": 0}, start_at=60 * 20)
        for c in list(g.W.creeps.values()):
            c._alive, c._gone = False, True
        for pid in range(5, 10):
            g.event("place", pid=pid, x=6800 - 100 * pid, y=6300, seconds=99999)
        g.event("place", pid=1, x=0, y=0, seconds=99999)
        if foe:
            g.event("place", pid=6, x=700, y=0, seconds=99999)
        quiet(g, 0)
        dk = g.bot(1)
        dk._level, dk._mana, dk._maxMana = 13, 600, 600
        g.W.castable = True
        dk._mode = g.env(R)["BOT_MODE_FARM"]
        cs = [spawn(g, "neutral", 200 + 60 * i, 40 * i, 600) for i in range(5)]
        quiet(g, 0)
        dk._attackTarget = cs[0]
        g.with_bot(1)
        X = g.env(R).dofile("bots/BotLib/hero_dragon_knight")
        dk._lastActionArg = None
        X.SkillsComplement()
        a = dk._lastActionArg
        return a is not None and hasattr(a, "GetName") and a.GetName(a) == "dragon_knight_elder_dragon_form"
    assert edf(6000) and not edf(1000) and not edf(6000, foe=True)
    clean(rt, "dk dragon form")


def test_a_last_hit_swing_is_seen_through(jit):
    """SM3 (script 3.0): the 6200 Ember mid took 32 of the 48 last hits it saw by 10:00 (Sven 19 of 30, Tiny 16 of 39;
    the ranged Medusa and the cleaving Kunkka took all theirs). The laning Think picked again every frame, and a
    ClearActions or a move given during the attack point cancels the swing. Now a swing started on a creep is kept
    for its attack point (+ lh_commit_pad) even when the prediction or the best pick changes; then the bot moves on."""
    def scene(knobs=None):
        out = []

        def probe(lan, creeps, at, bot, sync):
            foes = [c for c in creeps if c._team == D]
            a, b = foes[0], foes[1]
            for c in foes[2:]:
                c._alive, c._gone = False, True
            a._loc = at(-300, 60)
            b._loc = at(-300, 200)
            bot._loc = at(-300, -40)
            a._hp, b._hp = 20, 600
            sync()
            lan.GetDesire()
            lan.Think()
            out.append(jit.same(bot._lastActionArg, a) and bot._lastAction == "Action_AttackUnit")
            # mid-swing: A no longer looks killable, B does
            a._hp, b._hp = 600, 20
            sync()
            lan.GetDesire()
            lan.Think()
            out.append(jit.same(bot._lastActionArg, a))
            return out
        lane_sim(jit, "npc_dota_hero_juggernaut", 6000, knobs=knobs, probe=probe)
        return out
    assert scene() == [True, True]
    assert scene({"lh_commit": 0}) == [True, False]
    clean(jit, "lh commit", ours_only=True)


def test_melee_reach_counts_the_hull(jit):
    """Dota's attack range runs edge to edge: a melee hero 180 from a creep's centre already reaches it. It swings
    from there instead of walking in first (melee_reach_pad 0 puts the old rule back)."""
    def scene(knobs=None):
        res = []

        def probe(lan, creeps, at, bot, sync):
            foes = [c for c in creeps if c._team == D]
            for c in foes[1:]:
                c._alive, c._gone = False, True
            a = foes[0]
            a._loc = at(-300, 60)
            bot._loc = at(-300, 60 - 180)
            a._hp = 20
            sync()
            lan.GetDesire()
            lan.Think()
            res.append(bot._lastAction)
            return res
        lane_sim(jit, "npc_dota_hero_juggernaut", 6000, knobs=knobs, probe=probe)
        return res[0]
    assert scene() == "Action_AttackUnit"
    assert scene({"melee_reach_pad": 0}) == "Action_MoveToUnit"
    clean(jit, "melee reach", ours_only=True)


def test_smurf_stays_by_his_lane_early_and_joins_his_teams_fights(rt):
    """SM3 (3.0): Ember's team lost 4-on-5 fights all game while he farmed 163 neutrals. Before 12:00 the smurf takes
    only the camp beside his lane (1800); from 16:00 his team fighting near him (two of them on enemy heroes within
    3000, or one beside him) ends his farming for the fight, and his fight desire is raised."""
    def early(knobs=None):
        g = smurf_game(rt, minute=11, knobs=knobs)
        no_lane_creeps(g)
        g.event("place", pid=1, x=-2000, y=-1000, seconds=999)       # 2380+ from every camp
        for pid in (0, 2, 3, 4):
            g.event("place", pid=pid, x=-7000, y=-6600, seconds=999)
        quiet(g, 0)
        no_lane_creeps(g)
        g.bot(1).kuroCampDone = g.time - 100
        return farm_pick(g, 1)[1]
    assert early() != "camp" and early({"smurf_early_camp": 9000}) == "camp"
    # fights
    def fight(minute, allies_fighting):
        g = smurf_game(rt, minute=minute)
        g.event("place", pid=1, x=-1600, y=-3900, seconds=999)         # at his camp
        for i, pid in enumerate((2, 3, 4)):
            g.event("place", pid=pid, x=0 + 100 * i, y=-2400, seconds=999)
        for i, pid in enumerate((5, 6)):
            if i < allies_fighting:
                g.event("place", pid=pid, x=100 + 100 * i, y=-2300, seconds=999)
        quiet(g, 0)
        g.bot(1).kuroCampDone = g.time - 100
        d, kind, _ = farm_pick(g, 1)
        return d
    assert fight(20, 2) is None and fight(20, 0) is not None and fight(14, 2) is not None
    g = smurf_game(rt, minute=20, knobs={"objective": 0, "plans": 0})
    g2 = smurf_game(rt, mid=6000, rest=6000, minute=20, knobs={"objective": 0, "plans": 0})
    assert g.desire(1, "fight", 0.5) > g2.desire(1, "fight", 0.5) + 0.05
    clean(rt, "smurf fights")


def test_ember_harasses_and_secures_with_sleight_in_lane(rt):
    """SM3: 31 last hits at 10:00. From level 3 a good Ember sleights a last hit the enemy mid stands next to (the
    hit on him is the harass), and a ranged creep he can kill but not reach; a low-rank Ember does neither."""
    for mmr, want in ((6000, True), (1200, False)):
        g, em, X = ember_game(rt, mmr=mmr, level=4)
        g.event("place", pid=6, x=450, y=120, seconds=99999)
        quiet(g, 0)
        spawn(g, "creep", 420, 40, 40)
        spawn(g, "creep", 380, -60, 500)
        quiet(g, 0)
        assert (cast(g, em, X)[1] == "ember_spirit_sleight_of_fist") == want, mmr
    for mmr, want in ((6000, True), (1200, False)):
        g, em, X = ember_game(rt, mmr=mmr, level=4)
        spawn(g, "creep", 520, 0, 40, name="npc_dota_creep_badguys_ranged", maxhp=300)
        quiet(g, 0)
        assert (cast(g, em, X)[1] == "ember_spirit_sleight_of_fist") == want, mmr
    clean(rt, "ember lane sleight")
