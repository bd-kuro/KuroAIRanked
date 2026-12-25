"""The real app, closed in the middle of a ranked game and opened again after the game has ended (qa/fake_runner.py stands in
for StarCraft II, the service runs locally).

Run:  python -m pytest -q app/kuroladder/tests/test_reopen_app.py
"""
import os
import shutil
import socket
import sys
import time

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(REPO, "qa"))
with socket.socket() as _s:              # a service of its own: other tests may be using the usual port and its one test license
    _s.bind(("127.0.0.1", 0))
    os.environ.setdefault("QA_SERVICE_PORT", str(_s.getsockname()[1]))
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="needs node for the local service")


@pytest.fixture(scope="module", autouse=True)
def service():
    from common import start_service
    p = start_service()
    yield
    if p:
        p.kill()
        p.wait()


@pytest.fixture
def app(tmp_path):
    from common import App
    open_apps = []

    def go(**env):
        a = App("shared", data=str(tmp_path / "data"), root=str(tmp_path / "root"), env=env).start()
        open_apps.append(a)
        return a
    yield go
    for a in open_apps:
        a.stop()


@pytest.mark.parametrize("outcome", ["win", "loss"])
def test_a_game_finished_while_the_app_is_closed_counts(app, outcome):
    a = app(QA_GAME_S="4", QA_OUTCOME=outcome)
    a.onboard("Reopen")
    a.post("queue", dict(mode="ranked"))
    a.post("launch", {})
    t = time.time()
    while a.get("current")["current"]["phase"] != "playing" and time.time() - t < 20:
        time.sleep(0.1)
    a.proc.kill()                                        # the game itself keeps running
    a.proc.wait()
    a.proc = None
    time.sleep(6)
    b = app()
    t = time.time()
    while time.time() - t < 30:
        st = b.get("state")
        if st["recent"] and st["recent"][0]["delta"]:
            break
        time.sleep(0.5)
    game, p = st["recent"][0], st["player"]
    assert game["outcome"] == outcome and game["delta"], "the finished game never counted: %s" % game
    assert (p["wins"], p["losses"]) == ((1, 0) if outcome == "win" else (0, 1))
    assert not st["shared"]["pending"] and not st["shared"]["notice"]
