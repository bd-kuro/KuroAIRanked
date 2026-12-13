"""Team Ranked, Challengers and the Pro League (dota/teams.py). Runs on a fake clock in 2027; only the teams' own
clock is ticked (the solo ladder's bots stay where they are), so a whole season takes a few seconds."""
import calendar, json, os, sqlite3, sys, tempfile, time

import pytest

APP = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
if APP not in sys.path:
    sys.path.insert(0, APP)
os.environ.setdefault("KL_DATA", tempfile.mkdtemp(prefix="klteams_"))
os.environ["KL_NO_WORLD"] = "1"
from kuroladder.dota import ladder as L, teams as TM, setup as S      # noqa: E402

DAY = 86400
_real_time = time.time


def utc(*a):
    return float(calendar.timegm(a + (0,) * (6 - len(a))))


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


def make(path=None, opened=None, clock=None):
    """A Dota save that opened at `opened` (fake time), with no background clock thread."""
    loop = L.DotaLadder._tick_loop
    L.DotaLadder._tick_loop = lambda self: None
    try:
        d = L.DotaLadder(path or os.path.join(tempfile.mkdtemp(prefix="klteams_"), "dota.db"))
    finally:
        L.DotaLadder._tick_loop = loop
    if opened is not None:
        d.set_kv("ladder_start", opened)
        d.set_kv("season_key", time.strftime("%Y-%m", time.gmtime(opened)))
        d.set_kv("season_no", 1)
        d.db.execute("DELETE FROM kv WHERE k='team_clock'")
        d.db.commit()
    return d


def run_to(d, clock, ts, step=DAY):
    while clock.t < ts:
        clock.t = min(ts, clock.t + step)
        d.teams.tick(clock.t)


def tiers(d):
    out = {}
    for r in d.db.execute("SELECT tier, COUNT(*) n FROM teams GROUP BY tier").fetchall():
        out[r["tier"]] = r["n"]
    return out


def ids(d, tier):
    return {r["id"] for r in d.db.execute("SELECT id FROM teams WHERE tier=?", (tier,)).fetchall()}


def eligible(T):
    return [t for t in T.ranked_order() if t["act_games"] >= TM.QUALIFY_GAMES]


@pytest.fixture(scope="module")
def season():
    """One save from 3 March 2027 to 2 June 2027, with snapshots just before and after each act change."""
    old = time.time
    clock = Clock(utc(2027, 3, 3, 12))
    time.time = clock
    try:
        d = make(opened=clock.t)
        T = d.teams
        snap = {}
        d.teams.tick(clock.t + 60)
        snap["first_act"] = T.view()
        run_to(d, clock, utc(2027, 4, 1) - 1)
        snap["march_view"] = T.view()
        snap["march_tiers"] = tiers(d)
        snap["march_top"] = [t["id"] for t in eligible(T)]
        snap["march_short"] = [t["id"] for t in T._tier("ranked") if not T.placed(t) or t["act_games"] < TM.QUALIFY_GAMES]
        run_to(d, clock, utc(2027, 4, 1, 1), step=3600)
        snap["april_tiers"], snap["april_chal"], snap["april_view"] = tiers(d), ids(d, "chal"), T.view()
        snap["april_orgs"] = [t["org"] for t in T._tier("chal")]
        run_to(d, clock, utc(2027, 4, 20))
        snap["april_mid"] = T.view()
        run_to(d, clock, utc(2027, 5, 1) - 1)
        snap["april_chal_order"] = [t["id"] for t in T.league_order(T._tier("chal"))]
        snap["april_top"] = [t["id"] for t in eligible(T)]
        run_to(d, clock, utc(2027, 5, 1, 1), step=3600)
        snap["may_tiers"], snap["may_pro"], snap["may_chal"], snap["may_view"] = tiers(d), ids(d, "pro"), ids(d, "chal"), T.view()
        run_to(d, clock, utc(2027, 6, 1) - 1)
        snap["may_pro_order"] = [t["id"] for t in T.league_order(T._tier("pro"))]
        snap["may_chal_order"] = [t["id"] for t in T.league_order(T._tier("chal"))]
        snap["may_top"] = [t["id"] for t in eligible(T)]
        run_to(d, clock, utc(2027, 6, 1, 1), step=3600)
        snap["june_tiers"], snap["june"] = tiers(d), {t: ids(d, t) for t in ("ranked", "chal", "pro")}
        snap["june_moves"] = d.kv("team_moves")
        snap["champions"] = d.kv("team_champions")
    finally:
        time.time = old
    return d, snap


def test_first_act_has_no_challengers_and_no_pro_league(season):
    d, s = season
    v = s["first_act"]
    assert v["chal"] == [] and v["pro"] == []
    assert not v["formed"]["chal"] and not v["formed"]["pro"]
    assert "end of this act" in v["chal_note"] and "Not formed yet" in v["pro_note"]
    assert v["ranked"]["teams"] >= 300
    json.dumps(v, allow_nan=False)
    # a whole first act of play: still nobody in either league
    assert set(s["march_tiers"]) == {"ranked"}
    assert s["march_view"]["chal"] == [] and s["march_view"]["pro"] == []
    assert s["march_view"]["ranked"]["placed"] >= 300


def test_act_change_forms_challengers_from_top_32(season):
    d, s = season
    assert s["april_tiers"].get("chal") == TM.CHAL_SIZE and not s["april_tiers"].get("pro")
    assert s["april_chal"] == set(s["march_top"][:TM.CHAL_SIZE])
    assert not s["april_chal"] & set(s["march_short"]), "a team without its placements or games this act qualified"
    assert all(s["april_orgs"]), "orgs sign every team that qualifies"
    v = s["april_view"]
    assert v["formed"]["chal"] and v["chal_note"] is None and "end of this act" in v["pro_note"]
    assert any("Challengers has formed" in n["text"] for n in v["news"])
    mid = s["april_mid"]["chal"]
    assert all(r["played"] > 0 for r in mid) and sum(r["pts"] for r in mid) == 3 * sum(r["played"] for r in mid) // 2
    assert all(r["played"] <= 2 * 4 for r in mid), "two league matches a week (four weeks have opened by 20 April)"


def test_next_act_change_forms_pro_league(season):
    d, s = season
    assert s["may_tiers"] == {"ranked": s["may_tiers"]["ranked"], "chal": TM.CHAL_SIZE, "pro": TM.PRO_SIZE}
    assert s["may_pro"] == set(s["april_chal_order"][:TM.PRO_SIZE])
    refill = s["may_chal"] - set(s["april_chal_order"])
    assert set(s["april_chal_order"][TM.PRO_SIZE:]) <= s["may_chal"] and refill == set(s["april_top"][:TM.PRO_SIZE])
    v = s["may_view"]
    assert v["formed"]["pro"] and v["pro_note"] is None and len(v["pro"]) == TM.PRO_SIZE
    assert all(r["pts"] == 0 or r["played"] > 0 for r in v["pro"] + v["chal"])


def test_movers(season):
    d, s = season
    pro, chal, top = s["may_pro_order"], s["may_chal_order"], s["may_top"]
    m = TM.MOVERS
    want_pro = set(pro[:-m]) | set(chal[:m])
    want_chal = set(chal[m:-m]) | set(pro[-m:]) | set(top[:m])
    assert s["june"]["pro"] == want_pro
    assert s["june"]["chal"] == want_chal
    assert set(chal[-m:]) <= s["june"]["ranked"]
    assert s["june_tiers"]["pro"] == TM.PRO_SIZE and s["june_tiers"]["chal"] == TM.CHAL_SIZE
    mv = s["june_moves"]
    assert len(mv["up_pro"]) == len(mv["down_pro"]) == len(mv["up_chal"]) == len(mv["down_chal"]) == m
    assert [c["act"] for c in s["champions"]] == ["2027-04", "2027-05"] and s["champions"][1].get("pro")


def test_short_first_act_waits_a_week():
    old = time.time
    clock = Clock(utc(2027, 3, 27, 12))
    time.time = clock
    try:
        d = make(opened=clock.t)
        d.teams.tick(clock.t + 60)
        assert "next act" in d.teams.view()["chal_note"]
        run_to(d, clock, utc(2027, 4, 1, 2), step=6 * 3600)
        assert set(tiers(d)) == {"ranked"}, "Challengers formed after only a few days of Team Ranked"
        assert "end of this act" in d.teams.view()["chal_note"]
        run_to(d, clock, utc(2027, 5, 1, 2))
        assert tiers(d).get("chal") == TM.CHAL_SIZE and not tiers(d).get("pro")
    finally:
        time.time = old


def _old_save(path):
    """The structure before 13 Dec 2026: twelve orgs with a T1 main roster and a T2 academy, four independent T2
    teams, 80 open teams, 8-week seasons, an offer from your solo rank, and you on an open team."""
    con = sqlite3.connect(path)
    con.executescript("""
        DROP TABLE IF EXISTS teams; DROP TABLE IF EXISTS tmatches;
        CREATE TABLE teams (id INTEGER PRIMARY KEY, name TEXT, tag TEXT, tier TEXT, org TEXT, roster TEXT, rating REAL DEFAULT 1500,
                            wins INTEGER DEFAULT 0, losses INTEGER DEFAULT 0, pts INTEGER DEFAULT 0, played INTEGER DEFAULT 0);
        CREATE TABLE tmatches (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, a INTEGER, b INTEGER, winner INTEGER, tier TEXT, week INTEGER, mine INTEGER DEFAULT 0);
    """)
    rows, tid, bid = [], 1, 1
    for tier, n in (("T1", 12), ("T2", 16), ("open", 80)):
        for k in range(n):
            rows.append((tid, "%s team %d" % (tier, k), "T%d" % tid, tier, "Kestrel" if tier != "open" else "", json.dumps(list(range(bid, bid + 5)))))
            tid, bid = tid + 1, bid + 5
    con.executemany("INSERT INTO teams (id,name,tag,tier,org,roster) VALUES (?,?,?,?,?,?)", rows)
    con.execute("INSERT INTO tmatches (ts,a,b,winner,tier,week) VALUES (1,1,2,1,'T1',0)")
    kv = dict(my_team=dict(id=40, since=1, seat=1, benched=197, games=0, wins=0), team_offers=[dict(id=13, tier="T2", text="trial", until=9e9)],
              team_season=dict(start=0, week=0, no=1), team_champions=[dict(no=1, T1="x")], fixtures=[dict(week=0, opp=41, tier="open", done=False)])
    for k, v in kv.items():
        con.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (k, json.dumps(v)))
    con.execute("DELETE FROM kv WHERE k='teams_version'")
    con.commit()
    con.close()


def test_migrates_an_old_save_once():
    old = time.time
    clock = Clock(utc(2027, 3, 13, 12))
    time.time = clock
    try:
        path = os.path.join(tempfile.mkdtemp(prefix="klteams_"), "dota.db")
        d = make(path, opened=clock.t - 7 * 3600)          # Will's save: reset an hour ago, no games
        d.onboard("Kuro", "some")
        d.db.close()
        _old_save(path)
        d = make(path)
        assert d.kv("teams_version") == TM.VERSION
        assert set(tiers(d)) == {"ranked"} and sum(tiers(d).values()) >= 300
        assert d.kv("my_team") is None and d.kv("team_offers") is None and d.kv("team_season") is None and d.kv("team_champions") is None
        assert d.db.execute("SELECT COUNT(*) FROM tmatches").fetchone()[0] == 0
        cols = [r[1] for r in d.db.execute("PRAGMA table_info(teams)")]
        assert "mmr" in cols and "rating" not in cols
        v = d.teams.view()
        assert v["chal"] == [] and v["pro"] == [] and "end of this act" in v["chal_note"]
        json.dumps(v, allow_nan=False)
        run_to(d, clock, utc(2027, 3, 31, 23))
        assert set(tiers(d)) == {"ranked"}, "a rebuilt save put somebody in a league during the act"
        # the player founds a team; opening the save again must not rebuild anything
        S.find_dota = lambda *_: tempfile.mkdtemp()
        mine = d.teams.found("Kuro Five")["mine"]
        n = d.db.execute("SELECT COUNT(*) FROM teams").fetchone()[0]
        d.db.close()
        d = make(path)
        assert d.teams.mine()["id"] == mine["id"] and d.db.execute("SELECT COUNT(*) FROM teams").fetchone()[0] == n
    finally:
        time.time = old


class _Result:
    reason = ""

    def __init__(self, won):
        self.won = won

    def result(self):
        return dict(status="done", won=self.won, players=[], duration_s=1800)


def test_your_team_plays_team_ranked_and_qualifies():
    old = time.time
    clock = Clock(utc(2027, 3, 3, 12))
    time.time = clock
    try:
        d = make(opened=clock.t)
        S.find_dota = lambda *_: tempfile.mkdtemp()
        d.onboard("Kuro", "some")
        T = d.teams
        T.tick(clock.t + 60)
        v = T.view()
        with pytest.raises(ValueError):
            T.play()
        v = T.found("Kuro Five")
        assert v["mine"]["tier"] == "ranked" and v["mine"]["medal"].startswith("Placing") and sum(1 for p in v["mine"]["players"] if p.get("me")) == 1
        run_to(d, clock, utc(2027, 3, 30, 12))
        mmr = d.player()["mmr"]
        for _ in range(20):                                 # a strong run in team queue near the act's end
            T.play()
            c = d.current
            assert c["tmatch"]["ranked"] and len(c["team"]) == 4
            d._record(c, _Result(True))
            d.current = None
        assert d.player()["mmr"] == mmr, "team games moved solo MMR"
        me = T.team(T.mine()["id"])
        assert me["wins"] == 20 and T.placed(me) and me["act_games"] == 20
        assert T._rank_of(me) <= TM.CHAL_SIZE, "20 straight wins should put a team in the top 32 (rank %s)" % T._rank_of(me)
        run_to(d, clock, utc(2027, 4, 1, 1), step=DAY)
        me = T.team(T.mine()["id"])
        assert me["tier"] == "chal" and me["org"] and me["name"] == "Kuro Five"
        v = T.view()
        assert any(n["mine"] and "qualified for Challengers" in n["text"] for n in v["news"])
        assert v["fixtures"] and len(v["fixtures"]) == 2
        with pytest.raises(ValueError):
            T.play()                                        # league teams play their fixtures, not team queue
        T.play(0)
        d._record(d.current, _Result(True))
        d.current = None
        me = T.team(T.mine()["id"])
        assert me["pts"] == 3 and me["played"] == 1
        other = next(t for t in T._tier("chal") if t["id"] != me["id"])
        with pytest.raises(ValueError):
            T.join(other["id"])                             # nobody just joins a league team
        # the unplayed fixture goes to the stand-in when the week ends
        run_to(d, clock, TM.next_monday(clock.t) + 60, step=DAY)
        assert T.team(me["id"])["played"] == 2
        T.leave()
        assert T.team(me["id"]) and 0 not in T.team(me["id"])["roster"], "a qualified team lives on without you"
    finally:
        time.time = old


def test_startup_is_quick_with_the_full_roster():
    t = _real_time()
    d = make()
    built = _real_time() - t
    assert len(d.sim.bots) == L.ROSTER_SIZE
    assert built < 8, "a new Dota save took %.1fs to open" % built
    t = _real_time()
    d.db.execute("DELETE FROM teams")
    TM.Teams(d)
    made = _real_time() - t
    assert made < 1.5, "making the teams took %.1fs" % made
    n = d.db.execute("SELECT COUNT(*) FROM teams").fetchone()[0]
    assert 300 <= n <= 340
    rosters = [json.loads(r["roster"]) for r in d.db.execute("SELECT roster FROM teams").fetchall()]
    flat = [i for r in rosters for i in r]
    assert len(flat) == len(set(flat)), "a bot is on two teams"
    assert all([d.sim.bots[i]["role"] for i in r] == [1, 2, 3, 4, 5] for r in rosters)
    # opening again is a no-op for the teams, and a 10-day catch-up of Team Ranked stays cheap
    t = _real_time()
    d2 = make(d.path)
    assert _real_time() - t < 8
    c = d2.kv("team_clock")
    t = _real_time()
    d2.teams.tick(_real_time() + 12 * DAY if c is None else c["t"] + 12 * DAY)
    assert _real_time() - t < 3, "ten days of Team Ranked took %.1fs" % (_real_time() - t)
