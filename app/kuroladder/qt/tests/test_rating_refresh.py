from . import test_sc2pages as pages
from .test_sc2pages import win, open_, pump, texts
from kuroladder.qt import widgets as W
from PySide6.QtWidgets import QComboBox, QStackedWidget
import pytest


def test_profile_minute(win, monkeypatch):
    original = pages.profile
    latest = [4008]

    def profile(pid):
        p = original(pid)
        p.update(reward_period="2026-12", graph_race="zerg", rating_synced=pages.NOW,
                 graphs_by_race={"zerg": p["graph"], "terran": p["graph"][:2]},
                 rating_by_race={"zerg": 3100, "terran": latest[0], "random": 2777})
        p["races"][0].update(act_verified=True)
        p["races"][1].update(act_verified=True, ranked=True, placements_left=0, league="diamond",
                             mmr=latest[0], rank=93, league_name="Diamond 2")
        return p

    monkeypatch.setattr(pages, "profile", profile)
    win.prefs["local_rank_rewards"] = {"Tester":{"pin":"badge:2026-12"}}
    open_(win, "profile/0")
    page = win.page
    timer = page._rating_timer
    assert timer.interval() == 60000 and timer.isActive()
    tabs = page.findChild(W.Seg, "rating_races")
    tabs.buttons["terran"].click()
    assert page._graph_race == "terran" and page.p["race"] == "zerg"
    selector = page.findChild(QComboBox, "triangle_race")
    if hasattr(page, "_picture_busy"):
        assert selector is not None
        selector.setCurrentIndex(selector.findData("terran"))
    latest[0] = 4123
    timer.timeout.emit()
    pump(win)
    assert win.page is page and page._rating_timer is timer and len(page.timers) == 1
    assert page.findChild(W.Seg, "rating_races").value == "terran"
    if selector is not None:
        assert page.findChild(QComboBox, "triangle_race").currentData() == "terran"
    assert "4123 MMR" in texts(win)
    assert "2777 MMR" in texts(win)
    chart = next(c for c in page.findChildren(W.LineChart) if any(s.get("dashed") for s in c.series))
    assert chart.series[-1]["points"][-1][1] == 4123
    assert len(page.p["graphs_by_race"]["terran"]) == 2
    assert not win.fake.posts
    page.grab()
    page.closing()
    assert not timer.isActive()


def test_stats_refresh_guards(win, monkeypatch):
    open_(win,"stats")
    page = win.page
    calls = []
    monkeypatch.setattr(page,"fetch",lambda *a,**kw: calls.append(kw))
    page._rating_timer.timeout.emit()
    page._rating_timer.timeout.emit()
    assert len(calls)==1
    calls[0]["fail"]("offline")
    assert not page._rating_busy and "Averages" in texts(win)
    page._rating_timer.timeout.emit()
    page._rating_epoch = object()
    calls[-1]["ok"]({"all":{}})
    assert "Averages" in texts(win)
    page.render(dict(all={},rating_by_race={"random":3900}, graph_race="random"))
    assert "3900 MMR" in texts(win)
