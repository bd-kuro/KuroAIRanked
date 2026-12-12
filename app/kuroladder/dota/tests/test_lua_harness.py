"""Offline harness for the Dota 2 bot scripts: runs the installed Lua (Open Hyper AI + our overlay + our hooks)
against a mock of the bot API, so Lua errors and broken behaviour show up without starting Dota.

RERUN (one command, from the repository root, about 45 seconds on two cores):

    python3 -m pytest app/kuroladder/dota/tests/test_lua_harness.py -q

    -rx                      also list the known findings (the xfail reasons)
    KL_LUA_FUZZ_GAMES=20     a shorter fuzz run (default 200 games per runtime)
    KL_LUA_FUZZ_DT=30        a finer fuzz clock (default one tick per 90 simulated seconds; 30 takes three times as long)
    KL_LUA_RESULTS=dir       keep the two worker result files (JSON: every error with its traceback) in dir

    PYTHONPATH=app python3 app/kuroladder/dota/tests/lua/harness.py coverage
                             which of our own lines ran in the scripted game plus a short fuzz (about a minute)

Needs: python3, pytest, lupa (with lupa.luajit21 and lupa.lua51). Nothing is installed or downloaded, Dota is not
needed, and nothing outside a temp folder is written.

What it does
  * builds the bots folder exactly as the app installs it (setup.build_pinned) and compiles every .lua file in it
  * loads it per team and per bot the way Dota does (see lua/harness.lua) on top of lua/mock_api.lua
  * plays a scripted 60-minute game with upstream's own code running under our hooks, on LuaJIT 2.1 and Lua 5.1
  * plays 200 random games per runtime at one tick per 90 simulated seconds with only our own code loaded (the fuzz)
  * checks the behaviour our skill layer is meant to have (the scenario tests below)
The two long parts run in two background processes started when the session starts; the tests that need them wait.

KNOWN FINDINGS. These tests state the intended behaviour and are marked xfail(strict) with the reason, so the suite
stays readable and still fails if anything else breaks. When a finding is fixed its test passes, strict xfail turns
that into a failure, and the marker is then removed.
  F1  mode_retreat_generic.lua does not compile once our hook is appended (it ends in `return X`)
  F2  closing out: a farm / ward / Roshan / roam desire of 0.9 or more is left as it is, and outranks the push
  F3  knob persona=0 does not switch off the `team` trait in the objective push
  F4  kuro/report.lua's console lines are swallowed by Open Hyper AI's own print override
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

FUZZ_GAMES = int(os.environ.get("KL_LUA_FUZZ_GAMES", "200"))
FUZZ_DT = int(os.environ.get("KL_LUA_FUZZ_DT", "90"))          # simulated seconds per fuzz tick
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
    plan = {"luajit21": ("12", "1"), "lua51": ("30", "0")}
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
    g.tick(dt, real=False, think=False, modules=False)


def clean(rt, what="", ours_only=False):
    """No Lua error reached the harness, no contract was broken, and no error was swallowed inside our own code."""
    d = rt.diag() if hasattr(rt, "diag") else rt
    errors = dict((k, e) for k, e in d["errors"].items() if not ours_only or e.get("ours") or e.get("touches_ours"))
    swallowed = dict((k, e) for k, e in d["swallowed"].items() if (e.get("ours") or e.get("caller_ours")) and not e.get("missing_module"))
    violations = dict((k, e) for k, e in d["violations"].items() if "so was the base" not in k and "[broken lineup file]" not in k)
    assert not errors and not swallowed and not violations, "%s\n%s" % (what, hz.summarize(dict(errors=errors, swallowed=swallowed, violations=violations)))


# ------------------------------------------------------------------------------------------------- the installed files
@pytest.mark.xfail(strict=True, reason="F1: setup.py HOOKS appends the retreat hook after mode_retreat_generic.lua's final "
                                       "`return X` (built file line 783), so the file does not compile: "
                                       "\"mode_retreat_generic.lua:786: '<eof>' expected near 'do'\"")
def test_every_installed_file_compiles(rt):
    assert set(rt.compile_all()) - rt.needs_luajit == set()


def test_only_the_retreat_file_fails_to_compile(rt):
    """Guards the rest of the folder while F1 is open: nothing else may stop compiling. (On plain Lua 5.1 the
    upstream files that use `goto` cannot compile; Dota runs LuaJIT, where they do.)"""
    bad = rt.compile_all()
    assert set(bad) - rt.needs_luajit <= {"bots/mode_retreat_generic.lua"}, bad
    if rt.kind == "luajit21":
        assert set(bad) == {"bots/mode_retreat_generic.lua"}, bad


def test_every_hook_wraps_its_function(jit):
    """Each mode file our installer touches ends up with our wrapper around GetDesire (and Think / the two usage
    functions where it adds those). Run on the repaired copy for the retreat file (see F1)."""
    g = jit.game(seed=2)
    rec = g.g.rec(g.g, 0)
    B = rec[0] if isinstance(rec, tuple) else rec
    for kind in hz.KINDS:
        assert B.probe[kind] is not None, "no hook found around GetDesire for " + kind
        assert B.probe[kind].orig is not None, "the hook around %s wraps nothing" % kind
    for name in ("farm_think", "ability", "item"):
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
    root = hz.planted_copy([
        ("bots/kuro/skill.lua", "local lead = aliveCount(bot:GetTeam()) - aliveCount(GetOpposingTeam())\n\tif M.TeamHasAegis(bot) then lead = lead + 1 end                       --".split("\n")[0],
         "local lead = aliveCount(bot:GetTeam()) - aliveCont(GetOpposingTeam())"),
        ("bots/kuro/farm.lua", "\tif target.kind == \"walk\" then", "\tif target.kind == \"walk\" then bot:Action_MoveToLocatoin(target.loc)"),
        ("bots/kuro/farm.lua", 'return knob("kfarm_desire", 0.7)', 'return knob("kfarm_desire", 1.7)'),
    ])
    try:
        rt = hz.Runtime("luajit21", root=root)
        rt.fuzz(games=12, seed=5)
        d = rt.diag()
    finally:
        shutil.rmtree(root, ignore_errors=True)
    swallowed = [e for e in d["swallowed"].values() if e.get("ours") and "aliveCont" in e["msg"]]
    assert swallowed and swallowed[0]["src"] == "bots/kuro/skill.lua" and swallowed[0]["line"] == 268, d["swallowed"].keys()
    assert any(e["ours"] and e["name"] == "aliveCont" and e["line"] == 268 for e in d["unknown_globals"].values())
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
                 "J.IsInLaningPhase", "GetDesire[laning overlay]", "AbilityUsageThink(real)", "ItemUsageThink(real)"):
        assert c.get(name, 0) == 10 * ticks, (name, c.get(name))
    assert c.get("TeamThink", 0) == 2 * ticks
    assert c.get("F.Think", 0) > 0 and c.get("Think[farm](our routine active)", 0) > 0 and c.get("Think[laning]", 0) > 0
    assert c.get("AbilityUsageThink ran", 0) > 0 and c.get("AbilityUsageThink lapsed", 0) > 0
    picked = workers(kind)["real"]["picked"]
    assert sorted(picked["radiant"]) == sorted(hz.RADIANT) and sorted(picked["dire"]) == sorted(hz.DIRE), picked


@pytest.mark.parametrize("kind", hz.RUNTIMES)
def test_fuzz_no_error(workers, kind):
    """200 games of random events and random lineups (a quarter of them deliberately broken lineup files), one tick
    every 90 simulated seconds, our own code only: no Lua error at all, and none swallowed."""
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
    """Minute `minute`, Radiant's top lane pushed furthest, `down` Dire heroes dead for the next two minutes."""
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


@pytest.mark.xfail(strict=True, reason="F2: kuro/skill.lua:412 only lowers a competing desire when it is below 0.9 "
                                       "(`if d < 0.9 or PUSH_LANE[kind]`), so farm / ward / Roshan / roam at 0.9+ keep "
                                       "their value and tie or outrank the push lane's 0.93 (close_want)")
def test_a_closing_holds_against_urgent_farm_ward_roshan(rt):
    """(a), the part that does not hold: 'farm/ward/roshan desires are at most 0.2' also when upstream asks for them
    at 0.9 or more. In the scripted game upstream's farm desire was 0.9+ in about 3% of calls (see the report)."""
    g = closing_game(rt)
    for base in (0.9, 0.95, 1.0):
        for pid in range(5):
            for kind in ("farm", "ward", "roshan"):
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
    g = traits_game(rt, bold, timid, knobs={"persona": 0})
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


@pytest.mark.xfail(strict=True, reason="F3: kuro/skill.lua:271-276 (objective) reads Persona(bot).team for the 'doing its own "
                                       "thing' roll without asking knob('persona'), so with persona=0 two bots that differ only "
                                       "in the team trait still answer the same push call differently")
def test_e_persona_off_removes_the_team_trait_from_the_push_call(rt):
    """(e), the part that does not hold. Enemy two down in the mid game (closing switched off so the objective rule
    is what answers): with persona=0 a loner (team 0) and a team player (team 1) should want the push the same."""
    g = traits_game(rt, dict(aggr=0.5, greed=0.5, aware=0.5, team=0.0), dict(aggr=0.5, greed=0.5, aware=0.5, team=1.0),
                    knobs={"persona": 0, "closing": 0})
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


# ------------------------------------------------------------------------------------------------- more of our rules
def test_objective_push_after_a_pick(rt):
    """Two enemies dead at minute 12 (before the closing rule's minute 15): a healthy bot's desire for the team's
    lane goes up to at least 0.55, the other lanes are not raised, and a bot under half health does not go."""
    g = traits_game(rt, hz.default_traits()[hz.RADIANT[0]], hz.default_traits()[hz.RADIANT[1]], minute=12, knobs={"solo_share": 0})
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


def test_roshan_rule(rt):
    """After minute 18 with one more hero alive, nobody near and Roshan up, a healthy bot wants Roshan (0.4 .. 0.84
    by skill). Not with an enemy hero close, not while he is dead, not while the team holds the Aegis."""
    def setup(**ev):
        g = rt.game(seed=8, light=True, no_selection=True, skill=hz.default_skill(4800), traits=hz.default_traits(), knobs={"persona": 0})
        g.set_time(19 * 60)
        g.event("dead_for", pid=9, seconds=40)
        quiet(g)
        g.event("alone", pid=0, seconds=60)
        for name, a in ev.items():
            g.event(name, **a)
        return g
    g = setup()
    want = g.desire(0, "roshan", 0.1)
    assert want == pytest.approx(0.4 + 0.44 * 0.8)
    assert setup(foes_near=dict(pid=0, n=1, dist=900, seconds=30)).desire(0, "roshan", 0.1) == pytest.approx(0.1)
    assert setup(roshan_kill=dict()).desire(0, "roshan", 0.1) == pytest.approx(0.1)
    assert setup(aegis=dict(pid=3)).desire(0, "roshan", 0.1) == pytest.approx(0.1)
    assert setup(low_hp=dict(pid=0, frac=0.4, seconds=30)).desire(0, "roshan", 0.1) == pytest.approx(0.1)
    # he is back eleven minutes after he died
    g = setup(roshan_kill=dict())
    g.set_time(19 * 60 + 11 * 60 + 10)
    g.event("dead_for", pid=9, seconds=40)
    quiet(g)
    g.event("alone", pid=0, seconds=60)
    assert g.desire(0, "roshan", 0.1) > 0.4
    clean(rt, "roshan")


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


@pytest.mark.xfail(strict=True, reason="F4: Open Hyper AI replaces print() for the whole team VM (FunLib/aba_global_overrides.lua:74, "
                                       "a no-op unless Utils.DebugMode), so kuro/report.lua's [KUROLADDER] LOADED / BEAT / END "
                                       "lines never reach the console once upstream's files are loaded")
def test_report_lines_reach_the_console(workers):
    lines = workers("luajit21")["real"]["lines"]
    assert any("LOADED" in line for line in lines) and any("BEAT" in line for line in lines), lines[:3]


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
    lines = [c for c in jit.diag()["chat"] if " KL" in c]
    assert len(lines) == 18, lines
    for line in lines:
        assert re.search(r": KL[012] \w{1,6} (\w+\d+ ?)+ h\d+ m\d+$", line), line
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
