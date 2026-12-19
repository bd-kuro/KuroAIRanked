"""The building blocks every page is made of: panels, headings, buttons, tabs, tiles, tables, chips, charts and art.

Pages only use these (plus plain Qt layouts), so the whole app keeps one look. Art (league emblems, trophies, the
pro mark, the name-tile pictures) is the same vector art as before, drawn with QtSvg."""
import math
import os
import time
from datetime import datetime

from PySide6.QtCore import QByteArray, QPointF, QRectF, QSize, Qt, Signal, QTimer, QPoint, QRect
from PySide6.QtGui import (QBrush, QColor, QFontMetrics, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
                           QPolygonF, QImage)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QAbstractItemView, QStyledItemDelegate, QCheckBox, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
                               QLayout, QLineEdit, QPushButton, QSizePolicy, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget, QWidgetItem, QStyle, QStyleOptionButton, QComboBox)

from . import theme
from .theme import C, LEAGUE, MEDAL, RACE, font

LNAME = dict(grandmaster="Grandmaster", masters="Masters", diamond="Diamond", platinum="Platinum", gold="Gold",
             silver="Silver", bronze="Bronze", unranked="Unranked")
RNAME = dict(NA="Americas", EU="Europe", KR="Korea", CN="China")


# ============================================================================ text helpers (same as the old app)
def fmt_dur(s):
    s = max(0, round(s or 0))
    return f"{s // 60}:{s % 60:02d}"


def fmt_num(n):
    return "–" if n is None else f"{round(n):,}"


def ago(ts):
    if not ts:
        return ""
    d = time.time() - ts
    if d < 60:
        return "just now"
    if d < 3600:
        return f"{int(d // 60)} min ago"
    if d < 86400:
        return f"{int(d // 3600)} h ago"
    if d < 86400 * 14:
        return f"{int(d // 86400)} d ago"
    return datetime.fromtimestamp(ts).strftime("%b %d, %Y")


def strftime(ts, fmt):
    """datetime.strftime that also understands %-d, %-I, %-m and %-H (no leading zero) on Windows, whose strftime
    refuses them (ValueError: Invalid format string). ts: a timestamp or a datetime."""
    dt = ts if isinstance(ts, datetime) else datetime.fromtimestamp(ts or 0)
    for k, v in (("%-d", str(dt.day)), ("%-I", str(int(dt.strftime("%I")))), ("%-m", str(dt.month)), ("%-H", str(dt.hour))):
        fmt = fmt.replace(k, v)
    return dt.strftime(fmt)


def date_str(ts):
    return datetime.fromtimestamp(ts or 0).strftime("%b %d, %H:%M")


def cap(s):
    return (s[0].upper() + s[1:]) if s else ""


def signed(n):
    n = round(n or 0)
    return f"+{n}" if n > 0 else str(n)


def pct(w, l):
    return f"{round(100 * w / (w + l))}%" if (w or 0) + (l or 0) else "–"


def esc(s):
    return (str("" if s is None else s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def color_span(text, color, bold=False):
    """Rich-text piece for a QLabel. Text is escaped; never pass raw HTML from the engine."""
    w = "font-weight:700;" if bold else ""
    return f'<span style="color:{color};{w}">{esc(text)}</span>'


def league_color(key):
    return LEAGUE.get(str(key or "unranked").lower(), LEAGUE["unranked"])


def league_key(label):
    t = str(label or "")
    return "grandmaster" if t.startswith("(GM)") or t == "Grandmaster" else (t.split(" ")[0].lower() or "unranked")


def league_html(r):
    """'Diamond 2' in its colour; a Grandmaster under the Masters line shows as '(GM) Diamond 1'."""
    sub = r.get("sub")
    ln = str(r.get("league_name") or "")
    if not sub and ln.startswith("(GM) "):
        sub = ln[5:]
    if sub:
        return color_span("(GM)", LEAGUE["grandmaster"]) + " " + color_span(sub, league_color(str(sub).split(" ")[0]))
    lg = r.get("league") or "unranked"
    return color_span(LNAME.get(lg, cap(lg)) + (f" {r['tier']}" if r.get("tier") else ""), league_color(lg))


def name_html(r):
    """Clan tag, name and the pro mark, as rich text."""
    out = ""
    if r.get("clan"):
        out += color_span(f"<{r['clan']}>", C["dim"], bold=True) + " "
    out += esc(r.get("name"))
    if r.get("pro"):
        out += " " + color_span("★", "#f3cd62")
    return out


def medal_color(key):
    return MEDAL.get(key or "uncalibrated", C["mute"])


# ============================================================================ text widgets
def label(text="", *, muted=False, dim=False, small=False, color=None, bold=False, size=None, wrap=True, rich=False,
          display=False, align=None, selectable=False):
    l = QLabel()
    l.setTextFormat(Qt.RichText if rich else Qt.PlainText)
    l.setText(str(text))
    l.setWordWrap(wrap)
    if muted:
        l.setProperty("muted", True)
    if dim:
        l.setProperty("dim", True)
    if small:
        l.setProperty("small", True)
    if display or size or bold:
        l.setFont(font(size or (22 if display else 15), 700 if bold else 500, display=display))
    if color:
        l.setStyleSheet(f"color:{C.get(color, color)};")
    if align:
        l.setAlignment(align)
    if selectable:
        l.setTextInteractionFlags(Qt.TextSelectableByMouse)
    if rich:
        l.setOpenExternalLinks(False)
    return l


def h1(text):
    l = label(text, display=True, size=34, wrap=True)
    l.setContentsMargins(0, 0, 0, 2)
    return l


def h2(text, extra=None):
    """Panel heading. extra: a small muted word after it (e.g. 'Zerg')."""
    if extra:
        l = QLabel()
        l.setTextFormat(Qt.RichText)
        l.setText(f'<span style="font-family:\'{theme.DISPLAY}\';font-size:19px;">{esc(text)}</span>'
                  f'<span style="font-family:\'{theme.DISPLAY}\';font-size:13px;color:{C["mute"]};"> {esc(extra)}</span>')
        return l
    return label(text, display=True, size=19, wrap=True)


def h3(text):
    return label(text, bold=True, size=14, color="mute")


def sub(text, rich=False):
    l = label(text, muted=True, rich=rich)
    l.setContentsMargins(0, 0, 0, 14)
    return l


def empty(text):
    l = label(text, muted=True, align=Qt.AlignCenter)
    l.setContentsMargins(10, 28, 10, 28)
    return l


# ============================================================================ panels
def _cut_path(r, cut):
    p = QPainterPath()
    p.moveTo(r.left() + cut, r.top())
    p.lineTo(r.right(), r.top())
    p.lineTo(r.right(), r.bottom() - cut)
    p.lineTo(r.right() - cut, r.bottom())
    p.lineTo(r.left(), r.bottom())
    p.lineTo(r.left(), r.top() + cut)
    p.closeSubpath()
    return p


class Panel(QFrame):
    """A card. kind: '' | 'red' | 'violet' | 'tile' (smaller, darker) | 'flat' (no border). cut=True clips the corners."""

    def __init__(self, title=None, kind="", cut=False, pad=None, spacing=10, extra=None):
        super().__init__()
        self.kind, self.cut = kind, cut
        self.setAttribute(Qt.WA_StyledBackground, False)
        lay = QVBoxLayout(self)
        p = pad if pad is not None else ((14, 12, 14, 12) if kind == "tile" else (22, 20, 22, 20))
        lay.setContentsMargins(*p)
        lay.setSpacing(spacing)
        self.body = lay
        if title:
            lay.addWidget(h2(title, extra))
            lay.addSpacing(4)

    def add(self, w, stretch=0):
        if isinstance(w, QLayout):
            self.body.addLayout(w, stretch)
        else:
            self.body.addWidget(w, stretch)
        return w

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = _cut_path(r, 14) if self.cut else None
        if self.kind == "red":
            g = QLinearGradient(r.topLeft(), r.bottomRight())
            g.setColorAt(0, QColor("#1d0a12"))
            g.setColorAt(0.55, QColor(C["panel"]))
            bg, border = QBrush(g), QColor(C["blood"])
        elif self.kind == "violet":
            bg, border = QBrush(QColor("#140f22")), QColor(C["violet"])
        elif self.kind == "alert":
            bg, border = QBrush(QColor("#1a0910")), QColor(C["red"])
        elif self.kind == "tile":
            bg, border = QBrush(QColor(C["night"])), QColor(C["line"])
        elif self.kind == "flat":
            bg, border = QBrush(Qt.NoBrush), None
        else:
            bg, border = QBrush(QColor(C["panel"])), QColor(C["line"])
        p.setBrush(bg)
        p.setPen(QPen(border, 1) if border else Qt.NoPen)
        if path is not None:
            p.drawPath(path)
        else:
            p.drawRect(r)


class Banner(Panel):
    """A one-line notice with buttons: kind 'alert' (red border), 'violet' or ''."""

    def __init__(self, text, kind="alert", buttons=(), rich=False):
        super().__init__(kind=kind, pad=(16, 12, 16, 12))
        row = QHBoxLayout()
        row.setSpacing(14)
        self.text = label(text, rich=rich)
        row.addWidget(self.text, 0)
        for b in buttons:
            row.addWidget(b)
        row.addStretch(1)
        self.body.addLayout(row)


# ============================================================================ buttons
class Button(QPushButton):
    """A button with the app's cut corners. kind: '' | 'red' | 'ghost' | 'big' (the huge Find match button)."""

    def __init__(self, text, on_click=None, kind="", tip=None):
        super().__init__(text)
        self.kind = kind
        self.setCursor(Qt.PointingHandCursor)
        f = font(26, display=True) if kind == "big" else font(15, 700)
        self.setFont(f)
        if on_click:
            self.clicked.connect(lambda *_: on_click())
        if tip:
            self.setToolTip(tip)
        self.setAttribute(Qt.WA_Hover, True)

    def sizeHint(self):
        fm = QFontMetrics(self.font())
        w = fm.horizontalAdvance(self.text())
        if self.kind == "big":
            return QSize(w + 92, fm.height() + 44)
        return QSize(w + 38, fm.height() + 18)

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        hover = self.underMouse() and self.isEnabled()
        if self.kind == "big":
            path = QPainterPath()
            s = 22
            path.addPolygon(QPolygonF([QPointF(r.left() + s, r.top()), QPointF(r.right(), r.top()),
                                       QPointF(r.right() - s, r.bottom()), QPointF(r.left(), r.bottom())]))
            path.closeSubpath()
            bg, border, fg = QColor(C["red2"] if hover else C["red"]), QColor(C["red2"]), QColor("#fff")
        else:
            path = _cut_path(r, 8)
            if self.kind == "red":
                bg, border, fg = QColor(C["red2"] if hover else C["red"]), QColor(C["red2"]), QColor("#fff")
            elif self.kind == "ghost":
                bg, border, fg = QColor("#231d31") if hover else QColor(0, 0, 0, 0), QColor(C["violet2"] if hover else C["line2"]), QColor(C["text"])
            else:
                bg, border, fg = QColor("#231d31" if hover else C["panel2"]), QColor(C["violet2"] if hover else C["line2"]), QColor(C["text"])
        if not self.isEnabled():
            p.setOpacity(0.45)
        p.setBrush(bg)
        p.setPen(QPen(border, 1))
        p.drawPath(path)
        if self.hasFocus() and self.isEnabled():
            p.setPen(QPen(QColor(C["violet2"]), 1.5))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
        p.setPen(fg)
        p.setFont(self.font())
        p.drawText(self.rect().adjusted(-4 if self.kind == "big" else 0, 0, 0, 0), Qt.AlignCenter, self.text())

    def enterEvent(self, e):
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.update()
        super().leaveEvent(e)


def link_button(text, on_click, color=None):
    b = QPushButton(text)
    b.setProperty("kind", "link")
    b.setCursor(Qt.PointingHandCursor)
    if color:
        b.setStyleSheet(f"color:{C.get(color, color)};")
    b.clicked.connect(lambda *_: on_click())
    return b


def _restyle(w):
    w.style().unpolish(w)
    w.style().polish(w)
    w.update()


class Seg(QFrame):
    """A segmented choice: [ Ranked | Unranked ]. options: [(value, label)] or [label]. Emits changed(value)."""
    changed = Signal(object)

    def __init__(self, options, current=None, on_change=None, kind="seg"):
        super().__init__()
        self.setObjectName("seg")
        if kind == "seg":
            self.setStyleSheet(f"QFrame#seg {{ border: 1px solid {C['line2']}; background: transparent; }}")
        if kind == "tab":
            row = FlowLayout(self, 4)       # old .tabs: flex-wrap, so a long row of tabs wraps instead of widening the page
        else:
            row = QHBoxLayout(self)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(0)
        self.buttons = {}
        self.value = current
        for o in options:
            v, t = (o if isinstance(o, (tuple, list)) else (o, o))[:2]
            b = QPushButton(str(t))
            b.setProperty("kind", kind)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda *_, v=v: self.set(v, emit=True))
            row.addWidget(b)
            self.buttons[v] = b
        self.set(current)
        if on_change:
            self.changed.connect(on_change)

    def set(self, v, emit=False):
        self.value = v
        for k, b in self.buttons.items():
            b.setProperty("on", k == v)
            _restyle(b)
        if emit:
            self.changed.emit(v)


def tabs(options, current=None, on_change=None):
    """Underlined tabs (league filter, Learn sections). Same API as Seg."""
    return Seg(options, current, on_change, kind="tab")


class Switch(QCheckBox):
    """The settings switch: a dark track that turns red, with a square knob that slides right when on."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(42, 22)
        self.setCursor(Qt.PointingHandCursor)

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, e):
        p = QPainter(self)
        on = self.isChecked()
        p.fillRect(self.rect(), QColor(C["red"] if on else C["line2"]))
        x = 23 if on else 3
        p.fillRect(QRect(x, 3, 16, 16), QColor("#fff" if on else C["mute"]))
        if self.hasFocus():
            p.setPen(QPen(QColor(C["violet2"]), 1))
            p.drawRect(self.rect().adjusted(0, 0, -1, -1))


class Toggle(QWidget):
    """A switch with a bold title and a muted explanation, like the old settings rows."""
    toggled = Signal(bool)

    def __init__(self, title, text="", checked=False, on_change=None):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 10, 0, 10)
        row.setSpacing(12)
        self.box = Switch()
        self.box.setChecked(bool(checked))
        row.addWidget(self.box, 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(label(title, bold=True))
        if text:
            col.addWidget(label(text, muted=True, small=True))
        row.addLayout(col, 1)
        self.box.toggled.connect(self.toggled.emit)
        if on_change:
            self.toggled.connect(on_change)

    def mousePressEvent(self, e):
        self.box.toggle()

    def isChecked(self):
        return self.box.isChecked()


def line_edit(placeholder="", text="", max_len=None, on_enter=None, width=None):
    e = QLineEdit()
    e.setPlaceholderText(placeholder)
    e.setText(text or "")
    if max_len:
        e.setMaxLength(max_len)
    if on_enter:
        e.returnPressed.connect(on_enter)
    if width:
        e.setFixedWidth(width)
    return e


def combo(options, current=None, on_change=None, width=None):
    """options: [(value, label)]. on_change(value)."""
    c = QComboBox()
    c.setCursor(Qt.PointingHandCursor)
    for v, t in options:
        c.addItem(str(t), v)
    if current is not None:
        i = c.findData(current)
        if i >= 0:
            c.setCurrentIndex(i)
    if on_change:
        c.currentIndexChanged.connect(lambda i: on_change(c.itemData(i)))
    if width:
        c.setFixedWidth(width)
    return c


def field(title, w):
    """A labelled form field."""
    box = QWidget()
    col = QVBoxLayout(box)
    col.setContentsMargins(0, 0, 0, 10)
    col.setSpacing(6)
    col.addWidget(label(title, bold=True, small=True, color="mute"))
    col.addWidget(w)
    return box


# ============================================================================ layout helpers
def hbox(*items, spacing=12, margins=(0, 0, 0, 0), align=None):
    """A row. Items: widgets, layouts, ints (spacing), None (stretch), or (widget, stretch)."""
    return _box(QHBoxLayout(), items, spacing, margins, align)


def vbox(*items, spacing=10, margins=(0, 0, 0, 0)):
    return _box(QVBoxLayout(), items, spacing, margins, None)


def _box(layout, items, spacing, margins, align):
    layout.setSpacing(spacing)
    layout.setContentsMargins(*margins)
    for item in items:
        if item is None:
            layout.addStretch(1)
        elif isinstance(item, int):
            layout.addSpacing(item)
        elif isinstance(item, tuple):
            add = layout.addLayout if isinstance(item[0], QLayout) else layout.addWidget
            add(item[0], item[1])
        elif isinstance(item, QLayout):
            layout.addLayout(item)
        elif align is not None:
            layout.addWidget(item, 0, align)
        else:
            layout.addWidget(item)
    return layout


def wrap(layout):
    w = QWidget()
    w.setLayout(layout)
    return w


class Columns(QWidget):
    """Side-by-side columns that stack when the window is narrow (like the old .g2 / .g2e / .g3 grids).
    ratios: e.g. (1.45, 1) or (1, 1, 1). Each column is a QVBoxLayout: cols[i].addWidget(...)."""

    def __init__(self, ratios=(1.45, 1), spacing=20, breakpoint=1000):
        super().__init__()
        self.ratios, self.breakpoint = ratios, breakpoint
        self.grid = QGridLayout(self)
        self.grid.setSizeConstraint(QLayout.SetNoConstraint)      # minimumSizeHint below decides, not the wide layout
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(spacing)
        self.grid.setVerticalSpacing(spacing)
        self.cols = []
        self._holders = []
        for _ in ratios:
            h = QWidget()
            lay = QVBoxLayout(h)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(spacing)
            self.cols.append(lay)
            self._holders.append(h)
        self._wide = None
        self._place(True)

    def finish(self):
        for c in self.cols:
            c.addStretch(1)
        return self

    def _place(self, wide):
        if wide == self._wide:
            return
        self._wide = wide
        for h in self._holders:
            self.grid.removeWidget(h)
        for i in range(max(len(self.ratios), 4)):
            self.grid.setColumnStretch(i, 0)
            self.grid.setRowStretch(i, 0)
        for i, h in enumerate(self._holders):
            if wide:
                self.grid.addWidget(h, 0, i, Qt.AlignTop)
                self.grid.setColumnStretch(i, int(self.ratios[i] * 100))
            else:
                self.grid.addWidget(h, i, 0)
        if not wide:
            self.grid.setColumnStretch(0, 1)

    def _col_min(self):
        return [h.minimumSizeHint().width() if h.layout() is None else h.layout().minimumSize().width() for h in self._holders]

    def minimumSizeHint(self):
        # stacked, the columns only need the widest one: so the page can always get narrow enough to stack them
        mins = self._col_min()
        return QSize(max(mins) if mins else 0, super().minimumSizeHint().height())

    def resizeEvent(self, e):
        mins = self._col_min()
        wide_min = sum(mins) + self.grid.horizontalSpacing() * max(0, len(mins) - 1)
        self._place(e.size().width() >= max(self.breakpoint, wide_min))
        super().resizeEvent(e)


class FlowLayout(QLayout):
    """Lays widgets left to right and wraps (chips, tiles, trophy shelves)."""

    def __init__(self, parent=None, spacing=8):
        super().__init__(parent)
        self._items = []
        self._sp = spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return self._do(QRect(0, 0, w, 0), True)

    def setGeometry(self, r):
        super().setGeometry(r)
        self._do(r, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        s = QSize()
        for it in self._items:
            s = s.expandedTo(it.minimumSize())
        return s

    def _do(self, r, test):
        x, y, line = r.x(), r.y(), 0
        for it in self._items:
            hint = it.sizeHint()
            nx = x + hint.width() + self._sp
            if nx - self._sp > r.right() + 1 and line > 0:
                x, y = r.x(), y + line + self._sp
                nx, line = x + hint.width() + self._sp, 0
            if not test:
                it.setGeometry(QRect(QPoint(x, y), hint))
            x, line = nx, max(line, hint.height())
        return y + line - r.y()


def flow(widgets=(), spacing=8):
    w = QWidget()
    fl = FlowLayout(w, spacing)
    for x in widgets:
        fl.addWidget(x)
    w.flow = fl
    return w


# ============================================================================ tiles, chips, bars
class Tile(Panel):
    def __init__(self, value, key, color=None, tip=None):
        super().__init__(kind="tile", spacing=2)
        self.setMinimumWidth(120)
        v = label(value, display=True, size=22, color=color, wrap=False)
        self.add(v)
        self.add(label(key, bold=True, small=True, color="mute"))
        if tip:
            self.setToolTip(tip)


class _Tiles(QWidget):
    """The tiles grid: as many equal columns as fit, wrapping onto more rows when the window is narrow."""

    def __init__(self, items, min_w, spacing):
        super().__init__()
        self.min_w, self.spacing = min_w, spacing
        self.g = QGridLayout(self)
        self.g.setContentsMargins(0, 0, 0, 0)
        self.g.setSpacing(spacing)
        self.ws = [Tile(*it) for it in items]
        self.n = None
        self._place(900)

    def _place(self, width):
        n = max(1, min(len(self.ws), (width + self.spacing) // (self.min_w + self.spacing)))
        if n == self.n:
            return
        self.n = n
        for t in self.ws:
            self.g.removeWidget(t)
        for c in range(self.g.columnCount()):
            self.g.setColumnStretch(c, 0)
        for i, t in enumerate(self.ws):
            self.g.addWidget(t, i // n, i % n)
        for c in range(n):
            self.g.setColumnStretch(c, 1)
        self.updateGeometry()

    def minimumSizeHint(self):
        # one tile wide: the grid re-flows on resize, so it never holds the page wider than the window
        s = super().minimumSizeHint()
        return QSize(min(s.width(), self.min_w), s.height())

    def resizeEvent(self, e):
        self._place(e.size().width())
        super().resizeEvent(e)


def tiles(items, min_w=130, spacing=12):
    """items: [(value, key)] or [(value, key, color)]. Equal-width grid that wraps."""
    w = _Tiles(items, min_w, spacing)
    return w


class Chip(QLabel):
    """A small skewed box with one letter (races) or a short tag (regions, badges)."""

    def __init__(self, text, color, skew=True, fill=False, tip=None, size=22):
        super().__init__()
        self.t, self.c, self.skew, self.fill = text, QColor(color), skew, fill
        f = font(12, 900)
        self.setFont(f)
        w = max(size, QFontMetrics(f).horizontalAdvance(text) + 14)
        self.setFixedSize(w + (4 if skew else 0), size)
        if tip:
            self.setToolTip(tip)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(2.5 if self.skew else 0.5, 0.5, -2.5 if self.skew else -0.5, -0.5)
        k = 2.5 if self.skew else 0
        poly = QPolygonF([QPointF(r.left() + k, r.top()), QPointF(r.right() + k, r.top()),
                          QPointF(r.right() - k, r.bottom()), QPointF(r.left() - k, r.bottom())])
        if self.fill:
            p.setBrush(self.c)
            p.setPen(Qt.NoPen)
        else:
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(self.c, 1))
        p.drawPolygon(poly)
        p.setPen(QColor("#fff") if self.fill else self.c)
        p.setFont(self.font())
        p.drawText(self.rect(), Qt.AlignCenter, self.t)


def race_chip(race):
    r = (race or "random").lower()
    return Chip(r[0].upper(), RACE.get(r, RACE["random"]), tip=cap(r))


def region_tag(r):
    return Chip(r, C["diamond"] if False else "#6ea8ff", skew=False, tip=RNAME.get(r, r), size=20) if r else QWidget()


def badge(text, color=None):
    """A thin bordered word: 'friend', 'player', 'playing as', a medal."""
    l = QLabel()
    l.setTextFormat(Qt.PlainText)          # badges can hold engine text (an opponent's name, a note)
    l.setText(str(text))
    c = C.get(color, color) if color else C["line2"]
    fg = C.get(color, color) if color else C["mute"]
    l.setStyleSheet(f"border:1px solid {c}; color:{fg}; padding:1px 7px; font-size:12px; font-weight:700;")
    l.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Maximum)
    return l


def count_tag(n):
    """The red pill with a number (unread messages)."""
    l = QLabel(str(n))
    l.setAlignment(Qt.AlignCenter)
    l.setStyleSheet(f"background:{C['red']}; color:#fff; font-size:11px; font-weight:700; border-radius:9px; padding:0 7px;")
    l.setFixedHeight(18)
    l.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
    return l


def dot(state=""):
    """Online dot: '' offline, 'on' online, 'game' in a game."""
    l = QLabel()
    l.setFixedSize(8, 8)
    col = C["win"] if state == "on" else C["red2"] if state == "game" else C["dim"]
    l.setStyleSheet(f"background:{col}; border-radius:4px;")
    return l


class Bar(QWidget):
    """A thin progress bar, red to violet."""

    def __init__(self, frac, height=8):
        super().__init__()
        self.frac = max(0.0, min(1.0, frac or 0))
        self.setFixedHeight(height)

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(C["line"]))
        w = int(self.width() * self.frac)
        if w:
            g = QLinearGradient(0, 0, max(1, w), 0)
            g.setColorAt(0, QColor(C["red"]))
            g.setColorAt(1, QColor(C["violet"]))
            p.fillRect(QRect(0, 0, w, self.height()), g)


class Pips(QWidget):
    """Placement pips: states like ['w', 'l', 'done', '']."""

    def __init__(self, states):
        super().__init__()
        self.states = list(states)
        self.setFixedSize(len(self.states) * 42, 12)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        for i, s in enumerate(self.states):
            c = C["win"] if s == "w" else C["loss"] if s == "l" else C["violet"] if s == "done" else C["line2"]
            x = i * 42 + 4
            p.setBrush(QColor(c))
            p.drawPolygon(QPolygonF([QPointF(x + 4.5, 1), QPointF(x + 38.5, 1), QPointF(x + 34, 11), QPointF(x, 11)]))


# ============================================================================ vector art
class Svg(QWidget):
    """Shows an SVG string at a fixed size."""

    def __init__(self, svg, size, tip=None):
        super().__init__()
        self.r = QSvgRenderer(QByteArray(svg.encode("utf-8")))
        w, h = size if isinstance(size, tuple) else (size, size)
        self.setFixedSize(w, h)
        if tip:
            self.setToolTip(tip)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        self.r.render(p, QRectF(self.rect()))


def _hash(t):
    h = 2166136261
    for ch in str(t):
        h ^= ord(ch)
        h = (h * 16777619) & 0xFFFFFFFF
    return h


def _hsl(h, s, l):
    c = QColor()
    c.setHslF((h % 360) / 360.0, s, l)
    return c.name()


def tile_face_svg(name, size):
    """The picture for anyone without one: a mirrored 5x5 pattern from their name (same as the old app)."""
    h = _hash(name)
    hue = h % 360
    bits = (_hash(str(name) + "#") ^ (h >> 13)) & 0x7FFF
    if sum((bits >> i) & 1 for i in range(15)) < 5:
        bits ^= 0x5AB5
    cells = ""
    for y in range(5):
        for x in range(3):
            if (bits >> (y * 3 + x)) & 1:
                cells += f'<rect x="{x}" y="{y}" width="1" height="1"/>'
                if x < 2:
                    cells += f'<rect x="{4 - x}" y="{y}" width="1" height="1"/>'
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="-1 -1 7 7">'
            f'<rect x="-1" y="-1" width="7" height="7" fill="{_hsl(hue, .32, .13)}"/>'
            f'<g fill="{_hsl(hue + 40, .70, .66)}">{cells}</g></svg>')


class Face(QWidget):
    """A profile picture: the uploaded image when there is one (loaded in the background), else the name tile."""

    def __init__(self, person, size=40):
        super().__init__()
        self.setFixedSize(size, size)
        self.name = (person or {}).get("name") or "?"
        self.pix = None
        self.svg = QSvgRenderer(QByteArray(tile_face_svg(self.name, size).encode()))
        url = (person or {}).get("avatar_url")
        if url:
            _load_image(url, self._got)

    def _got(self, img):
        if img is not None and not img.isNull():
            self.pix = QPixmap.fromImage(img).scaled(self.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.pix:
            p.drawPixmap(0, 0, self.pix)
        else:
            self.svg.render(p, QRectF(self.rect()))


_IMG_CACHE = {}


def _load_image(url, cb):
    """Picture urls are either data: urls or files the engine serves. Cached per run."""
    if url in _IMG_CACHE:
        cb(_IMG_CACHE[url])
        return
    import base64
    if url.startswith("data:"):
        try:
            img = QImage.fromData(base64.b64decode(url.split(",", 1)[1]))
        except Exception:
            img = None
        _IMG_CACHE[url] = img
        cb(img)
        return
    from .shell import app_window
    win = app_window()
    if win is None:
        return
    full = url if url.startswith("http") else win.api.base.rstrip("/") + "/" + url.lstrip("/")

    def fetch():
        import urllib.request
        # urllib supplies the actual host (including the port for local engines).
        from ..core import VERSION
        with urllib.request.urlopen(urllib.request.Request(full, headers={"User-Agent": "KuroLadder/" + VERSION}), timeout=20) as r:
            return r.read()

    def ok(data):
        img = QImage.fromData(data)
        if not img.isNull():
            _IMG_CACHE[url] = img
            cb(img)
    owner = getattr(cb, "__self__", None)
    win.api._run(fetch, ok, lambda _e: None, owner if isinstance(owner, QWidget) else None)


# ============================================================================ custom rank emblems (assets/ranks)
RANK_ASSET_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "ranks")
RANK_LEAGUES = ("bronze", "silver", "gold", "platinum", "diamond", "masters")
_RANK_PIX = {}


def rank_icon_name(rank_name, tier=None):
    """Asset name for a rank: 'bronze_3' ... 'masters_1', 'grandmaster', 'unranked'.
    Accepts a league key ('diamond'), a label ('Diamond 2') or None. Grandmaster has no divisions."""
    raw = str(rank_name or "unranked").strip().lower()
    if raw.startswith("(gm)") or raw == "grandmaster":
        return "grandmaster"
    parts = raw.replace("-", " ").replace("_", " ").split()
    lg = parts[0] if parts else "unranked"
    if tier is None and len(parts) > 1 and parts[1].isdigit():
        tier = parts[1]
    if lg == "grandmaster":
        return "grandmaster"
    if lg not in RANK_LEAGUES:
        return "unranked"
    try:
        t = int(tier) if tier not in (None, "", 0, "0") else 3
    except (TypeError, ValueError):
        t = 3
    if t not in (1, 2, 3):
        t = 3
    return f"{lg}_{t}"


def rank_icon_path(rank_name, tier=None):
    """Full path of the 512px PNG emblem for a rank, or None if the file is missing."""
    p = os.path.join(RANK_ASSET_DIR, rank_icon_name(rank_name, tier) + ".png")
    return p if os.path.isfile(p) else None


def get_rank_pixmap(rank_name, size=64, tier=None, dpr=1.0):
    """The rank emblem as a QPixmap scaled to size logical px (sharp on high-DPI screens), or None if missing."""
    path = rank_icon_path(rank_name, tier)
    if not path:
        return None
    size = int(size)
    dpr = float(dpr or 1.0)
    key = (path, size, round(dpr, 3))
    pm = _RANK_PIX.get(key)
    if pm is None:
        src = QPixmap(path)
        if src.isNull():
            return None
        px = max(1, int(round(size * dpr)))
        pm = src.scaled(px, px, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        pm.setDevicePixelRatio(dpr)
        _RANK_PIX[key] = pm
    return pm


class RankIcon(QWidget):
    """Shows a custom rank emblem PNG at a fixed size."""

    def __init__(self, league, tier, size, tip=None):
        super().__init__()
        self.league, self.tier = league, tier
        w, h = size if isinstance(size, tuple) else (size, size)
        self.side = min(w, h)
        self.setFixedSize(w, h)
        if tip:
            self.setToolTip(tip)

    def paintEvent(self, e):
        try:
            dpr = self.devicePixelRatioF()
        except Exception:
            dpr = 1.0
        pm = get_rank_pixmap(self.league, self.side, self.tier, dpr)
        if pm is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        lw, lh = pm.width() / dpr, pm.height() / dpr
        p.drawPixmap(QRectF((self.width() - lw) / 2, (self.height() - lh) / 2, lw, lh), pm, QRectF(pm.rect()))


def emblem_svg(league, tier=None, size=64):
    c = league_color(league)
    if league in (None, "", "unranked"):
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 64 64"><path d="M32 5 56 20v24L32 59 8 44V20Z" '
                f'fill="none" stroke="{c}" stroke-width="2" stroke-dasharray="5 4"/><text x="32" y="41" text-anchor="middle" '
                f'font-family="{theme.DISPLAY}" font-size="24" fill="{c}">?</text></svg>')
    shards = 5 if league == "grandmaster" else 4 - (tier or 3)
    sets = {1: [(32, 14, 44)], 2: [(24, 18, 42), (40, 18, 42)], 3: [(20, 22, 42), (32, 12, 46), (44, 22, 42)],
            5: [(14, 28, 40), (23, 20, 44), (32, 10, 48), (41, 20, 44), (50, 28, 40)]}
    inner = "".join(f'<path d="M{x} {t} l5 {(b - t) * .62:.2f} -5 {(b - t) * .38:.2f} -5 -{(b - t) * .38:.2f}Z" fill="{c}"/>'
                    for x, t, b in sets.get(shards, sets[1]))
    crown = f'<path d="M18 52h28l-3 5H21Z" fill="{c}"/>' if league == "grandmaster" else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 64 64"><path d="M32 3 58 18v26L32 61 6 44V18Z" fill="#0c0a11" '
            f'stroke="{c}" stroke-width="2.5"/><path d="M32 3 58 18v26L32 61 6 44V18Z" fill="{c}" opacity=".10"/>{inner}{crown}</svg>')


def emblem(league, tier=None, size=64):
    """League emblem: the custom rank PNG from qt/assets/ranks, or the old vector shard mark if it is missing."""
    tip = LNAME.get(league or "unranked", cap(league or ""))
    side = min(size) if isinstance(size, tuple) else size
    if get_rank_pixmap(league, side, tier) is not None:
        return RankIcon(league, tier, size, tip)
    return Svg(emblem_svg(league, tier, size), size, tip=tip)


TROPHY_KIND = dict(cup="Kuro Cup", major="Kuro Major", pro="Pro Cup", pro_player="Pro Cup", challengers="Challengers",
                   challengers_open="Challengers", pro_league="Pro League", kwc="Kuro World Cup")
TROPHY_METAL = {"Champion": ("#f3cd62", "#a9781c"), "Runner-up": ("#cfd6e0", "#77808d"), "Top 4": ("#d18f5e", "#7d4a26"),
                "Top 8": ("#7f7890", "#463f55"), "Top 16": ("#5d566c", "#37313f")}


def trophy_svg(kind, place, size=48):
    hi, lo = TROPHY_METAL.get(place, TROPHY_METAL["Top 16"])
    gid = "tg%d" % _hash(f"{kind}{place}")
    k = dict(pro_player="pro", pro_league="pro", challengers="major", challengers_open="major").get(kind, kind)
    defs = (f'<defs><linearGradient id="{gid}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{hi}"/>'
            f'<stop offset="1" stop-color="{lo}"/></linearGradient></defs>')
    head = f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 -5 48 48">{defs}'
    if k == "kwc":
        return (head + f'<g fill="url(#{gid})"><circle cx="24" cy="9" r="10"/><path d="M13 12c-2 6 1 11 7 13l-1 3h10l-1-3c6-2 9-7 7-13-1 5-5 9-11 9s-10-4-11-9z"/>'
                '<rect x="18" y="29" width="12" height="3"/><rect x="14" y="32" width="20" height="4"/><rect x="11" y="36" width="26" height="5"/></g>'
                '<g fill="none" stroke="rgba(0,0,0,.35)" stroke-width="1"><ellipse cx="24" cy="9" rx="4.5" ry="10"/><path d="M14 9h20M15.5 4h17M15.5 14h17"/></g></svg>')
    if k == "cup":
        bowl = '<path d="M14 8h20v8a10 10 0 0 1-20 0z"/>'
        stem = '<rect x="22" y="25" width="4" height="7"/><rect x="16" y="32" width="16" height="4"/>'
    elif k == "major":
        bowl = (f'<path d="M12 6h24v9a12 12 0 0 1-24 0z"/><path d="M12 8H6a6 6 0 0 0 7 8M36 8h6a6 6 0 0 1-7 8" fill="none" '
                f'stroke="url(#{gid})" stroke-width="2.4"/>')
        stem = '<rect x="22" y="26" width="4" height="6"/><rect x="15" y="32" width="18" height="3"/><rect x="12" y="35" width="24" height="4"/>'
    else:
        bowl = (f'<path d="M11 6h26v8a13 13 0 0 1-26 0z"/><path d="M11 8H5a7 7 0 0 0 8 9M37 8h6a7 7 0 0 1-8 9" fill="none" '
                f'stroke="url(#{gid})" stroke-width="2.4"/><path d="M24 -3l2.2 4.6 5 .6-3.7 3.4 1 5-4.5-2.6-4.5 2.6 1-5L16.8 2.2l5-.6z"/>')
        stem = ('<rect x="22" y="26" width="4" height="5"/><rect x="16" y="31" width="16" height="3"/><rect x="13" y="34" width="22" height="3"/>'
                '<rect x="10" y="37" width="28" height="4"/>')
    return head + f'<g fill="url(#{gid})">{bowl}{stem}</g></svg>'


def trophy(kind, place, size=48):
    return Svg(trophy_svg(kind, place, size), size, tip=f"{TROPHY_KIND.get(kind, cap(kind))}: {place}")


# ============================================================================ tables
class Table(QTableWidget):
    """A plain list table that is as tall as its rows (the page scrolls, not the table).

        t = Table([("Rank", "r"), ("Player", "", 1), ("MMR", "r")])   # (title, align 'r'/'c'/'', stretch)
        t.add([1, name_html(r), "4,120"], on_click=lambda: go("profile/5"), me=True, rich={1})

    Cells: str/number, (text, colour), or a QWidget. rich: column indexes whose strings are rich text."""
    ROW_H = 40

    def __init__(self, columns, row_h=None):
        super().__init__(0, len(columns))
        self.cols = [(c if isinstance(c, tuple) else (c,)) for c in columns]
        self.row_h = row_h or self.ROW_H
        self.setHorizontalHeaderLabels([c[0] for c in self.cols])
        self.verticalHeader().hide()
        self.setShowGrid(False)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setSelectionMode(QAbstractItemView.NoSelection)
        self.setFocusPolicy(Qt.NoFocus)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)       # columns squeeze to fit instead (_squeeze)
        self.setMouseTracking(True)
        self.setWordWrap(False)
        hh = self.horizontalHeader()
        hh.setHighlightSections(False)
        hh.setSectionsClickable(False)
        hh.setMinimumSectionSize(40)
        stretch_any = any(len(c) > 2 and c[2] for c in self.cols)
        for i, c in enumerate(self.cols):
            al = c[1] if len(c) > 1 else ""
            item = self.horizontalHeaderItem(i)
            item.setTextAlignment(Qt.AlignVCenter | (Qt.AlignRight if al == "r" else Qt.AlignHCenter if al == "c" else Qt.AlignLeft))
            hh.setSectionResizeMode(i, QHeaderView.Stretch if (len(c) > 2 and c[2]) else QHeaderView.ResizeToContents)
        if not stretch_any:
            hh.setStretchLastSection(True)
        self._click = {}
        self._me = set()
        self.setItemDelegate(_MeRowDelegate(self))
        self.cellClicked.connect(self._on_click)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def add(self, cells, on_click=None, me=False, rich=(), tip=None):
        r = self.rowCount()
        self.insertRow(r)
        self.setRowHeight(r, self.row_h)
        for i, v in enumerate(cells):
            al = self.cols[i][1] if len(self.cols[i]) > 1 else ""
            align = Qt.AlignVCenter | (Qt.AlignRight if al == "r" else Qt.AlignHCenter if al == "c" else Qt.AlignLeft)
            if isinstance(v, QWidget):
                holder = QWidget()
                lay = QHBoxLayout(holder)
                lay.setContentsMargins(10, 0, 10, 0)
                lay.setSpacing(6)
                if al == "r":
                    lay.addStretch(1)
                lay.addWidget(v)
                if al != "r":
                    lay.addStretch(1)
                holder.setAttribute(Qt.WA_TransparentForMouseEvents, True)
                self.setCellWidget(r, i, holder)
                continue
            if i in rich:
                l = QLabel(str(v))
                l.setTextFormat(Qt.RichText)
                l.setAlignment(align)
                l.setContentsMargins(10, 0, 10, 0)
                l.setAttribute(Qt.WA_TransparentForMouseEvents, True)
                self.setCellWidget(r, i, l)
                continue
            color = None
            if isinstance(v, tuple):
                v, color = v
            it = QTableWidgetItem("" if v is None else str(v))
            it.setTextAlignment(align)
            if color:
                it.setForeground(QColor(C.get(color, color)))
            if tip:
                it.setToolTip(tip)
            self.setItem(r, i, it)
        if on_click:
            self._click[r] = on_click
        if me:
            self._me.add(r)         # painted by _MeRowDelegate (the style sheet's ::item rule hides item backgrounds)
        self._fit()
        if not getattr(self, "_squeeze_due", False):
            self._squeeze_due = True
            QTimer.singleShot(0, self._squeeze_later)
        return r

    def _squeeze_later(self):
        try:
            self._squeeze_due = False
            self._squeeze()
            self._fit()
        except RuntimeError:        # the page was closed before the timer fired
            pass

    def _fit(self):
        h = self.horizontalHeader().height() + sum(self.rowHeight(i) for i in range(self.rowCount())) + 4
        if self.horizontalScrollBar().isVisible():
            h += self.horizontalScrollBar().height()
        self.setFixedHeight(h)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._squeeze()
        self._fit()

    # -------------------------------------------------- fitting the width
    def _natural(self, i):
        """How wide column i wants to be: its header, its text cells and its widget cells."""
        hh = self.horizontalHeader()
        w = 0 if hh.isHidden() else hh.sectionSizeHint(i)
        w = max(w, self.sizeHintForColumn(i))
        for r in range(self.rowCount()):
            cw = self.cellWidget(r, i)
            if cw is not None:
                w = max(w, cw.sizeHint().width() + 24)
        return w

    def _squeeze(self):
        """Like the old HTML tables: when the columns do not fit, every column gives up width in proportion (text is
        cut with ...) instead of the table scrolling sideways. When they fit again the columns go back to normal."""
        if getattr(self, "_squeezing", False) or self.columnCount() == 0:
            return
        avail = self.viewport().width()
        if avail < 80:
            return
        self._squeezing = True
        try:
            hh = self.horizontalHeader()
            minimum = min(40, avail // self.columnCount())
            hh.setMinimumSectionSize(minimum)
            nat = [max(minimum, self._natural(i)) for i in range(self.columnCount())]
            total = sum(nat)
            stretch = [len(c) > 2 and c[2] for c in self.cols]
            if total <= avail:
                if getattr(self, "_squeezed", False) or getattr(self, "_fixed_cols", False):
                    for i, w in enumerate(nat):
                        if stretch[i]:
                            hh.setSectionResizeMode(i, QHeaderView.Stretch)
                        else:
                            hh.setSectionResizeMode(i, QHeaderView.Fixed)
                            self.setColumnWidth(i, w)
                self._squeezed = False
                return
            self._squeezed = True
            self.setTextElideMode(Qt.ElideRight)
            # Reserve every column's minimum before apportioning remaining pixels.
            reserve = minimum * len(nat)
            extra = avail - reserve
            for i, w in enumerate(nat):
                hh.setSectionResizeMode(i, QHeaderView.Fixed)
                self.setColumnWidth(i, minimum + (w - minimum) * extra // (total - reserve))
        finally:
            self._squeezing = False

    def _on_click(self, r, c):
        fn = self._click.get(r)
        if fn:
            fn()

    def mouseMoveEvent(self, e):
        r = self.rowAt(e.position().toPoint().y())
        self.viewport().setCursor(Qt.PointingHandCursor if r in self._click else Qt.ArrowCursor)
        super().mouseMoveEvent(e)


class _MeRowDelegate(QStyledItemDelegate):
    """Your own row (old tr.me): a red-to-violet wash under every cell and a red bar on the left edge."""

    def paint(self, p, opt, idx):
        t = self.parent()
        if idx.row() in getattr(t, "_me", ()):
            r = opt.rect
            g = QLinearGradient(r.left(), 0, r.right(), 0)
            g.setColorAt(0, QColor(224, 25, 62, 38))
            g.setColorAt(1, QColor(138, 92, 246, 18))
            p.fillRect(r, QBrush(g))
            if idx.column() == 0:
                p.fillRect(QRect(r.left(), r.top(), 4, r.height()), QColor(C["red2"]))
        super().paint(p, opt, idx)


# ============================================================================ charts
class LineChart(QWidget):
    """A line chart drawn with QPainter.

    series: [dict(points=[(x, y)], color, dashed=False, width=2.2, dots=None)]; dots: list of colours per point or None.
    hlines: [(y, colour, label)] dashed reference lines (league lines). xlabels: [(x, text)].
    foot: (left text, right text) under the chart. y_step: grid step (auto when None)."""

    def __init__(self, series, height=260, hlines=(), xlabels=(), foot=None, y_min=None, y_max=None, y_step=None,
                 y_pad=0.12, round_to=50, tips=None):
        super().__init__()
        self.series, self.hlines, self.xlabels, self.foot = series, list(hlines), list(xlabels), foot
        self.setMinimumHeight(height)
        self.setMaximumHeight(height)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        ys = [p[1] for s in series for p in s["points"]]
        xs = [p[0] for s in series for p in s["points"]]
        lo, hi = (min(ys), max(ys)) if ys else (0, 1)
        if y_min is None or y_max is None:
            pad = max(round_to * 0.8, (hi - lo) * y_pad)
            lo = math.floor((lo - pad) / round_to) * round_to if y_min is None else y_min
            hi = math.ceil((hi + pad) / round_to) * round_to if y_max is None else y_max
        else:
            lo, hi = y_min, y_max
        if hi <= lo:
            hi = lo + 1
        self.lo, self.hi = lo, hi
        self.x0, self.x1 = (min(xs), max(xs)) if xs else (0, 1)
        if self.x1 <= self.x0:
            self.x1 = self.x0 + 1
        self.step = y_step or max(round_to, math.ceil((hi - lo) / 5 / round_to) * round_to)
        self.tips = tips
        self.setMouseTracking(bool(tips))

    def _geo(self):
        L, R, T, B = 52, 14, 14, 26
        W, H = self.width(), self.height()
        fx = lambda x: L + (W - L - R) * (x - self.x0) / (self.x1 - self.x0)
        fy = lambda y: T + (H - T - B) * (1 - (y - self.lo) / (self.hi - self.lo))
        return L, R, T, B, W, H, fx, fy

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        L, R, T, B, W, H, fx, fy = self._geo()
        p.setFont(font(12))
        v = math.ceil(self.lo / self.step) * self.step
        while v <= self.hi:
            y = fy(v)
            p.setPen(QPen(QColor(C["line"]), 1))
            p.drawLine(QPointF(L, y), QPointF(W - R, y))
            p.setPen(QColor(C["mute"]))
            p.drawText(QRectF(0, y - 9, L - 8, 18), Qt.AlignRight | Qt.AlignVCenter, f"{int(v)}")
            v += self.step
        for (yv, col, text) in self.hlines:
            if self.lo < yv < self.hi:
                y = fy(yv)
                pen = QPen(QColor(col), 1, Qt.DashLine)
                p.setOpacity(0.7)
                p.setPen(pen)
                p.drawLine(QPointF(L, y), QPointF(W - R, y))
                p.setOpacity(1)
                p.setPen(QColor(col))
                p.drawText(QRectF(L, y - 20, W - R - L - 4, 16), Qt.AlignRight | Qt.AlignVCenter, text)
        for (xv, text) in self.xlabels:
            p.setPen(QColor(C["dim"]))
            p.drawText(QRectF(fx(xv) - 30, H - 20, 60, 18), Qt.AlignCenter, text)
        for s in self.series:
            pts = s["points"]
            if len(pts) < 2:
                continue
            path = QPainterPath(QPointF(fx(pts[0][0]), fy(pts[0][1])))
            for x, y in pts[1:]:
                path.lineTo(QPointF(fx(x), fy(y)))
            pen = QPen(QColor(s.get("color", C["red2"])), s.get("width", 2.2))
            pen.setJoinStyle(Qt.RoundJoin)
            if s.get("dashed"):
                pen.setStyle(Qt.DashLine)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
            dots = s.get("dots")
            if dots and len(pts) <= 140:
                p.setPen(Qt.NoPen)
                for (x, y), col in zip(pts, dots):
                    p.setBrush(QColor(col))
                    p.drawEllipse(QPointF(fx(x), fy(y)), 3.4, 3.4)
        if self.foot:
            p.setPen(QColor(C["dim"]))
            p.drawText(QRectF(L, H - 20, (W - L - R) / 2, 18), Qt.AlignLeft | Qt.AlignVCenter, self.foot[0])
            p.drawText(QRectF(L + (W - L - R) / 2, H - 20, (W - L - R) / 2, 18), Qt.AlignRight | Qt.AlignVCenter, self.foot[1])

    def mouseMoveEvent(self, e):
        if not self.tips or not self.series:
            return
        L, R, T, B, W, H, fx, fy = self._geo()
        pts = self.series[0]["points"]
        best = min(range(len(pts)), key=lambda i: abs(fx(pts[i][0]) - e.position().x()), default=None)
        if best is not None:
            from PySide6.QtWidgets import QToolTip
            QToolTip.showText(e.globalPosition().toPoint(), self.tips[best], self)


def mmr_chart(points, lines=(), empty_text="The graph appears after a couple of ranked games."):
    """points: [{mmr, ts, win, delta}] (the engine's MMR history). lines: [(mmr, league name)] league lines."""
    if not points or len(points) < 2:
        return empty(empty_text)
    pts = [(i, p["mmr"]) for i, p in enumerate(points)]
    dots = [C["violet2"] if p.get("win") is None else C["win"] if p.get("win") else C["loss"] for p in points]
    tips = [f"{p['mmr']} MMR" + (f" ({signed(p['delta'])})" if p.get("delta") is not None else "") + f", {date_str(p.get('ts'))}"
            for p in points]
    hl = [(v, league_color(n.lower()), n) for v, n in lines if v is not None]
    return LineChart([dict(points=pts, color=C["red2"], dots=dots)], hlines=hl, tips=tips,
                     foot=(date_str(points[0].get("ts")), f"{date_str(points[-1].get('ts'))}, {len(points)} games"))


class Spinner(QWidget):
    """Three dots while a page loads."""

    def __init__(self, text="Loading"):
        super().__init__()
        self.text, self.n = text, 0
        self.setMinimumHeight(80)
        self.t = QTimer(self)
        self.t.timeout.connect(self._tick)
        self.t.start(350)

    def _tick(self):
        self.n = (self.n + 1) % 4
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setPen(QColor(C["mute"]))
        p.setFont(font(15))
        p.drawText(self.rect(), Qt.AlignCenter, self.text + "." * self.n)
