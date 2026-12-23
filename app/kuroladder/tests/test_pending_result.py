"""A ranked result that could not be sent: it must end up on the game it belongs to, never on another one, and never be
lost because the next search started. Against a local copy of the real service (node).

Run:  python -m pytest -q app/kuroladder/tests/test_pending_result.py
"""
import json
import os
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.request

import pytest

os.environ.setdefault("KL_DATA", tempfile.mkdtemp())        # for the ladder's own threads that outlive a test

from kuroladder import core, online  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="needs node for the local service")


@pytest.fixture(scope="module")
def service():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    url = "http://127.0.0.1:%d" % port
    p = subprocess.Popen(["node", "--no-warnings", os.path.join(REPO, "server", "test", "serve.mjs"), str(port)], cwd=REPO,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(240):
            try:
                urllib.request.urlopen(url + "/health", timeout=2).read()
                break
            except Exception:
                time.sleep(0.25)
        else:
            raise RuntimeError("the local service did not start")
        yield url
    finally:
        p.kill()
        p.wait()


@pytest.fixture
def ladder(service, tmp_path, monkeypatch):
    monkeypatch.setenv("KL_DATA", str(tmp_path))
    monkeypatch.setenv("KL_LICENSE_KEY", "KURO-TEST-TEST-TEST-TEST")
    monkeypatch.setattr(online, "SERVICE", service)
    monkeypatch.setattr(online.time, "sleep", lambda s: None)
    from kuroladder import license as lic
    lic.check(force=True)
    L = online.OnlineLadder(str(tmp_path / "a.db"))
    L.down = False
    real = L.net.call

    def call(path, body=None, timeout=12):
        if L.down:
            raise online.NetError("The shared ladder could not be reached.")
        return real(path, body, timeout)
    L.net.call = call
    L.onboard("Pend%d" % (time.time_ns() % 1000000), "unsure", "zerg", "NA")
    L.sync(force=True)
    return L


def play(L, mode="ranked", outcome="win"):
    L.find_match(mode, "zerg")
    c = L.current
    mid = L.process_result(c, dict(outcome=outcome, duration=30, reason=""))
    L.current = None
    return mid


def lost_result(L):
    L.find_match("ranked", "zerg")
    c, L.down = L.current, True
    mid = L.process_result(c, dict(outcome="win", duration=30, reason=""))
    L.current = None
    assert L.store.get("pending_result")
    return mid


def row(L, mid):
    r = L.store.one("SELECT * FROM matches WHERE id=?", (mid,))
    return dict(delta=r["delta"], pending=json.loads(r["stats"])["rating"].get("pending"))


def test_a_late_result_goes_on_its_own_game(ladder):
    mid = lost_result(ladder)
    other = play(ladder, "unranked", "loss")             # an unranked game needs no service
    ladder.down = False
    ladder.retry_pending()
    assert row(ladder, mid)["delta"] > 0 and row(ladder, mid)["pending"] is False
    assert row(ladder, other)["delta"] == 0


def test_searching_again_sends_the_kept_result_first(ladder):
    mid = lost_result(ladder)
    ladder.down = False
    ladder.find_match("ranked", "zerg")
    p = ladder.player()
    assert (p["wins"], p["losses"]) == (1, 0) and row(ladder, mid)["delta"] > 0
    ladder.process_result(ladder.current, dict(outcome="loss", duration=30, reason=""))
    p = ladder.player()
    assert (p["wins"], p["losses"]) == (1, 1), "the new game must still count"


def test_no_ranked_search_while_the_result_cannot_be_sent(ladder):
    lost_result(ladder)
    real, ladder.down = ladder.net.call, False

    def only_result_fails(path, body=None, timeout=12):
        if path == "/result":
            raise online.NetError("busy", 503)
        return real(path, body, timeout)
    ladder.net.call = only_result_fails
    with pytest.raises(ValueError, match="last ranked result"):
        ladder.find_match("ranked", "zerg")
    ladder.net.call = real
    ladder.retry_pending()
    assert ladder.player()["wins"] == 1


def test_a_result_the_service_no_longer_wants_stops_waiting(ladder):
    mid = lost_result(ladder)
    ladder.down = False
    ladder.net.call("/cancel", {})                       # the service has let the game go
    ladder.retry_pending()
    assert not ladder.store.get("pending_result") and row(ladder, mid)["pending"] is False


def test_grandmaster_is_yours_only_when_the_list_has_you(ladder, monkeypatch):
    for _ in range(core.PLACEMENTS):
        mid = play(ladder)
    monkeypatch.setattr(ladder.sim, "rank_of", lambda mmr: 1)
    monkeypatch.setattr(ladder, "refresh_lines", lambda *a, **k: None)
    monkeypatch.setattr(core, "_GM_IDS", frozenset([999999]))
    monkeypatch.setitem(core._L, "gm_n", 50)
    monkeypatch.setitem(core._L, "lines", [0, 1, 2, 3, 4, 5, 99999])      # well above the Masters line
    mid = play(ladder)
    league = json.loads(ladder.store.one("SELECT stats FROM matches WHERE id=?", (mid,))["stats"])["rating"]["league"]
    assert "Grandmaster" not in league
    assert [r["league"] for r in ladder.races_view() if r["ranked"]] == ["masters"]
