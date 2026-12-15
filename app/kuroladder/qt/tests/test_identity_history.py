"""Regression coverage for race history and avatar HTTP routing."""
import json
from types import SimpleNamespace
from kuroladder.game import Ladder
from kuroladder.qt import widgets, shell


def test_history_uses_queued_race_and_independent_placements():
    rows = [dict(id=i, ts=i, kind="ranked", opp_race="zerg", my_race="terran",
                 rated_race=r, map="test", outcome="win", mmr_after=2000+i,
                 delta=40, duration=300, placement=i<10, stats="{}", season="act")
            for i, r in enumerate(["protoss", "random"]*6)]
    rows[-1].update(kind="friend", delta=0)
    store = SimpleNamespace(q=lambda sql: [] if "FROM seasons" in sql else rows)
    d = Ladder.stats(SimpleNamespace(player=lambda: dict(race="protoss"), store=store))
    json.dumps(d)
    by = d["graphs_by_race"]
    assert by["protoss"] == d["graph"]
    assert [p["id"] for p in by["protoss"] if not p["placement"]] == [8, 10]
    assert [p["id"] for p in by["random"] if not p["placement"]] == [9]


def test_avatar_host_and_retry(monkeypatch):
    import urllib.request
    from io import BytesIO
    from base64 import b64decode
    url = "https://ladder.invalid/avatar?id=42&v=1"
    seen = []
    def request(req, timeout):
        assert req.host == "ladder.invalid" and not req.has_header("Host")
        return BytesIO(payload)
    monkeypatch.setattr(urllib.request, "urlopen", request)
    api = SimpleNamespace(_run=lambda fetch, ok, fail, owner: ok(fetch()))
    monkeypatch.setattr(shell, "app_window", lambda: SimpleNamespace(api=api))
    monkeypatch.setattr(widgets, "_IMG_CACHE", {})
    payload = b"bad response"
    widgets._load_image(url, seen.append)
    assert url not in widgets._IMG_CACHE
    payload = b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")
    widgets._load_image(url, seen.append)
    assert len(seen) == 1 and seen[0].width() == 1


def test_graph_switch_keeps_active_race():
    from PySide6.QtWidgets import QApplication, QStackedWidget
    from kuroladder.qt.sc2common import history_panel
    app = QApplication.instance() or QApplication([])
    data = dict(graph_race="terran", graphs_by_race={
        "terran": [dict(mmr=3000)], "protoss": [dict(mmr=4020)]})
    panel = history_panel({}, data)
    stack = panel.findChild(QStackedWidget)
    assert stack.currentIndex() == 1
    panel.findChild(widgets.Seg).changed.emit("protoss")
    assert stack.currentIndex() == 0 and data["graph_race"] == "terran"
    panel.grab()
