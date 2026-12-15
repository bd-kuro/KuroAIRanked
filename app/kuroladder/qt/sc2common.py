"""StarCraft II pieces several pages share (match rows, news lines, the MMR chart with league lines, trophies,
levels, titles, achievements, the Learn text renderer). Ported from the old app.js helpers of the same names.

Not a page module: pages import it (like common.py). Everything here is additive; nothing in widgets.py changed."""
import re
import time
from datetime import datetime

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QScrollArea, QSizePolicy, QVBoxLayout,
                               QWidget)

from . import widgets as W
from .theme import C, LEAGUE

LNAMES = ["Silver", "Gold", "Platinum", "Diamond", "Masters"]
TROPHY_ORDER = ["kwc", "pro_league", "challengers", "challengers_open", "pro", "pro_player", "major", "cup"]
PLACE_ORDER = ["Champion", "Runner-up", "Top 4", "Top 8", "Top 16"]
LEAGUE_UP = ["bronze", "silver", "gold", "platinum", "diamond", "masters", "grandmaster"]
GOLD = LEAGUE["gold"]


# ============================================================================ small widgets
class ClickLabel(QLabel):
    """A wrapping text link (news lines, rival names). Plain text unless rich=True (then the caller escaped it)."""
    clicked = Signal()

    def __init__(self, text, on_click=None, color=None, rich=False, bold=False, wrap=True):
        super().__init__()
        self.setTextFormat(Qt.RichText if rich else Qt.PlainText)
        self.setText(str(text))
        self.setWordWrap(wrap)
        self.setCursor(Qt.PointingHandCursor)
        self._col = C.get(color, color) if color else C["violet2"]
        self.setStyleSheet(f"color:{self._col};" + ("font-weight:700;" if bold else ""))
        if on_click:
            self.clicked.connect(on_click)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(e)

    def enterEvent(self, e):
        self.setStyleSheet(self.styleSheet().replace(self._col, C["text"]))
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.setStyleSheet(self.styleSheet().replace(C["text"], self._col))
        super().leaveEvent(e)


def rich(html, small=False, muted=False, wrap=True):
    """A QLabel of rich text the caller built with escaped values."""
    l = QLabel()
    l.setTextFormat(Qt.RichText)
    l.setText(html)
    l.setWordWrap(wrap)
    if small:
        l.setProperty("small", True)
    if muted:
        l.setProperty("muted", True)
    return l


class Line(QFrame):
    """A 1px separator (the old table rows' border)."""

    def __init__(self, color=None, h=1):
        super().__init__()
        self.setFixedHeight(h)
        self.setStyleSheet(f"background:{C.get(color, color) if color else C['line']}; border:0;")


def feed_line(parts, t=None):
    """One '.feed .it' line: widgets left to right, the time (dim) on the right, a line under it."""
    box = QWidget()
    col = QVBoxLayout(box)
    col.setContentsMargins(0, 0, 0, 0)
    col.setSpacing(0)
    row = QHBoxLayout()
    row.setContentsMargins(0, 8, 0, 8)
    row.setSpacing(8)
    for p in parts:
        if isinstance(p, tuple):
            row.addWidget(p[0], p[1])
        else:
            row.addWidget(p)
    if t is not None:
        tl = W.label(t, dim=True, wrap=False)
        tl.setStyleSheet("font-size:12.5px;")
        row.addStretch(0)
        row.addWidget(tl, 0, Qt.AlignRight | Qt.AlignVCenter)
    col.addLayout(row)
    col.addWidget(Line())
    return box


def html_chip(race):
    """A race letter as rich text (for lines that are rich text): coloured, bold."""
    r = (race or "random").lower()
    from .theme import RACE
    return f'<span style="color:{RACE.get(r, RACE["random"])};font-weight:900;">{W.esc(r[0].upper())}</span>'


def lg_span(league_key, text, bold=False):
    return W.color_span(text, W.league_color(league_key), bold)


class GridTable(QWidget):
    """A plain table whose cells can wrap (the old <table> where rows are not clickable).

        t = GridTable([("", ""), ("Games", "r")], stretch=0)
        t.row(["Win rate", "55%"])            # cells: str, (str, colour), widget, or ('<rich>', 'rich')"""

    def __init__(self, columns=None, stretch=0, header=True, pad=(10, 8), row_lines=True):
        super().__init__()
        self.cols = columns or []
        self.g = QGridLayout(self)
        self.g.setContentsMargins(0, 0, 0, 0)
        self.g.setHorizontalSpacing(0)
        self.g.setVerticalSpacing(0)
        self.pad, self.row_lines = pad, row_lines
        self.r = 0
        if stretch is not None and self.cols:
            self.g.setColumnStretch(stretch, 1)
        if header and self.cols and any(c[0] for c in self.cols):
            for i, (t, al) in enumerate(self.cols):
                l = W.label(t, muted=True, wrap=True, align=self._al(al))      # "Army value" may break in a narrow window
                l.setMinimumWidth(min(56, l.fontMetrics().horizontalAdvance(t) + 2 * pad[0]))
                l.setStyleSheet(f"font-size:12px; font-weight:700; color:{C['mute']};")
                l.setContentsMargins(pad[0], 7, pad[0], 7)
                self.g.addWidget(l, self.r, i)
            self.r += 1
            self.g.addWidget(Line(C["line2"]), self.r, 0, 1, len(self.cols))
            self.r += 1

    @staticmethod
    def _al(al):
        return Qt.AlignVCenter | (Qt.AlignRight if al == "r" else Qt.AlignHCenter if al == "c" else Qt.AlignLeft)

    def row(self, cells, line_color=None, bold=False):
        n = max(len(self.cols), len(cells))
        for i, v in enumerate(cells):
            al = self.cols[i][1] if i < len(self.cols) else ""
            if isinstance(v, QWidget):
                w = QWidget()
                h = QHBoxLayout(w)
                h.setContentsMargins(self.pad[0], self.pad[1], self.pad[0], self.pad[1])
                h.setSpacing(6)
                if al == "r":
                    h.addStretch(1)
                h.addWidget(v)
                if al != "r":
                    h.addStretch(1)
                self.g.addWidget(w, self.r, i)
                continue
            color, is_rich = None, False
            if isinstance(v, tuple):
                v, color = v
                if color == "rich":
                    color, is_rich = None, True
            l = W.label("" if v is None else v, rich=is_rich, wrap=True, align=self._al(al), bold=bold)
            if color:
                l.setStyleSheet(f"color:{C.get(color, color)};")
            l.setContentsMargins(self.pad[0], self.pad[1], self.pad[0], self.pad[1])
            self.g.addWidget(l, self.r, i)
        self.r += 1
        if self.row_lines:
            self.g.addWidget(Line(line_color), self.r, 0, 1, n)
            self.r += 1
        return self


def scroll_box(inner, max_h):
    """A box that scrolls once its content is taller than max_h (the old max-height + overflow:auto)."""
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    sa.setFrameShape(QFrame.NoFrame)
    sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    sa.setWidget(inner)
    sa.setMaximumHeight(max_h)
    inner.adjustSize()

    def fit():
        h = inner.sizeHint().height()
        sa.setFixedHeight(min(max_h, max(10, h + 2)))
    fit()
    sa._fit = fit
    return sa


# ============================================================================ text
def inline_md(s):
    """**bold** inside escaped text."""
    return re.sub(r"\*\*(.+?)\*\*", lambda m: f'<b style="color:{C["text"]}">{m.group(1)}</b>', W.esc(s))


def md_html(text):
    """The Learn pages' mini-markdown (paragraphs, '- ' lists, '  - ' sub lists, '1. ' lists) as Qt rich text.
    Every piece of text is escaped first; only the tags made here are HTML."""
    out, lst, sub, ol = [], None, None, None
    li = 'style="margin-bottom:5px; line-height:125%;"'

    def close():
        nonlocal lst, sub, ol
        if sub is not None:
            lst.append(f'<ul style="margin:5px 0 0 0;">{"".join(sub)}</ul>')
            sub = None
        if lst is not None:
            out.append(f'<ul style="margin:0 0 10px 0; -qt-list-indent:1;">{"".join(lst)}</ul>')
            lst = None
        if ol is not None:
            out.append(f'<ol style="margin:0 0 10px 0; -qt-list-indent:1;">{"".join(ol)}</ol>')
            ol = None

    for raw in str(text or "").split("\n"):
        line = raw.rstrip()
        m = re.match(r"^  - (.*)", line)
        if m and lst is not None:
            (sub := sub if sub is not None else []).append(f"<li {li}>{inline_md(m.group(1))}</li>")
            continue
        m = re.match(r"^- (.*)", line)
        if m:
            if sub is not None:
                lst.append(f'<ul style="margin:5px 0 0 0;">{"".join(sub)}</ul>')
                sub = None
            if ol is not None:
                close()
            (lst := lst if lst is not None else []).append(f"<li {li}>{inline_md(m.group(1))}</li>")
            continue
        m = re.match(r"^\d+\. (.*)", line)
        if m:
            if lst is not None:
                close()
            (ol := ol if ol is not None else []).append(f"<li {li}>{inline_md(m.group(1))}</li>")
            continue
        close()
        if line.strip():
            out.append(f'<p style="margin:0 0 10px 0; line-height:135%;">{inline_md(line)}</p>')
    close()
    return "".join(out)


def md(text):
    l = rich(md_html(text))
    l.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return l


# ============================================================================ state helpers
def league_lines(state):
    l = ((state or {}).get("lines") or {}).get("lines")
    return [(l[i + 1], n) for i, n in enumerate(LNAMES)] if l else []


def mmr_chart(state, points, empty_text=None):
    return W.mmr_chart(points or [], league_lines(state), **({"empty_text": empty_text} if empty_text else {}))


def watch_ratings(page, route):
    """One page-owned timer. The engine already syncs the shared ladder independently."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    if hasattr(page, "_rating_timer"):
        return

    def editing():
        return any(w is not None and page.win.isAncestorOf(w)
                   for w in (QApplication.activePopupWidget(), QApplication.activeModalWidget()))

    def refresh():
        if (page.win.page is not page or page._rating_busy or editing() or getattr(page.win, "_picture_pending", False)):
            return
        params = {"id": page.pid, "page": page.page_no} if route == "profile" else None
        epoch = page._rating_epoch
        page._rating_busy = True

        def failed(_):
            page._rating_busy = False
            if page.win.page is page and epoch is page._rating_epoch:
                page.toast("Rating refresh unavailable. Retrying in one minute.")

        def got(data):
            page._rating_busy = False
            if (page.win.page is not page or epoch is not page._rating_epoch or not data
                    or getattr(page.win, "_picture_pending", False) or editing()):
                return
            bar = page.win.area.verticalScrollBar()
            position = bar.value()
            if route == "profile":
                page.render(data, page._rating_catalog)
            else:
                page.render(data)
            QTimer.singleShot(0, page, lambda: bar.setValue(position) if page.win.page is page else None)

        page.fetch(route, params, ok=got, fail=failed)

    page._rating_busy = False
    page._rating_timer = page.every(60000, refresh)
    page._rating_timer.setTimerType(Qt.PreciseTimer)


def history_panel(state, data, page=None):
    """Local rated games by queued race, plus a distinct reading from the ladder."""
    from PySide6.QtWidgets import QStackedWidget
    panel = W.Panel("MMR over time")
    active = data.get("graph_race") or data.get("race") or "terran"
    histories = data.get("graphs_by_race") or {active: data.get("graph") or []}
    ratings = data.get("rating_by_race") or {}
    races = sorted(set(histories) | set(ratings) | {active})
    stack = QStackedWidget()
    stamp = data.get("rating_synced")
    for race in races:
        points = [p for p in histories.get(race, []) if not p.get("placement")]
        rating = ratings.get(race)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 4, 0, 0)
        if rating is not None:
            text = f"{W.cap(race)}   {rating} MMR"
            if stamp:
                text += "   ·   Synced " + W.date_str(stamp)
            elif stamp == 0:
                text += "   ·   Last saved rating"
            layout.addWidget(W.label(text, bold=True))
        hint = ("No rated games recorded on this PC." if rating is not None else
                f"Finish placements with {W.cap(race)} to see your rating.")
        if points and rating is not None and points[-1]["mmr"] != rating:
            # A live rating may include games on a different PC. It is not a match.
            dots = [C["violet2"] if p.get("win") is None else C["win"] if p["win"] else C["loss"] for p in points]
            pts = [(i, p["mmr"]) for i, p in enumerate(points)]
            end = (len(pts), rating)
            tips = [f"{p['mmr']} MMR · {W.date_str(p.get('ts'))}" for p in points]
            tips.append(f"{rating} MMR · Latest rating")
            chart = W.LineChart([
                dict(points=pts + [end], color="#00000000", dots=dots + [C["violet2"]]),
                dict(points=pts, color=C["red2"]),
                dict(points=[pts[-1], end], color=C["violet2"], dashed=True)],
                hlines=[(v, W.league_color(n.lower()), n) for v, n in league_lines(state) if v is not None],
                tips=tips, foot=(W.date_str(points[0].get("ts")), "Latest rating"))
            layout.addWidget(chart)
            layout.addWidget(W.label("Dashed line from the last recorded game to the latest rating.", muted=True, small=True))
        else:
            if len(points) == 1:
                hint = f"{points[0]['mmr']} MMR · Play another rated game to draw the line."
            layout.addWidget(mmr_chart(state, points, empty_text=hint))
        stack.addWidget(body)
    key = getattr(page, "_graph_race", None)
    if key not in races:
        key = active

    def choose(race):
        stack.setCurrentIndex(races.index(race))
        if page is not None:
            page._graph_race = race

    stack.setCurrentIndex(races.index(key))
    tabs = W.Seg([(r, W.cap(r)) for r in races], key, choose, kind="tab")
    tabs.setObjectName("rating_races")
    panel.add(tabs)
    panel.add(stack)
    return panel



def is_rival(state, oid):
    return any(r.get("id") == oid for r in ((state or {}).get("rivals") or []))


def get_catalog(win, then):
    """The achievements catalog, fetched once per run (window.catalog)."""
    if win.catalog is not None:
        then(win.catalog)
        return

    def ok(c):
        win.catalog = c or {"achievements": []}
        then(win.catalog)
    win.api.get("catalog", ok=ok, fail=lambda e: ok({"achievements": []}), owner=win.page)


def get_learn(win, then, fail=None):
    """The Learn content (builds, answers, ...), fetched once per run."""
    lc = getattr(win, "learn_c", None)
    if lc is not None:
        then(lc)
        return

    def ok(c):
        win.learn_c = c
        then(c)
    win.api.get("learn", ok=ok, fail=fail or (lambda e: then(None)), owner=win.page)


def play_memory(win):
    """What the Play page remembers (mode, unranked opponent): shared with the Play page through common.mem."""
    from .common import mem
    return mem(win, "play", mode="ranked", custom={})


def queue_game(page, mode, opts):
    """Start the match flow (old queue()): POST queue, then hand the found match to the Play page's flow."""
    st = page.state
    race = (st.get("player") or {}).get("race")

    def ok(r):
        start = getattr(page.win, "start_flow", None)
        if callable(start):
            start((r or {}).get("current"), True)
        else:
            page.go("play")     # the Play page picks up a found match and opens the flow itself
    page.post("queue", dict(mode=mode, race=race, opts=opts), ok=ok)


def learn_practice(page, style, race):
    """Set the Play page up for an unranked game against this kind of opponent (old learnPractice)."""
    p = page.state.get("player") or {}
    m = play_memory(page.win)
    m["mode"] = "unranked"
    m["custom"] = dict(mmr=round(p.get("mmr") or p.get("hidden_mmr") or 2700), race=race or "", style=style, map="")
    page.toast("Unranked is set up with that opponent type. Press Find match when you're ready.")
    page.go("play")


def learn_build(page, bid):
    """Open a build order on the Learn page (old learnBuild)."""
    from .common import mem
    lc = getattr(page.win, "learn_c", None) or {}
    L = mem(page.win, "learn", race=None, build=None, vs="any", tvs="any")
    b = (lc.get("builds") or {}).get(bid)
    if b:
        L["race"] = b["race"]
    L["build"] = bid
    if page.win.route == "learn/builds":
        page.refresh()
    else:
        page.go("learn/builds")


# ============================================================================ match rows
def kind_word(m):
    k = m.get("kind") or ""
    return "tournament" if k == "event" else "Legend League" if k == "legend" else k


def match_row(t, m, go):
    """One row of the matches table (old matchRow): Result, Matchup, Map, Length, MMR, When."""
    o = m.get("outcome") or ""
    res = (W.color_span("WIN", C["win"], True) if o == "win" else W.color_span("LOSS", C["loss"], True) if o == "loss"
           else W.color_span(o.upper(), C["mute"], True))
    dl = m.get("delta") or 0
    dspan = W.color_span(W.signed(dl), C["win"] if dl >= 0 else C["loss"])
    mute = lambda s: W.color_span(s, C["mute"])
    if m.get("kind") == "friend":
        d = mute("placement, friend") if m.get("placement") else (dspan + " " + mute("friend")) if m.get("delta") else mute("friend, not rated")
    elif m.get("kind") == "ranked" and o in ("win", "loss"):
        d = mute("placement") if m.get("placement") else dspan
    else:
        d = mute(kind_word(m))
    t.add([res, matchup(m.get("my_race"), m.get("opp_race"), m.get("opp_name")), (m.get("map_name"), "mute"),
           (W.fmt_dur(m.get("duration")), "mute"), d, (W.ago(m.get("ts")), "dim")],
          on_click=lambda mid=m.get("id"): go(f"match/{mid}"), rich={0, 4})


def matchup(my_race, opp_race, opp_name, extra=None):
    """'Z vs T  Name' as a widget for a table cell."""
    w = QWidget()
    row = QHBoxLayout(w)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(6)
    row.addWidget(W.race_chip(my_race))
    row.addWidget(W.label("vs", dim=True, wrap=False))
    row.addWidget(W.race_chip(opp_race))
    row.addWidget(W.label(opp_name or "", bold=True, wrap=False))
    for x in extra or ():
        row.addWidget(x)
    return w


def match_table():
    return W.Table([("Result", ""), ("Matchup", "", 1), ("Map", ""), ("Length", ""), ("MMR", "r"), ("When", "r")])


# ============================================================================ news
def news_line(page, n):
    """A news line opens what it is about: its page, else the first player it names."""
    link = n.get("link")
    ids = n.get("ids") or []
    if link:
        w = ClickLabel(n.get("text", ""), lambda: page.go(link))
    elif ids and ids[0] is not None:
        w = ClickLabel(n.get("text", ""), lambda: page.go(f"profile/{ids[0]}"))
    else:
        w = W.label(n.get("text", ""))
    return feed_line([(w, 1)], W.ago(n.get("ts")))


def news_panel(page, news, limit=6):
    """The 'Ladder news' panel (old newsPanel). None when there is no news."""
    if not news:
        return None
    p = W.Panel("Ladder news")
    for n in news[:limit]:
        p.add(news_line(page, n))
    return p


# ============================================================================ races
def race_standing_html(r):
    if r.get("ranked"):
        return lg_span(r.get("league"), r.get("league_name") or "") + " " + W.esc(r.get("mmr"))
    if r.get("played"):
        return W.color_span(f"placements {5 - (r.get('placements_left') or 0)}/5", C["mute"])
    return W.color_span("new", C["dim"])


def races_panel(p):
    rs = [r for r in (p.get("races") or []) if r.get("played") or r.get("ranked")]
    if not rs:
        return None
    panel = W.Panel("Races")
    t = GridTable([("", ""), ("", ""), ("", "r"), ("", "r")], stretch=1, header=False)
    for r in rs:
        name = QWidget()
        h = QHBoxLayout(name)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        h.addWidget(W.race_chip(r["race"]))
        h.addWidget(W.label(W.cap(r["race"]), wrap=False))
        if r.get("active"):
            h.addWidget(W.badge("playing as"))
        stand = race_standing_html(r) + (" " + W.color_span(f"rank {r.get('rank')}", C["mute"]) if r.get("ranked") else "")
        t.row([name, (stand, "rich"),
               (f"{r.get('s_wins', 0)}–{r.get('s_losses', 0)} " + W.color_span("this act", C["dim"]), "rich"),
               (f"{r.get('wins', 0)}–{r.get('losses', 0)} " + W.color_span("all time", C["dim"]), "rich")])
    panel.add(t)
    return panel


# ============================================================================ trophies
def trophy_items(tro):
    items = []
    for k, v in (tro or {}).items():
        kind, _, place = k.partition(":")
        items.append((kind, place, v))
    key = lambda x: (TROPHY_ORDER.index(x[0]) if x[0] in TROPHY_ORDER else -1,
                     PLACE_ORDER.index(x[1]) if x[1] in PLACE_ORDER else -1)
    return sorted(items, key=key)


def trophy_badges(tro):
    """Small trophies with their name and place (the Stats page's 'Trophies'). None when there are none."""
    items = trophy_items(tro)
    if not items:
        return None
    ws = []
    for kind, place, v in items:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)
        name = W.TROPHY_KIND.get(kind, kind)
        h.addWidget(W.trophy(kind, place, 40))
        h.addWidget(rich(f'<b>{W.esc(name)}</b><br><span style="color:{C["mute"]}">{W.esc(place)}{" ×" + str(v) if v > 1 else ""}</span>', small=True, wrap=False))
        w.setToolTip(f"{name}: {place}")
        ws.append(w)
    return W.flow(ws, spacing=14)


class Shelf(QWidget):
    """The shelf the trophies stand on: a plank across the bottom."""

    def __init__(self):
        super().__init__()
        self.fl = W.FlowLayout(self, 10)
        self.fl.setContentsMargins(10, 12, 10, 8)

    def paintEvent(self, e):
        p = QPainter(self)
        h = self.height()
        top = int(h * 0.78)
        g = QLinearGradient(0, top, 0, h)
        g.setColorAt(0, QColor("#2a2238"))
        g.setColorAt(1, QColor("#1a1524"))
        p.fillRect(0, top, self.width(), h - top, g)
        p.fillRect(0, h - 3, self.width(), 3, QColor("#3a2f4d"))


def trophy_shelf(p):
    tro = p.get("trophies") or {}
    if not tro:
        if not p.get("is_player"):
            return None
        panel = W.Panel("Trophy shelf")
        panel.add(W.empty("Empty for now. Every tournament you finish in the top 16 puts a trophy here."))
        return panel
    panel = W.Panel("Trophy shelf")
    shelf = Shelf()
    for kind, place, v in trophy_items(tro):
        cab = QWidget()
        cab.setFixedWidth(108)
        c = QVBoxLayout(cab)
        c.setContentsMargins(0, 0, 0, 0)
        c.setSpacing(2)
        art = W.trophy(kind, place, 72)
        c.addWidget(art, 0, Qt.AlignHCenter)
        name = W.TROPHY_KIND.get(kind, kind)
        c.addWidget(W.label(name, bold=True, size=12, align=Qt.AlignHCenter))
        pl = W.label(place + (f" ×{v}" if v > 1 else ""), muted=True, small=True, align=Qt.AlignHCenter)
        c.addWidget(pl)
        cab.setToolTip(f"{name}: {place}")
        shelf.fl.addWidget(cab)
    panel.add(shelf)
    last = (p.get("trophy_log") or [])[:5]
    if last:
        panel.add(W.h3("Latest"))
        for t in last:
            panel.add(W.hbox(rich(f'{W.esc(t.get("name"))}: <b>{W.esc(t.get("place"))}</b>', small=True, wrap=False), None,
                             W.label(W.date_str(t.get("ts")), dim=True, small=True, wrap=False)))
    return panel


# ============================================================================ titles, levels, achievements
def act_tag(no):
    return f"E{no // 3 + 1} A{no % 3 + 1}"


def act_no_of(state, key, v):
    if v and v.get("no") is not None:
        return v["no"]
    se = (state or {}).get("season") or {}
    if not se.get("key"):
        return None
    try:
        y, m = map(int, key.split("-")[:2])
        y2, m2 = map(int, se["key"].split("-")[:2])
    except Exception:
        return None
    back = (y2 - y) * 12 + (m2 - m)
    return se.get("number", 0) - back if back >= 0 and se.get("number", 0) - back >= 0 else None


def tier_from_mmr(state, league, mmr):
    l = ((state or {}).get("lines") or {}).get("lines")
    order = ["bronze", "silver", "gold", "platinum", "diamond", "masters"]
    if not l or league not in order:
        return 0
    i = order.index(league)
    pos = (mmr - l[i]) / ((l[i + 1] - l[i]) / 3)
    return 3 if pos < 1 else 2 if pos < 2 else 1


def title_text(state, cat, prog, tid):
    if not tid:
        return ""
    for a in cat.get("achievements") or []:
        if a.get("id") == tid:
            return a.get("title") or ""
    parts = str(tid).split(":")
    kind, key, ev = (parts + ["", "", ""])[:3]
    if kind == "act":
        v = (prog.get("acts") or {}).get(key)
        no = act_no_of(state, key, v)
        if not v or no is None:
            return ""
        tier = 0 if v.get("league") == "grandmaster" else (v.get("tier") or tier_from_mmr(state, v.get("league"), v.get("mmr") or 0))
        return f"{act_tag(no)} {W.LNAME.get(v.get('league'), v.get('league'))}" + (f" {tier}" if tier else "")
    if kind == "champ":
        v = (prog.get("champ") or {}).get(key)
        no = act_no_of(state, key, v)
        if not v or no is None or not ((v.get("won") or {}).get(ev, 0) > 0):
            return ""
        if ev == "kwc":
            return f"E{no // 3 + 1} KWC Champion"
        return f"{act_tag(no)} {W.TROPHY_KIND.get(ev, ev)} Champion"
    if kind == "pro":
        v = (prog.get("pro") or {}).get(key)
        no = act_no_of(state, key, v)
        if not v or no is None or v.get("tier") != "t1":
            return ""
        return f"{act_tag(no)} T1 Pro"
    return ""


def title_choices(state, cat, g):
    out = [(a["id"], a["title"]) for a in (cat.get("achievements") or []) if a.get("title") and (g.get("achievements") or {}).get(a["id"])]
    recent = lambda o: sorted((o or {}).keys(), reverse=True)
    for k in recent(g.get("champ")):
        for ev in ((g["champ"][k] or {}).get("won") or {}):
            tid = f"champ:{k}:{ev}"
            t = title_text(state, cat, g, tid)
            if t:
                out.append((tid, t))
    for k in recent(g.get("pro")):
        tid = f"pro:{k}"
        t = title_text(state, cat, g, tid)
        if t:
            out.append((tid, t))
    for k in recent(g.get("acts")):
        tid = f"act:{k}"
        t = title_text(state, cat, g, tid)
        if t:
            out.append((tid, t))
    return out


def pro_title(tid):
    return bool(re.match(r"^pro:|^champ:[^:]+:(kwc|pro_league)$|^(turn_pro|kwc_champ|pro_league_champ)$", str(tid or "")))


def title_of(state, cat, prog):
    return title_text(state, cat, prog, prog.get("title")) if prog and prog.get("title") else ""


PRO_MARK_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 16 16"><defs><linearGradient id="pmg" x1="0" y1="0" x2="1" y2="1">'
                '<stop offset="0" stop-color="#ffe08a"/><stop offset="1" stop-color="#b07a1a"/></linearGradient></defs>'
                '<path d="M8 .8 14.6 3v5.1c0 3.6-2.7 6.2-6.6 7.4C4.1 14.3 1.4 11.7 1.4 8.1V3z" fill="url(#pmg)"/>'
                '<path d="M8 3.6l1.3 2.7 3 .4-2.2 2.1.5 3L8 10.4l-2.6 1.4.5-3-2.2-2.1 3-.4z" fill="#3a2606"/></svg>')


def pro_mark(size=15):
    return W.Svg(PRO_MARK_SVG, size, tip="Pro: plays in the Pro League this act")


def level_bar(label_widget, lv, main=False):
    """'Account   Level 7  120 / 1000 XP' over a bar (old levelBar)."""
    w = QWidget()
    c = QVBoxLayout(w)
    c.setContentsMargins(0, 12, 0, 0)
    c.setSpacing(6)
    lvl = lv.get("level", 1)
    right = f'<b>Level {lvl}</b> <span style="color:{C["mute"]}">' + ("max" if lvl >= 100 else f'{lv.get("into", 0)} / {lv.get("need", 1)} XP') + "</span>"
    rl = rich(right, wrap=False)
    if not main:
        rl.setStyleSheet("font-size:13.5px;")
    c.addLayout(W.hbox(label_widget, None, rl))
    frac = 1.0 if lvl >= 100 else (lv.get("into", 0) / max(1, lv.get("need", 1)))
    c.addWidget(W.Bar(frac, 10 if main else 6))
    return w


def _race_label(race):
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(6)
    h.addWidget(W.race_chip(race))
    h.addWidget(W.label(W.cap(race), wrap=False))
    return w


class AchCard(QFrame):
    def __init__(self, a, got_ts):
        super().__init__()
        self.got = bool(got_ts)
        c = QVBoxLayout(self)
        c.setContentsMargins(11, 9, 11, 9)
        c.setSpacing(2)
        c.addWidget(W.label(a.get("name", ""), bold=True, size=13.5))
        d = W.label(a.get("desc", ""))
        d.setStyleSheet(f"font-size:12px; color:{C['mute']};")
        c.addWidget(d)
        if a.get("title"):
            t = W.label(f"Title: {a['title']}")
            t.setStyleSheet(f"font-size:11.5px; color:{C['violet2'] if self.got else C['dim']};")
            c.addWidget(t)
        self.setToolTip(("Unlocked " + datetime.fromtimestamp(got_ts).strftime("%x")) if got_ts else "Locked")
        if not self.got:
            from PySide6.QtWidgets import QGraphicsOpacityEffect
            eff = QGraphicsOpacityEffect(self)
            eff.setOpacity(0.5)
            self.setGraphicsEffect(eff)

    def paintEvent(self, e):
        p = QPainter(self)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if self.got:
            g = QLinearGradient(r.topLeft(), r.bottomRight())
            g.setColorAt(0, QColor("#1b1430"))
            g.setColorAt(0.7, QColor(C["night"]))
            p.setBrush(g)
            p.setPen(QPen(QColor(C["violet"]), 1))
        else:
            p.setBrush(QColor(C["night"]))
            p.setPen(QPen(QColor(C["line"]), 1))
        p.drawRect(r)


class AchGrid(QWidget):
    """Achievement cards in equal columns at least 190 px wide (old .achs grid)."""

    def __init__(self, cards):
        super().__init__()
        self.cards = cards
        self.g = QGridLayout(self)
        self.g.setContentsMargins(0, 0, 4, 0)
        self.g.setSpacing(8)
        self._n = None
        self._place(600)

    def _place(self, width):
        n = max(1, (width + 8) // (190 + 8))
        if n == self._n:
            return
        self._n = n
        for c in self.cards:
            self.g.removeWidget(c)
        for i, c in enumerate(self.cards):
            self.g.addWidget(c, i // n, i % n)
        for i in range(8):
            self.g.setColumnStretch(i, 1 if i < n else 0)

    def resizeEvent(self, e):
        self._place(e.size().width())
        super().resizeEvent(e)


def progress_panels(page, p, cat, mine, on_title=None):
    """Levels (+ title picker, best league each act) and Achievements, side by side (old progressPanels)."""
    g = p.get("progress")
    if not g:
        return None
    st = page.state
    got = g.get("achievements") or {}
    lst = cat.get("achievements") or []
    cols = W.Columns((1, 1))
    lv = W.Panel("Levels")
    lv.add(level_bar(W.label("Account"), g.get("account") or {}, main=True))
    for r in ("terran", "zerg", "protoss"):
        lv.add(level_bar(_race_label(r), (g.get("races") or {}).get(r) or {}))
    note = W.label("XP comes from rated games: 100 for playing, 60 for a win, up to 60 for time played, 40 for a placement game, "
                   "100 for your first win of the day.", muted=True, small=True)
    note.setContentsMargins(0, 10, 0, 0)
    lv.add(note)
    if mine:
        titles = title_choices(st, cat, g)
        sel = W.combo([("", "None")] + titles, g.get("title") or "", on_change=on_title)
        sel.setObjectName("titlesel")
        row = [W.label("Title", muted=True, small=True, wrap=False), sel]
        if not titles:
            row.append(W.label("Finish placements, win a tournament or unlock achievements to earn titles.", muted=True, small=True))
        lv.add(W.hbox(*row, None, spacing=6, margins=(0, 8, 0, 0)))
        page.title_sel = sel
    acts = sorted((g.get("acts") or {}).items())
    if acts:
        lv.add(W.h3("Best league each act"))
        badges = []
        for k, v in acts:
            no = act_no_of(st, k, v)
            b = QWidget()
            c = QVBoxLayout(b)
            c.setContentsMargins(0, 0, 0, 0)
            c.setSpacing(2)
            c.addWidget(W.emblem(v.get("league"), v.get("tier") or 1, 34), 0, Qt.AlignHCenter)
            t = W.label(k if no is None else act_tag(no), align=Qt.AlignHCenter, wrap=False)
            t.setStyleSheet(f"font-size:11px; color:{W.league_color(v.get('league'))};")
            c.addWidget(t)
            b.setToolTip(f"Best league in {k}: {v.get('mmr')} MMR")
            badges.append(b)
        lv.add(W.flow(badges, spacing=6))
    cols.cols[0].addWidget(lv)
    n = sum(1 for a in lst if got.get(a.get("id")))
    ach = W.Panel("Achievements", extra=f"{n} of {len(lst)}")
    if lst:
        grid = AchGrid([AchCard(a, got.get(a.get("id"))) for a in lst])
        ach.add(scroll_box(grid, 420))
    else:
        ach.add(W.empty("Nothing to show yet."))
    cols.cols[1].addWidget(ach)
    return cols.finish()


def earned_panel(e, cat):
    """What the last rated game earned: XP, level-ups, achievements (old earnedPanel)."""
    if not e:
        return None
    p = EarnedPanel()
    parts = " · ".join(f"{k} {v}" for k, v in (e.get("parts") or []))
    p.add(W.hbox(W.h2(f"+{e.get('xp', 0)} XP"), None, W.label(parts, muted=True, small=True)))
    if (e.get("level") or 0) > (e.get("level_before") or 0):
        p.add(W.label(f"Account level {e.get('level_before')} to {e.get('level')}"))
    if (e.get("race_level") or 0) > (e.get("race_level_before") or 0):
        p.add(W.label(f"{W.cap(e.get('race'))} level {e.get('race_level_before')} to {e.get('race_level')}"))
    by_id = {a.get("id"): a for a in (cat.get("achievements") or [])}
    for aid in e.get("achievements") or []:
        a = by_id.get(aid)
        if not a:
            continue
        html = f'Achievement: <b>{W.esc(a.get("name"))}</b> <span style="color:{C["mute"]}">{W.esc(a.get("desc"))}</span>'
        if a.get("title"):
            html += f' You can now wear the title <b>{W.esc(a["title"])}</b>.'
        p.add(rich(html))
    return p


class EarnedPanel(W.Panel):
    def __init__(self):
        super().__init__(pad=(22, 18, 22, 18), spacing=8)

    def paintEvent(self, e):
        p = QPainter(self)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, QColor("#1b1430"))
        g.setColorAt(0.6, QColor(C["panel"]))
        p.setBrush(g)
        p.setPen(QPen(QColor(C["violet"]), 1))
        p.drawRect(r)


# ============================================================================ popups (promotion, trophy)
class Popup(QDialog):
    """A dark frameless box in the middle of the window (old #modal)."""

    def __init__(self, win):
        super().__init__(win)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setModal(True)
        self.setObjectName("popup")
        self.setStyleSheet(f"QDialog#popup {{ background:{C['panel']}; border:1px solid {C['violet']}; }}")
        self.col = QVBoxLayout(self)
        self.col.setContentsMargins(40, 34, 40, 30)
        self.col.setSpacing(10)
        self.setMinimumWidth(460)

    def center(self, w, a=Qt.AlignHCenter):
        self.col.addWidget(w, 0, a)
        return w

    def showEvent(self, e):
        super().showEvent(e)
        pw = self.parentWidget()
        if pw is not None:
            g = pw.geometry()
            self.adjustSize()
            self.move(g.x() + (g.width() - self.width()) // 2, g.y() + (g.height() - self.height()) // 2)


def seen_once(win, key):
    """True the first time a key is asked for (kept in the window's prefs, like the old localStorage flags)."""
    if win.prefs.get(key):
        return False
    win.prefs[key] = 1
    win.save_prefs()
    return True


def league_key(label):
    return W.league_key(label)


def maybe_promotion(page, m, rt):
    """A promotion gets its own moment, once, right after the game that earned it."""
    if not rt or not rt.get("league"):
        return None
    placed = bool(rt.get("placement") and rt.get("ranked"))
    frm, to = league_key(rt.get("league_before")), league_key(rt.get("league"))
    up = placed or (rt.get("league_before") and to in LEAGUE_UP and frm in LEAGUE_UP and LEAGUE_UP.index(to) > LEAGUE_UP.index(frm))
    if not up or time.time() - (m.get("ts") or 0) > 900 or not seen_once(page.win, f"kl_promo_{m.get('id')}"):
        return None
    tm = re.search(r"(\d)$", str(rt.get("league")))
    tier = int(tm.group(1)) if tm else 1
    d = Popup(page.win)
    d.center(W.emblem(to, tier, 150))
    d.center(W.label("Placed" if placed else "Promoted", display=True, size=40, align=Qt.AlignHCenter))
    d.center(W.label(rt.get("league"), display=True, size=24, color=W.league_color(to), align=Qt.AlignHCenter))
    d.center(W.label(f"Your placements are done. {rt.get('after')} MMR, rank {rt.get('rank')}." if placed
                     else f"Up from {rt.get('league_before')}. {rt.get('after')} MMR, rank {rt.get('rank')}.", muted=True, align=Qt.AlignHCenter))
    ok = W.Button("Nice", d.accept, kind="red")
    ok.setObjectName("promook")
    d.center(ok)
    d.show()
    return d


def maybe_trophy(page, m, e):
    """A trophy gets a reveal, once, right after the game that won it. Returns the dialog (or None)."""
    if not e or not e.get("place") or not e.get("kind"):
        return None
    if time.time() - (m.get("ts") or 0) > 900 or not seen_once(page.win, f"kl_trophy_{m.get('id')}"):
        return None
    champ = e["place"] == "Champion"
    d = Popup(page.win)
    d.center(W.trophy(e["kind"], e["place"], 170))
    d.center(W.label("Champion" if champ else "Trophy earned", display=True, size=40, align=Qt.AlignHCenter))
    d.center(W.label(e.get("name", ""), display=True, size=24, align=Qt.AlignHCenter))
    txt = (("You are the Kuro World Cup champion. The trophy is on your shelf." if e["kind"] == "kwc" else "You won it. The trophy is on your shelf.")
           if champ else f"You finished {e['place']}. It is on your trophy shelf.")
    d.center(W.label(txt, muted=True, align=Qt.AlignHCenter))
    ok = W.Button("Nice", d.accept, kind="red")
    shelf = W.Button("See my shelf", lambda: (d.accept(), page.go("profile/0")))
    d.col.addLayout(W.hbox(None, ok, shelf, None, spacing=10))
    d.show()
    return d


class Grid(QWidget):
    """Equal columns with rows lined up (the old .g2e / .g3 grids); one column when the page is narrow."""

    def __init__(self, widgets, n=2, spacing=20, breakpoint=1000):
        super().__init__()
        self.ws, self.n, self.bp = list(widgets), n, breakpoint
        self.g = QGridLayout(self)
        self.g.setContentsMargins(0, 0, 0, 0)
        self.g.setSpacing(spacing)
        self._cur = None
        self._place(n)

    def _place(self, n):
        if n == self._cur:
            return
        self._cur = n
        for w in self.ws:
            self.g.removeWidget(w)
        for i, w in enumerate(self.ws):
            self.g.addWidget(w, i // n, i % n)
        for c in range(max(self.n, 1)):
            self.g.setColumnStretch(c, 1 if c < n else 0)

    def resizeEvent(self, e):
        self._place(self.n if e.size().width() >= self.bp else 1)
        super().resizeEvent(e)


class HScroll(QScrollArea):
    """Scrolls sideways when its content is wider than the page (the old overflow-x:auto); as tall as its content."""

    def __init__(self, inner):
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setWidget(inner)
        self.inner = inner
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def _fit(self):
        h = self.inner.sizeHint().height()
        if self.horizontalScrollBar().isVisible():
            h += self.horizontalScrollBar().height()
        self.setFixedHeight(h)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def showEvent(self, e):
        super().showEvent(e)
        self._fit()
