"""The main window: the sidebar on the left, the page on the right, the friends bar on the far right (shared
ladder), toasts, and the router.

Routes are the same short strings the old app used ("ladder", "profile/5", "dmatch/12"). win.go(route) opens one;
Back / Forward (mouse side buttons, Alt+Left / Alt+Right) walk the history. Each page is a class registered in
qt/pages with @page("name"); it gets the part after the first "/" as its argument."""
import json
import os
import time

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QKeySequence, QLinearGradient, QPainter, QPolygonF, QShortcut, QFont
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QMainWindow, QPushButton, QScrollArea, QSizePolicy,
                               QVBoxLayout, QWidget, QGraphicsOpacityEffect)

from .. import brand
from . import theme
from .theme import C, font
from . import widgets as W

_WINDOW = None


def app_window():
    return _WINDOW


NAV = [("", "StarCraft II"), ("play", "Play"), ("ladder", "Ladder"), ("chat", "Chat"), ("friends", "Friends"),
       ("matches", "Matches"), ("stats", "Stats"), ("learn", "Learn"), ("events", "Tournaments"), ("orgs", "Orgs"),
       ("clans", "Clans"), ("profile/0", "Profile"),
       ("", "Dota 2"), ("dota", "Play"), ("dladder", "Ladder"), ("dchat", "Chat"), ("dfriends", "Friends"),
       ("dteams", "Teams"), ("dmatches", "Matches"), ("dstats", "Stats"), ("dlearn", "Learn"), ("dcups", "Tournaments"),
       ("dprofile", "Profile"),
       ("", brand.SHORT), ("scene", "Scene"), ("inbox", "Inbox"), ("settings", "Settings"), ("dev", "Dev tools")]
NAV_ALSO = dict(match="matches", event="events", dmatch="dmatches", dbot="dladder", bfriends="chat", dteam="dteams",
                clan="clans")


# ============================================================================ pages
class Page(QWidget):
    """Base for every page. Override load(); call self.fetch(...) and build the page in its callback.

    Helpers: self.api, self.go(route), self.toast(text), self.state (last /api/state), self.clear(), self.add(w),
    self.every(ms, fn) (a timer that stops when the page closes), self.fail(message), self.refresh()."""
    title = ""

    def __init__(self, win, arg=""):
        super().__init__()
        self.win, self.arg, self.api = win, arg or "", win.api
        self.setObjectName("page")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(38, 30, 38, 60)
        self.lay.setSpacing(18)
        self.timers = []
        self._spinner = None

    # -------------------------------------------------- to override
    def load(self):
        pass

    # -------------------------------------------------- helpers
    @property
    def state(self):
        return self.win.state or {}

    def go(self, route):
        self.win.go(route)

    def toast(self, text):
        self.win.toast(text)

    def clear(self):
        while self.lay.count():
            it = self.lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.deleteLater()
            elif it.layout() is not None:
                _delete_layout(it.layout())
        self._spinner = None

    def add(self, w, stretch=0):
        if isinstance(w, (QHBoxLayout, QVBoxLayout)) or hasattr(w, "addWidget") and not isinstance(w, QWidget):
            self.lay.addLayout(w, stretch)
        else:
            self.lay.addWidget(w, stretch)
        return w

    def busy(self, text="Loading"):
        self.clear()
        self._spinner = W.Spinner(text)
        self.lay.addWidget(self._spinner)
        self.lay.addStretch(1)

    def fail(self, message):
        self.clear()
        p = W.Panel("Something went wrong")
        p.add(W.label(message, muted=True))
        p.add(W.hbox(W.Button("Try again", self.refresh), None))
        self.add(p)
        self.lay.addStretch(1)

    def fetch(self, name, params=None, ok=None, fail=None):
        self.api.get(name, params, ok=ok, fail=fail or self.fail, owner=self)

    def post(self, name, body=None, ok=None, fail=None):
        """POST; by default an error becomes a toast (the page stays as it is)."""
        self.api.post(name, body, ok=ok, fail=fail or self.toast, owner=self)

    def fetch_many(self, calls, ok, fail=None):
        self.api.many(calls, ok=ok, fail=fail or self.fail, owner=self)

    def refresh(self):
        self.load()

    def every(self, ms, fn):
        t = QTimer(self)
        t.timeout.connect(fn)
        t.start(ms)
        self.timers.append(t)
        return t

    def finish(self):
        """Call after the last add(): pushes the content to the top."""
        self.lay.addStretch(1)

    def closing(self):
        """The page is being replaced. Override to stop anything that is not a child of the page."""
        for t in self.timers:
            t.stop()


def _delete_layout(lay):
    while lay.count():
        it = lay.takeAt(0)
        if it.widget() is not None:
            it.widget().deleteLater()
        elif it.layout() is not None:
            _delete_layout(it.layout())
    lay.deleteLater()


class MissingPage(Page):
    def load(self):
        self.clear()
        p = W.Panel("Not built yet")
        p.add(W.label(f"This page ({self.arg}) is not in this version of the app yet.", muted=True))
        self.add(p)
        self.finish()


# ============================================================================ sidebar
class Logo(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(100)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(QRectF(0, 16, 6, 70), QColor(C["red"]))
        f = font(22, display=True)
        p.setFont(f)
        y = 38
        for i, line in enumerate(brand.LOGO):
            p.setPen(QColor(C["red2"] if i == 1 else C["text"]))
            p.drawText(QPointF(22, y), line)
            y += 23


class Rail(QFrame):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setFixedWidth(228)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(Logo())
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.navw = QWidget()
        self.nav = QVBoxLayout(self.navw)
        self.nav.setContentsMargins(0, 4, 0, 8)
        self.nav.setSpacing(0)
        self.scroll.setWidget(self.navw)
        lay.addWidget(self.scroll, 1)
        self.foot = QLabel()
        self.foot.setTextFormat(Qt.RichText)
        self.foot.setWordWrap(True)
        self.foot.setContentsMargins(22, 12, 18, 18)
        self.foot.setStyleSheet(f"color:{C['mute']}; font-size:13px;")
        lay.addWidget(self.foot)
        self.shut = set(win.prefs.get("nav_shut", []))

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(C["night"]))
        p.setPen(QColor(C["line"]))
        p.drawLine(self.width() - 1, 0, self.width() - 1, self.height())
        # the kanji watermark (黒, "kuro"), behind the menu
        f = QFont("Yu Mincho")
        f.setPixelSize(250)
        f.setWeight(QFont.Black)
        p.setFont(f)
        p.setPen(QColor("#15111e"))
        p.drawText(QRectF(self.width() - 180, self.height() - 340, 260, 270), Qt.AlignLeft | Qt.AlignTop, "黒")

    def draw(self):
        win, st = self.win, self.win.state or {}
        top = self.scroll.verticalScrollBar().value()
        while self.nav.count():
            it = self.nav.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        base = win.route.split("/")[0]
        sec, hide, head, pending = "", False, None, 0
        self.buttons = {}

        def close_head():
            if head is not None and sec in self.shut and pending:
                head.setText(head.text() + f"   ({pending})")

        for k, text in NAV:
            if not k:
                close_head()
                hide = text == "Dota 2" and not st.get("dota")
                if hide:
                    continue
                sec, pending = text, 0
                head = QPushButton(("▸  " if sec in self.shut else "▾  ") + text.upper())
                head.setProperty("kind", "navh")
                head.setCursor(Qt.PointingHandCursor)
                head.setToolTip(("Show " if sec in self.shut else "Hide ") + text)
                head.clicked.connect(lambda *_, s=sec: self.fold(s))
                self.nav.addWidget(head)
                continue
            if hide or (k == "dev" and not st.get("dev")):
                continue
            on = (k.split("/")[0] == base or NAV_ALSO.get(base) == k) and (k != "profile/0" or win.route == "profile/0")
            n = self._count(k, st)
            if isinstance(n, int):
                pending += n
            elif n:
                pending += 1
            if sec in self.shut:
                continue
            b = QPushButton(text)
            b.setProperty("kind", "nav")
            b.setProperty("on", on)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda *_, r=k: win.go(r))
            if n:
                row = QHBoxLayout(b)
                row.setContentsMargins(0, 0, 16, 0)
                row.addStretch(1)
                tag = W.count_tag(n)
                tag.setAttribute(Qt.WA_TransparentForMouseEvents, True)
                row.addWidget(tag)
            self.nav.addWidget(b)
            self.buttons[k] = b
        close_head()
        self.nav.addStretch(1)
        QTimer.singleShot(0, lambda: self.scroll.verticalScrollBar().setValue(top))
        if st.get("season"):
            s = st["season"]
            nxt = "a new episode" if s.get("next_hard") else "a soft reset"
            html = (f'<b style="color:{C["text"]}">{W.esc(s.get("name", "").split(" (")[0])}</b><br>'
                    f'{s.get("days_left", 0)} days left, then {nxt}<br><br>'
                    f'<span style="color:{C["win"]}">●</span> <b style="color:{C["text"]}">{st.get("online", 0)}</b> online, '
                    f'<b style="color:{C["text"]}">{st.get("in_game", 0)}</b> in a game<br>{W.fmt_num(st.get("games_today"))} games in the last day')
            sh = st.get("shared") or {}
            if sh.get("on"):
                html += f'<br><br><b style="color:{C["violet2"]}">Shared ladder</b>' + ("" if sh.get("ok") else f'<span style="color:{C["violet2"]}"> (offline)</span>')
            self.foot.setText(html)

    def _count(self, k, st):
        soc = self.win.soc
        if k == "events" and (st.get("event") or {}).get("waiting"):
            return "match"
        if k == "inbox" and st.get("inbox_unread"):
            return st["inbox_unread"]
        if k == "dchat" and soc["dota"]["unread"]:
            return soc["dota"]["unread"]
        if k == "dfriends" and soc["dota"]["requests"]:
            return soc["dota"]["requests"]
        if k == "chat" and soc["sc2"]["unread"] + soc["sc2"]["requests"]:
            return soc["sc2"]["unread"] + soc["sc2"]["requests"]
        if k == "clans" and (st.get("clan") or {}).get("alerts"):
            return st["clan"]["alerts"]
        return ""

    def fold(self, sec):
        self.shut ^= {sec}
        self.win.prefs["nav_shut"] = sorted(self.shut)
        self.win.save_prefs()
        self.draw()


# ============================================================================ page area
class Backdrop(QWidget):
    """The page background: ink with two faint diagonal stripes (red and violet), like the old app."""

    def paintEvent(self, e):
        paint_backdrop(self)


def paint_backdrop(w_):
    """The page background: ink with two faint diagonal stripes (red and violet), like the old app."""
    p = QPainter(w_)
    p.fillRect(w_.rect(), QColor(C["ink"]))
    w, h = w_.width(), w_.height()
    p.setRenderHint(QPainter.Antialiasing)
    import math
    k = math.tan(math.radians(25)) * h

    def stripe(a, b, col):
        p.setBrush(QColor(col))
        p.setPen(Qt.NoPen)
        p.drawPolygon(QPolygonF([QPointF(w * a + k * 0.5, 0), QPointF(w * b + k * 0.5, 0),
                                 QPointF(w * b - k * 0.5, h), QPointF(w * a - k * 0.5, h)]))
    stripe(0.62, 0.624, QColor(224, 25, 62, 13))
    stripe(0.70, 0.78, QColor(138, 92, 246, 12))


class PageArea(QScrollArea):
    def __init__(self):
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.bg = Backdrop()
        self.setViewport(self.bg)

    def paintEvent(self, e):
        # a scroll area handles its viewport's paint events itself (Backdrop.paintEvent is never called), so the
        # backdrop is drawn here, onto the viewport
        paint_backdrop(self.viewport())

    def show_page(self, page):
        holder = QWidget()
        holder.setAutoFillBackground(False)
        lay = QHBoxLayout(holder)
        lay.setContentsMargins(0, 0, 0, 0)
        page.setMaximumWidth(1356)
        lay.addWidget(page, 1)
        lay.addStretch(0)
        old = self.takeWidget()
        self.setWidget(holder)
        self.verticalScrollBar().setValue(0)
        if old is not None:
            old.deleteLater()


class Toast(QLabel):
    def __init__(self, parent):
        super().__init__(parent)
        self.setTextFormat(Qt.PlainText)     # toasts carry engine messages and names
        self.setWordWrap(True)
        self.setStyleSheet(f"background:{C['panel2']}; border:1px solid {C['violet']}; border-left:4px solid {C['red2']};"
                           f" padding:12px 16px; font-weight:700;")
        self.hide()
        self.t = QTimer(self)
        self.t.setSingleShot(True)
        self.t.timeout.connect(self.hide)

    def show_text(self, text):
        self.setText(str(text))
        self.setMaximumWidth(460)
        self.adjustSize()
        p = self.parentWidget()
        self.move(p.width() - self.width() - 28, p.height() - self.height() - 28)
        self.raise_()
        self.show()
        self.t.start(5200)


# ============================================================================ the window
class MainWindow(QMainWindow):
    route_changed = Signal(str)

    def __init__(self, api, data_dir=None):
        super().__init__()
        global _WINDOW
        _WINDOW = self
        self.api = api
        self.data_dir = data_dir
        self.prefs = self._load_prefs()
        self.state, self.update_info, self.maps, self.catalog = None, None, None, None
        self.soc = dict(sc2=dict(unread=0, requests=0), dota=dict(unread=0, requests=0))
        self.route, self.page = "", None
        self.back, self.fwd = [], []
        self.flow = None              # the match flow overlay (set by pages/play.py while a game starts)
        self.setWindowTitle(brand.NAME)
        self.setMinimumSize(980, 640)
        self.resize(1400, 900)
        icon = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "icon.ico")
        if os.path.exists(icon):
            self.setWindowIcon(QIcon(icon))

        root = QWidget()
        root.setObjectName("root")
        row = QHBoxLayout(root)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.rail = Rail(self)
        row.addWidget(self.rail)
        self.area = PageArea()
        row.addWidget(self.area, 1)
        self.side = QWidget()        # the friends bar (shared ladder), filled by pages/friendsbar.py
        self.side.hide()
        row.addWidget(self.side)
        self.setCentralWidget(root)
        self.toaster = Toast(root)
        api.error.connect(self.toast)

        QShortcut(QKeySequence("Alt+Left"), self, activated=self.go_back)
        QShortcut(QKeySequence("Alt+Right"), self, activated=self.go_forward)
        QShortcut(QKeySequence("F5"), self, activated=lambda: self.page and self.page.refresh())
        self.t_state = QTimer(self)
        self.t_state.timeout.connect(lambda: self.refresh_state() if not self.flow else None)
        self.t_state.start(30000)
        self.t_soc = QTimer(self)
        self.t_soc.timeout.connect(self.poll_social)
        self.t_soc.start(20000)
        QTimer.singleShot(4000, self.poll_social)
        self._slow = QTimer(self)
        self._slow.setSingleShot(True)
        self._slow.timeout.connect(lambda: self.toast("Catching up on what happened while the app was closed. One moment."))

    # -------------------------------------------------- prefs (window-only things, e.g. folded menu sections)
    def _prefs_file(self):
        return os.path.join(self.data_dir, "window.json") if self.data_dir else None

    def _load_prefs(self):
        try:
            with open(self._prefs_file(), encoding="utf-8") as f:
                return json.load(f) or {}
        except Exception:
            return {}

    def save_prefs(self):
        try:
            with open(self._prefs_file(), "w", encoding="utf-8") as f:
                json.dump(self.prefs, f)
        except Exception:
            pass

    # -------------------------------------------------- state
    def refresh_state(self, then=None):
        def ok(res):
            self.maps = self.maps or (res[0] or {}).get("maps")
            self.update_info = res[1]
            self.state = res[2]
            self.rail.draw()
            hooks.after_state(self)
            if then:
                then()
        def got_update(u):
            self.update_info = u
        # the update check needs the internet and may fail; it never holds up the page
        self.api.get("update", ok=got_update, fail=lambda e: None)
        calls = [("maps", None), ("state", None)]
        self.api.many(calls, ok=lambda res: ok([res[0], self.update_info, res[1]]),
                      fail=lambda e: (self.toast(e), then and then()) if then else self.toast(e))

    def poll_social(self):
        if self.route.split("/")[0] in ("dchat", "dfriends", "chat", "bfriends"):
            return
        for key, name in (("sc2", "sc2_social"), ("dota", "dota_social")):
            if key == "dota" and not (self.state or {}).get("dota"):
                continue

            def ok(v, key=key):
                self.soc[key]["unread"] = max(0, (v.get("unread") or 0) - len(v.get("incoming") or []))
                self.soc[key]["requests"] = len(v.get("incoming") or [])
                self.rail.draw()
            self.api.get(name, ok=ok, fail=lambda e: None)

    def set_social(self, key, view):
        """Chat pages call this with what they just loaded so the menu counts stay right."""
        self.soc[key]["unread"] = max(0, (view.get("unread") or 0) - len(view.get("incoming") or []))
        self.soc[key]["requests"] = len(view.get("incoming") or [])
        self.rail.draw()

    # -------------------------------------------------- routing
    def go(self, route, push=True):
        route = (route or "play").strip("/")
        if push and self.route and route != self.route:
            self.back.append(self.route)
            del self.back[:-60]
            self.fwd.clear()
        self.open(route)

    def go_back(self):
        if self.back:
            self.fwd.append(self.route)
            self.open(self.back.pop())

    def go_forward(self):
        if self.fwd:
            self.back.append(self.route)
            self.open(self.fwd.pop())

    def open(self, route):
        from .pages import resolve
        self.route = route
        name, _, arg = route.partition("/")
        cls = resolve(name)
        if self.page is not None:
            try:
                self.page.closing()
            except Exception:
                pass
        if cls is None:
            # like the old app: a route nobody knows opens Play (a page module that failed to load says so instead)
            from .pages import BROKEN, ROUTES
            if ROUTES.get("play") is not None and not BROKEN:
                self.route, name, arg = "play", "play", ""
                cls = ROUTES["play"]
            else:
                cls, arg = MissingPage, route
        self.page = cls(self, arg)
        self.area.show_page(self.page)
        self.rail.draw()
        self.route_changed.emit(route)
        self._slow.start(1800)

        def start():
            self._slow.stop() if False else None
            try:
                self.page.load()
            except Exception as e:
                import traceback
                traceback.print_exc()
                self.page.fail(f"Something went wrong: {e}")
        if self.state is None:
            self.refresh_state(then=start)
        else:
            start()
        QTimer.singleShot(0, self._watch_slow)

    def _watch_slow(self):
        """Stop the 'catching up' toast as soon as the page's first answers are in."""
        if self.api.pending() == 0:
            self._slow.stop()
        elif self._slow.isActive():
            QTimer.singleShot(150, self._watch_slow)

    def toast(self, text):
        self.toaster.show_text(text)

    def mousePressEvent(self, e):
        if e.button() == Qt.BackButton:
            self.go_back()
        elif e.button() == Qt.ForwardButton:
            self.go_forward()
        else:
            super().mousePressEvent(e)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.toaster.isVisible():
            self.toaster.show_text(self.toaster.text())

    def closeEvent(self, e):
        if self.page is not None:
            try:
                self.page.closing()
            except Exception:
                pass
        super().closeEvent(e)


class _Hooks:
    """Things other modules hang on the window without the shell importing them (onboarding, recaps, the friends bar)."""

    def __init__(self):
        self.state_hooks = []

    def after_state(self, win):
        for fn in list(self.state_hooks):
            try:
                fn(win)
            except Exception:
                import traceback
                traceback.print_exc()


hooks = _Hooks()
