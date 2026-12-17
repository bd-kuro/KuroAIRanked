"""Deterministic SC2 client regressions. No game, network or application save."""
import json
import random
import threading
import unittest
from collections import Counter
from copy import deepcopy
from itertools import product
from types import SimpleNamespace
from unittest.mock import Mock

from kuroladder import core, scene
from kuroladder.circuit import Circuit
from kuroladder.game import Ladder
from kuroladder.online import OnlineLadder

RACES = ("terran", "protoss", "zerg", "random")


class ClientProperties(unittest.TestCase):
    def test_race_switches_preserve_legacy_and_independent_ratings(self):
        # a08a972. Compare against an independent model after every transition.
        for start in RACES:
            p = dict(race=start, mmr=3200, wins=2, losses=1)
            core.ensure_races(p)
            self.assertEqual(p["legacy_race"], start)
            expected = {start: [3200, 2, 1]}
            rng = random.Random(start)
            for _ in range(100):
                race = rng.choice(RACES)
                mmr, wins, losses = expected.setdefault(race, [core.START_MMR, 0, 0])
                core.set_active_race(p, race)
                self.assertEqual((p["mmr"], p["wins"], p["losses"]), (mmr, wins, losses))
                win = rng.randrange(2)
                p.update(mmr=mmr + 50 * (2 * win - 1), wins=wins + win, losses=losses + 1 - win)
                expected[race] = [p["mmr"], wins + win, losses + 1 - win]
                totals = core.career(p)
                self.assertEqual(totals["wins"], sum(v[1] for v in expected.values()))
                self.assertEqual(totals["losses"], sum(v[2] for v in expected.values()))
                snapshot = deepcopy(p)
                core.ensure_races(p)
                core.set_active_race(p, "unknown")
                self.assertEqual(p, snapshot)
                self.assertEqual(p["legacy_race"], start)

    def test_standings_are_a_stable_merge_and_gm_requires_masters(self):
        # a08a972, 89706be. Force ties around both count and rating cutoffs.
        rng = random.Random(89706)
        floor = core.DEFAULT_LINES[5]
        for n, mask in product((0, 1, 49, 50, 51, 100), range(16)):
            rating = lambda: floor + rng.choice((-1, -0.1, 0, 0, 1, 100))
            bots = [dict(id=i, mmr=rating()) for i in range(n)]
            bots.sort(key=lambda x: -x["mmr"])
            mine = [dict(race=r, ranked=bool(mask & (1 << i)), mmr=rating())
                    for i, r in enumerate(RACES)]
            rows = core.merge_players(bots, mine)
            expected = sorted([x for x in mine if x["ranked"]] + bots, key=lambda x: -x["mmr"])
            self.assertEqual(rows, expected)
            ratings = [x["mmr"] for x in rows]
            lines = core.lines_from(ratings)
            self.assertEqual(lines["gm_n"], sum(m >= floor for m in ratings[:50]))
            for m in ratings:
                self.assertEqual(core.league_of(m, True)[0] == "grandmaster", m >= floor)
                if m < floor:
                    self.assertEqual(core.league_label(m, True), core.league_label(m, False))

    def test_histories_partition_by_queue_and_reset_placement_count_each_act(self):
        # ed1f103, 838caab. Monotonic timestamps make order observable.
        for active, legacy in product(RACES, repeat=2):
            rng = random.Random(active + legacy)
            rows, graphs, counts = [], {}, Counter()
            for i in range(240):
                season = i // 120
                kind = rng.choice(("ranked", "ranked", "friend", "event", "unranked"))
                race = rng.choice((*RACES, None))
                delta = rng.choice((-50, 0, 50))
                confirmed = bool(rng.randrange(2))
                placement = rng.randrange(4) != 0
                row = dict(id=i, ts=i, kind=kind, rated_race=race, my_race=rng.choice(RACES[:3]),
                           placement=placement, opp_race="zerg", mmr_after=2700+i, season=str(season),
                           delta=delta, map="Arena", outcome="win" if delta > 0 else "loss",
                           duration=rng.choice((359, 360, 719, 720, 1199, 1200)),
                           stats=json.dumps({"rating": {"rated": confirmed}}))
                rows.append(row)
                if kind == "ranked":
                    race = race or legacy
                elif kind != "friend" or not race or (delta == 0 and not confirmed):
                    continue
                if placement:
                    counts[race, season] += 1
                graphs.setdefault(race, []).append((i, 2700+i, placement and counts[race, season] < 5))
            store = SimpleNamespace(q=lambda sql: [] if "FROM seasons" in sql else deepcopy(rows))
            p = dict(race=active, legacy_race=legacy, mmr=5200, ranked=True, peak=4800)
            data = Ladder.stats(SimpleNamespace(player=lambda: p, store=store, online=True, _rating_synced=42))
            actual = {r: [(g["id"], g["mmr"], g["placement"]) for g in gs]
                      for r, gs in data["graphs_by_race"].items()}
            self.assertEqual(actual, graphs)
            self.assertEqual(data["graph"], data["graphs_by_race"][active])
            self.assertEqual(data["rating_by_race"][active], 5200)
            self.assertEqual((data["peak"], data["rating_synced"]), (5200, 42))
            self.assertEqual(sum(b["games"] for b in data["length_buckets"]), len(rows))
            json.dumps(data)

    def test_delayed_friend_reports_preserve_queue_and_score_at_confirmation(self):
        # ed1f103. Cross service, report and selected race, including zero movement.
        for active, rated, delta in product(RACES, RACES, (-50, 0, 50)):
            ladder = OnlineLadder.__new__(OnlineLadder)
            ladder.lock = threading.RLock()
            ladder.store = core.Store(":memory:")
            ladder.sim = SimpleNamespace(rank_of=lambda _: 100, season_no=0)
            ladder.build_score = Mock(return_value={})
            ladder.set_race = Mock(side_effect=AssertionError("queue changed"))
            ladder.share = Mock(side_effect=AssertionError("unexpected share"))
            try:
                p = ladder.player()
                core.set_active_race(p, active)
                p.update(mmr=4200, ranked=True, placements_left=0)
                ladder.save_player(p)
                item = dict(body=dict(my_race="zerg", opp_race="terran", race="zerg"),
                            map="Arena", opp_name="Guest", duration=360, path="fixture", me_i=0, mtime=1700000000)
                current = dict(core.fresh_rating(3000), ranked=True, placements_left=0)
                result = dict(race=rated, before=2800, after=2800+delta, delta=delta, won=delta > 0,
                              ranked=True, placements_left=0, me=dict(races={rated: current}))
                ladder.record_friend_game(item, result)
                p = ladder.player()
                self.assertEqual((p["race"], p["mmr"]), (active, 3000 if active == rated else 4200))
                self.assertEqual(p["races"][rated]["mmr"], 3000)
                row = ladder.store.one("SELECT * FROM matches")
                self.assertEqual((row["my_race"], row["rated_race"]), ("zerg", rated))
                points = ladder.stats()["graphs_by_race"]
                self.assertEqual(list(points), [rated])
                self.assertEqual(points[rated][0]["mmr"], 2800 + delta)
            finally:
                ladder.store.db.close()

    def test_pro_repair_preserves_live_members_and_fills_from_challengers(self):
        # ed1f103. Simultaneous departures in both tiers, including too few replacements.
        for missing, reserves in product(range(17), (0, 1, 8, 16, 32)):
            alive = set(range(1 + missing, 17)) | set(range(17, 17 + reserves)) | set(range(49, 100))
            c = Circuit(SimpleNamespace(sim=SimpleNamespace(bots={i: dict(mmr=i) for i in alive})))
            c.standings = lambda *args: []
            state = dict(t1=list(range(1, 17)), t2=list(range(17, 49)), key="act")
            c._repair(state)
            a, b = state["t1"], state["t2"]
            self.assertEqual(len(a), min(16, 16 - missing + reserves))
            self.assertEqual(set(a+b), alive & set(range(1, 49)))
            self.assertEqual(len(a+b), len(set(a+b)))
            before = deepcopy(state)
            c._repair(state)
            self.assertEqual(state, before)

    def test_final_reports_include_legacy_forfeit_even_when_loser_leads(self):
        # ed1f103. Exhaust every possible settled final score for Bo1 to Bo9.
        entrants = [dict(pid=0, name="Home"), dict(pid=1, name="Guest")]
        for need, winner in product(range(1, 6), range(2)):
            for won, lost in product(range(need + 1), range(need)):
                for flag in ((True, False) if won < need else (False,)):
                    m = dict(a=0, b=1, winner=winner, wins=[won, lost] if not winner else [lost, won])
                    if flag:
                        m["forfeit"] = 1 - winner
                    st = dict(entrants=entrants, champion=winner, bo=[need*2-1], bracket=[[m]])
                    row = dict(state=json.dumps(st), id=3, finished=100, name="Final")
                    obj = SimpleNamespace(store=SimpleNamespace(q=lambda *args: [row]),
                                          player=lambda: dict(name="Home"))
                    story, = scene._event_results(obj, 0)
                    self.assertEqual("forfeited" in story["text"], won < need)
                    self.assertEqual(story["ids"], [winner, 1 - winner])
                    self.assertTrue(story["mine"])


if __name__ == "__main__":
    unittest.main()
