"""Conversations between bots in general chat (social.py): playback, with the download stubbed.
Run:  python -m pytest -q app/kuroladder/tests/test_convos.py   (or python app/kuroladder/tests/test_convos.py)"""
from contextlib import ExitStack
import json, os, random, sys, tempfile, threading, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
os.environ.pop("KL_NO_WORLD", None); os.environ.pop("KL_NO_CONVOS", None)
from kuroladder import social
from kuroladder.convos import FALLBACK

LINES = dict(lfg=["lfg"], win=["win"], loss=["loss"], banter=["banter"], tilted=["tilted"])


class Fake(social.SocialBase):
    """A room of 30 bots and no ladder behind it."""
    GENERAL, REPLY, REPLY_DEFAULT = LINES, [(r"\bhi\b", ["yo"])], ["reply"]
    WHISPER, WHISPER_PLAY, REQUEST_NOTE, PARTY = dict(default=["x"], open=["x"]), r"\bplay\b", ["gg"], dict(leave=["bye"])
    CONVO_GAME = "sc2"

    def __init__(self, path, served=None, offline=False, seed=1, bots=30):
        self.bots = {i: dict(id=i, name="bot%d" % i) for i in range(1, bots + 1)}
        self.online_ids, self.busy_ids, self._kv = {i: 1 for i in range(1, bots - 5)}, {1, 2, 3}, {}
        self.served, self.offline, self.asked, self.log = served or [], offline, [], []
        super().__init__(social.DB(path, threading.RLock()))
        self.rng = random.Random(seed)

    kv = lambda self, k, default=None: self._kv.get(k, default)
    set_kv = lambda self, k, v: self._kv.__setitem__(k, v)
    me = lambda self: dict(name="Me", role="mid", label="guy")
    top_name = lambda self: "top"
    fields = lambda self, b: {}
    mins_left = lambda self, bid: 0
    row = lambda self, b: dict(b)
    keep_online = lambda self, bid: None

    def _convo_tick(self, now, online):
        """As the app does it, and note which chat lines were said as part of which conversation."""
        last = self.db.execute("SELECT COALESCE(MAX(id), 0) FROM chat").fetchone()[0]
        cid = self.convo["id"] if self.convo else None
        super()._convo_tick(now, online)
        for row in self.db.execute("SELECT text, ts, sender FROM chat WHERE id>? ORDER BY id", (last,)).fetchall():
            assert cid is not None, "a line was said with no conversation going on"
            self.log.append((cid, row["text"], row["ts"], row["sender"]))

    def _convo_download(self, after):
        self.asked.append(after)
        if self.offline:
            raise OSError("no internet")
        return dict(convos=[c for c in self.served if c["id"] > after], latest=max([c["id"] for c in self.served] or [0]))


def script(cid, n, speakers="AB"):
    return dict(id=cid, ts=1.0, topic="t", lines=[dict(who=speakers[i % len(speakers)], text=("c%d line %d %s" % (cid, i, "x" * (i * 9))).strip()) for i in range(n)])


def run(s, start, seconds, step=1.0):
    """Tick once a second of pretend time; wait for a download whenever one was started."""
    t = start
    while t < start + seconds:
        t += step
        s.tick(t)
        while s._convo_fetching:
            time.sleep(0.001)
    return t


def general(s):
    return [dict(r) for r in s.db.execute("SELECT id, ts, sender, name, text FROM chat WHERE channel='general' ORDER BY id").fetchall()]


def convo_lines(s):
    """The general chat lines that were said as part of a conversation, grouped by conversation in the order they were said."""
    out = []
    for cid, text, ts, sender in s.log:
        if not out or out[-1]["id"] != cid:
            out.append(dict(id=cid, said=[]))
        out[-1]["said"].append((text, ts, sender))
    return out


def check_playback(s, groups, scripts):
    assert groups
    for g in groups:
        lines = scripts[g["id"]]
        assert [x[0] for x in g["said"]] == [l["text"] for l in lines], "every line, in order: %r" % (g,)
        who = {}
        for (_, ts, sender), l in zip(g["said"], lines):
            assert who.setdefault(l["who"], sender) == sender, "one speaker is one bot"
            assert sender in s.bots and sender not in s.busy_ids
        assert len(set(who.values())) == len(who) >= 2, "different speakers are different bots"
        gaps = [b[1] - a[1] for a, b in zip(g["said"], g["said"][1:])]
        assert all(social.CONVO_LINE[0] <= x <= social.CONVO_LINE[1] for x in gaps), gaps
        assert len(set(round(x, 3) for x in gaps)) > 1 or len(gaps) < 2, "jitter"
    for a, b in zip(groups, groups[1:]):
        assert b["said"][0][1] - a["said"][-1][1] >= social.CONVO_GAP[0], "a few minutes between two conversations"
    # in the chat itself the lines of one conversation are in order too (other people may talk in between)
    order = [m["text"] for m in general(s)]
    for g in groups:
        pos = [m["id"] for t in g["said"] for m in general(s) if m["text"] == t[0] and abs(m["ts"] - t[1]) < 1e-6]
        assert pos == sorted(pos) and len(pos) >= len(g["said"])


def test_playback_downloaded_then_own():
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as cleanup:
        served = [script(11, 3), script(12, 7, "ABC"), script(14, 5, "AC" if False else "AB"), dict(id=15, ts=1, topic="bad", lines=[dict(who="A", text="see http://x.y"), dict(who="B", text="b"), dict(who="A", text="c")]),
                  dict(id=16, ts=1, topic="bad", lines=[dict(who="Q", text="a"), dict(who="B", text="b"), dict(who="A", text="c")]), dict(id=17, ts=1, topic="short", lines=[dict(who="A", text="a")])]
        s = Fake(os.path.join(tmp, "a.db"), served)
        cleanup.callback(s.db.close)
        T = 1_800_000_000.0
        s.last = T; s.next_convo = T + 30; s.next_general = T
        t = run(s, T, 3 * 3600)
        assert s.asked[0] == 0 and all(a == 17 or a == 0 for a in s.asked) and len(s.asked) >= 10, s.asked[:5]
        groups = convo_lines(s)
        scripts = {c["id"]: c["lines"] for c in served}
        scripts.update({-(i + 1): sc for i, sc in enumerate(FALLBACK["sc2"])})
        check_playback(s, groups, scripts)
        ids = [g["id"] for g in groups]
        assert sorted(ids[:3]) == [11, 12, 14], "the downloaded ones first: %r" % ids[:5]
        assert all(i < 0 for i in ids[3:]) and len(ids) > 12, "then the hand-written ones"
        assert len(set(ids)) == len(ids), "nothing twice: %r" % ids
        assert not any(15 <= i <= 17 for i in ids), "unusable scripts are never played"
        # what the pages get must be JSON
        json.dumps(dict(s.friends_view(), threads=s.threads(), unread=s.unread(), messages=s.chat_view("general")))
        # the app is closed and opened again: what was played stays played
        s.db.commit()
        s2 = Fake(os.path.join(tmp, "a.db"), served + [script(20, 4)], seed=2)
        cleanup.callback(s2.db.close)
        s2.last = t; s2.next_convo = t + 30; s2.next_general = t
        before = len(convo_lines(s2))
        t = run(s2, t, 1500)
        new = [g["id"] for g in convo_lines(s2)[before:]]
        assert new and new[0] == 20 and not set(new) & {11, 12, 14}, new
        assert s2.asked[0] == 17


def test_offline_plays_own_and_cycles_slowly():
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as cleanup:
        s = Fake(os.path.join(tmp, "a.db"), offline=True)
        cleanup.callback(s.db.close)
        T = 1_800_000_000.0
        s.last = T; s.next_convo = T + 30; s.next_general = T
        run(s, T, 5 * 3600)
        groups = convo_lines(s)
        scripts = {-(i + 1): sc for i, sc in enumerate(FALLBACK["sc2"])}
        check_playback(s, groups, scripts)
        ids = [g["id"] for g in groups]
        assert set(ids[:len(scripts)]) == set(scripts) or len(set(ids)) == len(ids), "all of them once before any comes again"
        when = {}
        for g in groups:
            if g["id"] in when:
                assert g["said"][0][1] - when[g["id"]] >= social.CONVO_AGAIN
            when[g["id"]] = g["said"][0][1]
        assert 2 <= len(s.asked) <= 5 * 3600 / social.CONVO_RETRY[0] + 1, "offline it asks again only now and then: %d" % len(s.asked)


def test_one_at_a_time_and_quieter_chatter_and_replies():
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as cleanup:
        s = Fake(os.path.join(tmp, "a.db"), [script(i, 7, "ABC") for i in range(1, 30)], bots=400)
        cleanup.callback(s.db.close)
        T = 1_800_000_000.0
        s.last = T; s.next_convo = T + 5; s.next_general = T
        t, during, outside, seen, spoke = T, [0, 0], [0, 0], set(), False
        n0 = 0
        while t < T + 2 * 3600:
            t += 1.0
            had = s.convo["id"] if s.convo else None
            s.tick(t)
            while s._convo_fetching:
                time.sleep(0.001)
            if had and s.convo:
                assert s.convo["id"] == had, "a conversation is never replaced by another while it is going on"
            if s.convo and len(s.convo["lines"]) <= 4 and not spoke:
                s.say("general", "hi everyone")                 # you talk in the middle of one
                spoke = True
            n = s.db.execute("SELECT COUNT(*) FROM chat WHERE channel='general' AND text IN ('lfg','win','loss','banter','tilted')").fetchone()[0]
            bucket = during if (had and s.convo) else outside
            bucket[0] += n - n0; bucket[1] += 1; n0 = n
            if s.convo:
                seen.add(s.convo["id"])
        rate_in, rate_out = during[0] / during[1], outside[0] / outside[1]
        assert during[1] > 300 and rate_in < rate_out * 0.6, (rate_in, rate_out, during, outside)
        msgs = general(s)
        mine = next(i for i, m in enumerate(msgs) if m["sender"] == 0)
        after = [m["text"] for m in msgs[mine + 1:mine + 12]]
        assert "yo" in after, "the usual replies to what you say still come: %r" % after
        assert sum(1 for x in after if x.startswith("c")) >= 2, "and the conversation goes on: %r" % after
        # (the conversation still going on when the two hours are up is not finished yet)
        done = [g for g in convo_lines(s) if not (s.convo and g["id"] == s.convo["id"])]
        check_playback(s, done, {c["id"]: c["lines"] for c in s.served})


def test_never_blocks_and_can_be_switched_off():
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as cleanup:
        s = Fake(os.path.join(tmp, "a.db"))
        cleanup.callback(s.db.close)
        gate = threading.Event()
        s._convo_download = lambda after: gate.wait(5) and dict(convos=[script(5, 3)], latest=5)
        T = time.time()
        t0 = time.time(); s.tick(T + 1); s.tick(T + 2); took = time.time() - t0
        assert took < 0.5 and s._convo_fetching, "the tick does not wait for the download"
        assert threading.active_count() >= 2
        gate.set()
        for _ in range(500):
            if not s._convo_fetching: break
            time.sleep(0.01)
        assert s.db.execute("SELECT COUNT(*) FROM convos WHERE id=5 AND played=0").fetchone()[0] == 1
        os.environ["KL_NO_CONVOS"] = "1"
        try:
            s3 = Fake(os.path.join(tmp, "b.db"), [script(1, 3)])
            cleanup.callback(s3.db.close)
            run(s3, T, 2000)
            assert s3.asked == [] and convo_lines(s3), "no download, the hand-written ones still play"
        finally:
            os.environ.pop("KL_NO_CONVOS")


def test_own_scripts_are_well_formed():
    for game in ("sc2",):
        own = FALLBACK[game]
        assert len(own) >= 20
        for sc in own:
            assert social.SocialBase._convo_clean(sc) == sc, sc
            assert all(len(l["text"]) <= 120 and "\u2014" not in l["text"] and "{" not in l["text"] for l in sc)


class Cast(Fake):
    """Bots with a race and a league, as the StarCraft II chat has them."""
    RACES = ("terran", "zerg", "protoss")
    LEAGUES = ("bronze", "silver", "gold", "platinum")

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        for i, b in self.bots.items():
            b.update(race=self.RACES[i % 3], league=self.LEAGUES[(i // 3) % 4])

    def _convo_traits(self, b):
        return (b["race"], b["league"])

    def _convo_want(self, spec):
        return (spec.get("race"), str(spec.get("league") or "").split(" ")[0].lower())

    def chat_tag(self, b):
        return "%s, %s" % (b["race"], b["league"])


def test_cast_is_honoured_and_longer_scripts_play():
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as cleanup:
        # bot 20 is online and free; bot 2 is in a game (busy), bot 29 is offline
        cast = {"A": dict(id=20, name="bot20", race="protoss", league="Gold 1"), "B": dict(id=999, name="gone", race="zerg", league="Platinum 2"),
                "C": dict(id=29, name="bot29", race="terran", league="Bronze 3")}
        served = [dict(script(31, 9, "ABC"), cast=cast), dict(script(32, 10, "AB"), cast=cast), dict(script(33, 4, "AB"), cast=dict(A=dict(id=20, name="someone else", race="zerg", league="Silver 1")))]
        s = Cast(os.path.join(tmp, "a.db"), served, bots=60)
        cleanup.callback(s.db.close)
        s.online_ids = {i: 1 for i in range(1, 29)}
        T = 1_800_000_000.0
        s.last = T; s.next_convo = T + 30; s.next_general = T
        run(s, T, 1800)
        groups = {g["id"]: g for g in convo_lines(s)}
        assert 31 in groups and 32 not in groups, "9 lines play, 10 do not: %r" % list(groups)
        said = {l["who"]: sender for (_, _, sender), l in zip(groups[31]["said"], served[0]["lines"])}
        assert said["A"] == 20, "the bot the part was written for, when he is online"
        assert s.bots[said["B"]]["race"] == "zerg" and s.bots[said["B"]]["league"] == "platinum", "else one of the same race and league"
        assert said["C"] != 29 and s.bots[said["C"]]["race"] == "terran" and said["C"] in s.online_ids, "an offline bot does not talk"
        a33 = {l["who"]: sender for (_, _, sender), l in zip(groups[33]["said"], served[2]["lines"])}
        assert s.bots[a33["A"]]["race"] == "zerg", "an id with another name is not that bot"
        msgs = s.chat_view("general")
        assert msgs and all(m.get("tag") for m in msgs if m["sender"]), "general chat says who is talking"
        # a save from before speakers were kept still opens, and plays its scripts
        db = social.DB(os.path.join(tmp, "old.db"), threading.RLock())
        db.executescript("CREATE TABLE convos (id INTEGER PRIMARY KEY, ts REAL, topic TEXT, lines TEXT, played REAL DEFAULT 0);")
        db.execute("INSERT INTO convos VALUES (5, 1, 't', ?, 0)", (json.dumps(script(5, 3)["lines"]),))
        db.commit(); db.close()
        s2 = Cast(os.path.join(tmp, "old.db"), [], offline=True)
        cleanup.callback(s2.db.close)
        assert s2._convo_pick(T)[0] == 5


def test_download_asks_for_longer_scripts():
    from kuroladder import online
    seen = []

    class Net:
        def call(self, path, timeout=0):
            seen.append(path)
            return dict(convos=[], latest=0)
    real = online.Net
    online.Net = Net
    try:
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as cleanup:
            s = Fake(os.path.join(tmp, "a.db"))
            cleanup.callback(s.db.close)
            social.SocialBase._convo_download(s, 7)
    finally:
        online.Net = real
    assert seen == ["/convos?game=sc2&after=7&max=9"], seen


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn(); print(name, "ok")
