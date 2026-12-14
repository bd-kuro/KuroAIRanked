"""Tests for the Dota foundation. Run from kuroladder_dota:  python -m pytest dota/tests -q   (or python dota/tests/test_dota.py)"""
import json, os, socket, sys, tempfile, time, urllib.request
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from dota import setup, watch, SCRIPT_VERSION


def fake_dota(tmp):
    root = os.path.join(tmp, "dota 2 beta")
    os.makedirs(os.path.join(root, "game", "dota", "cfg"))
    os.makedirs(os.path.join(root, "game", "dota", "scripts", "vscripts", "game"))
    return root


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def test_install_and_lineup():
    with tempfile.TemporaryDirectory() as tmp:
        root = fake_dota(tmp)
        assert setup.find_dota(root) == os.path.normpath(root)
        p = setup.paths(root)
        os.makedirs(p["bots"]); open(os.path.join(p["bots"], "someone_elses.lua"), "w").write("x")
        r = setup.install_script(p)
        assert r["changed"] and r["backup"] and os.path.isfile(os.path.join(r["backup"], "someone_elses.lua"))
        assert setup.installed_version(p) == SCRIPT_VERSION
        assert os.path.isfile(os.path.join(p["bots"], "kuro", "report.lua"))
        assert os.path.isfile(os.path.join(p["bots"], "team_desires.lua"))
        assert not setup.install_script(p)["changed"]
        gp = setup.write_gsi_config(p, 47816, "abc")
        assert '"uri"\t"http://127.0.0.1:47816/"' in open(gp).read()
        open(p["autoexec"], "w").write("bind f1 foo")
        assert setup.ensure_autoexec(p) and not setup.ensure_autoexec(p)
        t = open(p["autoexec"]).read()
        assert t.startswith("bind f1 foo") and t.count(setup.AUTOEXEC_LINE) == 1
        os.makedirs(os.path.dirname(p["customize"]))
        open(p["customize"], "w").write("-- user file")
        setup.write_lineup(p, "L-42", ["Vex'ra", "Halcyon"], ["Grim\\wald"], ["npc_dota_hero_sven"], None)
        assert os.path.isfile(p["customize"] + ".user_backup")
        src = open(p["customize"], encoding="utf-8").read()
        from lupa import lua51
        lua = lua51.LuaRuntime()
        c = lua.execute(src)
        assert c.KuroLineupId == "L-42" and c.Radiant_Names[1] == "Vex'ra" and c.Dire_Names[1] == "Grim\\wald"
        assert c.Allow_AI_GPT_Response is False and c.Radiant_Heros[1] == "npc_dota_hero_sven" and c.Dire_Heros[1] == "Random"
        assert c.Ban[1] is None                # (the engine plays the heroes the old base could not: setup.BLOCKED_HEROES is empty)


def test_lineup_seats():
    """Rating and leanings by team and role go into the lineup file (the bot script reads them before the by-hero
    tables), and ladder.lineup_seats builds them from a found match."""
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
    from kuroladder.dota import ladder
    team = [dict(id=11, name="a", mmr=3000, skill=3100, role=1, hero="npc_dota_hero_sven", habit="plays safe to a fault"),
            dict(id=12, name="b", mmr=2900, role=3, hero="npc_dota_hero_axe", habit=None),
            dict(id=13, name="c", mmr=2800, role=4, hero="npc_dota_hero_lion", habit=None),
            dict(id=14, name="d", mmr=2700, role=5, hero="npc_dota_hero_lich", habit=None)]
    enemy = [dict(id=20 + r, name="e%d" % r, mmr=2000 + r, skill=2500 + r, role=r, hero="h%d" % r, habit=None) for r in range(1, 6)]
    seats = ladder.lineup_seats(dict(team=team, enemy=enemy, my_role=2))
    assert sorted(seats["radiant"]) == [1, 3, 4, 5] and sorted(seats["dire"]) == [1, 2, 3, 4, 5]
    assert seats["radiant"][1]["mmr"] == 3100 and seats["radiant"][3]["mmr"] == 2900 and seats["dire"][4]["mmr"] == 2504
    assert seats["radiant"][1]["aggr"] == 0.05                                    # the habit
    assert seats["radiant"][3] == dict(ladder.bot_traits(12, None, 2900), mmr=2900)     # the same leanings as the by-hero table (teamplay grows with skill)
    src = setup.render_lineup("L-7", ["a"], ["b"], seats=seats, skill={"radiant": 2900, "dire": 2500})
    from lupa import lua51
    c = lua51.LuaRuntime().execute(src)
    assert c.KuroSeats.radiant[1].mmr == 3100 and abs(c.KuroSeats.radiant[1].aggr - 0.05) < 1e-9
    assert c.KuroSeats.radiant[2] is None and c.KuroSeats.dire[5].mmr == 2505
    assert set(c.KuroSeats.dire[2].keys()) == {"mmr", "aggr", "greed", "aware", "team"}
    # two bots written for one role, or none: nobody is dropped and the person's role stays free
    odd = ladder.lineup_seats(dict(team=[dict(team[0]), dict(team[1], role=1), dict(team[2], role=None)], enemy=[], my_role=2))
    assert sorted(odd["radiant"]) == [1, 3, 4]


def test_report_lua_prints_lineup():
    from lupa import lua51
    lua = lua51.LuaRuntime()
    out = []
    lua.globals().print = lambda s: out.append(s)
    lua.execute('''
    TEAM_RADIANT=2 TEAM_DIRE=3 GAME_STATE_POST_GAME=6
    package.preload["game/Customize/general"] = function() return {Dire_Names={"A","B"}, KuroLineupId="L-7"} end
    function GetTeam() return 3 end
    function GetTeamPlayers() return {5} end
    function GetTeamMember(i) return nil end
    function GetSelectedHeroName() return "npc_dota_hero_lich" end
    function IsPlayerBot() return true end
    function GetHeroKills() return 2 end GetHeroDeaths=GetHeroKills GetHeroAssists=GetHeroKills
    function GetGameMode() return 1 end
    gt=-30 function DotaTime() return gt end
    function GetGameState() return 5 end
    hp=100 function GetAncient() return {GetHealth=function() return hp end} end
    ''')
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    R = lua.execute(open(os.path.join(here, "overlay", "bots", "kuro", "report.lua")).read())
    R.Think(); lua.execute("gt=900 hp=0"); R.Think(); R.Think()
    kinds = [s.split(" ")[1] for s in out]
    assert kinds == ["LOADED", "BEAT", "END"], kinds
    loaded = json.loads(out[0].split(" ", 2)[2])
    assert loaded["lineup_id"] == "L-7" and loaded["team"] == "dire" and loaded["v"] == SCRIPT_VERSION
    end = json.loads(out[2].split(" ", 2)[2])
    assert end["lost"] is True and end["players"][0]["hero"] == "npc_dota_hero_lich"


def gsi_post(port, d):
    req = urllib.request.Request("http://127.0.0.1:%d/" % port, data=json.dumps(d).encode(), method="POST")
    urllib.request.urlopen(req, timeout=5).read()


def fake_reader(radiant_win, heroes_r, heroes_d):
    def read(path):
        pl = [dict(hero=h, team="radiant", k=1, lh=10) for h in heroes_r] + [dict(hero=h, team="dire", k=2, lh=20) for h in heroes_d]
        return dict(finished=radiant_win is not None, radiant_win=radiant_win, duration_s=1800, players=pl)
    return read


R5 = ["npc_dota_hero_ursa", "npc_dota_hero_dragon_knight", "npc_dota_hero_beastmaster", "npc_dota_hero_warlock", "npc_dota_hero_bane"]
D5 = ["npc_dota_hero_skeleton_king", "npc_dota_hero_venomancer", "npc_dota_hero_viper", "npc_dota_hero_mirana", "npc_dota_hero_crystal_maiden"]


def run_match(radiant_win, gsi_win=None, expected=None, heroes=(R5, D5), log_lines=(), token="tok"):
    tmp = tempfile.mkdtemp()
    rdir = os.path.join(tmp, "replays"); os.makedirs(rdir)
    old = os.path.join(rdir, "auto-old.dem"); open(old, "wb").write(b"x" * 10); os.utime(old, (1, 1))
    logp = os.path.join(tmp, "console.log"); open(logp, "w").write('[KUROLADDER] END {"team":"radiant","lost":true}\n')
    port = free_port()
    g = watch.GsiServer(port, token).start()
    try:
        m = watch.Match("L-1", "radiant", rdir, started_after=100.0, expected_heroes=expected or {"dire": D5[:4]},
                        gsi=g, log=watch.LogTail(logp), reader=fake_reader(radiant_win, *heroes))
        assert m.step(1000.0) == "waiting"
        dem = os.path.join(rdir, "auto-new.dem"); open(dem, "wb").write(b"y" * 100)
        assert m.step(1001.0) == "running"
        with open(logp, "a") as f:
            for l in log_lines:
                f.write("[VScript] " + l + "\n")
        if gsi_win:
            gsi_post(port, {"auth": {"token": token}, "map": {"game_state": "DOTA_GAMERULES_STATE_POST_GAME", "win_team": gsi_win}})
            gsi_post(port, {"auth": {"token": "wrong"}, "map": {"win_team": "nonsense"}})
        for k in range(1, 12):
            if m.step(1001.0 + k * 30) in ("done", "void", "abandoned"):
                break
        return m
    finally:
        g.stop()


def test_match_replay_only():
    m = run_match(True)
    assert m.status == "done" and m.winner == "radiant" and m.result()["won"] is True, (m.status, m.reason)


def test_match_agree_with_live_stats():
    m = run_match(False, gsi_win="dire")
    assert m.status == "done" and m.winner == "dire" and m.result()["won"] is False


def test_match_disagree_voids():
    m = run_match(True, gsi_win="dire")
    assert m.status == "void" and "disagree" in m.reason


def test_console_disagree_voids():
    m = run_match(True, log_lines=['[KUROLADDER] END {"team":"radiant","lost":true}'])
    assert m.status == "void" and "console" in m.reason


def test_wrong_bots_void():
    m = run_match(True, heroes=(R5, ["npc_dota_hero_axe"] * 5))
    assert m.status == "void" and "Wrong bots" in m.reason


def test_one_swapped_hero_is_fine():
    m = run_match(True, heroes=(R5, ["npc_dota_hero_axe"] + D5[1:]))
    assert m.status == "done", (m.status, m.reason)


def test_abandoned():
    m = run_match(None)
    assert m.status == "abandoned", (m.status, m.reason)


if __name__ == "__main__":
    n = 0
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f(); n += 1; print("ok", k)
    print(n, "tests passed")


def test_teamplay_grows_with_skill():
    """Teamplay and awareness lean up with a bot's hidden skill (not its MMR); habits still win; values stay in 0..1."""
    from kuroladder.dota.ladder import bot_traits
    lo = [bot_traits(i, None, 300)["team"] for i in range(1, 400)]
    hi = [bot_traits(i, None, 6000)["team"] for i in range(1, 400)]
    assert sum(hi) / len(hi) - sum(lo) / len(lo) > 0.2
    assert min(hi) < 0.5                                    # some top players still play alone
    assert all(0 <= v <= 1 for t in (bot_traits(i, None, s) for i in range(1, 200) for s in (0, 9000)) for v in t.values())
    assert bot_traits(7, "splits a lane and never groups", 6000)["team"] == 0.05
    assert bot_traits(7, None) == bot_traits(7, None)       # no skill given: the old leanings, unchanged


def test_reference_has_every_medal_and_feeds_learn_and_tune():
    """reference.json (dota-laning, 487 clean ranked 7.42 games, 12 Dec 2026): eight medals with Legend, the same
    17 keys per position as before; learn.benchmarks shows all eight; tune holds band 4 against Legend and Ancient
    and finds a target for every band, role and key it uses."""
    from dota import learn, tune
    ref = json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "reference.json"), encoding="utf-8"))
    medals = ["herald", "guardian", "crusader", "archon", "legend", "ancient", "divine", "immortal"]
    assert sorted(ref["medals"]) == sorted(medals)
    keys = set(ref["medals"]["archon"]["pos"]["1"])
    assert {"lh10", "gpm", "lane_per_min", "neutral_per_min", "d_per10", "k", "a"} <= keys
    for m in medals:
        assert sorted(ref["medals"][m]["pos"]) == ["1", "2", "3", "4", "5"], m
        for r in "12345":
            assert set(ref["medals"][m]["pos"][r]) == keys, (m, r)
    for role in range(1, 6):
        rows = learn.benchmarks(role)
        assert [x["medal"] for x in rows] == medals
    assert tune.BAND_MEDALS[4] == ("legend", "ancient")
    for b in range(tune.BANDS):
        for role in range(1, 6):
            for key in ("lh10", "lane_per_min", "neutral_per_min"):
                assert tune._target(b, role, key) is not None, (b, role, key)
    # the rank signal is in it: a pos 1 at Immortal last hits more at 10:00 than one at Herald
    assert tune._target(6, 1, "lh10") > tune._target(0, 1, "lh10") + 10



def test_hard_reset_once(tmp_path):
    from kuroladder.dota import ladder as L
    db = tmp_path / "dota.db"
    db.write_text("old")
    L._hard_reset(str(db))
    assert not db.exists() and (tmp_path / ("dota_before_reset_%d.db" % L.RESET_EPOCH)).read_text() == "old"
    db.write_text("new")
    L._hard_reset(str(db))          # already done: the new save stays
    assert db.read_text() == "new"


def test_hard_reset_keeps_who_you_are(tmp_path, monkeypatch):
    monkeypatch.setenv("KL_DATA", str(tmp_path))
    monkeypatch.setenv("KL_NO_WORLD", "1")
    from kuroladder.dota import ladder as L
    a = L.DotaLadder()
    a.onboard("Kuro", "some")
    a.set_role(1)
    a.set_kv("gsi_token", "tok123")
    a.db.close() if hasattr(a.db, "close") else None
    monkeypatch.setattr(L, "RESET_EPOCH", L.RESET_EPOCH + 1)
    b = L.DotaLadder()
    p = b.player()
    assert p["name"] == "Kuro" and p["role"] == 1 and p["placements_left"] == L.PLACEMENTS and p["mmr"] == L.START["some"], p
    assert b.kv("gsi_token") == "tok123" and b.profile_view()["onboarded"]


def test_gg_concedes_for_the_human_only(tmp_path):
    from kuroladder.dota import watch
    log = tmp_path / "console.log"
    log.write_text("")
    t = watch.LogTail(str(log))
    m = watch.Match("KL-1", human_team="radiant", log=t)
    with open(log, "a") as f:
        f.write('[KUROLADDER] LOADED {"team":"radiant","lineup_id":"KL-1"}\n')
        f.write('[KUROLADDER] GG {"team":"dire","pid":7}\n')        # not your team: nothing
    assert m.step(now=100) == "waiting"
    with open(log, "a") as f:
        f.write('[KUROLADDER] GG {"team":"radiant","pid":0}\n')
    assert m.step(now=101) == "done"
    r = m.result()
    assert r["won"] is False and r["winner"] == "dire" and "gg" in r["reason"]
