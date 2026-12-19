"""Bots whispering you first, on the SHARED ladder as a REGISTERED player, against a local copy of the service with its
stand-in model and every event allowed to start one (the caps still apply). Start it first, from the repo root:
  KL_FAKE_AI=1 DM_CHANCE=1 node --no-warnings server/test/serve.mjs 18801
then:  KL_ONLINE_URL=http://127.0.0.1:18801 python -m pytest -q app/tests/test_botdm_online.py
Skipped under pytest when nothing answers on that address (or the service there does not write them).

Checks: smart replies on by default; real games start a whisper on the service; /ping brings it to this PC, not while a
game is running; it lands in the bot's whisper thread and you can answer it (the answer comes from the service's
smart replies); org news from this PC; a check-in after a day away; every view JSON-serialisable."""
import json
import os
import tempfile
import time
import urllib.request

os.environ.setdefault("KL_ONLINE_URL", "http://127.0.0.1:18801")
os.environ.setdefault("KL_LICENSE_KEY", "KURO-TEST-TEST-TEST-TEST")


def _svc(path, body=None):
    req = urllib.request.Request(os.environ["KL_ONLINE_URL"] + path, data=None if body is None else json.dumps(body).encode(),
                                 headers={"content-type": "application/json", "x-admin-key": "test", "user-agent": "KuroLadder/9.9.9"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode())


def _sql(q):
    return _svc("/admin/sql", dict(sql=q))


def _service_ready():
    try:
        _svc("/world")
        _sql("SELECT COUNT(*) n FROM bot_dms")
        return True
    except Exception:
        return False


def run():
    os.environ["KL_DATA"] = tempfile.mkdtemp()
    os.environ.pop("KL_NO_WORLD", None)
    from kuroladder import botdm
    from kuroladder.online import OnlineLadder
    from kuroladder.social_sc2 import Sc2Social
    from kuroladder.core import data_dir
    L = OnlineLadder(os.path.join(data_dir(), "ladder_online.db"))      # where the app keeps it (smart replies read the token there)
    L.onboard("Dmtest" + str(int(time.time()) % 100000), "unsure", "zerg")
    token = L.account().get("token")
    assert token, "registered on the service"
    pid = int(token.split(".")[0])
    for _ in range(60):
        L.sync(force=True)
        if L.sim.bots and L.world:
            break
        time.sleep(1)
    S = Sc2Social(L, True)
    L.on_ranked_result = S.result
    v = S.view()
    assert v["smart"] is True, "smart replies are on by default"
    json.dumps(v, allow_nan=False)
    L.sync(force=True)
    assert time.time() - getattr(L, "dm_service_at", 0) < 60, "the service answers /ping with a dms list"
    assert botdm.service_writes(L)

    def find():
        for _ in range(40):                     # the local service's bots are mostly in games now and then: wait a little
            try:
                return L.find_match("ranked", "zerg")
            except ValueError as e:
                if "Nobody is free" not in str(e):
                    raise
                time.sleep(2)
        raise AssertionError("nobody free on the local service")

    def play(outcome):
        find()
        c = L.current
        bid = c["bot_id"]
        L.process_result(c, dict(outcome=outcome, duration=30, reason=""))
        L.current = None
        return bid

    def deliver():
        """The chat's clock, twice: what /ping brought goes in the queue, then (due now) into the thread."""
        with S.lock:
            S.tick()
            for q in S._dm_queue:
                q[0] = time.time()
            S.tick(time.time() + 1)

    def rows():
        return _sql("SELECT id, bot, kind, text, sent, due FROM bot_dms WHERE pid=%d ORDER BY id" % pid)

    def ready_now():
        _sql("UPDATE bot_dms SET due=0 WHERE pid=%d AND sent=0 RETURNING id" % pid)
        _svc("/admin/tick", dict(steps=1, clans=False))

    # ---- two real games: the service starts one, from the bot of the second
    play("win")
    assert not rows(), "one game is not enough"
    b2 = play("loss")
    for k in range(6):                       # (with DM_CHANCE=1 the second game starts it; otherwise a few more)
        if rows():
            break
        b2 = play("win" if k % 2 else "loss")
    r = rows()
    assert len(r) == 1 and r[0]["bot"] == b2 and r[0]["kind"] in ("postgame", "promo", "streak"), r
    ready_now()
    r = rows()
    assert r[0]["text"], "written by the cron: " + json.dumps(r)
    # not while a game is running: the ping says so and the service keeps it
    find()
    L.current["phase"] = "playing"
    L.sync(force=True)
    assert rows()[0]["sent"] == 0, "kept while he plays"
    L.current = None
    L.net.call("/cancel", {})                 # (the game is called off: the service lets the bot go)
    L.sync(force=True)
    assert rows()[0]["sent"] > 0, "handed over after the game"
    deliver()
    ch = "w:%d" % r[0]["bot"]
    v = S.view(ch)
    json.dumps(v, allow_nan=False)
    assert [m["text"] for m in v["messages"] if m["sender"] == r[0]["bot"]] == [r[0]["text"]], v["messages"]
    assert any(t["channel"] == ch and t["unread"] == 1 for t in v["threads"]), v["threads"]
    print("1 ok: a game's whisper arrived:", r[0]["kind"], repr(r[0]["text"]))

    # ---- he answers: smart replies (on by default) send the thread, the service's model answers
    S.do("say", channel=ch, text="gg, want a rematch later?")
    got = None
    for _ in range(80):
        time.sleep(0.25)
        with S.lock:
            for q in S.queue:
                q[0] = 0
            S.tick()
        msgs = S.view(ch)["messages"]
        got = [m for m in msgs if m["sender"] == r[0]["bot"] and m["text"] != r[0]["text"]]
        if got:
            break
    assert got and got[-1]["text"].startswith("whisper reply"), "the service's smart reply: %s" % msgs
    print("2 ok: he answered, the bot replied:", repr(got[-1]["text"]))

    # ---- org news from this PC: a player of that org
    for o in ("win", "loss"):
        play(o)
    with S.lock:
        pass
    # the game rows are ready (one per two games); hand them over first so the org message is not "one waiting"
    ready_now(); L.sync(force=True)
    org_bot = next(i for i in L.sim.bots if i > 0 and i != b2)
    botdm.queue_event(L, "scout", "Tidal", org_bot, "+300 MMR in a week")
    L.sync(force=True)
    sc = [x for x in rows() if x["kind"] == "scout"]
    assert sc and sc[0]["bot"] == org_bot, rows()
    ready_now(); L.sync(force=True)
    deliver()
    msgs = S.view("w:%d" % org_bot)["messages"]
    assert msgs and msgs[-1]["text"] == [x for x in rows() if x["kind"] == "scout"][0]["text"], msgs
    print("3 ok: org news:", repr(msgs[-1]["text"]))

    # ---- a day away: a bot friend checks in
    friend = next(i for i in L.sim.bots if i > 0 and i not in (b2, org_bot))
    with S.lock:
        S.db.execute("INSERT OR REPLACE INTO friends VALUES (?,?,?,?)", (friend, "friend", time.time(), ""))
        S.db.commit()
    _sql("UPDATE players SET last_seen=%d WHERE id=%d RETURNING id" % (time.time() - 2 * 86400, pid))
    L.sync(force=True)
    ci = [x for x in rows() if x["kind"] == "checkin"]
    assert ci and ci[0]["bot"] == friend, rows()
    ready_now(); L.sync(force=True)
    deliver()
    ci = [x for x in rows() if x["kind"] == "checkin"]
    v = S.view("w:%d" % friend)
    assert v["messages"] and v["messages"][-1]["text"] == ci[0]["text"]
    json.dumps(v, allow_nan=False)
    diag = _svc("/convos?game=sc2&diag=1")["diag"]["dms"]
    json.dumps(diag)
    print("4 ok: check-in:", repr(ci[0]["text"]), "| service:", json.dumps({k: diag[k] for k in ("calls_today", "by_model", "written_lines", "last_24h")}))
    texts = [x["text"] for x in rows() if x["text"]]
    assert len(set(texts)) == len(texts), texts
    print("botdm online: all checks passed")


def test_botdm_online():
    import pytest
    if not _service_ready():
        pytest.skip("start KL_FAKE_AI=1 DM_CHANCE=1 node --no-warnings server/test/serve.mjs 18801 to run this")
    if not _svc("/admin/sql", dict(sql="SELECT 1 AS x")) or os.environ.get("KL_SKIP_DM_ONLINE"):
        pytest.skip("no admin sql")
    run()


if __name__ == "__main__":
    run()
