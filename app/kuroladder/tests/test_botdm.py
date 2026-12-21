"""Bots whispering you first (botdm.py): only from real events, rare, never in a game, never the same line, threads you
can answer; on the shared ladder the service writes them and this PC only delivers. Smart replies are on by default.
Run:  python -m pytest -q app/kuroladder/tests/test_botdm.py"""
import json, os, random, sys, tempfile, threading, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from kuroladder import botdm, social
from kuroladder import social_sc2 as S2
from kuroladder.core import league_label


import pytest


@pytest.fixture(autouse=True)
def _no_downloads(monkeypatch):
    monkeypatch.setenv("KL_NO_CONVOS", "1")            # no conversations fetched from a service in these tests


class FakeLadder:
    def __init__(self):
        self.online = False
        self.current = None
        self.last_ranked = None
        self.p = dict(name="Kuro", mmr=2000.0, ranked=True, streak=0, last_opps=[], placements_left=0)

    def player(self):
        return dict(self.p)


class Fake(botdm.BotDMs, social.SocialBase):
    GENERAL, REPLY, REPLY_DEFAULT = dict(lfg=["lfg"], win=["win"], loss=["loss"], banter=["banter"], tilted=["tilted"]), [(r"\bhi\b", ["yo"])], ["reply"]
    WHISPER, WHISPER_PLAY, REQUEST_NOTE, PARTY = S2.WHISPER, S2.WHISPER_PLAY, ["gg"], dict(leave=["bye"])
    REPLY_LINES = S2.REPLY_LINES
    CONVO_GAME = "sc2"

    def __init__(self, path, L=None, kv=None):
        self.L = L or FakeLadder()
        self.bots = {i: dict(id=i, name="Bot%d" % i, race="zerg", mmr=2000 + i, streak=0, manner="toxic" if i == 2 else "friendly") for i in range(1, 9)}
        self.online_ids, self.busy_ids, self._kv = {i: 1 for i in range(1, 9)}, set(), kv if kv is not None else {}
        super().__init__(social.DB(path, threading.RLock()))
        self.rng = random.Random(5)
        self.dm_init()

    kv = lambda self, k, default=None: json.loads(json.dumps(self._kv.get(k, default)))
    set_kv = lambda self, k, v: self._kv.__setitem__(k, json.loads(json.dumps(v)))
    me = lambda self: dict(name="Kuro", role="Zerg", label="gold 1 player")
    top_name = lambda self: "top"
    fields = lambda self, b: {}
    mins_left = lambda self, bid: 7
    row = lambda self, b: dict(b)
    keep_online = lambda self, bid: None

    def whisper_facts(self, b):
        return dict(ranked=True, streak=0, games=10, manner="neutral", last=None, fmt=dict(league="Gold 2", mmr=2000, games=10, record="5-5", streak=0,
                    streak_text="up and down", race="zerg", medal_me="gold 1 player", matchup="ZvT"), send=dict(race="zerg"))

    def tick(self, now=None):
        now = now or time.time()
        social.SocialBase.tick(self, now)
        self.dm_tick(now)
        self.db.commit()


def whispers(s, bid=None):
    q = "SELECT channel, sender, text FROM chat WHERE channel LIKE 'w:%'" + (" AND sender=%d" % bid if bid else "") + " ORDER BY id"
    return [dict(r) for r in s.db.execute(q).fetchall()]


def flush(s, later=200):
    for q in s._dm_queue:
        q[0] = time.time()
    s.tick(time.time() + later)


def game(s, bid, won, mins=11, map_key="PylonLE"):
    s.L.last_ranked = dict(bot_id=bid, map=map_key, duration=mins * 60, ts=time.time())
    s.L.p["last_opps"] = (s.L.p["last_opps"] + [bid])[-10:]
    return s.dm_after_game(s.bots[bid], won)


def test_smart_replies_on_by_default(monkeypatch):
    from kuroladder import server as _srv
    with tempfile.TemporaryDirectory() as tmp:
        s = Fake(os.path.join(tmp, "a.db"))
        monkeypatch.setattr(_srv, "dev_cfg", lambda: {"admin_key": "owner"})
        assert s.smart_on(), "the owner's copy, a save that never touched the box: on"
        monkeypatch.setattr(_srv, "dev_cfg", lambda: {})
        assert not s.smart_on(), "a friend's copy: off until ticked"
        s.set_smart(False)
        assert not s.smart_on()
        s.set_smart(True)
        assert s.smart_on()


def test_games_rare_real_and_never_in_a_game(monkeypatch):
    monkeypatch.setattr(botdm, "CHANCE", {k: 1.0 for k in botdm.CHANCE})
    with tempfile.TemporaryDirectory() as tmp:
        s = Fake(os.path.join(tmp, "a.db"))
        assert game(s, 1, True) == "too soon after the last", "one game is not enough"
        assert game(s, 2, True) == "postgame"
        q = s._dm_queue[0]
        assert q[1] == 2, "the bot he just played"
        assert q[3] in botdm.LINES["postgame_lost_salty"] + botdm.LINES["postgame_lost"] or "Pylon" in q[3] or "11 min" in q[3], q
        assert game(s, 3, False) == "one is waiting"
        # never while a game is running
        s.L.current = dict(phase="playing")
        flush(s)
        assert not whispers(s), "held while he plays"
        s.L.current = dict(phase="found")
        flush(s)
        assert not whispers(s), "and while a match is found"
        s.L.current = None
        flush(s)
        w = whispers(s)
        assert len(w) == 1 and w[0]["channel"] == "w:2" and w[0]["sender"] == 2
        # the thread goes on: he can answer a bot who is not his friend once it whispered him
        s.say("w:2", "gg man")
        assert any(r["sender"] == 0 for r in whispers(s))
        try:
            s.say("w:5", "hi")
            raise AssertionError("a bot who never whispered him and is no friend")
        except ValueError:
            pass
        # the daily cap, and at most one per two games
        for i in range(40):
            game(s, 1 + i % 8, i % 3 == 0)
            flush(s)
        st = s._dm_state()
        day = [x for x in st["log"] if time.time() - x[0] < 86400]
        assert len(day) == botdm.CAP_DAY, len(day)
        texts = [x[3] for x in st["log"]]
        posted = {botdm.norm(r["text"]) for r in whispers(s) if r["sender"] != 0}
        assert len(set(texts)) == len(texts) and set(texts) <= posted, "no line twice: %s" % texts
        json.dumps(st, allow_nan=False)


def test_promotion_streak_checkin_and_orgs(monkeypatch):
    monkeypatch.setattr(botdm, "CHANCE", {k: 1.0 for k in botdm.CHANCE})
    with tempfile.TemporaryDirectory() as tmp:
        kv = {}
        s = Fake(os.path.join(tmp, "a.db"), kv=kv)
        game(s, 1, True)                                  # the league he is in is known now
        s.L.p["mmr"] = 4800.0
        assert game(s, 2, True) == "promo"
        q = s._dm_queue[0]
        assert q[1] == 1, "someone he played lately notices"
        word = league_label(4800).split(" ")[0].lower()
        assert word in q[3].lower(), q
        flush(s)
        s.L.p["streak"] = 5
        game(s, 3, True)
        assert game(s, 4, True) == "streak"
        assert "5" in s._dm_queue[0][3]
        flush(s)
        # org news (orgs.py): a player of that org, the org's name
        botdm.queue_event(s.L, "scout", "Tidal", 6, "+300 MMR in a week")
        flush(s)
        flush(s)
        w = whispers(s, 6)
        assert w and "tidal" in w[-1]["text"].lower(), w
        botdm.queue_event(s.L, "scout", "Tidal", 7, "again")
        flush(s); flush(s)
        assert not whispers(s, 7), "one org message of a kind a day"
        # a day away: a friend checks in
        s.db.execute("INSERT INTO friends VALUES (8,'friend',0,'')")
        s.db.commit()
        st = s.kv("dm"); st["active"] = time.time() - 3 * 86400; s.set_kv("dm", st)
        s2 = Fake(os.path.join(tmp, "a.db"), L=s.L, kv=kv)
        flush(s2); flush(s2)
        w = whispers(s2, 8)
        assert w and w[-1]["text"] in [l.replace("{days}", "3") for l in botdm.LINES["checkin"]], w
        s3 = Fake(os.path.join(tmp, "a.db"), L=s.L, kv=kv)
        flush(s3); flush(s3)
        assert len(whispers(s3, 8)) == 1, "no second check-in"


def test_shared_ladder_service_writes_them(monkeypatch):
    monkeypatch.setattr(botdm, "CHANCE", {k: 1.0 for k in botdm.CHANCE})
    with tempfile.TemporaryDirectory() as tmp:
        L = FakeLadder()
        L.online = True
        s = Fake(os.path.join(tmp, "a.db"), L=L)
        assert botdm.service_writes(L), "right after the start the service gets the first word"
        botdm.received(L, [dict(bot=3, kind="postgame", text="gg, that one was sweaty"), dict(bot=999, text="who"), dict(bot=4, text="")])
        game(s, 1, True)
        assert game(s, 2, True) == "service", "the service saw the same games"
        assert not [q for q in s._dm_queue if q[2] == "postgame" and q[1] == 2]
        L.current = dict(phase="playing")
        flush(s)
        assert not whispers(s)
        L.current = None
        flush(s, later=20)
        w = whispers(s)
        assert [(x["sender"], x["text"]) for x in w] == [(3, "gg, that one was sweaty")], "an unknown bot or an empty line is skipped"
        botdm.received(L, [dict(bot=3, kind="postgame", text="GG, that one was sweaty!")])
        flush(s, later=20)
        assert len(whispers(s)) == 1, "never the same line twice"
        # org events wait for /ping while the service writes; written here when it stops answering
        botdm.queue_event(L, "trial", "Tidal", 5, "climb")
        flush(s)
        assert not whispers(s, 5)
        L.dm_service_at = time.time() - 3600
        L.dm_started = time.time() - 3600
        flush(s); flush(s)
        assert whispers(s, 5) and "tidal" in whispers(s, 5)[0]["text"].lower()


def test_lines_are_safe_and_match_the_service():
    import re
    src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), "server", "src", "botdms.js"), encoding="utf-8").read()
    for key, lines in botdm.LINES.items():
        for l in lines:
            assert json.dumps(l) in src, "the same line on the service: " + l
            assert not re.search(r"https?:|www\.|@|discord|real person|staff|admin", l, re.I), l
    assert botdm.line_for("checkin", dict(days=1), set(), random.Random(1)) in ("yo, haven't seen you on in a while", "you alive? ladder's been weird without you", "back? been a minute")
    assert botdm.line_for("postgame", dict(won=False), set(), random.Random(1)) in [l for l in botdm.LINES["postgame_won"] if "{" not in l]
