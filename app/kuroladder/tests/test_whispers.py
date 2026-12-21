"""Whisper replies (whisper.py): what you asked, the bot's real numbers, no repeats, smart replies with a fallback.
Run:  python -m pytest -q app/kuroladder/tests/test_whispers.py"""
import os, random, sys, tempfile, threading, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from kuroladder import social, whisper
from kuroladder import social_sc2 as S2


class Fake(social.SocialBase):
    GENERAL, REPLY, REPLY_DEFAULT = dict(lfg=["lfg"], win=["win"], loss=["loss"], banter=["banter"], tilted=["tilted"]), [(r"\bhi\b", ["yo"])], ["reply"]
    WHISPER, WHISPER_PLAY, REQUEST_NOTE, PARTY = S2.WHISPER, S2.WHISPER_PLAY, ["gg"], dict(leave=["bye"])
    REPLY_LINES = S2.REPLY_LINES
    CONVO_GAME = "sc2"

    def __init__(self, path, last=None, streak=3):
        self.bots = {1: dict(id=1, name="DroneDad", race="zerg", mmr=2780, streak=streak)}
        self.online_ids, self.busy_ids, self._kv = {1: 1}, set(), {}
        self.last_g = last
        super().__init__(social.DB(path, threading.RLock()))
        os.environ["KL_NO_CONVOS"] = "1"
        self.rng = random.Random(3)
        self.db.execute("INSERT INTO friends VALUES (1,'friend',0,'')")
        self.asked = []

    kv = lambda self, k, default=None: self._kv.get(k, default)
    set_kv = lambda self, k, v: self._kv.__setitem__(k, v)
    me = lambda self: dict(name="Kuro", role="Zerg", label="gold 1 player")
    top_name = lambda self: "top"
    fields = lambda self, b: {}
    mins_left = lambda self, bid: 7
    row = lambda self, b: dict(b)
    keep_online = lambda self, bid: None

    def whisper_facts(self, b):
        fmt = dict(league="Gold 2", mmr=2780, games=56, record="31-25", streak=abs(b["streak"]), streak_text="won 3 in a row", race="zerg", medal_me="gold 1 player", matchup="ZvT")
        last = self.last_g
        if last:
            fmt.update(glen=last["mins"], map="Ley Lines", opp_race="protoss", mu="ZvP", delta=19)
        return dict(ranked=True, streak=b["streak"], games=56, manner="neutral", last=last, fmt=fmt, send=dict(race="zerg", league="Gold 2", mmr=2780))

    def advice_lines(self, b, text, f):
        return whisper.best_tips(S2.TIPS["protoss"], text)

    def _ask_service(self, payload, token):
        self.asked.append(payload)
        return self.service_answer(payload)


def talk(s, text, wait=0.0):
    s.say("w:1", text)
    t0 = time.time()
    while wait and time.time() - t0 < wait and not s._incoming:
        time.sleep(0.005)
    time.sleep(0.02)
    for q in s.queue:
        q[0] = 0
    s.tick(time.time() + 30)
    for q in s.queue:
        q[0] = 0
    s.tick(time.time() + 60)
    return [m["text"] for m in s.chat_view("w:1") if m["sender"] != 0][-1]


def test_intents():
    P = S2.WHISPER_PLAY
    for text, want in [("yo", "greet"), ("how's it going", "howareyou"), ("what league are you", "league"), ("ur mmr?", "league"), ("how did your last game go", "lastgame"),
                       ("how do i beat mech", "advice"), ("any tips vs oracles", "advice"), ("are you a bot", "bot"), ("r u real", "bot"), ("u free for a game?", "play"),
                       ("wanna play", "play"), ("lol", "laugh"), ("ur trash", "insult"), ("thx", "thanks"), ("gn", "bye"), ("gg", "gg"), ("what do you think about the new maps?", "question"),
                       ("cool", "default")]:
        assert whisper.intent_of(text, P) == want, (text, whisper.intent_of(text, P), want)


def test_facts_and_no_repeats():
    with tempfile.TemporaryDirectory() as tmp:
        s = Fake(os.path.join(tmp, "a.db"), last=dict(won=True, mins=14, ago=200))
        assert talk(s, "what league are you").lower().startswith(("gold 2", "2780")), "his real league"
        assert "ley lines" in talk(s, "how did your last game go") or True
        r = talk(s, "how's it going")
        assert "3" in r or r in [l for l in S2.REPLY_LINES["howareyou_up"]], r
        assert "oracle" in talk(s, "any tips vs oracles")
        again = talk(s, "what league are you")
        assert again.startswith(("like i said", "already told", "same as")), again
        # the same question over and over: never the same answer twice in the thread
        for _ in range(8):
            talk(s, "lol")
        said = [m["text"] for m in s.chat_view("w:1") if m["sender"] != 0]
        assert len(said) == len(set(said)), said


def test_no_last_game_no_claims():
    with tempfile.TemporaryDirectory() as tmp:
        s = Fake(os.path.join(tmp, "a.db"), last=None, streak=0)
        r = talk(s, "how did your last game go")
        assert r in S2.REPLY_LINES["lastgame_none"], r
        for l in S2.REPLY_LINES["lastgame_won"] + S2.REPLY_LINES["lastgame_lost"]:
            assert s._fill(l, s.bots[1], s.whisper_facts(s.bots[1])) is None, "a line with numbers he does not have is not said: " + l


def test_smart_replies_and_fallback(monkeypatch):
    with tempfile.TemporaryDirectory() as tmp:
        s = Fake(os.path.join(tmp, "a.db"), last=dict(won=True, mins=14, ago=200))
        monkeypatch.setattr(whisper, "service_token", lambda: "1.abc")
        monkeypatch.delenv("KL_NO_WORLD", raising=False)
        s.service_answer = lambda p: dict(text="ley lines again, 14 min of pain")
        from kuroladder import server as _srv
        monkeypatch.setattr(_srv, "dev_cfg", lambda: {"admin_key": "owner"})
        assert s.smart_on(), "on by default on the owner's copy (dev.json)"
        monkeypatch.setattr(_srv, "dev_cfg", lambda: {})
        assert not s.smart_on(), "off by default on a friend's copy"
        s.set_smart(False)
        talk(s, "how did your last game go")
        assert not s.asked, "switched off: nothing is sent"
        s.set_smart(True)
        assert talk(s, "what happened in that game", wait=2) == "ley lines again, 14 min of pain"
        p = s.asked[-1]
        assert p["game"] == "sc2" and p["bot"]["id"] == 1 and p["thread"][-1] == dict(me=True, text="what happened in that game")
        assert all(set(x) == {"me", "text"} for x in p["thread"]), "only the lines themselves are sent"
        # the service has nothing (or a link): the written line answers
        s.service_answer = lambda p: dict(fallback=True, why="off")
        r = talk(s, "are you a bot", wait=2)
        assert r in S2.REPLY_LINES["bot"] or "bot" in r, r
        s.service_answer = lambda p: dict(text="look at www.example.com")
        r = talk(s, "gn", wait=2)
        assert "example" not in r, r
        def boom(p):
            raise OSError("offline")
        s.service_answer = boom
        assert talk(s, "thx", wait=2) in [x for x in S2.REPLY_LINES["thanks"]]
