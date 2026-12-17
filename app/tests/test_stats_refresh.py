"""Stats refresh reuses historical work but always reads current ratings."""
from types import SimpleNamespace

from kuroladder.core import Store
from kuroladder.game import Ladder


INSERT = """INSERT INTO matches
    (ts,kind,opp_race,my_race,map,outcome,mmr_after,delta,duration,placement,stats,season,rated_race)
    VALUES (?, 'ranked','terran','zerg','Test','win',?,?,720,0,?,'2026-01','zerg')"""


def test_stats_refresh(tmp_path):
    path = str(tmp_path / "history.db")
    store, writer = Store(path), Store(path)
    p = dict(race="zerg", ranked=True, mmr=2200)
    board = SimpleNamespace(store=store, player=lambda: p, online=True)
    try:
        store.run(INSERT, (100, 2200, 23, "{}"))
        first = Ladder.stats(board)
        first["graph"][0]["mmr"] = 0
        first["all"]["wins"] = 0
        store.set("test", True)
        p["mmr"] = 2401
        board._rating_synced = 150
        reads = []
        store.db.set_trace_callback(reads.append)
        fresh = Ladder.stats(board)
        assert not any("FROM matches" in s for s in reads)
        assert fresh["rating_by_race"]["zerg"] == 2401 and fresh["rating_synced"] == 150
        assert fresh["graph"][0]["mmr"] == 2200 and fresh["all"]["wins"] == 1
        store.run("UPDATE matches SET mmr_after=2201")
        assert Ladder.stats(board)["graph"][0]["mmr"] == 2201
        store.run(INSERT, (101, 2300, 99, "{}"))
        assert len(Ladder.stats(board)["graph"]) == 2
        writer.run("UPDATE matches SET outcome='loss'")
        assert Ladder.stats(board)["all"]["wins"] == 0
        store.run("DELETE FROM matches WHERE ts=100")
        assert len(Ladder.stats(board)["graph"]) == 1
        p["race"] = "terran"
        assert Ladder.stats(board)["graph"] == []
    finally:
        writer.close()
        store.close()
