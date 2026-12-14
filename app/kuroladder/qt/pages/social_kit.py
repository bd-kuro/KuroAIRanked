"""Small pieces the social lane's pages share (chat, friends, tournaments, orgs, scene, clans, dev tools).

Not a page: it registers no route. Kept here (not in widgets.py) so other lanes' merges stay clean.

- ask(parent, text) / ask_text(parent, text): the old confirm() / prompt(), as dark Qt dialogs.
- rich(html, page): a QLabel of rich text whose links are routes (href="profile/5" -> page.go("profile/5")).
- a(text, route, color, bold): an escaped link for rich(); b(text): escaped bold.
- Rows: rows of cells lined up in columns, a line under each, where buttons stay clickable (the old <table> with buttons).
- FeedItem: one line of a feed (.feed .it): text on the left, a time on the right, a line under it.
- state_dot(state): the online dot of the chat pages (online / in a game / in your party / offline).
- queue(page, mode, opts): start a game the way the old queue() did (the Play lane's match flow when it is there)."""
from datetime import datetime

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (QGridLayout, QHBoxLayout, QInputDialog, QLabel, QLayout, QMessageBox, QSizePolicy,
                               QWidget)

from .. import widgets as W
from ..theme import C

esc = W.esc


# ============================================================================ dialogs
def ask(parent, text, title="Are you sure?"):
    """The old confirm(): Yes / No. Returns True for Yes."""
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setTextFormat(Qt.PlainText)
    box.setText(str(text))
    box.setIcon(QMessageBox.NoIcon)
    box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
    box.setDefaultButton(QMessageBox.No)
    box.setStyleSheet(f"QMessageBox {{ background: {C['night']}; }} QLabel {{ color: {C['text']}; min-width: 320px; }}")
    return box.exec() == QMessageBox.Yes


def ask_text(parent, text, title=""):
    """The old prompt(): returns the text typed, or None when cancelled."""
    v, ok = QInputDialog.getText(parent, title or " ", str(text))
    return v if ok else None


# ============================================================================ rich text with route links
def a(text, route, color=None, bold=True):
    """A link for rich(): clicking it opens the route. Text is escaped."""
    col = C.get(color, color) if color else C["text"]
    t = esc(text)
    if bold:
        t = f"<b>{t}</b>"
    return f'<a href="{esc(route)}" style="color:{col}; text-decoration:none;">{t}</a>'


def b(text, color=None):
    return f'<b style="color:{C.get(color, color)}">{esc(text)}</b>' if color else f"<b>{esc(text)}</b>"


def span(text, color=None, small=False, bold=False):
    st = ""
    if color:
        st += f"color:{C.get(color, color)};"
    if small:
        st += "font-size:13px;"
    if bold:
        st += "font-weight:700;"
    return f'<span style="{st}">{esc(text)}</span>'


def rich(html, page=None, muted=False, small=False, wrap=True, on_link=None):
    """A rich-text label. Every value in html must already be escaped (use a(), b(), span(), esc())."""
    l = QLabel()
    l.setTextFormat(Qt.RichText)
    l.setText(html)
    l.setWordWrap(wrap)
    if muted:
        l.setProperty("muted", True)
    if small:
        l.setProperty("small", True)
    l.setOpenExternalLinks(False)
    if on_link is not None:
        l.linkActivated.connect(on_link)
    elif page is not None:
        l.linkActivated.connect(lambda href: page.go(href))
    return l


def time_str(ts):
    """Hour and minute, like toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'})."""
    return datetime.fromtimestamp(ts or 0).strftime("%I:%M %p")


def date_long(ts, fmt="%A, %B %-d"):
    return datetime.fromtimestamp(ts or 0).strftime(fmt)


# ============================================================================ the online dot
def state_dot(state):
    d = W.dot("game" if state == "game" else "" if state == "offline" else "on")
    d.setToolTip("In a game" if state == "game" else "In your party" if state == "party" else "Online" if state == "online" else "Offline")
    return d


def dot_html(state):
    col = C["red2"] if state in ("game", "playing") else C["dim"] if state in ("offline", "", None) else C["win"]
    return f'<span style="color:{col}">●</span>&nbsp;'


# ============================================================================ rows with live buttons
class Rows(QWidget):
    """Rows of cells lined up in columns, a thin line under each row; buttons inside keep working.

        t = Rows(["", "", "r"], stretch=1)     # one align per column ('', 'r', 'c'); stretch: the column that takes the room
        t.add([name_widget, "Archon 2", hbox(accept, decline)], me=False, on_click=None)

    Cells: str, (text, colour), a QWidget or a layout. head=[...] adds a header row."""

    def __init__(self, aligns, stretch=None, head=None, pad=8, hspace=14):
        super().__init__()
        self.aligns = list(aligns)
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(hspace)
        self.grid.setVerticalSpacing(0)
        self.pad = pad
        self.n = 0
        self.me, self.zone, self.clicks = set(), {}, {}
        self.head = bool(head)
        if stretch is not None:
            for s in (stretch if isinstance(stretch, (list, tuple)) else [stretch]):
                self.grid.setColumnStretch(s, 1)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        if head:
            cells = []
            for t in head:
                l = W.label(t, bold=True, small=True, color="mute", wrap=False)
                cells.append(l)
            self.add(cells, _pad=(6, 6))

    def _cell(self, c, al):
        if isinstance(c, QLayout):
            w = QWidget()
            w.setLayout(c)
            return w
        if isinstance(c, QWidget):
            return c
        color = None
        if isinstance(c, tuple):
            c, color = c
        l = W.label("" if c is None else str(c), wrap=False)
        if color:
            l.setStyleSheet(f"color:{C.get(color, color)};")
        return l

    def add(self, cells, me=False, on_click=None, zone=None, _pad=None):
        r = self.n
        top, bot = _pad or (self.pad, self.pad)
        for i, c in enumerate(cells):
            al = self.aligns[i] if i < len(self.aligns) else ""
            w = self._cell(c, al)
            holder = QWidget()
            lay = QHBoxLayout(holder)
            lay.setContentsMargins(10 if i == 0 else 0, top, 10 if i == len(cells) - 1 else 0, bot)
            lay.setSpacing(6)
            if al in ("r", "c"):
                lay.addStretch(1)
            lay.addWidget(w)
            if al in ("", "c"):
                lay.addStretch(1)
            if on_click is not None and not isinstance(w, (W.Button,)):
                holder.setCursor(Qt.PointingHandCursor)
            self.grid.addWidget(holder, r, i)
        if me:
            self.me.add(r)
        if zone:
            self.zone[r] = zone
        if on_click is not None:
            self.clicks[r] = on_click
        self.n += 1
        return r

    def _row_rect(self, r):
        rect = QRect()
        for c in range(self.grid.columnCount()):
            it = self.grid.itemAtPosition(r, c)
            if it is not None and it.widget() is not None:
                rect = rect.united(it.widget().geometry())
        return QRect(0, rect.top(), self.width(), rect.height())

    def paintEvent(self, e):
        p = QPainter(self)
        for r in range(self.n):
            rc = self._row_rect(r)
            if r in self.me:
                g = QLinearGradient(0, 0, max(400, self.width()), 0)
                g.setColorAt(0, QColor(224, 25, 62, 52))
                g.setColorAt(1, QColor(138, 92, 246, 20))
                p.fillRect(rc, QBrush(g))
                p.fillRect(QRect(0, rc.top(), 3, rc.height()), QColor(C["red2"]))
            if r in self.zone:
                p.fillRect(QRect(0, rc.top(), 4, rc.height()), QColor(C["win"] if self.zone[r] == "up" else C["loss"]))
            p.setPen(QPen(QColor(C["line2"] if (self.head and r == 0) else C["line"]), 1))
            if r < self.n - 1 or (self.head and r == 0):
                p.drawLine(0, rc.bottom(), self.width(), rc.bottom())

    def mouseReleaseEvent(self, e):
        y = e.position().toPoint().y()
        for r, fn in self.clicks.items():
            rc = self._row_rect(r)
            if rc.top() <= y <= rc.bottom():
                fn()
                return
        super().mouseReleaseEvent(e)


# ============================================================================ feed lines
class FeedItem(QWidget):
    """One line of a feed: left part (a widget or rich html), the time on the right in dim, a line under it."""

    def __init__(self, left, right_text="", page=None, mine=False, last=False):
        super().__init__()
        self.mine, self.last = mine, last
        row = QHBoxLayout(self)
        row.setContentsMargins(10 if mine else 0, 8, 0, 8)
        row.setSpacing(8)
        if isinstance(left, str):
            left = rich(left, page)
        row.addWidget(left, 1)
        if right_text:
            t = W.label(right_text, wrap=False, dim=True)
            t.setStyleSheet(f"color:{C['dim']}; font-size:12.5px;")
            row.addWidget(t, 0, Qt.AlignRight | Qt.AlignVCenter)

    def paintEvent(self, e):
        p = QPainter(self)
        if self.mine:
            p.fillRect(QRect(0, 4, 2, self.height() - 8), QColor(C["red2"]))
        if not self.last:
            p.setPen(QPen(QColor(C["line"]), 1))
            p.drawLine(0, self.height() - 1, self.width(), self.height() - 1)


# ============================================================================ starting a game
def queue(page, mode, opts=None):
    """The old queue(mode, opts): ask the engine for a game and show the match flow. The Play lane hangs its flow on
    shell.hooks.queue(win, mode, opts); without it the game is still queued and the Play page shows it."""
    from ..shell import hooks
    fn = getattr(hooks, "queue", None)
    if callable(fn):
        fn(page.win, mode, opts or {})
        return
    race = ((page.state.get("player") or {}).get("race"))
    page.post("queue", dict(mode=mode, race=race, opts=opts or {}), ok=lambda r: page.go("play"))


# ============================================================================ small things
def count_badge(n):
    """'Friends [6]': the red bordered number next to a button's text."""
    return W.badge(str(n), "red")


def button_with_count(text, n, on_click, kind=""):
    btn = W.Button(f"{text}  {n}" if n else text, on_click, kind=kind)
    return btn


def zone_cell(text, zone):
    """First cell of a standings row in the up or drop zone (the old inset bar)."""
    l = W.label(str(text), wrap=False)
    if zone:
        l.setStyleSheet(f"border-left:4px solid {C['win'] if zone == 'up' else C['loss']}; padding-left:8px;")
    return l


def banner(text, kind="alert", buttons=(), rich=False):
    """A banner whose text keeps to one line when it fits, and wraps (instead of widening the page past the window)
    when it does not: flow.banner. (A fixed minimum width here pushed the Friends page past a 980 px window.)"""
    from ..flow import banner as line_banner
    return line_banner(text, kind=kind, buttons=buttons, rich=rich)


def _strip(html):
    import re
    import html as h
    return h.unescape(re.sub(r"<[^>]+>", "", html))


def name_row(html, badges=(), page=None, sub_html=None):
    """A rich name followed by bordered badges (W.badge: rich text cannot draw borders), and an optional line under it."""
    w = QWidget()
    row = QHBoxLayout()
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(6)
    row.addWidget(rich(html, page, wrap=False))
    for t, col in badges:
        if t:
            row.addWidget(W.badge(t, col))
    row.addStretch(1)
    if sub_html is None:
        w.setLayout(row)
        return w
    from PySide6.QtWidgets import QVBoxLayout
    col = QVBoxLayout(w)
    col.setContentsMargins(0, 0, 0, 0)
    col.setSpacing(1)
    col.addLayout(row)
    col.addWidget(rich(sub_html, page, wrap=False))
    return w


class HScroll(QWidget):
    """Holds a wide table: it scrolls sideways when the window is too narrow (old overflow-x: auto)."""

    def __init__(self, inner):
        super().__init__()
        from PySide6.QtWidgets import QFrame, QScrollArea, QVBoxLayout
        self.inner = inner
        self.sa = QScrollArea()
        self.sa.setWidgetResizable(True)
        self.sa.setFrameShape(QFrame.NoFrame)
        self.sa.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.sa.setWidget(inner)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.sa)
        self.sa.setMinimumWidth(50)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def showEvent(self, e):
        super().showEvent(e)
        self._fit()

    def _fit(self):
        need = self.inner.minimumSizeHint().width()
        h = self.inner.sizeHint().height() + (12 if need > self.width() else 0)
        if self.sa.height() != h:
            self.sa.setFixedHeight(h)
            self.setFixedHeight(h)
