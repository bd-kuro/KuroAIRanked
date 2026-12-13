"""SC2 orgs (orgs.py v2) and the Scene on the private ladder: declining an offer, the Challengers and Pro League offers, a
trial you fail, and the private ladder's own upsets. python -m tests.test_orgs"""
import json
import os
import random
import tempfile
import time

os.environ["KL_DATA"] = tempfile.mkdtemp()

from kuroladder.game import Ladder  # noqa: E402
from kuroladder import orgs as O, scene  # noqa: E402

DAY = 86400


def setup():
    L = Ladder()
    L.onboard("Tester", "unsure", "zerg")
    rng = random.Random(4)
    for b in L.sim.bots.values():
        b["s_wins"], b["s_losses"], b["mmr"] = 3, 2, rng.uniform(1500, 5200)
    L.sim.invalidate()
    L.refresh_lines(force=True)
    p = L.player()
    for e in (p.get("races") or {}).values():
        e["ranked"], e["mmr"] = True, 3600.0
    p["ranked"], p["mmr"], p["placements_left"] = True, 3600.0, 0
    L.save_player(p)
    return L


def wins_over_higher(L, n, ts):
    for k in range(n):
        L.store.run("INSERT INTO matches (ts,season,kind,opp_id,opp_name,opp_race,opp_mmr,my_race,outcome,mmr_before,mmr_after,delta,placement) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,0)", (ts - 3600 * (k + 1), "x", "ranked", 1, "Big%d" % k, "terran", 3900, "zerg", "win", 3600, 3620, 20))


def main():
    L = setup()
    G = L.orgs
    now = time.time()
    with L.lock:
        s = G.tick(now, force=True)
        assert s["v"] == 2 and s["seeded"] and sum(len(o["main"]) for o in s["orgs"]) == 16
        wins_over_higher(L, 2, now)
        s["asked"] = {}
        G.save(s)
        G.tick(now + 1, force=True)
        s = G.tick(now + 2 + 13 * 3600, force=True)
        off = s["offer"]
        assert off and off["kind"] == "trial", s.get("scout")
        out = G.answer(False, now + 3 + 13 * 3600)
        assert out["offer"] is None and out["me"] is None
        s = G.state()
        assert s["declined"][off["org"]] and not s["scout"]
        # straight after a no, nobody asks again for a few days, and never the same org for two weeks
        s = G.tick(now + 4 + 13 * 3600, force=True)
        assert not s["offer"]
        t2 = now + 4 * DAY
        wins_over_higher(L, 2, t2)
        G.tick(t2, force=True)
        s = G.tick(t2 + 13 * 3600, force=True)
        assert s["offer"] and s["offer"]["org"] != off["org"], (s["offer"], off)
        # accept, then fail the trial (two games): released, and no scouting for two weeks
        G.answer(True, t2 + 13 * 3600 + 1)
        s = G.state()
        o, kind = G._where(s, 0)
        assert kind == "trial"
        next(c for c in o["trial"] if c["id"] == 0)["end"] = t2 + 13 * 3600 + 2
        G.save(s)
        s = G.tick(t2 + 14 * 3600, force=True)
        assert s["me"] is None and G._where(s, 0) == (None, None)
        assert "passed on you after the trial: you played" in L.living.inbox()["items"][0]["text"]
        assert G.tick(t2 + 15 * 3600, force=True)["offer"] is None

        # Challengers earns a direct academy offer; the Pro League a call-up
        c = L.circuit.state()
        c["t2"] = [0] + [b["id"] for b in L.sim.standings(None) if b["id"] > 0][16:47]
        L.circuit.save(c)
        s = G.tick(t2 + DAY, force=True)
        assert s["offer"]["kind"] == "academy" and "earned a place in Challengers" in s["offer"]["text"]
        G.answer(True, t2 + DAY + 1)
        assert G.state()["me"]["kind"] == "academy"
        c = L.circuit.state()
        c["t1"], c["t2"] = [0] + c["t2"][1:16], c["t2"][16:]
        L.circuit.save(c)
        s = G.tick(t2 + DAY + 2, force=True)
        assert s["offer"]["kind"] == "main" and "calling you up" in s["offer"]["text"]
        G.answer(True, t2 + DAY + 3)
        s = G.state()
        assert s["me"]["kind"] == "main" and len(G._where(s, 0)[0]["main"]) <= O.SEATS
        json.dumps(G.view(t2 + DAY + 4), allow_nan=False)
        G.leave(t2 + DAY + 5)
        assert G.state()["me"] is None and G._where(G.state(), 0) == (None, None)
    print("1 ok: decline, a failed trial, Challengers and Pro League offers")

    # the transfer window: with every org at its limit and every academy full of players without a circuit place, the
    # Challengers members who are unsigned take their seats, one for one
    with L.lock:
        s = G.state()
        while len(s["orgs"]) < O.ORG_MAX:
            name, tag = next(x for x in O.ORG_POOL if not G._org(s, x[0]))
            s["orgs"].append(G._blank_org(name, tag, now, s["act"]))
        c = L.circuit.state()
        ranked_ids = [b["id"] for b in L.sim.standings(None) if b["id"] > 0]
        pool = iter(ranked_ids[200:])
        for o in s["orgs"]:
            o["main"], o["trial"] = [], []
            o["academy"] = [G._contract(next(pool), 3000, 0, now, s["act"]) for _ in range(O.ACADEMY)]
        members = ranked_ids[100:132]
        c["t1"], c["t2"] = [], members
        L.circuit.save(c)
        s["window_until"] = t2 + 10 * DAY
        s["me"] = None
        G.save(s)
        for k in range(12):
            s = G.tick(t2 + 2 * DAY + k, force=True)
        swaps = [x for x in s["log"] if "leaves to make room" in x["text"]]
        assert len(swaps) >= 4, [x["text"] for x in s["log"][:5]]
        for x in swaps:
            assert x["ids"][0] in members and x["ids"][1] not in members and G._where(s, x["ids"][1]) == (None, None)
            assert G._where(s, x["ids"][0])[1] == "academy"
        assert all(len(o["academy"]) <= O.ACADEMY for o in s["orgs"])
    print("1b ok: the window swaps", len(swaps), "academy players for Challengers members:", swaps[0]["text"])

    # the private ladder's own upsets for the Scene
    with L.lock:
        line = __import__("kuroladder.core", fromlist=["lines"]).lines()["lines"][4]
        bots = sorted(L.sim.bots.values(), key=lambda b: b["mmr"])
        lo = next(b for b in bots if b["id"] > 0 and b["mmr"] > line - 600)
        hi = next(b for b in reversed(bots) if b["id"] > 0 and b["mmr"] > lo["mmr"] + 500)
        scene.local_tick(L)                     # first look: start from now
        L.store.run("INSERT INTO sim_games (ts,a,b,winner,map,dur,a_mmr,b_mmr,delta,note,a_race,b_race,a_after,b_after) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (time.time(), lo["id"], hi["id"], lo["id"], "m", 600, lo["mmr"], hi["mmr"], 30, "", "zerg", "terran",
                                                            lo["mmr"] + 30, hi["mmr"] - 30))
        assert scene.local_tick(L) == 1
        v = scene.view(L, None, "sc2")
        json.dumps(v, allow_nan=False)
        up = [x for x in v["items"] if x["kind"] == "upset"]
        assert up and up[0]["text"] == f"Upset: {lo['name']} ({round(lo['mmr']):,}) beat {hi['name']} ({round(hi['mmr']):,})."
        assert any(x["kind"].startswith("org_") for x in v["items"])
    print("2 ok: private-ladder upsets in the Scene")
    print("orgs: all checks passed")


def test_orgs():
    main()


if __name__ == "__main__":
    main()
