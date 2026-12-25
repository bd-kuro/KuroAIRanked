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
import threading
import time
import types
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


class Inline(threading.Thread):
    """The ladder's own background threads, run on the spot: one left over from an earlier test would talk to the service
    with this test's license and save."""
    def start(self):
        self.run()


@pytest.fixture
def ladder(service, tmp_path, monkeypatch):
    monkeypatch.setenv("KL_DATA", str(tmp_path))
    monkeypatch.setenv("KL_LICENSE_KEY", "KURO-TEST-TEST-TEST-TEST")
    monkeypatch.setattr(online, "SERVICE", service)
    monkeypatch.setattr(online.time, "sleep", lambda s: None)
    monkeypatch.setattr(online, "threading", types.SimpleNamespace(Thread=Inline, Lock=threading.Lock, current_thread=threading.current_thread))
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


def result_file(L, outcome="win"):
    """Start a ranked game and let it finish while the app is closed: what launch() saves, and the runner's result."""
    L.find_match("ranked", "zerg")
    c = L.current
    d = L.match_dir(c["token"])
    L.store.set("running", dict(token=c["token"], pid=0, dir=d, snapshot={k: c.get(k) for k in
                ("token", "mode", "race", "map", "bot_id", "bot_race", "level", "event_id", "placement", "card", "series", "legend", "engine")}))
    with open(os.path.join(d, "result.json"), "w") as f:
        json.dump(dict(match_id=c["token"], outcome=outcome, duration=30, reason=""), f)
    L.retry_pending = lambda: None                       # this copy of the app is closed: its threads send nothing more


@pytest.fixture
def reopen(tmp_path, monkeypatch):
    """Open the app again on the same save; its first sync is run by hand. Requests to the service are listed in .sent."""
    def go(before_call=lambda path: None):
        monkeypatch.setattr(online.OnlineLadder, "tick", lambda self, force=False: 0)
        sent, real = [], online.Net.call

        def call(self, path, body=None, timeout=12):
            before_call(path)
            r = real(self, path, body, timeout)
            sent.append(path)
            return r
        monkeypatch.setattr(online.Net, "call", call)
        L = online.OnlineLadder(str(tmp_path / "a.db"))
        L.sent = sent
        return L
    return go


@pytest.mark.parametrize("outcome", ["win", "loss"])
def test_a_game_that_ended_while_the_app_was_closed_is_sent_once(ladder, reopen, outcome):
    result_file(ladder, outcome)
    L = reopen()
    assert "/result" not in L.sent, "opening the app must not wait on the network"
    mid = L.current["result_id"]
    assert row(L, mid)["pending"] is True
    L.sync(force=True)
    L.sync(force=True)
    assert L.sent.count("/result") == 1, "the result was never sent" if "/result" not in L.sent else "sent more than once"
    p = L.player()
    assert (p["wins"], p["losses"]) == ((1, 0) if outcome == "win" else (0, 1))
    assert row(L, mid)["delta"] and row(L, mid)["pending"] is False
    assert not L.store.get("running") and not L.online_view()["notice"]
    again = reopen()
    again.sync(force=True)
    assert again.store.one("SELECT COUNT(*) c FROM matches WHERE kind='ranked'")["c"] == 1 and again.player()["wins"] == p["wins"]


def test_a_game_that_ended_before_the_roster_came_back_is_sent(ladder, reopen):
    """Reopened while the game was still on, and it ended before the opponents had loaded."""
    result_file(ladder)
    run = ladder.store.get("running")
    path = os.path.join(run["dir"], "result.json")
    os.rename(path, path + ".later")
    ladder.store.set("running", dict(run, pid=os.getpid()))
    L = reopen()
    assert L.current["phase"] == "playing" and not L.sim.bots
    os.rename(path + ".later", path)
    L.poll()
    assert L.player()["wins"] == 1 and row(L, L.current["result_id"])["delta"] > 0


def test_offline_when_reopened_then_back(ladder, reopen):
    result_file(ladder)
    net = dict(down=True)

    def gate(path):
        if net["down"]:
            raise online.NetError("no connection", 0)
    L = reopen(gate)
    mid = L.current["result_id"]
    L.sync(force=True)
    assert L.store.get("pending_result")
    net["down"] = False
    L.sync(force=True)
    assert row(L, mid)["delta"] > 0


def test_too_late_is_said_plainly(ladder, reopen):
    result_file(ladder)
    ladder.net.call("/cancel", {})                       # 90 minutes went by: the service let the game go
    L = reopen()
    mid = L.current["result_id"]
    L.sync(force=True)
    assert "not counted" in (L.online_view().get("notice") or "")
    rating = json.loads(L.store.one("SELECT stats FROM matches WHERE id=?", (mid,))["stats"])["rating"]
    assert rating["not_counted"] is True and rating["pending"] is False and L.player()["wins"] == 0
    L.dismiss()
    assert not L.online_view()["notice"]


def lose_answers(L, times):
    """The service gets the result and counts it, but the answer never reaches this PC."""
    real, left = L.net.call, [times]

    def call(path, body=None, timeout=12):
        r = real(path, body, timeout)
        if path == "/result" and left[0]:
            left[0] -= 1
            raise online.NetError("The connection was lost.", 0)
        return r
    L.net.call = call


@pytest.mark.parametrize("lost", [1, 2, 3])
def test_a_counted_game_whose_answer_was_lost_shows_its_real_change(ladder, lost):
    lose_answers(ladder, lost)
    mid = play(ladder)
    for _ in range(2):
        ladder.retry_pending()
    m = ladder.store.one("SELECT * FROM matches WHERE id=?", (mid,))
    who = ladder.net.call("/profile?id=%d" % ladder.sim.me_id)
    game = who["games"][0]
    assert m["delta"] != 0, "the game counted, but the history says +0"
    assert round(m["delta"], 1) == round(game["a_after"] - game["a_mmr"], 1) and round(m["mmr_after"], 1) == game["a_after"]
    assert len(who["games"]) == 1 and ladder.player()["wins"] == 1 and m["placement"] == 1
    rating = json.loads(m["stats"])["rating"]
    assert rating["placements_left"] == core.PLACEMENTS - 1 and rating["placement"] is True and not rating.get("not_counted")


def test_a_counted_game_is_found_even_a_day_later(ladder):
    lose_answers(ladder, 2)
    mid = play(ladder)
    pend = ladder.store.get("pending_result")
    ladder.store.set("pending_result", dict(pend, since=pend["since"] - 86400))
    ladder.store.run("UPDATE matches SET ts=? WHERE id=?", (pend["since"] - 86400, mid))
    ladder.retry_pending()
    assert row(ladder, mid)["delta"] != 0 and not ladder.online_view()["notice"]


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
