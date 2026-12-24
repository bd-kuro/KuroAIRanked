"""The StarCraft II match flow overlay (old queue / startFlow / endFlow / vsCard / drawFlow / tickFlow) and the update
banner (old updateBanner / wireUpdate). Used by the Play page, Settings (the test game), and any page that starts a
game (the tournament pages: flow.queue(win, "event")).

    from ..flow import queue, start_flow, update_banner
    queue(win, "ranked", {})            # find a match: searching, match found, launching, playing, then the result
    start_flow(win, state["current"])   # pick up a game that is already under way (found / launching / playing)
"""
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from .. import brand
from . import widgets as W
from .popups import Cover
from .theme import C, font


# ============================================================================ starting a game
def queue(win, mode, opts=None):
    race = getattr(win, "sc2_race", None) or ((win.state or {}).get("player") or {}).get("race")
    win.api.post("queue", dict(mode=mode, race=race, opts=opts or {}),
                 ok=lambda r: start_flow(win, r.get("current"), fresh=True), fail=win.toast)


def start_flow(win, c, fresh=False):
    if not c:
        return
    if win.flow is not None and win.flow.token == c.get("token"):
        return
    if win.flow is not None:
        win.flow.end()
    win.flow = Flow(win, c, fresh)
    win.flow.open()
    win.flow.draw()


def _attach():
    """win.start_flow(current, fresh) and hooks.queue(win, mode, opts): other pages (the profile scouting report, Learn) hand a found match to the flow."""
    from .shell import MainWindow, hooks
    if not hasattr(MainWindow, "start_flow"):
        MainWindow.start_flow = lambda self, c, fresh=False: start_flow(self, c, fresh)
    hooks.queue = queue           # shell.hooks.queue(win, mode, opts): the cups and Legend League buttons start games with it


_attach()


class Pulse(QWidget):
    """The searching mark: a red square turned 45 degrees that breathes (.pulse)."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(124, 124)
        self.t0 = time.time()
        self.t = QTimer(self)
        self.t.timeout.connect(self.update)
        self.t.start(40)

    def paintEvent(self, e):
        import math
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        k = (math.sin((time.time() - self.t0) / 1.3 * 2 * math.pi) + 1) / 2      # 0..1
        s = 42 * (0.86 + 0.14 * k)
        col = QColor(C["red"])
        col.setAlphaF(0.55 + 0.45 * k)
        p.setPen(QPen(col, 3))
        p.setBrush(Qt.NoBrush)
        cx, cy = self.width() / 2, self.height() / 2
        p.drawPolygon(QPolygonF([QPointF(cx, cy - s * 1.41), QPointF(cx + s * 1.41, cy), QPointF(cx, cy + s * 1.41), QPointF(cx - s * 1.41, cy)]))


class Side(QFrame):
    """One side of the VS card (.vs .side, .side.opp)."""

    def __init__(self, opp=False):
        super().__init__()
        self.opp = opp
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(22, 26, 22, 26)
        self.lay.setSpacing(4)
        self.lay.setAlignment(Qt.AlignHCenter | Qt.AlignTop)

    def paintEvent(self, e):
        from PySide6.QtGui import QLinearGradient
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = W._cut_path(r, 14)
        if self.opp:
            g = QLinearGradient(r.topRight(), r.bottomLeft())
            g.setColorAt(0, QColor("#25101a"))
            g.setColorAt(0.6, QColor(C["panel"]))
            p.setBrush(g)
            p.setPen(QPen(QColor(C["blood"]), 1))
        else:
            p.setBrush(QColor(C["panel"]))
            p.setPen(QPen(QColor(C["line2"]), 1))
        p.drawPath(path)


def _center(*ws, spacing=6):
    return W.hbox(None, *ws, None, spacing=spacing)


def vs_card(win, c):
    st = win.state or {}
    p = st.get("player") or {}
    o = c.get("card") or {}
    row = QHBoxLayout()
    row.setSpacing(26)
    me = Side()
    me.lay.addLayout(_center(W.emblem(p.get("league") if p.get("ranked") else "unranked", p.get("tier"), 76)))
    n = W.label(p.get("name") or "", display=True, size=26, align=Qt.AlignCenter)
    n.setContentsMargins(0, 12, 0, 4)
    me.lay.addWidget(n)
    me.lay.addLayout(_center(W.race_chip(c.get("race")),
                             W.label(f"{p.get('league_name')}, {p.get('mmr')} MMR" if p.get("ranked") else "Unranked", muted=True, wrap=False)))
    me.lay.addStretch(1)
    them = Side(opp=True)
    them.lay.addLayout(_center(W.emblem(o.get("league") or "unranked", o.get("tier"), 76)))
    oid = c.get("bot_id") if c.get("bot_id") is not None else o.get("id")
    rival = any(r.get("id") == oid for r in (st.get("rivals") or []))
    nm = QLabel()
    nm.setTextFormat(Qt.RichText)
    nm.setFont(font(26, display=True))
    nm.setAlignment(Qt.AlignCenter)
    nm.setWordWrap(True)
    nm.setText(W.name_html(o) + (f' <span style="font-family:sans-serif;font-size:12px;color:{C["violet2"]};"> rival </span>' if rival else ""))
    nm.setContentsMargins(0, 12, 0, 4)
    them.lay.addWidget(nm)
    them.lay.addLayout(_center(W.race_chip(o.get("race")),
                               W.label(f"{o.get('league_name')}, {o.get('mmr')} MMR" if o.get("ranked") else "Unranked, in placements", muted=True, wrap=False)))
    h2h = o.get("h2h") or [0, 0]
    rec = f"{o.get('wins', 0)}–{o.get('losses', 0)} this act" + (f", you are {h2h[0]}–{h2h[1]} against them" if h2h[0] + h2h[1] else "")
    l = W.label(rec, muted=True, small=True, align=Qt.AlignCenter)
    l.setContentsMargins(0, 8, 0, 0)
    them.lay.addWidget(l)
    if o.get("style_name"):
        s = W.label(f"Known for: <b>{W.esc(o['style_name'])}</b>", small=True, rich=True, align=Qt.AlignCenter)
        s.setContentsMargins(0, 8, 0, 0)
        them.lay.addWidget(s)
    them.lay.addStretch(1)
    mid = W.label("VS", display=True, size=46, color="red2", wrap=False)
    row.addWidget(me, 1)
    row.addWidget(mid, 0, Qt.AlignVCenter)
    row.addWidget(them, 1)
    w = QWidget()
    w.setLayout(row)
    w.setContentsMargins(0, 28, 0, 28)
    return w


def mode_label(c):
    m = c.get("mode")
    if m == "test":
        return "Setup test, 45 seconds"
    if m == "ranked":
        return "Ranked placement" if c.get("placement") else "Ranked"
    if m == "event":
        s = c.get("series")
        return f"{s.get('event')}, {s.get('round')}" if s else "Tournament"
    if m == "legend":
        return "Legend League"
    return "Unranked"


def stakes_html(c):
    s, lg, se = c.get("stakes"), c.get("legend"), c.get("series")
    win_, loss_ = C["win"], C["loss"]
    if s:
        return f'<span style="color:{win_}">+{s["win"]}</span> for a win, <span style="color:{loss_}">{s["loss"]}</span> for a loss'
    if lg:
        return (f'Legend rating {lg["rating"]}: <span style="color:{win_}">+{lg["win"]}</span> for a win, '
                f'<span style="color:{loss_}">{lg["loss"]}</span> for a loss. No MMR on the line')
    if c.get("placement"):
        return "Placement game"
    if se and (se.get("bo") or 0) > 1:
        return f"Best of {se['bo']}, series {se['score'][0]}–{se['score'][1]}"
    return "No MMR on the line"


class Flow(Cover):
    """The match overlay. One per game (its token); ticks twice a second like the old one."""

    def __init__(self, win, c, fresh):
        super().__init__(win, alpha=0xf2, box_width=880, panel=False)
        self.token, self.c, self.t0 = c.get("token"), c, time.time()
        self.searching = bool(fresh) and c.get("phase") == "found"
        self.launched = c.get("phase") != "found"
        self.found_at = None
        self.busy = False
        self.shown = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(500)

    def end(self):
        self.timer.stop()
        if self.win.flow is self:
            self.win.flow = None
        self.hide()
        self.deleteLater()

    # -------------------------------------------------- drawing
    def draw(self):
        c = self.c
        label = mode_label(c)
        if self.searching:
            if self.shown != "search":
                self.clear()
                self.shown = "search"
                self.add(_center(Pulse()))
                self.add(W.label("Searching for an opponent", display=True, size=30, align=Qt.AlignCenter))
                self.search_l = self.add(W.label("", muted=True, align=Qt.AlignCenter))
                b = W.Button("Cancel", self.cancel)
                b.setObjectName("cancel")
                self.add(_center(b))
                self._fit()
            self.search_l.setText(f"{label}, {W.fmt_dur(time.time() - self.t0)}")
            return
        stage = "Match found"
        msg = f"{W.esc(c.get('map_name'))}. {stakes_html(c)}."
        st = c.get("status") or {}
        if c.get("phase") == "launching":
            stage = "Starting StarCraft II"
            msg = W.esc(st.get("message") or "Opening the game") + ". This takes about half a minute."
        if c.get("phase") == "playing":
            stage = "Game in progress"
            msg = f"{W.esc(c.get('map_name'))}, {W.fmt_dur(st.get('game_time'))}. Good luck."
        key = ("card", c.get("token"))
        if self.shown != key:
            self.clear()
            self.shown = key
            self.top_l = self.add(W.label(label, muted=True, align=Qt.AlignCenter))
            self.stage_l = self.add(W.label(stage, display=True, size=30, align=Qt.AlignCenter))
            self.add(vs_card(self.win, c))
            self.msg_l = self.add(W.label(msg, muted=True, rich=True, align=Qt.AlignCenter))
            self._fit()
        self.top_l.setText(label)
        self.stage_l.setText(stage)
        self.msg_l.setText(msg)

    # -------------------------------------------------- the clock
    def cancel(self):
        self.win.api.post("cancel", {}, ok=lambda _r: self.end(), fail=lambda e: (self.win.toast(e), self.end()))

    def tick(self):
        if self.busy or self.win.flow is not self:
            return
        if self.searching:
            if time.time() - self.t0 >= (self.c.get("search_s") or 0):
                self.searching = False
                self.found_at = time.time()
            self.draw()
            return
        if not self.launched:
            if not self.found_at:
                self.found_at = time.time()
            if time.time() - self.found_at > 2.6:
                self.launched = True
                self.busy = True
                self.win.api.post("launch", {}, ok=self._launched, fail=self._failed)
            self.draw()
            return
        self.busy = True
        self.win.api.get("current", ok=self._current, fail=self._failed)

    def _launched(self, r):
        self.busy = False
        if r.get("current"):
            self.c = r["current"]
        self.draw()

    def _current(self, r):
        self.busy = False
        if self.win.flow is not self:
            return
        win = self.win
        c = r.get("current")
        if not c or c.get("token") != self.token:
            self.end()
            win.state = None
            win.refresh_state(then=lambda: win.go(win.route, push=False))
            return
        self.c = c
        self.draw()
        if c.get("phase") in ("review", "done"):
            self.end()
            if c.get("result_id"):
                win.refresh_state()
                win.go("match/%s" % c["result_id"])
                return

            def after():
                if c.get("mode") == "test":
                    win.go(win.route, push=False)
                else:
                    win.go("play") if win.route != "play" else win.go("play", push=False)
            if c.get("mode") == "test":
                win.toast(c.get("test_note") or c.get("error") or "Test finished.")
                win.api.post("dismiss", {}, ok=lambda _r: win.refresh_state(then=after), fail=lambda _e: win.refresh_state(then=after))
            else:
                win.refresh_state(then=after)

    def _failed(self, e):
        self.busy = False
        win = self.win
        win.toast(e)
        self.end()
        win.api.post("cancel", {}, ok=lambda _r: None, fail=lambda _e: None)
        win.state = None
        win.refresh_state(then=lambda: win.go(win.route, push=False))


# ============================================================================ banners
class _LineLabel(QLabel):
    """Wants its whole text on one line, but wraps when the row is too narrow."""

    def sizeHint(self):
        from PySide6.QtGui import QTextDocument
        d = QTextDocument()
        d.setDefaultFont(self.font())
        if self.textFormat() == Qt.RichText:
            d.setHtml(self.text())
        else:
            d.setPlainText(self.text())
        s = super().sizeHint()
        s.setWidth(int(d.idealWidth()) + 4)
        return s


def banner(text, kind="alert", buttons=(), rich=False):
    """The old .banner: text, then its buttons right after it (W.Banner, with text that keeps to one line when it fits)."""
    p = W.Panel(kind=kind, pad=(16, 12, 16, 12))
    row = QHBoxLayout()
    row.setSpacing(14)
    l = _LineLabel()
    l.setTextFormat(Qt.RichText if rich else Qt.PlainText)
    l.setText(text)
    l.setWordWrap(True)
    from PySide6.QtWidgets import QSizePolicy
    l.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
    row.addWidget(l, 0)
    for b in buttons:
        row.addWidget(b)
    row.addStretch(1)
    p.text = l
    p.body.addLayout(row)
    return p


# ============================================================================ updates
def update_banner(win):
    """The 'new version is out' banner with its Update now button, or None."""
    u = win.update_info
    if not u or not u.get("available"):
        return None
    import re
    lines = [l for l in (u.get("notes") or "").split("\n") if l.strip()][:4]
    notes = " · ".join(W.esc(re.sub(r"^[-*#\s]+", "", l)) for l in lines)
    b = W.Button("Update now", None, kind="red")
    b.setObjectName("doupdate")
    text = f"<b>{W.esc(brand.NAME)} {W.esc(u.get('latest'))} is out</b> (you have {W.esc(u.get('current'))})." + (f" {notes}" if notes else "")
    ban = banner(text, kind="violet", buttons=[b], rich=True)
    b.clicked.connect(lambda *_: _apply_update(win, b))
    return ban


def _apply_update(win, b):
    want = (win.update_info or {}).get("latest")
    b.setEnabled(False)
    b.setText("Updating...")

    def fail(e):
        win.toast(e)
        try:
            b.setEnabled(True)
            b.setText("Update now")
        except RuntimeError:
            pass

    def applied(_r):
        win.toast(f"Update installed. Restarting {brand.NAME}...")
        tries = dict(n=0)

        def poll():
            tries["n"] += 1
            if tries["n"] > 60:
                win.toast(f"The app did not come back by itself. Close this window and start {brand.NAME} again.")
                return

            def pong(p):
                if p.get("version") == want:
                    win.toast(f"Updated to {want}. Close this window and open the app again to finish.")     # the window itself still runs the old code
                    win.state, win.update_info = None, None
                    win.refresh_state(then=lambda: win.go(win.route, push=False))
                else:
                    QTimer.singleShot(1000, poll)
            win.api.get("ping", ok=pong, fail=lambda _e: QTimer.singleShot(1000, poll))     # (restarting)
        QTimer.singleShot(1000, poll)
    win.api.post("update_apply", {}, ok=applied, fail=fail)
