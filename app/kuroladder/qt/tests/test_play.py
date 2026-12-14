"""Play, the match flow, Settings, onboarding, the post-game moments and the friends bar, driven against a real engine
(qa/common.App in 'friend' mode: private ladder, no Dota; the QA fake runner stands in for StarCraft II)."""
import os
import sys
import time

import pytest
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication, QCheckBox, QLabel, QLineEdit, QPushButton

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path.insert(0, os.path.join(REPO, "qa"))

app = QApplication.instance() or QApplication([])


def pump(ms=50):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def until(fn, secs=20, what=""):
    t = time.time()
    while time.time() - t < secs:
        pump(60)
        try:
            v = fn()
        except RuntimeError:
            v = None
        if v:
            return v
    raise AssertionError("timed out: " + what)


def settle(win, secs=10):
    until(lambda: win.api.pending() == 0 and (win.page is None or win.page._spinner is None), secs, "page to load")
    pump(150)


def texts(w):
    return [l.text() for l in w.findChildren(QLabel) if l.isVisible()]


def has_text(w, s):
    return any(s in t for t in texts(w))


def button(w, text=None, name=None):
    for b in w.findChildren(QPushButton):
        if not b.isVisible():
            continue
        if (name and b.objectName() == name) or (text and b.text() == text):
            return b
    raise AssertionError(f"no button {text or name}")


@pytest.fixture(scope="module")
def eng():
    from common import App
    a = App("friend").start()
    yield a
    a.stop()


@pytest.fixture(scope="module")
def win(eng):
    from kuroladder.qt import theme
    from kuroladder.qt.api import Api
    from kuroladder.qt.shell import MainWindow
    theme.load_fonts()
    app.setStyleSheet(theme.qss())
    w = MainWindow(Api("http://127.0.0.1:%d" % eng.port), data_dir=None)
    w.resize(1400, 900)
    w.show()
    yield w
    w.close()


def test_onboarding_on_any_page(eng, win):
    win.go("ladder")
    settle(win)
    m = until(lambda: getattr(win, "_modal", None) is not None and win._modal.isVisible() and win._modal, what="onboarding")
    assert has_text(m, "Welcome to Kuro's AI Ranked System")
    m.findChild(QLineEdit, "oname").setText("Kuro")
    button(m, "Protoss").click()
    button(m, "Europe").click()
    button(m, name="ogo").click()
    until(lambda: not win._modal.isVisible(), what="onboarding to close")
    p = eng.get("state")["player"]
    assert p["onboarded"] and p["name"] == "Kuro" and p["race"] == "protoss" and p["region"] == "EU"
    eng.post("settings", dict(search_feel=True))


def test_play_page_and_race(eng, win):
    win.go("play")
    settle(win)
    assert has_text(win, "A brand new ladder") and has_text(win, "Placement 0 of 5")
    assert has_text(win, "Play 5 more ranked games to get your league and MMR.")
    button(win.page, "Zerg").click()
    until(lambda: eng.get("state")["player"]["race"] == "zerg", what="race change")
    settle(win)
    assert win.page.races.value == "zerg"


def test_cancel_search(eng, win):
    win.go("play")
    settle(win)
    button(win.page, name="find").click()
    f = until(lambda: win.flow, what="flow overlay")
    until(lambda: has_text(f, "Searching for an opponent"), what="searching")
    button(f, name="cancel").click()
    until(lambda: win.flow is None, what="flow to close")
    assert eng.get("current")["current"] is None


def test_ranked_game_end_to_end(eng, win):
    win.go("play")
    settle(win)
    button(win.page, name="find").click()
    f = until(lambda: win.flow, what="flow")
    until(lambda: has_text(f, "Match found"), 15, "match found")
    assert has_text(f, "VS") and has_text(f, "Ranked placement")
    until(lambda: win.route.startswith("match/"), 40, "the score screen after the game")
    assert win.flow is None
    assert eng.get("state")["player"]["placements_left"] == 4


def test_unranked_custom(eng, win):
    eng.post("dismiss", {})
    win.go("play")
    settle(win)
    button(win.page, "Unranked").click()
    pump(100)
    cu = win.page.custom
    assert cu is not None
    cu["mmr"].setValue(3000)
    cu["race"].setCurrentIndex(cu["race"].findData("terran"))
    assert has_text(win, "Practice game.")
    button(win.page, name="find").click()
    until(lambda: win.flow, what="flow")
    until(lambda: win.route.startswith("match/"), 40, "unranked game to finish")
    from kuroladder.qt.common import mem
    assert mem(win, "play")["custom"]["mmr"] == 3000 and mem(win, "play")["custom"]["race"] == "terran"
    mem(win, "play")["mode"] = "ranked"
    eng.post("dismiss", {})


def test_settings_controls(eng, win):
    win.go("settings")
    settle(win)
    pg = win.page
    assert has_text(win, "Shared ladder (play on one ladder with friends)")
    pg.toggles["search_feel"].box.setChecked(False)
    until(lambda: eng.get("state")["settings"]["search_feel"] is False, what="toggle")
    pg.toggles["confine_cursor"].box.setChecked(False)
    until(lambda: eng.get("state")["settings"]["confine_cursor"] is False, what="confine")
    pg.dmode.setCurrentIndex(pg.dmode.findData("windowed"))
    until(lambda: eng.get("state")["settings"]["display_mode"] == "windowed", what="display mode")
    assert pg.wsizebox.isVisible()
    pg.wsize.setCurrentIndex(pg.wsize.findData("1600x900"))
    until(lambda: eng.get("state")["settings"]["window_size"] == "1600x900", what="window size")
    pg.gamma.setValue(30)
    assert "1.50" in pg.gval.text()
    button(pg, name="gsave").click()
    until(lambda: abs(eng.get("state")["settings"]["gamma"] - 1.5) < 1e-6, what="gamma")
    settle(win)
    button(win.page, name="greset").click()
    until(lambda: eng.get("state")["settings"]["gamma"] == 0, what="gamma reset")
    settle(win)
    pg = win.page
    pg.webhook.setText("https://discord.com/api/webhooks/1/x")
    pg.sharer.setChecked(False)
    until(lambda: eng.get("state")["settings"]["share_results"] is False, what="share results")
    button(pg, name="savehook").click()
    until(lambda: eng.get("state")["settings"]["discord_webhook"].endswith("/1/x"), what="webhook")
    pg.name.setText("KuroTwo")
    pg.region.setCurrentIndex(pg.region.findData("KR"))
    button(pg, name="save").click()
    until(lambda: eng.get("state")["player"]["name"] == "KuroTwo" and eng.get("state")["player"]["region"] == "KR", what="save you")
    settle(win)
    pg = win.page
    boxes = [b for b in pg.map_boxes if b.isEnabled()]
    if len(boxes) > 1:
        boxes[0].setChecked(False)
        until(lambda: boxes[0].key in eng.get("state")["settings"]["maps_off"], what="map pool")
        boxes[0].setChecked(True)
        until(lambda: eng.get("state")["settings"]["maps_off"] == "", what="map pool back")
    pg.sc2path.setText("/nowhere/sc2")
    button(pg, name="savepath").click()
    until(lambda: eng.get("state")["settings"]["sc2_path"] == "/nowhere/sc2", what="sc2 path")
    settle(win)
    button(win.page, name="chk").click()
    until(lambda: win.toaster.isVisible() and ("GitHub" in win.toaster.text() or "version" in win.toaster.text()), what="update check toast")


def test_settings_test_game(eng, win):
    win.go("settings")
    settle(win)
    button(win.page, name="testgame").click()
    until(lambda: win.flow, what="test flow")
    until(lambda: win.flow is None, 40, "test game to end")
    assert win.route == "settings"
    until(lambda: eng.get("current")["current"] is None, 10, "test dismissed")


def test_moments(eng, win):
    from kuroladder.qt import popups
    win.go("play")
    settle(win)
    now = time.time()
    popups.maybe_promotion(win, dict(id=991, ts=now), dict(league="Gold 2", league_before="Silver 1", after=2500, rank=40))
    assert popups.modal_open(win) and has_text(win._modal, "PROMOTED")
    button(win._modal, "Nice").click()
    assert not popups.modal_open(win)
    popups.maybe_promotion(win, dict(id=991, ts=now), dict(league="Gold 2", league_before="Silver 1", after=2500, rank=40))
    assert not popups.modal_open(win)            # once per game
    assert popups.maybe_trophy(win, dict(id=992, ts=now), dict(kind="cup", place="Champion", name="Kuro Cup #1"))
    assert has_text(win._modal, "You won it. The trophy is on your shelf.")
    button(win._modal, "See my shelf").click()
    assert win.route == "profile/0" and not popups.modal_open(win)
    popups.show_recap(win, dict(name="Episode 1, Act 1 (December 2026)", games=10, wins=6, losses=4, final="Gold 2", rank=50,
                                races=[dict(race="zerg", wins=6, games=10, peak=2600, league="Gold 2", league_key="gold")],
                                best_streak=3, best_win=dict(name="Bob", mmr=2700), rival=dict(name="Ann", w=2, l=1)))
    assert has_text(win._modal, "Episode 1, Act 1 is over")
    button(win._modal, "On to the new act").click()
    assert not popups.modal_open(win)
    win.state["player"]["pro"] = True
    popups.maybe_turned_pro(win)
    assert has_text(win._modal, "You are a pro".upper()) or has_text(win._modal, "Pro League, tier 1")
    button(win._modal, "Tournaments").click()
    assert win.route == "events"
    win.state["player"]["pro"] = False


def test_friends_bar_visibility(eng, win):
    from kuroladder.qt.shell import hooks
    st = dict(win.state)
    win.state = dict(st, shared=dict(on=True, ok=True, registered=True, code="ABC123"))
    hooks.after_state(win)
    pump(300)
    assert win.side.isVisible()
    win.resize(1100, 700)
    pump(100)
    assert not win.side.isVisible()
    win.resize(1400, 900)
    win.state = st
    hooks.after_state(win)
    pump(100)
    assert not win.side.isVisible()


def test_update_banner(eng, win):
    win.update_info = dict(available=True, latest="9.9.9", current="1.9.15", notes="- Faster\n- Better")
    win.go("play")
    settle(win)
    assert has_text(win, "Kuro's AI Ranked System 9.9.9 is out")
    b = button(win.page, name="doupdate")
    b.click()
    until(lambda: win.toaster.isVisible() and b.isEnabled(), 20, "update error toast")    # nothing to install here
    assert b.text() == "Update now"
    win.update_info = None


def test_window_start_flow_and_learn_memory(eng, win):
    from kuroladder.qt.common import mem
    mem(win, "play").update(mode="unranked", custom=dict(style="cheese", race="zerg"))
    win.go("play")
    settle(win)
    cu = win.page.custom
    assert cu is not None and cu["style"].currentData() == "cheese" and cu["race"].currentData() == "zerg"
    r = win.api.sync("queue", body=dict(mode="unranked", opts={}))
    win.start_flow(r["current"], True)
    assert win.flow is not None
    until(lambda: win.flow is None, 40, "flow from win.start_flow to finish")
    mem(win, "play")["mode"] = "ranked"
    eng.post("dismiss", {})


def test_hooks_queue(eng, win):
    from kuroladder.qt.shell import hooks
    from kuroladder.qt import flow
    assert hooks.queue is flow.queue
    win.go("play")
    settle(win)
    hooks.queue(win, "unranked", {})
    until(lambda: win.flow, 10, "flow from hooks.queue")
    until(lambda: win.flow is None, 40, "game to finish")
    eng.post("dismiss", {})
