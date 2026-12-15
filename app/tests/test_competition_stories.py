"""Offline regression checks for draws, finals and ladder headlines."""
import json
import unittest
from types import SimpleNamespace

from kuroladder import events, scene
from kuroladder.circuit import Circuit
from kuroladder.world import World


class CompetitionStories(unittest.TestCase):
    def test_departures_before_rollover_leave_two_complete_draws(self):
        bots = {i: dict(id=i, name=str(i), race="zerg", mmr=i)
                for i in range(1, 81) if i not in (1, 17)}
        circuit = Circuit(SimpleNamespace(sim=SimpleNamespace(bots=bots)))
        circuit._close_running = lambda kinds: None
        circuit._news = lambda *args: None
        circuit.legend = lambda: dict(key="old")
        circuit.legend_rows = lambda g: [
            dict(pid=i, placed=True, rating=i, wins=10, losses=2) for i in range(49, 81)]
        circuit.standings = lambda kinds, key: []
        state = dict(t1=list(range(1, 17)), t2=list(range(17, 49)), log=[], key="old")
        circuit.state = lambda: state
        circuit.act_change(state, "old", "new", 42)
        circuit._repair(state)
        self.assertEqual(set(state["t1"]), set(range(6, 17)) | set(range(44, 49)))
        self.assertEqual(len(set(state["t2"])), 32)
        self.assertFalse(set(state["t2"]) & set(state["t1"]))
        draws = []
        circuit._insert = lambda kind, name, when, key, st, running: draws.append(st)
        self.assertEqual(circuit._challengers_week(state, "new", 1, 43), 2)
        self.assertEqual({e["pid"] for st in draws for e in st["entrants"]}, set(state["t2"]))

    def test_legacy_forfeit_in_bracket(self):
        from PySide6.QtWidgets import QApplication, QLabel
        from kuroladder.qt.pages.events import Bracket
        app = QApplication.instance() or QApplication([])
        m = dict(a=0, b=1, wins=[2, 0], winner=1)
        e = dict(entrants=[dict(name="A"), dict(name="B")], bo=[5], bracket=[[m]])
        bracket = Bracket(e)
        labels = [x.text() for x in bracket.findChildren(QLabel)]
        self.assertIn("FF", labels)
        self.assertIn("W", labels)
        self.assertNotIn("2", labels)
        self.assertNotIn("forfeit", m)
        m.update(winner=0, wins=[3, 0])
        played = Bracket(e)
        self.assertNotIn("FF", [x.text() for x in played.findChildren(QLabel)])
        app.processEvents()

    def test_empty_mirror_defers_rollover(self):
        ladder = SimpleNamespace(online=True, act_info=lambda now: {"key": "new"},
                                 sim=SimpleNamespace(bots={}))
        circuit = Circuit(ladder)
        self.assertEqual(circuit.tick(100000, force=True), 0)
        self.assertEqual(circuit._at, 0)

    def test_existing_pro_vacancy(self):
        bots = {i: dict(mmr=i) for i in range(1, 60)}
        circuit = Circuit(SimpleNamespace(sim=SimpleNamespace(bots=bots)))
        circuit.standings = lambda kinds, key: []
        state = dict(t1=list(range(1, 16)), t2=[16, 17], key="act")
        circuit._repair(state)
        self.assertEqual(state["t1"], list(range(1, 16)) + [17])
        self.assertEqual(state["t2"], [16])

    def test_forfeit_while_ahead(self):
        st = events.new_state("pro_league", [
            dict(pid=i, name=str(i), mmr=4000-i) for i in range(16)])
        sim = SimpleNamespace(bots={})
        events.progress(st, sim)
        while events.pending_player_match(st)[0] < 3:
            events.report_player_game(st, True)
            events.progress(st, sim)
        events.report_player_game(st, True)
        events.forfeit_player(st)
        events.progress(st, sim)
        final = st["bracket"][-1][0]
        self.assertEqual(final["forfeit"], 0)
        self.assertEqual(st["player_place"], "Runner-up")
        store = SimpleNamespace(q=lambda *args: [
            dict(state=json.dumps(st), id=1, finished=42, name="Week 1")])
        ladder = SimpleNamespace(store=store, player=lambda: dict(name="Kuro"))
        for legacy in (False, True):
            if legacy:
                del final["forfeit"]
            result = scene._event_results(ladder, 0)[0]
            self.assertIn("Kuro forfeited", result["text"])
            self.assertTrue(result["mine"])
            self.assertEqual(result["link"], "event/1")

    def test_lead_change_and_multiple_milestones(self):
        bots = {1: dict(name="A"), 2: dict(name="B")}
        world = World(SimpleNamespace(sim=SimpleNamespace(bots=bots), player=dict))
        world.rivals = lambda limit: []
        items = []
        world._diff({"1": [1, 5300, 0], "2": [2, 5200, 9]},
                    {"1": [2, 5300, 0], "2": [1, 5400, 20]}, 2, 42, items, [], None)
        self.assertEqual([x["kind"] for x in items], ["top1", "streak"])
        self.assertEqual(items[0]["ids"], [2, 1])
        self.assertIn("up from #2", items[1]["text"])
