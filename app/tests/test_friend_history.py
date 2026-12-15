"""Friend replay history. No game, network, or real save required."""
import json
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from kuroladder.core import Store, fresh_rating, set_active_race
from kuroladder.game import Ladder
from kuroladder.online import OnlineLadder


class FriendHistoryTests(unittest.TestCase):
    def ladder(self, cls=OnlineLadder, race="terran", legacy=None):
        # Bypass startup and run the normal store and rating/history methods.
        obj = cls.__new__(cls)
        obj.lock = threading.RLock()
        obj.store = Store(":memory:")
        self.addCleanup(obj.store.db.close)
        obj.sim = SimpleNamespace(rank_of=lambda _: 100, season_no=0)
        obj.build_score = Mock(return_value={})
        obj.set_race = Mock(side_effect=AssertionError("Result changed the queue"))
        obj.share = Mock(side_effect=AssertionError("Unexpected share"))
        p = obj.player()
        set_active_race(p, race)
        p.update(mmr=3300, ranked=True, placements_left=0)
        if legacy:
            p["legacy_race"] = legacy
        obj.save_player(p)
        return obj

    @staticmethod
    def replay():
        return dict(seed=1, duration=360, map="fixture", players=[
            dict(name="Player", race="Zerg", toon="", result="win", human=True),
            dict(name="Guest", race="Terran", toon="", result="loss", human=True)])

    def report(self, obj):
        with patch("kuroladder.online.replay_mod.peek", return_value=self.replay()):
            return obj.read_friend_replay("synthetic", 1700000000, set(), "player")

    @staticmethod
    def result(race="random", after=2700, latest=2800):
        current = dict(fresh_rating(latest), ranked=True, placements_left=0)
        return dict(race=race, before=after-50, after=after, delta=50, won=True,
                    ranked=True, placements_left=0, me=dict(races={race: current}))

    def test_delayed_random_keeps_queue_and_match_time_values(self):
        obj = self.ladder(race="random")
        item = self.report(obj)
        self.assertEqual((item["body"]["race"], item["body"]["my_race"]), ("random", "zerg"))
        p = obj.player()
        set_active_race(p, "protoss")
        p.update(mmr=4100, ranked=True, placements_left=0)
        obj.save_player(p)
        obj.record_friend_game(item, self.result())
        obj.set_race.assert_not_called()
        p = obj.player()
        self.assertEqual((p["race"], p["mmr"], p["races"]["random"]["mmr"]), ("protoss", 4100, 2800))
        row = obj.store.one("SELECT * FROM matches")
        self.assertEqual((row["my_race"], row["rated_race"], row["mmr_after"]), ("zerg", "random", 2700))
        self.assertEqual(json.loads(row["stats"])["rating"]["after"], 2700)
        self.assertEqual(obj.stats()["graphs_by_race"]["random"][0]["mmr"], 2700)
        self.assertFalse(obj.stats()["graph"])

    def test_service_race_wins_even_if_report_differs(self):
        obj = self.ladder(legacy="protoss")
        item = self.report(obj)
        self.assertEqual(item["body"]["race"], "zerg")
        obj.record_friend_game(item, self.result("random"))
        self.assertEqual(list(obj.stats()["graphs_by_race"]), ["random"])

    def test_invalid_service_race_uses_valid_report(self):
        obj = self.ladder()
        result = self.result("zerg")
        result["race"] = "unknown"
        obj.record_friend_game(self.report(obj), result)
        self.assertEqual(list(obj.stats()["graphs_by_race"]), ["zerg"])

    def test_legacy_unknown_race_stays_null(self):
        obj = self.ladder(legacy="terran")
        item = self.report(obj)
        item["body"].pop("race")
        result = self.result()
        result.pop("race")
        obj.record_friend_game(item, result)
        self.assertIsNone(obj.store.one("SELECT rated_race FROM matches")["rated_race"])
        self.assertEqual(obj.stats()["graphs_by_race"], {})
        self.assertEqual(obj.stats()["by_kind"]["friend"]["games"], 1)

    def test_confirmed_zero_delta_keeps_point(self):
        obj = self.ladder()
        result = self.result()
        result.update(delta=0, before=800, after=800, won=False)
        obj.record_friend_game(self.report(obj), result)
        self.assertEqual(obj.stats()["graphs_by_race"]["random"][0]["mmr"], 800)

    def test_split_placements_across_races(self):
        obj = self.ladder()
        for n in range(5):
            for i, race in enumerate(("random", "zerg")):
                item = self.report(obj)
                item["mtime"] += 2*n + i
                item["body"]["race"] = race
                result = self.result(race)
                result.update(placement=True, placements_left=4-n, ranked=n == 4)
                obj.record_friend_game(item, result)
                rating = json.loads(obj.store.one("SELECT stats FROM matches ORDER BY id DESC LIMIT 1")["stats"])["rating"]
                self.assertEqual((rating["placements_left"], rating["ranked"]), (4-n, n == 4))
        graphs = obj.stats()["graphs_by_race"]
        self.assertEqual(set(graphs), {"random", "zerg"})
        for points in graphs.values():
            self.assertEqual([g["placement"] for g in points], [True]*4 + [False])

    def test_private_rated_uses_active_entry_and_unrated_stays_null(self):
        obj = self.ladder(Ladder, race="random")
        obj.store.run("INSERT INTO friends (name,rating,added) VALUES (?,?,?)", ("Guest", 3200, 1700000000))
        friend = obj.store.one("SELECT * FROM friends")
        with patch("kuroladder.game.replay_mod.peek", return_value=self.replay()):
            for t in (1699999000, 1700001000):
                self.assertTrue(obj.rate_friend_replay("synthetic", t, {"guest": friend}))
        self.assertEqual([(r["my_race"], r["rated_race"]) for r in obj.store.q(
            "SELECT * FROM matches ORDER BY ts")], [("zerg", None), ("zerg", "random")])
        p = obj.player()
        set_active_race(p, "protoss")
        obj.save_player(p)
        graphs = obj.stats()["graphs_by_race"]
        self.assertEqual(list(graphs), ["random"])
        self.assertEqual(len(graphs["random"]), 1)

    def test_normal_ranked_result_still_selects_race(self):
        obj = self.ladder()
        obj.set_race = Mock(side_effect=lambda p, race: set_active_race(p, race))
        p = obj.player()
        obj.apply_result(p, self.result())
        self.assertEqual((p["race"], p["mmr"]), ("random", 2800))


if __name__ == "__main__":
    unittest.main()
