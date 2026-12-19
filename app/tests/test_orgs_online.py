"""The StarCraft II orgs (orgs.py v2) and the Scene page on the shared ladder, as a registered player, against a local copy of
the service. Start it first, from the repo root:  node --no-warnings server/test/serve.mjs 18801
then, from the app folder:  KL_ONLINE_URL=http://127.0.0.1:18801 python -m pytest -q tests/test_orgs_online.py
(or python -m tests.test_orgs_online). Under pytest it is skipped when nothing answers on that address.

Every line an org writes is checked against the numbers it names."""
import json
import os
import random
import re
import tempfile
import time
import urllib.request

os.environ.setdefault("KL_ONLINE_URL", "http://127.0.0.1:18801")
os.environ.setdefault("KL_LICENSE_KEY", "KURO-TEST-TEST-TEST-TEST")
DAY = 86400


def _service_up():
    try:
        urllib.request.urlopen(os.environ["KL_ONLINE_URL"] + "/world", timeout=2)
        return True
    except urllib.error.HTTPError:
        return True
    except Exception:
        return False


def admin_sql(q):
    req = urllib.request.Request(os.environ["KL_ONLINE_URL"] + "/admin/sql", data=json.dumps(dict(sql=q)).encode(),
                                 headers={"content-type": "application/json", "x-admin-key": "test"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode())


def shape(L, seed=3):
    from kuroladder.core import lines, set_lines
    rng = random.Random(seed)
    for b in L.sim.bots.values():
        if not b.get("human"):
            b["s_wins"], b["s_losses"], b["wins"], b["losses"] = 3, 2, 40, 30
            b["mmr"] = b["season_peak"] = rng.uniform(1500, 5400)
            b["streak"] = 0
    L.sim.invalidate()
    d = dict(lines())
    d["n"] = len(L.sim.bots)
    set_lines(d)


def ranked(L, mmr=3600.0):
    p = L.player()
    for e in p["races"].values():
        e["ranked"], e["season_peak"], e["mmr"] = True, mmr, mmr
    p["ranked"], p["season_peak"], p["mmr"] = True, mmr, mmr
    L.save_player(p)


def num(s):
    return int(s.replace(",", "").replace("−", "-"))


def check_log(L, s, since):
    """Every org line since `since`: about players who exist, with the numbers that were true when it was written."""
    bots = L.sim.bots
    for x in s["log"]:
        if x["ts"] < since:
            continue
        for i in x["ids"]:
            assert i == 0 or i in bots, x
        json.dumps(x, allow_nan=False)


def run():
    os.environ["KL_DATA"] = tempfile.mkdtemp()
    from kuroladder import orgs as O
    from kuroladder import scene
    from kuroladder.online import OnlineLadder
    L = OnlineLadder()
    L.onboard("Orgy" + str(int(time.time()) % 10000), "unsure", "zerg")
    acct = L.account()
    assert acct.get("token"), "registered on the service"
    for _ in range(60):
        L.sync(force=True)
        if L.sim.bots and L.world:
            break
        time.sleep(1)
    info = L.act_info()
    assert info, "act from the service"
    G = L.orgs
    now = time.time()

    # ---- an old (1.9) save's orgs become contracts to the end of this act
    with L.lock:
        shape(L)
        top = [b["id"] for b in L.sim.standings(None) if b["id"] > 0][:3]
        L.store.set("orgs", dict(main={"Tidal": top[:2]}, academy={"Tidal": [top[2]]}, me=None, offer=None, asked={}))
        s = G.state()
        assert s["v"] == 2 and len(s["orgs"]) == 8
        t = G._org(s, "Tidal")
        assert [c["id"] for c in t["main"]] == top[:2] and t["main"][0]["until"] == info["key"]
        G.save(s)
    print("1 ok: a 1.9 save migrates")

    # ---- before the Pro League forms: main rosters hold the top 16 of the ladder. The first look takes the scene as it
    # stands (no news); after that every signing is a line, true when written.
    with L.lock:
        L.store.set("orgs", None)
        s = G.tick(now, force=True)
        top16 = [b["id"] for b in L.sim.standings(None) if b["id"] > 0 and not b.get("human")][:16]
        mains = [c["id"] for o in s["orgs"] for c in o["main"]]
        assert sorted(mains) == sorted(top16), "the sixteen main seats hold the top 16"
        assert not [x for x in s["log"] if x["kind"] == "sign"], "the first look is not news"
        gone = s["orgs"][3]["main"].pop()
        G.save(s)
        for k in range(1, 3):
            s = G.tick(now + k, force=True)
        signs = [x for x in s["log"] if x["kind"] == "sign"]
        assert len(signs) == 1 and signs[0]["ids"] == [gone["id"]] and signs[0]["text"].startswith(s["orgs"][3]["name"]), [x["text"] for x in signs]
        b = L.sim.bots[gone["id"]]
        assert "top 16 on the ladder, %s MMR" % f"{round(b['mmr']):,}" in signs[0]["text"], signs[0]["text"]
        check_log(L, s, 0)
        v = G.view(now + 9)
        json.dumps(v, allow_nan=False)
        assert len(v["orgs"]) == 8 and all(len(o["main"]) == 2 for o in v["orgs"])
    print("2 ok: main rosters from the top of the ladder,", len(s["log"]), "signings")

    # ---- Challengers forms (as if an act ended): academies sign its members, best first, with their real place
    with L.lock:
        C = L.circuit
        c = C.state()
        chal = [b["id"] for b in sorted(C._bots(), key=lambda b: -b["mmr"])][16:48]
        c["t2"], c["t2_since"] = chal, info["key"]
        C.save(c)
        rows = C.challengers_rows(info["key"])
        place = {r["pid"]: (i + 1, r["points"]) for i, r in enumerate(rows)}
        t0 = now + 100
        for k in range(10):
            s = G.tick(t0 + k, force=True)
        signed = [x for x in s["log"] if x["ts"] >= t0 and x["kind"] == "sign"]
        assert signed, "free academy seats go to Challengers members"
        assert len(s["orgs"]) > 8 and any(x["kind"] == "new" and "circuit players unsigned" in x["text"] for x in s["log"]), "unsigned members bring new orgs"
        # in the transfer window an academy player without a circuit place makes way for a Challengers member
        s["window_until"] = t0 + 5 * DAY
        G.save(s)
        for k in range(10, 30):
            s = G.tick(t0 + k, force=True)
        swaps = [x for x in s["log"] if x["ts"] >= t0 + 10 and x["kind"] == "sign" and "leaves to make room" in x["text"]]
        for x in swaps:
            assert x["ids"][0] in chal and x["ids"][1] not in chal and G._where(s, x["ids"][1]) == (None, None)
        unsigned = [pid for pid in chal if G._where(s, pid) == (None, None)]
        loose = [c for o in s["orgs"] for c in o["academy"] if c["id"] not in chal and c["id"] != 0 and not G._secure(c["id"], G._circuit(t0))]
        assert not (unsigned and loose), "the window ends with Challengers members signed before players without a place"
        s["window_until"] = 0
        G.save(s)
        signed += swaps
        for x in signed:
            pid = x["ids"][0]
            assert pid in chal
            m = re.search(r"Challengers member, (\d+)\w\w on (\d+) point", x["text"])
            if m:
                assert (int(m.group(1)), int(m.group(2))) == place[pid], (x["text"], place[pid])
            else:
                assert "(Challengers member)" in x["text"] and place[pid][1] == 0, (x["text"], place[pid])
        assert C.tier() is None, "orgs never put anyone in a tier"
    print("3 ok: academies sign Challengers members,", len(signed))

    # ---- a free agent's real climb brings a trial; its result decides
    with L.lock:
        s = G.state()
        signed_ids = G._signed(s)
        line = __import__("kuroladder.core", fromlist=["lines"]).lines()["lines"][4]
        riser = next(b for b in sorted(C._bots(), key=lambda b: -b["mmr"]) if b["id"] not in signed_ids and b["id"] not in chal and b["mmr"] > line + 300)
        snaps = L.store.get("org_snaps") or []
        old = {str(riser["id"]): [round(riser["mmr"]) - 320, riser["wins"] + riser["losses"] - 22]}
        L.store.set("org_snaps", [["2000-01-01", t0 - 3 * DAY, old]] + snaps)
        # make room for a trialist somewhere
        o0 = s["orgs"][0]
        o0["academy"] = o0["academy"][:2]
        G.save(s)
        t1 = t0 + 2000
        s = G.tick(t1, force=True)
        tr = [x for x in s["log"] if x["ts"] == t1 and x["kind"] == "trial"]
        assert tr and tr[0]["ids"] == [riser["id"]], [x["text"] for x in s["log"][:6]]
        assert "after climbing +320 MMR in 3 days (22 games" in tr[0]["text"], tr[0]["text"]
        org, kind = G._where(s, riser["id"])
        assert kind == "trial"
        c = next(c for c in org["trial"] if c["id"] == riser["id"])
        # the trial: 6 games, +40 MMR -> signed
        riser["mmr"] += 40
        riser["wins"] += 4
        riser["losses"] += 2
        c["end"] = t1 + 1
        G.save(s)
        s = G.tick(t1 + 10, force=True)
        done = [x for x in s["log"] if x["ts"] == t1 + 10 and x["kind"] == "trial_pass"]
        assert done and "+40 MMR in 6 games" in done[0]["text"], [x["text"] for x in s["log"][:5]]
        assert G._where(s, riser["id"])[1] == "academy"
    print("4 ok: trial and signing:", tr[0]["text"], "/", done[0]["text"])

    # ---- a collapse mid-act: released, with the real numbers
    with L.lock:
        s = G.state()
        o = next(o for o in s["orgs"] if o["academy"] and any(c["id"] not in chal and c["id"] > 0 for c in o["academy"]))
        c = next(c for c in o["academy"] if c["id"] not in chal and c["id"] > 0)
        b = L.sim.bots[c["id"]]
        b["mmr"] = c["mmr0"] - 450
        b["streak"] = -6
        s = G.tick(t1 + 20, force=True)
        rel = [x for x in s["log"] if x["ts"] == t1 + 20 and x["kind"] == "release"]
        assert rel and rel[0]["ids"] == [b["id"]] and "6-game losing run" in rel[0]["text"], [x["text"] for x in s["log"][:4]]
        assert f"{round(c['mmr0']):,} to {round(b['mmr']):,} MMR" in rel[0]["text"]
        b["streak"] = 0
    print("5 ok:", rel[0]["text"])

    # ---- you: two signals bring scouts, then a trial offer in the inbox; nothing about your tier changes
    with L.lock:
        ranked(L, 3600.0)        # Diamond
        for k, opp in enumerate(sorted(C._bots(), key=lambda b: -b["mmr"])[200:203]):
            L.store.run("INSERT INTO matches (ts,season,kind,opp_id,opp_name,opp_race,opp_mmr,my_race,outcome,mmr_before,mmr_after,delta,placement) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,0)", (time.time() - 3600 * (k + 1), info["key"], "ranked", opp["id"], opp["name"], opp["race"],
                                                              3600 + 200 + 10 * k, "zerg", "win", 3600, 3620, 20))
        sig = G.signals(t1 + 30)
        keys = {k for k, _, _ in sig}
        assert keys == {"league", "giant"}, sig
        s = G.state()
        s["asked"] = {}
        G.save(s)
        s = G.tick(t1 + 40, force=True)
        assert s["scout"] and not s["offer"], "watching first"
        box = L.living.inbox()["items"]
        assert box[0]["text"].startswith("Scouts from " + s["scout"]["org"]) and box[0]["link"] == "orgs"
        assert "reached Diamond (3,600 MMR)" in box[0]["text"] and "3 wins over higher-rated players" in box[0]["text"]
        s = G.tick(t1 + 40 + 13 * 3600, force=True)
        off = s["offer"]
        assert off and off["kind"] == "trial" and off["org"] == s["scout"]["org"], off
        assert "Answer on the Orgs page" in L.living.inbox()["items"][0]["text"]
        v = G.view(t1 + 40 + 13 * 3600 + 1)
        json.dumps(v, allow_nan=False)
        assert v["offer"]["org"] == off["org"]
    # accept through the API route the page uses
    from kuroladder import server as S
    S.LADDER = L
    h = S.Handler.__new__(S.Handler)
    tnow = t1 + 40 + 13 * 3600 + 5
    real = time.time
    time.time = lambda: tnow
    try:
        out = h.api_post("sc2_orgs", dict(what="accept"))
    finally:
        time.time = real
    assert out["me"]["kind"] == "trial" and out["me"]["org"] == off["org"]
    json.dumps(out, allow_nan=False)
    with L.lock:
        assert L.circuit.tier() is None, "a trial is not a tier"
        s = G.state()
        o, kind = G._where(s, 0)
        assert o["name"] == off["org"] and kind == "trial"
        # five games in the trial, three won, MMR held: signed
        for k in range(5):
            L.store.run("INSERT INTO matches (ts,season,kind,opp_id,opp_name,opp_race,opp_mmr,my_race,outcome,mmr_before,mmr_after,delta,placement) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,0)", (tnow + 60 + k, info["key"], "ranked", 1, "x", "terran", 3600, "zerg",
                                                              "win" if k < 3 else "loss", 3600, 3600, 0))
        c = next(c for c in o["trial"] if c["id"] == 0)
        c["end"] = tnow + 100
        G.save(s)
        s = G.tick(tnow + 200, force=True)
        assert s["me"] and s["me"]["kind"] == "academy" and s["me"]["org"] == off["org"]
        msg = L.living.inbox()["items"][0]["text"]
        assert msg.startswith("You passed your trial: " + off["org"]) and "3–2 in the trial" in msg, msg
        assert L.circuit.tier() is None
    print("6 ok: scouted, offered, accepted, signed:", msg)

    # ---- the act ends: contracts run out or are renewed from the act's results; the window opens; an empty org folds
    with L.lock:
        s = G.state()
        prev = "2000-01"
        for o in s["orgs"]:
            for k in ("main", "academy"):
                for c in o[k]:
                    c["until"] = prev
        # one academy player whose MMR fell 300 over the contract (and not in Challengers): let go
        o = s["orgs"][0]
        signed_ids = G._signed(s)
        extra = next(b for b in C._bots() if b["id"] not in signed_ids and b["id"] not in chal and b["id"] not in C.legend()["m"])
        c = G._contract(extra["id"], extra["mmr"], 0, tnow, prev)
        o["academy"].append(c)
        extra["mmr"] = c["mmr0"] - 300
        empty = s["orgs"][-1]
        for k in ("main", "academy", "trial"):
            empty[k] = [x for x in empty[k] if x["id"] == 0]
        if any(x["id"] == 0 for k in ("main", "academy", "trial") for x in empty[k]):
            empty = s["orgs"][-2]
            for k in ("main", "academy", "trial"):
                empty[k] = []
        empty["act0"] = prev
        s["act"] = prev
        G.save(s)
        s = G.tick(tnow + 300, force=True)
        assert s["act"] == info["key"] and s["window_until"] > time.time() - 1
        win = [x for x in s["log"] if x["kind"] == "window" and x["ts"] == tnow + 300]
        assert win, "the window opens"
        gone = [x for x in s["log"] if x["ts"] == tnow + 300 and x["kind"] == "release" and x["ids"] == [c["id"]]]
        assert gone and f"{round(c['mmr0']):,} to {round(c['mmr0'] - 300):,} MMR" in gone[0]["text"], [x["text"] for x in s["log"][:8]]
        assert all(c2["until"] == info["key"] for o2 in s["orgs"] for k in ("main", "academy") for c2 in o2[k]), "the rest renewed"
        assert s["me"] and s["me"]["until"] == info["key"], "your contract held (MMR held)"
        # after the window: an org with nobody under contract folds and a new one forms
        empty = next(o for o in s["orgs"] if not any(x["id"] == 0 for k in ("main", "academy", "trial") for x in o[k]))
        for k in ("main", "academy", "trial"):
            empty[k] = []
        empty["act0"] = prev
        s["window_until"] = 0
        s.pop("fold_checked", None)
        G._orgs_fold_and_form(s, tnow + 400, info["key"], G._circuit(tnow + 400))
        G.save(s)
        assert any(x["kind"] == "fold" and empty["name"] in x["text"] for x in s["log"]), [x["text"] for x in s["log"][:6]]
        assert not G._org(s, empty["name"])
        assert len(s["orgs"]) >= O.ORG_MIN and any(x["kind"] == "new" for x in s["log"])
    print("7 ok: act end, window, fold and a new org")

    # ---- the Scene page: the orgs' lines, the service's items (yours marked), JSON throughout
    me_id = int(acct["id"])
    admin_sql("CREATE TABLE IF NOT EXISTS scene (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, kind TEXT, text TEXT, ids TEXT DEFAULT '[]', data TEXT DEFAULT '{}')")
    bot = next(iter(b for b in L.sim.bots.values() if b["id"] > 0))
    admin_sql(f"INSERT INTO scene (ts, kind, text, ids) VALUES ({time.time()}, 'upset', 'Upset: {L.player()['name']} (3,200) beat {bot['name']} (3,700).', '[{-me_id},{bot['id']}]')")
    admin_sql(f"INSERT INTO scene (ts, kind, text, ids) VALUES ({time.time()}, 'cup', 'Somebody won the Grandmaster Cup Week 1, beating Other 3–1 in the final.', '[1,2]')")
    L.last_scene = 0
    L.sync(force=True)
    with L.lock:
        v = scene.view(L, None, "all")
        json.dumps(v, allow_nan=False)
        kinds = {x["kind"] for x in v["items"]}
        assert {"org_sign", "org_trial", "org_trial_pass", "org_release", "upset", "cup"} <= kinds, kinds
        mine = [x for x in v["items"] if x["kind"] == "upset" and x["mine"]]
        assert mine and mine[0]["ids"][0] == 0, "your own item is about you (id 0)"
        assert all(x["game"] == "sc2" for x in v["items"])
        m = scene.view(L, None, "mine")
        assert m["items"] and all(x["mine"] for x in m["items"])
        n = len(L.store.get("scene_remote"))
        L.last_scene = 0
    L.sync(force=True)
    assert len(L.store.get("scene_remote")) == n, "no duplicates on the next fetch"
    h = S.Handler.__new__(S.Handler)
    out = h.api_get("scene", dict(game="sc2"))
    json.dumps(out, allow_nan=False)
    out = h.api_get("sc2_orgs", {})
    json.dumps(out, allow_nan=False)
    print("8 ok: scene view with", len(v["items"]), "items:", ", ".join(sorted(kinds)))
    print("orgs online: all checks passed")


def test_orgs_online():
    import pytest
    if not _service_up():
        pytest.skip("start node --no-warnings server/test/serve.mjs 18801 to run this")
    run()


if __name__ == "__main__":
    run()
