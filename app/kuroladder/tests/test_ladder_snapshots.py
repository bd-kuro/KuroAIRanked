"""Generated SC2 ladder snapshots. No filesystem, live service or Qt dependency."""
from random import Random
from threading import RLock
from types import SimpleNamespace

from kuroladder.game import Ladder
from kuroladder.online import MirrorSim


def fixture(cls, n, games, seed, ranked=True):
    r = Random(seed)
    def make(i):
        return dict(id=i, name=f"Name{i}", race=r.choice(("terran", "protoss", "zerg")),
                    s_wins=r.randrange(8), s_losses=r.randrange(5), streak=0, region=r.choice(("NA","EU","KR")),
                    mmr=r.randrange(900,6000), clan=r.choice(("AB", "CD", "")), friend=r.randrange(5)==0,
                    human=i<0, ranked=r.choice((True, False)))
    pop = [make(i) for i in range(-n//4, n-n//4) if i]
    pop += [dict(b, race="random", mmr=b["mmr"]-150) for b in pop if b["human"] and b["ranked"]]
    me = dict(make(0), is_player=True, ranked=ranked, friend=False, onboarded=True, placements_left=2)
    live = [dict(a=i, b=i+1) for i in range(1, 2*games, 2)]
    board = cls.__new__(cls)
    board.sim = sim = MirrorSim.__new__(MirrorSim)
    sim.live = live
    sim.sessions = {}
    sim.gm_cut = lambda: 4700
    rows = sorted([b for b in pop if sim.is_ranked(b)] + ([me] if ranked else []), key=lambda b:-b["mmr"])
    pending = [b for b in pop if not sim.is_ranked(b)]
    sim.standings = lambda p: rows
    sim.unranked = lambda: pending
    board.player_entries = lambda p: []
    board.player_entry = board.player = lambda *args: me
    board.circuit = SimpleNamespace(is_pro=lambda i: i%13==0)
    board.lock = RLock()
    return board


def requests(seed):
    r = Random(seed)
    for league in ("", "friends", "unranked", "masters", "silver"):
        for q in ("", "nAmE", "AB", "missing"):
            yield dict(league=league, region=r.choice(("", "EU", "KR")), q=q,
                       around=bool(r.randrange(2)), page=r.randrange(4), per=r.randrange(1,25))


def test_generated_ladder_filters_and_live_games():
    for seed in range(32):
        board = fixture(Ladder, 72, seed%24, seed, seed%2==0)
        for case in requests(seed):
            page = board.ladder_view(**case)
            assert len(page["rows"]) <= case["per"]
            for row in page["rows"]:
                assert row["in_game"] == bool(row["id"] and board.sim.in_game(row["id"]))
                assert not case["region"] or row["region"] == case["region"]
                q = case["q"].lower()
                assert q in row["name"].lower() or q == row["clan"].lower()
                if case["league"] == "friends":
                    assert row["is_player"] or row["friend"]
                elif case["league"]:
                    assert row["league"] == case["league"]
        board.sim.live = [dict(a=0, b=-1), dict(a=-1,b=1)]
        page = board.ladder_view(q="name", per=200)
        assert all(row["in_game"] == (row["id"] in {-1, 1}) for row in page["rows"])
        board.sim.live = []
        assert not any(row["in_game"] for row in board.ladder_view(q="name", per=200)["rows"])

def test_page_only_materialization_and_exact_league_boundaries(monkeypatch):
    from collections import Counter
    from kuroladder import core

    board = fixture(Ladder, 192, 12, 42)
    rows = board.sim.standings(None)
    for i, b in enumerate(rows[:15]):
        b["mmr"] = core.lines()["lines"][5 - i // 3] + (1 - i % 3) * 0.1
    rows.sort(key=lambda b: -b["mmr"])
    best = {}
    for b in rows:
        if b["id"] < 0:
            best[b["id"]] = max(best.get(b["id"], 0), b["mmr"])
    reference = [board.row(b, i, best.get(b["id"])) for i, b in enumerate(rows, 1)]
    counts = Counter(r["league"] for r in reference)
    calls = []
    original = board.row

    def counted(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(board, "row", counted)
    for league in ["", "grandmaster", *[x[0] for x in core.LEAGUES]]:
        calls.clear()
        page = board.ladder_view(league=league, per=7)
        assert page["rows"] == [r for r in reference if not league or r["league"] == league][:7]
        assert len(calls) == len(page["rows"])
        assert {k: v for k, v in page["counts"].items() if k not in ("friends", "unranked")} == counts
