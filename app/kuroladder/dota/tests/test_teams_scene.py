"""The Dota teams' scene (dota/teams.py, 13 Dec 2026): league weeks, roster moves, disbandings and new teams, the
transfer window at an act's end, and tryouts for you. Same fake clock as test_teams.py; the solo bots' MMRs are spread
out first (the teams' clock alone does not move them)."""
import json
import random
import time
from collections import Counter

import pytest

from test_teams import Clock, make, run_to, tiers, utc      # noqa: F401  (also sets KL_DATA / KL_NO_WORLD)
from kuroladder.dota import teams as TM

DAY = 86400


def spread(d, seed=4):
    rng = random.Random(seed)
    for b in d.sim.bots.values():
        b["mmr"] = max(500.0, rng.gauss(3000, 1100))


def rosters(d):
    return {r["id"]: (r["name"], r["tier"], json.loads(r["roster"])) for r in d.db.execute("SELECT id, name, tier, roster FROM teams")}


def no_dupes(d):
    seen = Counter()
    for _, _, ro in rosters(d).values():
        seen.update(i for i in ro if i)
    assert not [k for k, v in seen.items() if v > 1], "a player on two teams"


@pytest.fixture(scope="module")
def world():
    old = time.time
    clock = Clock(utc(2027, 3, 3, 12))
    time.time = clock
    try:
        d = make(opened=clock.t)
        spread(d)
        d.teams.tick(clock.t + 60)
        out = dict(d=d, clock=clock, weeks=[])
        n0 = len(d.kv("team_news") or [])
        # week by week through March, checking each week's roster lines against the rosters right after it
        while clock.t < utc(2027, 3, 31):
            before = rosters(d)
            run_to(d, clock, clock.t + 7 * DAY, step=DAY)
            news = (d.kv("team_news") or [])[n0:]
            n0 = len(d.kv("team_news") or [])
            out["weeks"].append((before, rosters(d), news))
            no_dupes(d)
        run_to(d, clock, utc(2027, 4, 30, 23))
        out["pre_may"] = rosters(d)
        out["chal_order"] = [t["id"] for t in d.teams.league_order(d.teams._tier("chal"))]
        n0 = len(d.kv("team_news") or [])
        run_to(d, clock, utc(2027, 5, 1, 1), step=3600)
        out["may"] = rosters(d)
        out["may_news"] = (d.kv("team_news") or [])[n0:]
        out["count"] = sum(tiers(d).values())
        yield out
    finally:
        time.time = old


def test_weekly_lines_are_true(world):
    d = world["d"]
    bots = d.sim.bots
    kinds = Counter(n["kind"] for _, _, news in world["weeks"] for n in news)
    assert kinds["roster"] >= 3 and kinds["disband"] >= 1 and kinds["new"] == kinds["disband"], kinds
    for before, after, news in world["weeks"]:
        by_name = {v[0]: (k, v) for k, v in after.items()}
        gone_names = {v[0] for k, v in before.items() if k not in after}
        for n in news:
            t = n["text"]
            if n["kind"] == "roster":
                team = t.split(" went ")[0]
                tid, (_, tier, ro) = by_name[team]
                assert tier == "ranked", "only Team Ranked teams change rosters mid-act"
                out_name = t.split(" bench ")[1].split(" (")[0]
                in_name = t.split("; ")[1].split(" (")[0]
                names = [bots[i]["name"] for i in ro if i in bots]
                assert in_name in names and out_name not in names, t
                w, l = (int(x) for x in t.split(" went ")[1].split(" this week")[0].split("–"))
                assert w + l >= TM.BENCH_GAMES and w <= TM.BENCH_RATE * (w + l), t
            elif n["kind"] == "disband":
                assert t.split(" (")[0] in gone_names, t
            elif n["kind"] == "new":
                name = t.split("New team: ")[1].split(" (")[0]
                assert name in by_name and by_name[name][1][1] == "ranked", t
    assert world["count"] == 321, "every team that disbands is replaced by a new one"


def test_league_week_lines(world):
    d = world["d"]
    lines = [n["text"] for n in d.kv("team_news") if n.get("kind") == "league"]
    assert lines and all(" lead on " in x for x in lines)


def test_transfer_window_moves_players_up_one_tier_only(world):
    pre, may, news = world["pre_may"], world["may"], world["may_news"]
    tr = [n["text"] for n in news if n["kind"] == "transfer"]
    assert tr, "the window moves someone"
    assert any(n["kind"] == "window" for n in news)
    bots = world["d"].sim.bots
    name_of = {b["name"]: i for i, b in bots.items()}
    for t in tr:
        buyer = t.split("Transfer window: ")[1].split(" sign ")[0]
        player = name_of[t.split(" sign ")[1].split(" (")[0]]
        seller = t.split(" from ")[1].split("; ")[0]
        b_id = next(k for k, v in may.items() if v[0] == buyer)
        s_id = next(k for k, v in pre.items() if v[0] == seller)
        assert player in may[b_id][2] and player in pre[s_id][2], t
        order = ["ranked", "chal", "pro"]
        # the buyer's tier after the act's moves is exactly one above the seller's before them
        assert order.index(may[b_id][1]) == order.index(pre[s_id][1]) + 1, (t, may[b_id][1], pre[s_id][1])
    assert sum(1 for v in may.values() if v[1] == "pro") == TM.PRO_SIZE


def test_tryout_offer_accept_and_keep():
    old = time.time
    clock = Clock(utc(2027, 3, 3, 12))
    time.time = clock
    try:
        d = make(opened=clock.t)
        spread(d, 9)
        d.onboard("Kuro", "experienced")
        p = d.player()
        p.update(mmr=2600.0, placements_left=0, role=2)
        d.set_kv("player", p)
        d.teams.tick(clock.t + 60)
        run_to(d, clock, utc(2027, 3, 12))
        assert d.teams.signals(clock.t) == [], "nothing to see yet"
        # a real climb (games in the match list) and two team upsets
        for k in range(6):
            d.db.execute("INSERT INTO matches (ts,status,outcome,mmr_before,mmr_after,delta,placement) VALUES (?,?,?,?,?,?,0)",
                         (clock.t - 3600 * (k + 1), "done", "win", 2600 + 60 * k, 2660 + 60 * k, 60))
        p = d.player()
        p["mmr"] = 3000.0
        d.set_kv("player", p)
        d.set_kv("team_me_wins", [[clock.t - DAY, "Some Team", 3500.0, 3200.0], [clock.t - 2 * DAY, "Other Team", 3420.0, 3210.0]])
        sig = {k for k, _ in d.teams.signals(clock.t)}
        assert {"climb", "upsets"} <= sig, sig
        d.set_kv("team_scout_at", 0)
        d.teams._tryouts(clock.t)
        off = d.kv("team_offer")
        assert off, "two signals bring an offer"
        t = d.teams.team(off["id"])
        assert t["tier"] == "ranked" and not t["founded"]
        assert d.sim.bots[t["roster"][1]]["mmr"] < 3000, "their mid is below you"
        assert any(n["kind"] == "tryout" and n["mine"] for n in d.kv("team_news"))
        v = d.teams.view()
        assert v["offer"]["team"] == t["name"]
        json.dumps(v, allow_nan=False)
        d.teams.answer(True)
        m = d.kv("my_team")
        assert m["id"] == t["id"] and m["trial"] and d.teams.team(t["id"])["roster"][1] == 0
        assert d.teams.team(t["id"])["tier"] == "ranked", "a tryout never puts you in a league"
        # five team games, three won: the seat is yours
        m["games"], m["wins"] = m["games"] + 5, m["wins"] + 3
        d.set_kv("my_team", m)
        clock.t += TM.TRYOUT_DAYS * DAY + 60
        d.set_kv("team_scout_at", 0)
        d.teams._tryouts(clock.t)
        m = d.kv("my_team")
        assert m and "trial" not in m and m["id"] == t["id"]
        assert "sign you after the tryout (3–2)" in d.kv("team_news")[-1]["text"]
    finally:
        time.time = old


def test_tryout_decline_and_fail():
    old = time.time
    clock = Clock(utc(2027, 3, 3, 12))
    time.time = clock
    try:
        d = make(opened=clock.t)
        spread(d, 11)
        d.onboard("Kuro", "experienced")
        p = d.player()
        p.update(mmr=3000.0, placements_left=0, role=2)
        d.set_kv("player", p)
        d.teams.tick(clock.t + 60)
        run_to(d, clock, utc(2027, 3, 12))
        for k in range(6):
            d.db.execute("INSERT INTO matches (ts,status,outcome,mmr_before,mmr_after,delta,placement) VALUES (?,?,?,?,?,?,0)",
                         (clock.t - 3600 * (k + 1), "done", "win", 2600, 2660, 60))
        d.set_kv("team_me_snaps", [["2027-03-08", clock.t - 4 * DAY, 2600.0, 0]])
        d.set_kv("team_me_wins", [[clock.t - DAY, "A", 3500.0, 3200.0], [clock.t - DAY, "B", 3500.0, 3200.0]])
        d.set_kv("team_scout_at", 0)
        d.teams._tryouts(clock.t)
        off = d.kv("team_offer")
        assert off
        d.teams.answer(False)
        assert d.kv("team_offer") is None and d.kv("my_team") is None
        d.set_kv("team_scout_at", 0)
        d.teams._tryouts(clock.t + 60)
        assert d.kv("team_offer") is None, "no new offer straight after a no"
        # a week later another team asks; this time you take it and play only two games
        clock.t += TM.DECLINE_DAYS * DAY + 60
        d.set_kv("team_me_snaps", [["x", clock.t - 4 * DAY, 2600.0, 0]])
        d.set_kv("team_me_wins", [[clock.t - DAY, "A", 3500.0, 3200.0], [clock.t - DAY, "B", 3500.0, 3200.0]])
        for k in range(6):
            d.db.execute("INSERT INTO matches (ts,status,outcome,mmr_before,mmr_after,delta,placement) VALUES (?,?,?,?,?,?,0)",
                         (clock.t - 3600 * (k + 1), "done", "win", 2600, 2660, 60))
        d.set_kv("team_scout_at", 0)
        d.teams._tryouts(clock.t)
        off2 = d.kv("team_offer")
        assert off2 and off2["id"] != off["id"], "not the team you turned down"
        d.teams.answer(True)
        m = d.kv("my_team")
        m["games"], m["wins"] = m["games"] + 2, m["wins"] + 2
        d.set_kv("my_team", m)
        clock.t += TM.TRYOUT_DAYS * DAY + 60
        d.set_kv("team_scout_at", 0)
        d.teams._tryouts(clock.t)
        assert d.kv("my_team") is None
        assert "went another way" in d.kv("team_news")[-1]["text"]
        assert 0 not in d.teams.team(off2["id"])["roster"], "your seat went back to a player"
        no_dupes(d)
    finally:
        time.time = old
