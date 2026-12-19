"""The pro circuit (v2) on the shared ladder, as a registered player, against a local copy of the service.
Start it first, from the repo root:  node --no-warnings server/test/serve.mjs 8799
then, from the app folder:  KL_ONLINE_URL=http://127.0.0.1:8799 python -m pytest -q tests/test_circuit_online.py
(or python -m tests.test_circuit_online). Under pytest it is skipped when nothing answers on that address."""
import json
import os
import random
import tempfile
import time
import urllib.request

os.environ.setdefault("KL_ONLINE_URL", "http://127.0.0.1:8799")
os.environ.setdefault("KL_LICENSE_KEY", "KURO-TEST-TEST-TEST-TEST")


def _service_up():
    try:
        urllib.request.urlopen(os.environ["KL_ONLINE_URL"] + "/world", timeout=2)
        return True
    except urllib.error.HTTPError:
        return True
    except Exception:
        return False


def shape(L):
    """The local test service starts empty, so make the mirrored bots look like a ladder that has run a while."""
    from kuroladder.core import lines, set_lines
    rng = random.Random(3)
    for b in L.sim.bots.values():
        if not b.get("human"):
            b["s_wins"], b["s_losses"] = 3, 2
            b["mmr"] = b["season_peak"] = rng.uniform(1500, 5400)
    L.sim.invalidate()
    d = dict(lines())
    d["n"] = len(L.sim.bots)
    set_lines(d)


def ranked(L):
    """Your ratings come from the service; here they are set locally to stand for a ranked player."""
    p = L.player()
    for e in p["races"].values():
        e["ranked"], e["season_peak"] = True, 3600.0
    p["ranked"], p["season_peak"], p["mmr"] = True, 3600.0, 3600.0
    L.save_player(p)


def run():
    os.environ["KL_DATA"] = tempfile.mkdtemp()
    from kuroladder import events as ev
    from kuroladder.online import OnlineLadder
    L = OnlineLadder()
    L.onboard("Circ" + str(int(time.time()) % 10000), "unsure", "zerg")
    assert L.account().get("token"), "registered on the service"
    for _ in range(60):
        L.sync(force=True)
        if L.sim.bots and L.world:
            break
        time.sleep(1)
    info = L.act_info()
    assert info and info["key"] == L.world["season"]["key"], info
    C = L.circuit
    print("1 ok: act from the service", info["key"], info["no"])

    # the first act: no Pro League, no Challengers, the Legend League running on the shared bots
    with L.lock:
        shape(L)
        C.tick(force=True)
        c = C.state()
        assert c["t1"] == [] and c["t2"] == [] and c.get("v") == 2, (c["t1"], c["t2"])
        g = C.legend()
        assert g["key"] == info["key"] and len([k for k in g["m"] if k != "0"]) >= 50, len(g["m"])
        assert all(int(k) > 0 for k in g["m"]), "only bots, never other humans"
        v = L.events_view()
        assert v["shared"] and v["circuit"]["stage"] == "legend" and v["circuit"]["league"] == []
        assert not any(r["pro"] for r in L.ladder_view()["rows"])
    print("2 ok: no tiers yet; the Legend League has", len(g["m"]), "bots")

    # a Legend League game as a registered player: a real game, rated on the Legend ladder only
    with L.lock:
        ranked(L)
        mmr = L.player()["mmr"]
        cur = L.find_match("legend", "zerg")
        assert cur["mode"] == "legend" and cur["legend"]["rating"] == 1000, cur.get("legend")
        c0 = L.current
        mid = L.process_result(c0, dict(outcome="win", duration=600, reason=""))
        L.current = None
        assert L.player()["mmr"] == mmr and not L.store.get("pending_result")
        assert L.match(mid)["kind"] == "legend" and C.legend()["m"]["0"][1] == 1
        assert L.events_view()["circuit"]["legend"]["wins"] == 1
    print("3 ok: a Legend League game, MMR untouched")

    # in Challengers (as if the act had ended with you in the Legend League's top 32): the service hears t2,
    # and your Challengers Week bracket waits for you; winning it sends the trophy and title
    with L.lock:
        ranked(L)
        c = C.state()
        bots = [b["id"] for b in sorted(C._bots(), key=lambda b: -b["mmr"])][:31]
        c["t2"], c["t2_since"] = [0] + bots, info["key"]
        C.save(c)
        C.tick(force=True)
        assert C.tier() == "t2"
        made = C._challengers_week(C.state(), info["key"], 99, time.time())
        assert made == 2, made              # 32 members: two brackets of 16
        e = L.events.active()
        assert e and e["kind"] == "challengers"
    assert L.store.get("pro_tier_sent") == f"{info['key']}:t2"
    assert L.player()["prog"]["pro"][info["key"]]["tier"] == "t2"
    st = e["state"]
    with L.lock:
        while ev.pending_player_match(st):
            ev.report_player_game(st, True, dict(map="x", dur=600))
            ev.progress(st, L.sim)
        L.events.save(e["id"], st)
        p = L.player()
    out = L.finish_event(e["id"], st, p)
    with L.lock:
        L.save_player(p)
    assert out["place"] == "Champion"
    prog = L.player()["prog"]
    assert prog["champ"][info["key"]]["won"]["challengers"] == 1, prog.get("champ")
    L.set_title(f"champ:{info['key']}:challengers")
    print("4 ok: Challengers on the service")

    # the migration, on the shared ladder: an old save whose Pro League came from the ladder's top 16
    with L.lock:
        top = [b["id"] for b in sorted(C._bots(), key=lambda b: -b["mmr"])][:16]
        L.store.set("circuit", dict(key=info["key"], t1=top, acts={info["key"]: info["no"]}, done=[1], kwc=[], log=[], opens=[]))
        C._pros = None
        assert any(r["pro"] for r in L.ladder_view()["rows"])
        C.tick(force=True)
        c = C.state()
        assert c["t1"] == [] and c["t2"] == [] and C.tier() is None
        assert not any(r["pro"] for r in L.ladder_view()["rows"]) and not L.player_view()["pro"]
        json.dumps(L.events_view())
    print("5 ok: an old save migrates on the shared ladder")
    print("circuit online: all checks passed")


def test_circuit_online():
    import pytest
    if not _service_up():
        pytest.skip("start node --no-warnings server/test/serve.mjs 8799 to run this")
    run()


if __name__ == "__main__":
    run()
