"""The friends bar on the right of every page while you are on the shared ladder and registered (old drawFbar): who is
online and what they are doing, your friend code (click to copy), and a box to add a friend by code.
Lives in win.side, redrawn every time the app state is refreshed. Hidden when the window is under 1180 wide."""
from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from .. import widgets as W
from ..shell import hooks
from ..theme import C


class Row(QFrame):
    """One friend: dot and name, league and MMR, what they are doing. Click opens their profile."""

    def __init__(self, f, win):
        super().__init__()
        self.win, self.fid = win, f.get("id")
        self.setCursor(Qt.PointingHandCursor)
        self.setObjectName("fbrow")
        self.setStyleSheet(f"QFrame#fbrow {{ border-left: 3px solid transparent; }} QFrame#fbrow:hover {{ background: rgba(255,255,255,6); border-left-color: {C['violet']}; }}")
        self.setAttribute(Qt.WA_StyledBackground, True)
        col = QVBoxLayout(self)
        col.setContentsMargins(13, 9, 16, 9)
        col.setSpacing(1)
        game = f.get("state") == "playing"
        n = QHBoxLayout()
        n.setSpacing(7)
        n.addWidget(W.dot("game" if game else "on" if f.get("online") else ""))
        nm = W.label(f.get("name") or "", bold=True, wrap=False)
        n.addWidget(nm, 1)
        col.addLayout(n)
        lg = W.label(f"{f.get('league_name')} · {f.get('mmr')}" if f.get("ranked") else "Unranked", wrap=False,
                     color=W.league_color(f.get("league")))
        lg.setStyleSheet(lg.styleSheet() + "font-size:12px;")
        lg.setContentsMargins(15, 0, 0, 0)
        col.addWidget(lg)
        what = f"In a game vs {f.get('opp') or '?'}" if game else "Match found" if f.get("state") == "found" else "Online" if f.get("online") else "Offline"
        wl = W.label(what, wrap=False, color="red2" if game else "mute")
        wl.setStyleSheet(wl.styleSheet() + "font-size:12px;")
        wl.setContentsMargins(15, 0, 0, 0)
        col.addWidget(wl)
        if not f.get("online"):
            from PySide6.QtWidgets import QGraphicsOpacityEffect
            eff = QGraphicsOpacityEffect(self)
            eff.setOpacity(0.5)
            self.setGraphicsEffect(eff)

    def mousePressEvent(self, e):
        self.win.go(f"profile/{self.fid}")


class Bar(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setFixedWidth(248)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.head = QWidget()
        hl = QHBoxLayout(self.head)
        hl.setContentsMargins(16, 18, 16, 10)
        self.h_l = W.label("FRIENDS", bold=True, size=13, color="mute", wrap=False)
        self.h_r = W.label("", bold=True, size=13, color="mute", wrap=False)
        hl.addWidget(self.h_l)
        hl.addStretch(1)
        hl.addWidget(self.h_r)
        lay.addWidget(self.head)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.listw = QWidget()
        self.list = QVBoxLayout(self.listw)
        self.list.setContentsMargins(0, 0, 0, 0)
        self.list.setSpacing(0)
        self.scroll.setWidget(self.listw)
        lay.addWidget(self.scroll, 1)
        foot = QFrame()
        foot.setObjectName("fbfoot")
        foot.setStyleSheet(f"QFrame#fbfoot {{ border-top: 1px solid {C['line']}; }}")
        fl = QVBoxLayout(foot)
        fl.setContentsMargins(16, 12, 16, 16)
        fl.setSpacing(6)
        fl.addWidget(W.label("Your friend code", muted=True, wrap=False, size=12))
        self.code = QLabel("")
        self.code.setObjectName("fbmine")
        self.code.setCursor(Qt.PointingHandCursor)
        self.code.setToolTip("Click to copy")
        self.code.setStyleSheet(f"color:{C['violet2']}; font-size:18px; font-weight:700; letter-spacing:3px;")
        self.code.mousePressEvent = lambda e: self.copy()
        fl.addWidget(self.code)
        self.input = W.line_edit("Friend's code", max_len=8)
        self.input.setObjectName("fbcode")
        self.input.setStyleSheet("letter-spacing:2px; padding:6px 8px; font-size:13px;")
        self.input.textEdited.connect(lambda t: self.input.setText(t.upper()) if t != t.upper() else None)
        self.input.returnPressed.connect(self.add)
        fl.addWidget(self.input)
        self.addb = W.Button("Add friend", self.add)
        self.addb.setObjectName("fbadd")
        fl.addWidget(self.addb)
        lay.addWidget(foot)
        self.nf = dict(friends=[], code=None)

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(C["night"]))
        p.setPen(QColor(C["line"]))
        p.drawLine(0, 0, 0, self.height())

    def refresh(self):
        def ok(nf):
            self.nf = nf or dict(friends=[], code=None)
            self.draw()
        self.win.api.get("net_friends", ok=ok, fail=lambda e: (self.nf.update(friends=[], code=None), self.draw()))

    def draw(self):
        nf = self.nf
        fr = nf.get("friends") or []
        self.h_r.setText(f"{sum(1 for f in fr if f.get('online'))} online")
        while self.list.count():
            it = self.list.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        if fr:
            for f in fr:
                self.list.addWidget(Row(f, self.win))
        else:
            e = W.label("Nobody yet. Swap friend codes to see each other here.", muted=True, small=True)
            e.setContentsMargins(16, 10, 16, 10)
            self.list.addWidget(e)
        self.list.addStretch(1)
        self.code.setText(nf.get("code") or "")

    def copy(self):
        code = self.nf.get("code") or ""
        try:
            QApplication.clipboard().setText(code)
            self.win.toast("Code copied.")
        except Exception:
            self.win.toast("Your code is " + code)

    def add(self):
        code = self.input.text().strip()
        if not code:
            return

        def ok(nf):
            self.input.setText("")
            self.win.toast("Friend added.")
            self.nf = nf or self.nf
            self.refresh()

        def fail(e):
            self.win.toast(e)
            self.refresh()
        self.win.api.post("net_friend", dict(code=code), ok=ok, fail=fail)


class _Width(QObject):
    def __init__(self, win):
        super().__init__(win)
        self.win = win

    def eventFilter(self, obj, e):
        if e.type() == QEvent.Resize:
            _show(self.win)
        return False


def _on(win):
    sh = (win.state or {}).get("shared") or {}
    return bool(sh.get("on") and sh.get("registered"))


def _show(win):
    bar = getattr(win, "_fbar", None)
    if bar is None:
        return
    win.side.setVisible(_on(win) and win.width() >= 1180)


def _after_state(win):
    if getattr(win, "_fbar", None) is None:
        if not _on(win):
            return
        win._fbar = Bar(win)
        lay = win.side.layout() or QVBoxLayout(win.side)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(win._fbar)
        win.side.setFixedWidth(248)
        win.installEventFilter(_Width(win))
    _show(win)
    if _on(win):
        win._fbar.refresh()


hooks.state_hooks.append(_after_state)
