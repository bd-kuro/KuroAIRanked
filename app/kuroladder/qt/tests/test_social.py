"""The social lane's pages (chat and friends for both games, SC2 friends, tournaments, orgs, scene, clans, dev tools)
against a fake engine: every page draws, and its buttons send the call the old app sent."""
import time

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication, QPushButton, QLabel

app = QApplication.instance() or QApplication([])
NOW = time.time()


class FakeApi(QObject):
    error = Signal(str)

    def __init__(self, data):
        super().__init__()
        self.base = "http://127.0.0.1:1"
        self.data = data
        self.gets, self.posts = [], []

    def _answer(self, name, params):
        v = self.data.get(name)
        if callable(v):
            v = v(params or {})
        if isinstance(v, Exception):
            raise v
        return v if v is not None else {}

    def get(self, name, params=None, ok=None, fail=None, owner=None):
        self.gets.append((name, params))
        try:
            r = self._answer(name, params)
        except Exception as e:
            return fail(str(e)) if fail else None
        ok and ok(r)

    def post(self, name, body=None, ok=None, fail=None, owner=None):
        self.posts.append((name, body))
        r = self.data.get("POST " + name, {})
        if callable(r):
            r = r(body)
        ok and ok(r)

    def many(self, calls, ok=None, fail=None, owner=None):
        ok and ok([self._answer(c[0], c[1]) for c in calls])

    def pending(self):
        return 0

    def _run(self, fn, ok, fail, owner):
        pass


def bot(i, name, state="online", **kw):
    d = dict(id=i, name=name, ranked=True, mmr=2500, medal="Archon 2", medal_key="archon", role_name="Mid", wins=3, losses=2,
             region="EU", state=state, note="gg, add me", mins=7)
    d.update(kw)
    return d


def social(party=True):
    return dict(friends=[bot(1, "Alpha"), bot(2, "Bravo", "game"), bot(3, "Off<b>", "offline")], incoming=[bot(9, "Newbie", "offline")],
                outgoing=[bot(10, "Waiting")], party=[bot(4, "Partner", "party")] if party else [], max_party=4,
                threads=[dict(channel="w:1", id=1, name="Alpha", ts=NOW, unread=2, state="online")], unread=5, online=12, me="Kuro", smart=True,
                channel="general", messages=[dict(id=1, ts=NOW, sender=7, name="Bot<img>", text="hi <script>", tag="Archon 2, pos 3"),
                                             dict(id=2, ts=NOW, sender=0, name="Kuro", text="hello")])


STATE = dict(player=dict(name="Kuro", race="zerg", ranked=False, onboarded=True), dota=True, dev=True, shared=dict(on=False),
             season=dict(name="Episode 1, Act 1", days_left=3), online=1, in_game=0, games_today=0, event=dict(id=1, waiting=True, round="Final", opponent="Zed", bo=1, score=[0, 0]))

EVENT = dict(id=1, name="Kuro Cup #1", status="running", rounds=["Semifinals", "Final"], bo=[1, 3],
             entrants=[dict(pid=0, name="Kuro", race="zerg", mmr=3000, seed=1), dict(pid=5, name="Zed", race="terran", mmr=2900, seed=2),
                       dict(pid=6, name="Ann", race="protoss", mmr=2800, seed=3), dict(pid=7, name="Bo", race="zerg", mmr=2700, seed=4)],
             bracket=[[dict(a=0, b=3, wins=[1, 0], winner=0, games=[{}]), dict(a=1, b=2, wins=[1, 0], winner=1, games=[{}])],
                      [dict(a=0, b=1, wins=[0, 0], winner=None, games=[])]], champion=None, player=0, player_place=None)

EVENTS = dict(active=dict(id=1, name="Kuro Cup #1", waiting=True, round="Final", bo=1, opponent="Zed", opp_race="terran", score=[0, 0]),
              list=[dict(id=1, name="Kuro Cup #1", created=NOW, finished=None, champion=None, player=True, player_place=None)],
              circuit=dict(stage="pro", tier="t2", movers=4, next_week=NOW + 3600, legend=dict(ranked=True, rating=1100, can_play=True, top=[
                  dict(pid=5, name="Zed", race="terran", rating=1200, wins=3, losses=1, placed=True, chl=True)], min_games=10, members=1),
                  league=[dict(pid=i, name=f"P{i}", race="zerg", points=10 - i, events=2, titles=0) for i in range(6)],
                  challengers=[dict(pid=0, name="Kuro", race="zerg", points=5, events=1, titles=0, me=True)],
                  log=[dict(key="2026-11", formed="pro", up=[dict(name="Zed")], chl_up=[])], kwc=dict(pro_league=True, final_act=True, at=NOW, episode=1)))

CLAN = dict(mode="private", clan=dict(id=3, name="Night Shift", tag="NS", about="x", size=2, rating=None, rank=None, created=NOW, mine=True, bot_run=False),
            members=[dict(id=0, name="Kuro", race="zerg", region="NA", role="owner", me=True, mmr=None, wins=0, losses=0, league="Gold 1", ranked=True, online=True),
                     dict(id=8, name="Mate", race="terran", region="EU", role="member", mmr=2900, counts=True, wins=1, losses=0, league="Gold 2", ranked=True)],
            events=[dict(ts=NOW, kind="joined", name="Mate", id=8), dict(ts=NOW, kind="renamed", name="Night Shift")],
            mine=dict(clan=dict(id=3, name="Night Shift", tag="NS", role="owner", since=NOW), invites=[], requests=[], refused=[],
                      pending=[dict(id=11, name="Asker", kind="request", ts=NOW, human=True)]),
            limits=dict(top_n=5, min_roster=3, max_members=30, name_max=24, tag_min=2, tag_max=5, about_max=160), can_act=True)


def make(extra=None):
    from kuroladder.qt import theme
    theme.load_fonts()
    data = {"state": STATE, "maps": dict(maps=[]), "update": {}, "dota": dict(profile=dict(onboarded=True)),
            "dota_social": lambda p: social(True), "sc2_social": lambda p: social(False),
            "POST dota_social": lambda b: social(True) | dict(party=social(True)["party"] + ([bot(1, "Alpha", "party")] if b.get("what") == "invite" else [])),
            "POST sc2_social": lambda b: social(False),
            "events": EVENTS, "event": EVENT, "POST event_start": dict(event=dict(id=2)),
            "friends": dict(friends=[dict(id=1, name="Pal", rating=2950, league="Gold 1", league_key="gold", tier=1, wins=1, losses=0, last_ts=NOW)],
                            games=[dict(id=4, outcome="win", kind="friend", delta=12, my_race="zerg", opp_race="terran", opp_name="Pal", map_name="M", duration=600, ts=NOW)],
                            my_rating=None, my_league_key="unranked", folder_found=False, scan={}),
            "sc2_orgs": dict(orgs=[dict(name="Aurora", tag="AUR", main=[dict(id=5, name="Zed", league="Masters 1", form=20)], academy=[], trial=[])],
                             offer=dict(kind="trial", text="Aurora wants you.", until=NOW), me=None, log=[dict(ts=NOW, text="Zed signs", ids=[5])],
                             signals=[dict(text="a climb")], window=dict(open=True, until=NOW), rules=dict(main=2, academy=3, trial_days=5, transfer_days=3)),
            "scene": dict(items=[dict(ts=NOW, game="sc2", kind="upset", text="Upset!", ids=[5], mine=True)], dota=True),
            "sc2_clans": dict(mode="private", ok=True, can_act=True, clans=[CLAN["clan"]], limits=CLAN["limits"],
                              mine=dict(clan=None, invites=[dict(clan=4, name="Other", tag="OT", size=3)], requests=[], refused=[], pending=[])),
            "POST sc2_clans": dict(did=dict(clan=3)),
            "sc2_clan": CLAN,
            "dev_games": dict(games=[dict(id=4, ts=NOW, player="Kuro", opponent="Zed", race="zerg", opp_race="terran", map="M", dur=600, won=True, delta=20)]),
            "POST dev_void": dict(player="Kuro", opponent="Zed", mmr=3000),
            "dota_matches": dict(matches=[dict(id=8, ts=NOW, outcome="win", delta=25, duration=2100, hero_name="Storm Spirit", status="done")]),
            "POST dota_void": dict(mmr=2000)}
    data.update(extra or {})
    from kuroladder.qt.shell import MainWindow
    api = FakeApi(data)
    win = MainWindow(api)
    win.resize(1400, 900)
    win.state = dict(STATE)
    return win, api


def buttons(win, text):
    return [b for b in win.page.findChildren(QPushButton) if b.text().strip() == text]


def texts(win):
    return " ".join(l.text() for l in win.page.findChildren(QLabel))


def patch_ask(monkeypatch, answer=True):
    from kuroladder.qt.pages import clans, events, friends, orgs
    for m in (clans, events, friends, orgs):
        monkeypatch.setattr(m, "ask", lambda *a, **k: answer)
    monkeypatch.setattr(friends, "ask_text", lambda *a, **k: "3100")


def test_chat_sends_and_toggles():
    win, api = make()
    win.go("dchat/w:1")
    pg = win.page
    assert "&lt;script&gt;" in pg.log.toHtml() and "<script>" not in pg.log.toHtml()     # engine text is escaped
    assert ("dota_social", dict(what="seen", channel="w:1")) in api.posts
    pg.input.setText("  hey  ")
    pg.input.returnPressed.emit()
    assert ("dota_social", dict(what="say", channel="w:1", text="hey")) in api.posts
    pg.smart.setChecked(False)
    assert ("dota_social", dict(what="smart", text="off", channel="w:1")) in api.posts
    assert win.soc["dota"]["requests"] == 1
    pg.chan_buttons["party"].click()
    assert win.route == "dchat/party"
    win.go("chat/party")                     # SC2 has no party channel
    assert win.page.channel == "general"
    win.go("dchat/party")
    assert win.page.input.isEnabled()


def test_dota_friends_buttons():
    win, api = make()
    win.go("dfriends")
    for text, what, bid in (("Accept", "accept", 9), ("Decline", "decline", 9), ("Invite", "invite", 1), ("Disband", "leave", 0)):
        buttons(win, text)[0].click()
        assert ("dota_social", dict(what=what, id=bid)) in api.posts, text
    assert "joined your party" in win.toaster.text()
    buttons(win, "Remove")[0].click()
    assert ("dota_social", dict(what="kick", id=4)) in api.posts
    buttons(win, "Whisper")[0].click()
    assert win.route == "dchat/w:1"
    win.go("bfriends")
    assert not buttons(win, "Invite") and not buttons(win, "Disband")      # no party in StarCraft II


def test_events_and_bracket(monkeypatch):
    patch_ask(monkeypatch)
    win, api = make()
    win.go("events")
    assert "Kuro World Cup E1" in texts(win)
    buttons(win, "Withdraw")[0].click()
    assert ("event_leave", {}) in api.posts
    buttons(win, "Play this match")[0].click()
    assert api.posts[-1][0] == "queue" and api.posts[-1][1]["mode"] == "event"
    win.go("event/1")
    from kuroladder.qt.pages.events import MatchBox
    assert len(win.page.findChildren(MatchBox)) == 3
    assert "(best of 3)" in texts(win)


def test_friends_private(monkeypatch):
    patch_ask(monkeypatch)
    win, api = make()
    win.go("friends")
    win.page.fname.setText("Nightheart")
    win.page.fmmr.setText("2950")
    buttons(win, "Add friend")[0].click()
    assert ("friend_add", dict(name="Nightheart", league="2950")) in api.posts
    buttons(win, "set")[0].click()
    assert ("friend_mmr", dict(id=1, mmr=3100.0)) in api.posts
    buttons(win, "Remove")[0].click()
    assert ("friend_remove", dict(id=1)) in api.posts


def test_orgs_scene(monkeypatch):
    win, api = make()
    win.go("orgs")
    buttons(win, "Accept")[0].click()
    assert ("sc2_orgs", dict(what="accept")) in api.posts
    win.go("scene/mine")
    assert ("scene", dict(game="mine", limit=150)) in api.gets


def test_clans(monkeypatch):
    patch_ask(monkeypatch)
    win, api = make()
    win.go("clans")
    buttons(win, "Join")[0].click()
    assert ("sc2_clans", dict(what="accept", id=4)) in api.posts
    win.go("clan/3")
    buttons(win, "Let in")[0].click()
    assert ("sc2_clans", dict(what="approve", who=11)) in api.posts
    buttons(win, "Kick")[0].click()
    assert ("sc2_clans", dict(what="kick", who=8)) in api.posts
    buttons(win, "Rename or edit")[0].click()
    win.page.cname.setText("New Name")
    buttons(win, "Save")[0].click()
    assert any(p[0] == "sc2_clans" and p[1].get("what") == "edit" and p[1].get("name") == "New Name" for p in api.posts)


def test_dev_call_off():
    win, api = make()
    win.go("dev")
    b = buttons(win, "Call off")[0]
    b.click()
    assert b.text() == "Sure? Click again" and not any(p[0] == "dev_void" for p in api.posts)
    b.click()
    assert ("dev_void", dict(id=4)) in api.posts
    d = buttons(win, "Call off")[-1]
    d.click()
    d.click()
    assert ("dota_void", dict(id=8)) in api.posts
