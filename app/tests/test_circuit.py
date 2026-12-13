"""The pro circuit (v2): every tier is earned. The Legend League, Challengers forming from it, the Pro League
forming from Challengers a full act later, the movers, the World Cup only once there are pros, and the one-time
migration of saves whose Pro League was filled from the ladder.
python -m pytest -q tests/test_circuit.py   (or: python -m tests.test_circuit)"""
import json
import os
import random
import tempfile
import time

from kuroladder import events as ev
from kuroladder.circuit import LEGEND_MIN_GAMES, MOVERS, T1_SIZE, T2_SIZE, saturdays

DAY = 86400


def fresh_ladder(seed=7):
    """A private ladder that has taken shape, on its own data folder, with the act under the test's control."""
    os.environ["KL_DATA"] = tempfile.mkdtemp()
    from kuroladder.game import Ladder
    L = Ladder()
    L.onboard("Tester", "unsure", "zerg")
    rng = random.Random(seed)
    for b in L.sim.bots.values():
        b["s_wins"], b["s_losses"] = 3, 2
        b["mmr"] = rng.uniform(1500, 5400)
        b["season_peak"] = b["mmr"]
    L.sim.invalidate()
    L.refresh_lines(force=True)
    now = time.time()
    act = dict(key="2030-01", start=now - 20 * DAY, end=now + 10 * DAY, no=0)
    L.act_info = lambda t=None: dict(act)
    return L, act, now


def ranked(L, mmr=3600.0):
    p = L.player()
    for e in p["races"].values():
        e["ranked"], e["season_peak"] = True, mmr
    p["ranked"], p["season_peak"], p["mmr"] = True, mmr, mmr
    L.save_player(p)


def win_out(L, eid):
    """Win every game of the player's bracket."""
    e = L.events.get(eid)
    st = e["state"]
    while ev.pending_player_match(st):
        ev.report_player_game(st, True, dict(map="x", dur=600))
        ev.progress(st, L.sim)
    L.events.save(eid, st)
    p = L.player()
    out = L.finish_event(eid, st, p)
    L.save_player(p)
    return out


def play_legend(L, outcome):
    """One real Legend League game through the normal match flow."""
    cur = L.find_match("legend", "zerg")
    assert cur["mode"] == "legend" and cur["legend"] and cur["stakes"] is None, cur
    c = L.current
    mid = L.process_result(c, dict(outcome=outcome, duration=600, reason=""))
    L.current = None
    return c, mid


def kinds_in(L, key):
    return [r["kind"] for r in L.store.q("SELECT kind FROM events WHERE season=?", (key,))]


def next_act(L, act, months=1, days=28):
    act.update(key=f"2030-{int(act['key'][5:]) + months:02d}", start=act["end"], end=act["end"] + days * DAY, no=act["no"] + 1)


# --------------------------------------------------------------------------- the whole road, act by act
def test_circuit_is_earned():
    L, act, now = fresh_ladder()
    C = L.circuit

    # 1. the first act: no Pro League, no Challengers, nobody wears a pro mark; the Legend League runs
    C.tick(now, force=True)
    c = C.state()
    assert c["t1"] == [] and c["t2"] == [], (c["t1"], c["t2"])
    assert not {"pro_league", "challengers", "kwc"} & set(kinds_in(L, "2030-01"))
    assert all(not L.row(b, 1)["pro"] for b in list(L.sim.bots.values())[:300])
    assert not L.player_view()["pro"] and C.tier() is None
    assert sum(v[1] + v[2] for v in C.legend()["m"].values() if v) == 0, "the league opened now: no games played out from the act's start"
    C.tick(now + 4 * DAY, force=True)       # four days of Legend League later
    g = C.legend()
    line = C.legend_line()
    assert all(L.sim.bots[int(k)]["mmr"] >= line - 400 for k in g["m"] if k != "0"), "Platinum 1 and up only"
    ranked(L, line - 300)
    assert "Platinum 1" in (C.legend_why_not() or ""), C.legend_why_not()
    p = L.player()
    p["races"] = {r: e for r, e in p["races"].items() if r == "zerg"}
    p["races"]["zerg"].update(ranked=False)
    p["ranked"] = False
    L.save_player(p)
    bots_in = [k for k in g["m"] if k != "0"]
    assert 100 <= len(bots_in) <= 400, len(bots_in)
    assert sum(v[1] + v[2] for v in g["m"].values()) > 500, "the bots have been playing it"
    rows = C.legend_rows()
    assert rows[0]["placed"] and rows[0]["rating"] > 1000 and rows[-1]["rating"] < 1200
    v = L.events_view()["circuit"]
    assert v["stage"] == "legend" and not v["started"] and v["league"] == [] and v["challengers"] == []
    assert v["legend"]["top"] and v["legend"]["members"] == len(rows)
    assert not v["kwc"]["pro_league"]
    try:
        L.start_event("challengers")
        raise AssertionError("no more Challengers Opens")
    except ValueError as e:
        assert "Legend League" in str(e)
    assert C.tick(now, force=True) == 0, "running it again makes nothing"

    # 2. your own Legend League games: closed until you are ranked, then real games that never touch MMR
    try:
        L.find_match("legend", "zerg")
        raise AssertionError("not ranked yet")
    except ValueError as e:
        assert "placements" in str(e)
    assert not v["legend"]["can_play"] and v["legend"]["why"]
    ranked(L)
    mmr = L.player()["mmr"]
    c1, mid = play_legend(L, "win")
    g = C.legend()
    assert g["m"]["0"][1] == 1 and g["m"]["0"][0] > 1000
    assert L.player()["mmr"] == mmr, "Legend games never change MMR"
    m = L.match(mid)
    assert m["kind"] == "legend" and m["score"]["legend"]["delta"] > 0, m.get("score", {}).get("legend")
    for i in range(LEGEND_MIN_GAMES):
        play_legend(L, "win" if i % 4 else "loss")
    me = C.legend_me()
    assert me["placed"] and me["place"] and me["games"] == LEGEND_MIN_GAMES + 1
    assert L.player()["mmr"] == mmr and L.player()["s_wins"] == 0, "nor the ranked record"
    assert L.events_view()["circuit"]["legend"]["place"] == me["place"]
    # say you kept winning: you finish the act near the top
    g = C.legend()
    g["m"]["0"][0] = max(r[0] for r in g["m"].values()) + 300
    L.store.set("legend", g)

    # 3. the act ends: the Legend League's top 32 form Challengers, you among them; still no Pro League
    next_act(L, act)
    C.tick(act["start"] + 3600, force=True)
    c = C.state()
    old_legend = [r["pid"] for r in c["legend_last"]["rows"]]       # its last games were played out first
    assert len(c["t2"]) == T2_SIZE and c["t2"] == old_legend, "the old act's top 32"
    assert 0 in c["t2"] and c["t1"] == [] and c["t2_since"] == "2030-02"
    assert c["log"][0]["formed"] == "challengers" and c["legend_last"]["key"] == "2030-01"
    assert C.tier() == "t2" and not L.player_view()["pro"]
    assert C.legend()["key"] == "2030-02" and "0" not in C.legend()["m"], "the Legend League starts over"
    assert any("You made Challengers" in i["text"] for i in L.living.inbox()["items"])
    v = L.events_view()["circuit"]
    assert v["stage"] == "challengers" and v["pro_due"] and len(v["challengers"]) == T2_SIZE and v["league"] == []

    # 4. Challengers Weeks: two brackets of 16 every Saturday; yours waits for you
    sats = saturdays(act["start"], act["end"])
    C.tick(sats[0] + 60, force=True)
    weekly = L.store.q("SELECT name, status FROM events WHERE season='2030-02' AND kind='challengers'")
    assert len(weekly) == 2 and {w["name"] for w in weekly} == {"Challengers Week 1, Group A", "Challengers Week 1, Group B"}, weekly
    run = L.events.active()
    assert run and run["kind"] == "challengers" and ev.pending_player_match(run["state"]), run and run["kind"]
    assert not {"pro_league", "kwc"} & set(kinds_in(L, "2030-02"))
    out = win_out(L, run["id"])
    assert out["place"] == "Champion" and L.player()["trophies"].get("challengers:Champion") == 1
    C.tick(act["end"] - 3600, force=True)
    while L.events.active():                            # your last week's bracket: withdraw, so the table is final
        L.leave_event()
    assert kinds_in(L, "2030-02").count("challengers") == 2 * len(sats)
    table = C.challengers_rows("2030-02")
    assert len(table) == T2_SIZE and table[0]["points"] > 0

    # 5. the next act: Challengers has played a full act, so its top 16 form the Pro League
    top16 = [r["pid"] for r in table[:T1_SIZE]]
    next_act(L, act)
    C.tick(act["start"] + 3600, force=True)
    c = C.state()
    assert c["t1"] == top16, (c["t1"], top16)
    assert len(c["t2"]) == T2_SIZE and not set(c["t1"]) & set(c["t2"]), "Challengers fills up to 32 from the Legend League"
    assert c["log"][0]["formed"] == "pro" and len(c["log"][0]["chl_up"]) == T2_SIZE - (T2_SIZE - T1_SIZE)
    assert all(L.row(L.sim.bots[pid], 1)["pro"] for pid in c["t1"] if pid)
    assert L.events_view()["circuit"]["stage"] == "pro"

    # 6. weeks with both tiers, then the movers: top 4 of Challengers up, bottom 4 pros down,
    #    bottom 4 of Challengers back to the Legend League, the best of the Legend League up
    C.tick(act["end"] - 6 * DAY, force=True)       # act no 2 is an episode's last: the World Cup is played
    k = kinds_in(L, "2030-03")
    assert "pro_league" in k and "challengers" in k and k.count("kwc") == 1, k
    while L.events.active():
        L.leave_event()
    old_t1, old_t2 = list(C.state()["t1"]), list(C.state()["t2"])
    chl = [r["pid"] for r in C.challengers_rows("2030-03")]
    ups, chl_down = chl[:MOVERS], chl[-MOVERS:]
    downs = [r["pid"] for r in C.league_rows("2030-03")][-MOVERS:]
    next_act(L, act)
    C.tick(act["start"] + 3600, force=True)
    c = C.state()
    assert len(c["t1"]) == T1_SIZE and len(c["t2"]) == T2_SIZE
    assert set(ups) <= set(c["t1"]) and not set(downs) & set(c["t1"])
    assert set(downs) <= set(c["t2"]) and not set(chl_down) & set(c["t2"])
    e = c["log"][0]
    assert [x["pid"] for x in e["up"]] == ups and len(e["down"]) == MOVERS and len(e["chl_down"]) == MOVERS
    legend_up = [x["pid"] for x in e["chl_up"]]
    assert len(legend_up) == MOVERS and set(legend_up) <= set(c["t2"]) and not set(legend_up) & (set(old_t1) | set(old_t2))
    last = [r["pid"] for r in c["legend_last"]["rows"]]
    seen = [pid for pid in last if pid in legend_up]
    assert seen == legend_up[:len(seen)], "the best of the Legend League first"
    json.dumps(c), json.dumps(C.legend()), json.dumps(L.events_view())


def test_no_world_cup_without_a_pro_league():
    L, act, now = fresh_ladder(seed=3)
    act["no"] = 2                                       # an episode's last act, its last days
    L.circuit.tick(act["end"] - 2 * DAY, force=True)
    assert "kwc" not in kinds_in(L, "2030-01") and L.circuit.state()["kwc"] == []


def test_too_few_in_the_legend_league():
    """Challengers only forms once at least 16 have been placed in the Legend League."""
    L, act, now = fresh_ladder(seed=5)
    act.update(start=now - 3600, end=now + 3600)        # a two-hour act: nobody gets placed in it
    C = L.circuit
    C.tick(now, force=True)
    assert not any(r["placed"] for r in C.legend_rows())
    next_act(L, act)
    C.tick(act["start"] + 60, force=True)
    assert C.state()["t2"] == [] and C.state()["t1"] == []


def test_migration_of_an_old_save():
    L, act, now = fresh_ladder(seed=11)
    C = L.circuit
    # a save from before: the Pro League filled from the ladder's top 16, Challengers weeks already played
    top = sorted(L.sim.bots.values(), key=lambda b: -b["mmr"])[:16]
    L.store.set("circuit", dict(key="2030-01", t1=[b["id"] for b in top], acts={"2030-01": 0}, done=[1, 2], kwc=[],
                                log=[dict(key="2029-12", up=[], down=[], champion=None, ts=now)], opens=[1]))
    C._pros = None
    others = [b for b in L.sim.bots.values() if b["id"] not in {x["id"] for x in top}][:15]
    st = ev.new_state("challengers", [ev.entrant(b, 0) for b in others] + [dict(pid=0, name="Tester", clan="", race="zerg", mmr=3000, seed=0)])
    while ev.pending_player_match(st):
        ev.report_player_game(st, True, dict(map="x", dur=600))
        ev.progress(st, L.sim)
    old = L.store.run("INSERT INTO events (kind,name,created,finished,status,season,state) VALUES (?,?,?,?,?,?,?)",
                      ("challengers_open", "Challengers Open #1", now - DAY, now - DAY, "finished", "2030-01", json.dumps(st)))
    assert L.row(top[0], 1)["pro"] is True, "before: a pro badge"
    C.tick(now, force=True)
    c = C.state()
    assert c["v"] == 2 and c["t1"] == [] and c["t2"] == [] and c["log"] == []
    assert not any(L.row(b, 1)["pro"] for b in top) and not L.player_view()["pro"] and C.tier() is None
    assert C.standings(("challengers", "challengers_open"), "2030-01") == [], "old events count for nothing"
    assert L.events.get(old)["status"] == "finished" and any(e["id"] == old for e in L.events.list(40)), "history stays"
    news = [i["text"] for i in L.living.inbox()["items"]]
    assert sum("every tier is now earned" in t for t in news) == 1
    C.tick(now + 120, force=True)
    assert sum("every tier is now earned" in i["text"] for i in L.living.inbox()["items"]) == 1, "only once"
    assert L.events_view()["circuit"]["stage"] == "legend"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print(name, "ok")
