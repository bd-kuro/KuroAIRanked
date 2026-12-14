"""The StarCraft II pages (matches, match, stats, profile, inbox, learn) against a made-up engine: every panel the old
page had shows up with rich data (trophies, levels, achievements, a build check, fights, a promotion), and every
button sends the call the old page sent. Offscreen; no engine process needed."""
import time

import pytest
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

app = QApplication.instance() or QApplication([])
NOW = time.time()

LINES = [1323.0, 2080.0, 2600.0, 2960.0, 3400.0, 4680.0, 5437.0]


def state():
    return dict(player=dict(name="Tester", race="zerg", ranked=True, mmr=3100, league="platinum", onboarded=True, races=[]),
                season=dict(key="2026-12", number=4, name="Episode 2, Act 2 (December 2026)", days_left=10, next_hard=False),
                lines=dict(lines=LINES), rivals=[dict(id=7, name="Rivo")], current=dict(phase="review", result_id=1),
                inbox_unread=3, online=1, in_game=0, games_today=4, settings={}, shared={"on": False})


CATALOG = dict(achievements=[dict(id="first_win", name="First blood", desc="Win a ranked game.", title="Opener"),
                             dict(id="gm", name="Top of the world", desc="Reach Grandmaster.", title=None)])

PROGRESS = dict(xp=900, account=dict(level=3, into=0, need=600), races=dict(terran=dict(level=1, into=10, need=400),
                zerg=dict(level=2, into=200, need=500), protoss=dict(level=1, into=0, need=400)),
                achievements=dict(first_win=NOW - 3600), title="act:2026-11", acts={"2026-11": dict(league="diamond", tier=2, mmr=3500)},
                champ={"2026-11": dict(won=dict(cup=1))}, pro={}, games=12, wins=8)


def score():
    cp = lambda t, k: dict(t=t, me=dict(sup=20 + k, wrk=16 + k, inc=500 + k, unsp=300, army=400 + k, lost=100),
                           opp=dict(sup=18 + k, wrk=15 + k, inc=480, unsp=500, army=380, lost=150))
    return dict(me=dict(name="Tester", apm=140, build=[[20, "SpawningPool", "17", "s"], [60, "Zergling", "18", "u"], [90, "MetabolicBoost", "19", "r"]],
                        supply_block_s=12, supply_blocks=[[100, 5], [200, 7]], avg_unspent=420, peak_army=2000),
                opp=dict(name="Mibelero", apm=170, build=[], peak_army=1800),
                checkpoints=[cp(240, 0), cp(360, 6)], final=cp(600, 20),
                ref=dict(label="real NA/EU Gold Zerg players", rows={"240": dict(sup=30, wrk=25, unsp=428)}),
                graph=dict(me=[[0, 12], [120, 20], [240, 30], [360, 44]], opp=[[0, 12], [120, 19], [240, 28], [360, 40]]),
                fights=[dict(t=300, killed=600, lost=200, verdict="won"), dict(t=420, killed=100, lost=500, verdict="lost")],
                extras=dict(idle_production_s=33, inject_uptime_pct=61), opp_info=dict(style_name="Harasser", cheese="proxy_gate"),
                event=dict(place="Champion", kind="cup", name="Kuro Cup #3"),
                rating=dict(before=2900, after=3100, league="Platinum 3", league_before="Gold 1", rank=40, progress=dict(
                    xp=260, parts=[["game", 100], ["win", 60], ["time", 100]], level=3, level_before=2, race="zerg", race_level=2,
                    race_level_before=2, achievements=["first_win"])))


def match():
    return dict(id=1, ts=NOW - 60, kind="ranked", opp_id=7, opp_name="Mibelero", opp_race="terran", my_race="zerg", outcome="win",
                delta=200, duration=600, map_name="Pylon", has_replay=True, score=score(), build_check=None)


def check(bid):
    return dict(ok=True, id=bid, name="3-Hatch mass ling-bane", on_time=2, total=3, early_blocks=1, early_block_s=6,
                benches=[dict(label="54 drones", t=330, ref=330)],
                items=[dict(label="Pool", target=17, t=60, supply=17, status="ok", diff=0),
                       dict(label="Hatch", target=18, t=90, supply=20, status="late", diff=2, order=False),
                       dict(label="Extractor", target_t=120, status="missing")])


def profile(pid):
    base = dict(id=pid, name="Tester" if pid == 0 else "Rivo", clan="KURO", race="zerg", ranked=True, region="NA", rank=40, total=900,
                mmr=3100, league="platinum", tier=3, league_name="Platinum 3", placements=5, wins=8, losses=4, streak=-2,
                peak=3200, career_wins=20, career_losses=10, background="That's you" if pid == 0 else "Grinder",
                activity="Plays most days", country="SE", met=1, trophies={"cup:Champion": 2, "major:Top 4": 1},
                trophy_log=[dict(name="Kuro Cup #3", place="Champion", ts=NOW - 100)],
                races=[dict(race="zerg", played=True, active=True, ranked=True, league="platinum", league_name="Platinum 3", mmr=3100,
                            rank=40, s_wins=8, s_losses=4, wins=20, losses=10),
                       dict(race="terran", played=True, ranked=False, placements_left=3, s_wins=1, s_losses=1, wins=1, losses=1)],
                graph=[dict(mmr=2900, ts=NOW - 900, win=True, delta=30), dict(mmr=3000, ts=NOW - 600, win=True, delta=100),
                       dict(mmr=3100, ts=NOW - 60, win=False, delta=-20)],
                vs=dict(T=[3, 1], P=[2, 2]), maps=dict(Pylon=[4, 1]),
                history=[dict(ts=NOW - 60, opp="Mibelero", opp_id=7, opp_race="terran", my_race="zerg", won=True, delta=20, map="Pylon",
                              dur=600, note="placement", match_id=1)],
                history_total=60, page=0, avatar_url=None)
    if pid == 0:
        base.update(is_player=True, progress=PROGRESS, code="7KQ2MX", rivals=[dict(id=7, name="Rivo", race="terran", wins=3, losses=1)])
    else:
        base.update(is_player=False, style_name="Harasser", style_blurb="Pokes all game.", manner="Polite", quits="Never quits",
                    fav_map="Pylon", h2h=[dict(id=1, outcome="win", map_name="Pylon", ts=NOW - 60)], h2h_wins=1, h2h_losses=0,
                    story=["Won the Kuro Cup last week."], rivalry=dict(wins=1, losses=0, rival=True), online=True,
                    clan_info=dict(id=3, name="Kuro Clan"), clan_invite=True)
    return base


class Fake:
    def __init__(self):
        from kuroladder import learn
        self.learn = learn.CONTENT
        self.posts = []
        self.social = "none"

    def __call__(self, base, name, params=None, body=None, timeout=60):
        q = dict(params or {})
        if body is not None:
            self.posts.append((name, body))
            if name == "sc2_social":
                self.social = "outgoing"
            if name == "sc2_clans":
                return dict(did=dict(invited="Rivo", bot=True))
            return dict(ok=True, current=dict(phase="found", token="x"))
        if name == "state":
            return state()
        if name in ("maps",):
            return dict(maps=[])
        if name == "update":
            return dict(available=False)
        if name == "catalog":
            return CATALOG
        if name == "learn":
            return self.learn
        if name == "learn_me":
            return dict(race="zerg", league="platinum", picks={"zvt": "z_lingbane"}, mine=dict(games=10, wrk6=30, sup8=60, unspent=500),
                        ref=dict(zerg=[dict(league="gold", label="Gold", wrk6=32, sup8=66, unsp6=639, same_race=False)]),
                        history={"z_lingbane": dict(games=2, on_time=5, total=8, best={"54 drones": 330},
                                                     last=[dict(id=1, ts=NOW - 60, outcome="win", on_time=3, total=4, benches=[["54 drones", 330]])])})
        if name == "match":
            return match()
        if name == "build_check":
            self.last_check = q
            return check(q.get("build"))
        if name == "matches":
            m = match()
            return dict(total=2, rows=[m, dict(m, id=2, outcome="loss", delta=-15, kind="ranked", placement=0)])
        if name == "stats":
            row = dict(games=10, wins=6, losses=4, winrate=60.0, apm=120.5, wrk6=24, sup8=36, unspent=None, block_s=10, idle_s=None,
                       peak_army=1710, trade=1.25, avg_len=600)
            return dict(all=row, recent=row, season=row, by_race=dict(terran=row), by_map=dict(Pylon=row),
                        length_buckets=[dict(row, label="Under 10 min")], seasons=[dict(name="E1 A1", league="Gold 2", mmr=2700, rank=50, wins=10, losses=8)],
                        trophies={"cup:Champion": 1}, peak=3200, best_streak=5, worst_streak=3,
                        graph=[dict(mmr=2900, ts=NOW - 900), dict(mmr=3000, ts=NOW - 60, placement=False)])
        if name == "profile":
            return dict(profile(int(q.get("id") or 0)), page=int(q.get("page") or 0))
        if name == "sc2_social":
            return dict(bot=True, friend=None if self.social == "none" else self.social)
        if name == "inbox":
            return dict(items=[dict(text="Rivo passed you.", ids=[7], ts=NOW - 60), dict(text="Cup opens.", link="events", ts=NOW - 30)])
        if name == "news":
            return dict(items=[dict(text="Nobody did anything.", ts=NOW - 5)])
        return {}


@pytest.fixture()
def win(monkeypatch, tmp_path):
    from kuroladder.qt import api as api_mod, theme
    fake = Fake()
    monkeypatch.setattr(api_mod, "call", fake)
    theme.load_fonts()
    app.setStyleSheet(theme.qss())
    from kuroladder.qt.shell import MainWindow
    w = MainWindow(api_mod.Api("http://fake"), data_dir=str(tmp_path))
    w.resize(1400, 900)
    w.show()
    w.fake = fake
    yield w
    w.close()


def pump(win, ms=4000):
    t0 = time.time()
    while time.time() - t0 < ms / 1000:
        loop = QEventLoop()
        QTimer.singleShot(30, loop.quit)
        loop.exec()
        if win.api.pending() == 0 and (win.page is None or win.page._spinner is None):
            loop = QEventLoop()
            QTimer.singleShot(60, loop.quit)
            loop.exec()
            if win.api.pending() == 0:
                return


def texts(win):
    return " | ".join(l.text() for l in win.page.findChildren(QLabel))


def button(win, text):
    for b in win.page.findChildren(QPushButton):
        if b.text() == text and b.isVisible():
            return b
    raise AssertionError(f"no button {text!r}: " + ", ".join(b.text() for b in win.page.findChildren(QPushButton)))


def open_(win, route):
    win.go(route)
    pump(win)
    assert "Something went wrong" not in texts(win), texts(win)


def test_matches(win):
    open_(win, "matches")
    t = texts(win)
    assert "2 games played" in t and "LOSS" in t and "WIN" in t
    button(win, "Open the replays folder").click()
    pump(win)
    assert ("open_folder", {"which": "replays"}) in win.fake.posts
    win.page.table._on_click(1, 0)
    pump(win)
    assert win.route == "match/2"


def test_match_score_screen(win):
    open_(win, "match/1")
    from kuroladder.qt.sc2common import Popup
    pops = [d for d in win.findChildren(Popup) if d.isVisible()]
    assert pops and "Champion" in " ".join(l.text() for l in pops[0].findChildren(QLabel))      # trophy reveal first
    pops[0].accept()
    t = texts(win)
    for s in ("VICTORY", "+200 MMR", "up from Gold 1", "+260 XP", "Achievement: <b>First blood</b>", "Opponent's style",
              "real NA/EU Gold Zerg players", "your APM", "inject uptime", "idle production", "Fights", "you killed 600, lost 200",
              "Supply blocks", "1:40 (5s)", "Spawning Pool", "Mibelero's build", "Build check", "Pick a build"):
        assert s in t, s
    # the supply graph toggles
    button(win, "Show supply graph").click()
    pump(win)
    assert "Solid red is you" in texts(win)
    button(win, "Hide supply graph").click()
    pump(win)
    assert "Solid red is you" not in texts(win)
    button(win, "Show the replay file").click()
    pump(win)
    assert ("show_replay", {"id": 1}) in win.fake.posts
    # grade against a build
    sel = win.page.bcsel
    want = sel.itemData(1)
    sel.setCurrentIndex(1)
    pump(win)
    assert win.fake.last_check["build"] == want
    assert win.page.bcsel.currentData() == want
    t = texts(win)
    assert "Build check: 3-Hatch mass ling-bane" in t and "2 of 3 steps on time" in t and "late (+2 supply), out of order" in t
    assert "not built" in t and "Supply blocked 1 time before 7:00 (6s)" in t
    win.page.openbuild.clicked.emit()
    pump(win)
    assert win.route == "learn/builds"
    win.go_back()
    pump(win)
    # the review banner closes StarCraft II
    button(win, "Close it now").click()
    pump(win)
    assert ("close_sc2", {}) in win.fake.posts
    button(win, "Next match").click()
    assert win.route == "play"


def test_promotion_popup(win, monkeypatch):
    from kuroladder.qt import sc2common as S
    orig = Fake.__call__

    def no_event(self, base, name, params=None, body=None, timeout=60):
        out = orig(self, base, name, params, body, timeout)
        if name == "match":
            out["score"].pop("event")
        return out
    monkeypatch.setattr(Fake, "__call__", no_event)
    open_(win, "match/1")
    pops = [d for d in win.findChildren(S.Popup) if d.isVisible()]
    assert pops and "Promoted" in " ".join(l.text() for l in pops[0].findChildren(QLabel))
    pops[0].accept()
    open_(win, "matches")
    open_(win, "match/1")
    assert not [d for d in win.findChildren(S.Popup) if d.isVisible()]       # once only


def test_stats(win):
    open_(win, "stats")
    t = texts(win)
    for s in ("Peak 3200 MMR. Best win streak 5, worst losing streak 3.", "Averages", "120.5", "1.3", "By opponent race", "By map",
              "By game length", "Under 10 min", "Past acts", "Gold 2", "Trophies", "Kuro Cup", "60%"):
        assert s in t, s


def test_profile_mine(win, tmp_path):
    open_(win, "profile/0")
    t = texts(win)
    for s in ("Tester", "Platinum 3", "3100 MMR, rank 40 of 900", "account level", "Trophy shelf", "Kuro Cup", "×2", "Latest",
              "Races", "placements 2/5", "Levels", "Level 3", "Achievements", "1 of 2", "Best league each act", "MMR over time",
              "Your rivals", "Your friend code", "7KQ2MX", "Records", "vs Terran", "Match history", "Page 1 of 3", "E2 A1 Diamond 2"):
        assert s in t, s
    # title picker
    sel = win.page.title_sel
    assert [sel.itemText(i) for i in range(sel.count())] == ["None", "Opener", "E2 A1 Kuro Cup Champion", "E2 A1 Diamond 2"]
    sel.setCurrentIndex(sel.findData("first_win"))
    pump(win)
    assert ("title", {"id": "first_win"}) in win.fake.posts
    # picture: a still image is cropped to 256x256
    from PySide6.QtGui import QImage, QColor
    img = QImage(400, 300, QImage.Format_RGB32)
    img.fill(QColor("red"))
    f = str(tmp_path / "me.png")
    img.save(f)
    win.page._pick_picture(f)
    pump(win)
    post = [b for n, b in win.fake.posts if n == "avatar"][-1]
    import base64
    got = QImage.fromData(base64.b64decode(post["data"]))
    assert got.width() == 256 and got.height() == 256 and post["mime"] in ("image/webp", "image/jpeg")
    bad = tmp_path / "x.bmp"
    bad.write_bytes(b"xx")
    win.page._pick_picture(str(bad))
    assert "PNG, JPEG, WebP or GIF" in win.toaster.text()
    # older / newer pages
    button(win, "Older").click()
    pump(win)
    assert "Page 2 of 3" in texts(win)
    button(win, "Newer").click()
    pump(win)
    win.page.history_table._on_click(0, 0)
    assert win.route == "match/1"


def test_profile_bot(win):
    open_(win, "profile/7")
    t = texts(win)
    for s in ("Rivo", "Scouting report", "Harasser.", "Polite. Never quits. Favourite map: Pylon.", "You against them: 1–0", "Lately",
              "Won the Kuro Cup last week.", "online"):
        assert s in t, s
    button(win, "Add friend").click()
    pump(win)
    assert ("sc2_social", {"what": "request", "id": 7}) in win.fake.posts
    assert "Friend request sent" in texts(win)
    button(win, "Invite to your clan").click()
    pump(win)
    assert ("sc2_clans", {"what": "invite", "who": 7}) in win.fake.posts and "Rivo is invited." in win.toaster.text()
    button(win, "Play an unranked game against them").click()
    pump(win)
    assert ("queue", {"mode": "unranked", "race": "zerg", "opts": {"bot_id": 7}}) in win.fake.posts
    # with the play lane's win.start_flow the found match opens the flow overlay; without it, the Play page
    if getattr(win, "flow", None) is not None:
        win.flow.end()
    else:
        assert win.route == "play"


def test_inbox(win):
    open_(win, "inbox")
    t = texts(win)
    assert "Rivo passed you." in t and "Nobody did anything." in t
    assert win.state["inbox_unread"] == 0
    from kuroladder.qt.sc2common import ClickLabel
    links = {l.text(): l for l in win.page.findChildren(ClickLabel)}
    links["Rivo passed you."].clicked.emit()
    assert win.route == "profile/7"


@pytest.mark.parametrize("tab", ["start", "path", "builds", "timings", "answers", "climb"])
def test_learn_tabs(win, tab):
    open_(win, f"learn/{tab}")
    t = texts(win)
    assert "Build orders, answers and a league-by-league plan" in t and "PiG" in t
    assert "<script" not in t


def test_learn_controls(win):
    open_(win, "learn/builds")
    p = win.page
    assert "Practising vs Terran" in [b.text() for b in p.findChildren(QPushButton)]
    button(win, "Practising vs Terran").click()
    pump(win)
    assert ("learn_pick", {"matchup": "zvt", "build": ""}) in win.fake.posts
    button(win, "Practise vs Zerg").click()
    pump(win)
    assert ("learn_pick", {"matchup": "zvz", "build": "z_lingbane"}) in win.fake.posts
    # another build from the list
    other = [k for k in win.page.build_items if k != "z_lingbane"][0]
    win.page.build_items[other].click()
    pump(win)
    assert win.page.build_items[other].on
    # graded games open the match
    win.page.build_items["z_lingbane"].click()
    pump(win)
    win.page.hist_table._on_click(0, 0)
    assert win.route == "match/1"
    # race switch
    open_(win, "learn/builds")
    win.page.raceseg.buttons["terran"].click()
    pump(win)
    assert "Practise vs Terran" in " ".join(b.text() for b in win.page.findChildren(QPushButton))
    assert all(k.startswith("t") for k in win.page.build_items)
    win.page.raceseg.buttons["zerg"].click()
    # answers filter + practice
    open_(win, "learn/answers")
    n_all = len(win.page.practice_buttons)
    win.page.lvs.buttons["t"].click()
    pump(win)
    assert len(win.page.practice_buttons) <= n_all
    win.page.practice_buttons[0].click()
    from kuroladder.qt.common import mem
    m = mem(win, "play")
    assert m["mode"] == "unranked" and m["custom"]["style"] and win.route == "play"
    # timings filter
    open_(win, "learn/timings")
    win.page.tvs.buttons["protoss"].click()
    pump(win)
    assert "Attack timings" in [b.text() for b in win.page.tabs.buttons.values()]
    # league path build buttons open the build
    open_(win, "learn/path")
    win.page.stage_buttons[0].click()
    pump(win)
    assert win.route == "learn/builds"
    # climb practice
    open_(win, "learn/climb")
    win.page.climb_buttons[0].click()
    assert win.route == "play"
    # tabs route
    open_(win, "learn")
    win.page.tabs.buttons["climb"].click()
    pump(win)
    assert win.route == "learn/climb"


def test_md_escapes():
    from kuroladder.qt.sc2common import md_html
    h = md_html("<img src=x onerror=alert(1)> **bold**\n- one\n  - sub\n- two\n1. first")
    assert "<img" not in h and "&lt;img" in h and "<b" in h and h.count("<li") == 4 and "<ol" in h
