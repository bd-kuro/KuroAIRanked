"""The Dota 2 pages build from real engine answers (tests/data/dota.json, saved from a seeded owner-mode engine) in
every state the old pages had, without an engine: each page's render() is fed the data and the screen text checked.
The clicks against a live engine are in qa/qt_dota_flow.py."""
import copy
import json
import os

from PySide6.QtWidgets import QApplication, QLabel, QPushButton

app = QApplication.instance() or QApplication([])
DATA = json.load(open(os.path.join(os.path.dirname(__file__), "data", "dota.json")))


def window():
    from kuroladder.qt import theme
    from kuroladder.qt.api import Api
    from kuroladder.qt.shell import MainWindow
    theme.load_fonts()
    w = MainWindow(Api("http://127.0.0.1:9"))
    w.state = dict(dev=True, dota=True, player=dict(name="Tester"))
    w.resize(1400, 900)
    return w


def make(route, arg=""):
    from kuroladder.qt import pages
    w = window()
    p = pages.resolve(route)(w, arg)
    p.fetch = lambda *a, **k: None          # no engine: the tests call render() themselves
    p.post = lambda *a, **k: None
    w.page = p
    w.area.show_page(p)
    return p


def text(p):
    return " | ".join(l.text() for l in p.findChildren(QLabel)) + " | " + " | ".join(b.text() for b in p.findChildren(QPushButton))


def check(p):
    t = text(p)
    assert "—" not in t, "no em dashes in UI text"
    assert "KuroLadder" not in t, "the product name comes from brand.NAME"
    p.grab()
    return t


def play(v):
    p = make("dota")
    p.render(v)
    return p, check(p)


def test_play_idle_with_party():
    v = DATA["dota_idle"]
    p, t = play(v)
    assert "Your last games" in t and "Your role" in t and "1. Carry" in t
    assert p.find.text() == ("Find match with your party" if v["social"]["party_names"] else "Find match")
    assert "Party of" in t or "Playing solo" in t


def test_play_solo_and_unranked():
    v = copy.deepcopy(DATA["dota_idle"])
    v["social"]["party_names"] = []
    v["profile"].update(ranked=False, placements_left=3)
    p, t = play(v)
    assert p.find.text() == "Find match" and "Playing solo" in t and "Placement game." in t
    assert "Uncalibrated" in t and "2 of 5 placement games played" in t


def test_play_found_launching_playing_done_void():
    f = DATA["dota_found"]["current"]
    v = copy.deepcopy(DATA["dota_idle"])
    v["current"] = f
    p, t = play(v)
    assert "Match found" in t and "Start Dota and load the bots" in t and "Your team (Radiant)" in t and "your pick" in t
    assert all(b["name"] in t for b in f["team"] + f["enemy"])
    v["current"] = dict(f, phase="launching", live=dict(seen=False, me={}))
    p, t = play(v)
    assert "Waiting for your game to start" in t and "Make the lobby in Dota" in t and "gg" in t and "Cancel" in t
    assert any(x.isActive() for x in p.timers), "launching polls every 3 seconds"
    v["current"] = dict(f, phase="playing", live=dict(seen=True, clock=754, me=dict(kills=4, deaths=0, assists=7, last_hits=88)))
    p, t = play(v)
    assert "Game clock 12:34." in p.status.text.text() and "You: 4/0/7, 88 last hits." in p.status.text.text() and "Game running" in t
    v["current"] = dict(f, phase="done", result_id=3)
    p, t = play(v)
    assert "Game over. Your score screen is ready." in t and p.score.text() == "Score screen" and p.ok_btn.text() == "OK"
    assert not any(x.isActive() for x in p.timers)
    v["current"] = dict(f, phase="void", reason="Wrong bots played", result_id=None)
    p, t = play(v)
    assert "That game didn't count: Wrong bots played" in t and not hasattr(p, "score")


def test_play_cup_and_team_titles():
    f = DATA["dota_found"]["current"]
    v = copy.deepcopy(DATA["dota_idle"])
    v["current"] = dict(f, cup=dict(round_name="Semi-final", opp="Red Wolves"))
    assert "Cup semi-final against Red Wolves" in play(v)[1]
    v["current"] = dict(f, tmatch=dict(team="Us", opp_name="Them", league=None))
    assert "Team Ranked: Us against Them" in play(v)[1]


def test_play_not_installed_reader_onboarding():
    v = copy.deepcopy(DATA["dota_idle"])
    v["dota"] = dict(found=False)
    assert "Dota 2 isn't installed" in play(v)[1]
    v["dota"] = dict(found=True, reader="missing: No module named 'gem'")
    assert "The replay reader didn't load" in play(v)[1]
    v = copy.deepcopy(DATA["dota_idle"])
    v["profile"]["onboarded"] = False
    p, t = play(v)
    assert "Set up your Dota 2 ladder" in t and "Brand new to Dota" in t and p.name.text() == "Tester"


def test_match_screen():
    p = make("dmatch", "2")
    p.mid = 2
    p.render(DATA["dota_match"])
    t = check(p)
    m = DATA["dota_match"]
    assert ("VICTORY" if m["outcome"] == "win" else "DEFEAT") in t
    assert "Radiant (your team)" in t and "Dire" in t and "Next match" in t
    assert p.void_btn is not None
    p.void_btn.click()
    assert p.void_btn.text() == "Sure? Click again"
    for kind, word in (("cup", "Back to the cup"), ("tmatch", "Back to your team")):
        x = dict(m, **{kind: dict(round_name="Final", opp="X", team="T", opp_name="O", league=None)})
        p.render(x)
        assert word in check(p)


def test_ladder():
    p = make("dladder")
    from kuroladder.qt.common import mem
    p.render(DATA["dota_ladder"], mem(p.win, "dladder", medal="", q="", page=0, region=""))
    t = check(p)
    assert "Dota 2 ladder" in t and "Find me" in t and "Immortal" in t and "Placements" in t
    assert p.table.rowCount() == len(DATA["dota_ladder"]["rows"])


def test_matches_stats_learn_profile_bot():
    p = make("dmatches")
    p.render(DATA["dota_matches"])
    assert "Dota 2 matches" in check(p)
    p = make("dstats")
    p.render(DATA["dota_stats"])
    p.tuning(DATA["dota_tuning"])
    from kuroladder.qt import dota_common as D
    p.compare_box.layout().addWidget(D.compare_panel(DATA["dota_learn"]))
    t = check(p)
    assert "By hero" in t and "By role" in t and "What the bots have learned" in t and "How you compare" in t
    p = make("dlearn")
    L = dict(DATA["dota_learn"], focus=dict(text="Last hits", lesson=DATA["dota_learn"]["lessons"][2]["id"]),
             links=[dict(title="A guide", url="https://example.com")])
    p.render(L)
    t = check(p)
    assert "Learn Dota 2" in t and "Work on this next:" in t and "Show me" in t and "A guide" in t and "Real medians" in t
    p = make("dprofile")
    p.render(DATA["dota_idle"], DATA["dota_stats"])
    assert "Dota 2 profile" in check(p) and "Your heroes" in check(p)
    p = make("dbot", "7")
    p.bid = 7
    b = DATA["dota_bot"]
    for fr, st, want in ((None, "offline", "Add friend"), ("incoming", "online", "Accept friend request"), ("outgoing", "online", "Friend request sent"),
                         ("friend", "online", "Invite to party"), ("friend", "party", "Remove from party"), ("friend", "game", "In a game: invite them when it ends")):
        p.render(dict(b, friend=fr, state=st))
        assert want in check(p), want


def test_invite_text():
    from kuroladder.qt.pages.dota_pages import invite_text
    assert invite_text(dict(party=[dict(id=3, name="Ana")], max_party=4), 3) == "Ana joined your party (1 of 4)."
    assert invite_text(dict(party=[], friends=[dict(id=3, name="Ana")]), 3) == "Ana did not join. Their answer is in your whispers."


def test_cups():
    p = make("dcups")
    p.render(DATA["dota_cup_none"])
    assert "Enter a cup" in check(p) and "Your cups" in check(p)
    p.render(DATA["dota_cup"])
    t = check(p)
    assert "Leave the cup" in t
    c = copy.deepcopy(DATA["dota_cup"])
    c["cup"].update(done=True, place="Champion")
    p.render(c)
    assert "You won the cup." in check(p) and "Done" in check(p)
    c["cup"].update(place="Top 4", champion="Big Team")
    p.render(c)
    assert "You went out: Top 4. Big Team took it." in check(p)


def test_teams():
    p = make("dteams")
    v = DATA["dota_teams"]
    p.render(v)
    t = check(p)
    assert "Dota 2 teams" in t and "Team Ranked" in t and "Challengers" in t and "Pro League" in t and "Moves and champions" in t
    assert ("Team queue" in t) == bool(v.get("mine") and v["mine"]["tier"] == "ranked")
    w = copy.deepcopy(v)
    w["mine"] = None
    w["offer"] = dict(text="Team X wants you", until=w["week_end"])
    p.render(w)
    t = check(p)
    assert "Found a team" in t and "Join a team" in t and "Accept" in t and "Decline" in t and p.join_buttons
    league = copy.deepcopy(v)
    if league.get("mine"):
        league["mine"].update(tier="chal", tier_name="Challengers", rank=3)
        league["fixtures"] = [dict(i=0, league="Challengers", opp="Foes", opp_id=1, done=False), dict(i=1, league="Challengers", opp="B", opp_id=2, done=True)]
        league["chal"] = [dict(v["ranked"]["rows"][0], rank=i + 1, mine=i == 2) for i in range(10)]
        league["formed"]["chal"] = True
        p.render(league)
        t = check(p)
        assert "This week in Challengers" in t and "played" in t and len(p.fx_buttons) == 1 and "Leave the team" in t
    p = make("dteam", "1")
    p.render(DATA["dota_team"])
    assert "All teams" in check(p) and "Recent matches" in check(p)
