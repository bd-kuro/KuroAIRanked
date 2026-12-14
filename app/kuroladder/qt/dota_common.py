"""Pieces the Dota 2 pages share (lane "dota"): medal text and chips, the rank heading, match rows, the per-hero and
per-role split, the comparison with real players, the "set up first" gate and a dark yes/no question.

Only the Dota pages (qt/pages/dota_*.py) import this module."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QHBoxLayout, QHeaderView, QLabel, QMessageBox, QWidget

from . import widgets as W
from .theme import C, MEDAL


def medal_color(key, default=None):
    return MEDAL.get(key or "", default or C["mute"])


def medal_html(r):
    """medalText: the medal in its colour, bold. r: a row with medal and medal_key."""
    return W.color_span(r.get("medal"), medal_color(r.get("medal_key")), bold=True)


def medal_chip(key, text):
    """medalChip: a thin bordered word in the medal's colour."""
    return W.badge(text, MEDAL.get(key or "", MEDAL["uncalibrated"]))


def bold(text, color=None):
    """A bold word in a colour, as rich text (for Table cells marked rich)."""
    return W.color_span(text, C.get(color, color) if color else C["text"], bold=True)


def outcome_word(o):
    return "Win" if o == "win" else "Loss" if o == "loss" else "No result"


def outcome_color(o):
    return "win" if o == "win" else "loss" if o == "loss" else "mute"


def streak_cell(n):
    """streakTd: (text, colour) for a Table cell."""
    if n and n > 0:
        return (f"W{n}", "win")
    if n and n < 0:
        return (f"L{-n}", "loss")
    return ("–", "mute")


def dot_tip(r):
    d = W.dot("game" if r.get("in_game") else "on" if r.get("online") else "")
    d.setToolTip("In a game" if r.get("in_game") else "Online" if r.get("online") else "Offline")
    return d


class Table(W.Table):
    """W.Table plus bold cells: add(cells, bold={0, 3}) makes those columns' text bold (the old <b> in a cell), sized right."""

    def add(self, cells, on_click=None, me=False, rich=(), tip=None, bold=(), small=()):
        """bold / small: column indexes whose text is bold (<b>) or small (class="small", 13px)."""
        r = super().add(cells, on_click=on_click, me=me, rich=rich, tip=tip)
        self.__dict__.setdefault("_fonted", set()).update(set(bold) | set(small))
        for i in set(bold) | set(small):
            it = self.item(r, i)
            if it is not None:
                f = QFont(self.font())
                f.setBold(i in bold)
                if i in small:
                    f.setPixelSize(13)
                it.setFont(f)
        # Qt sizes ResizeToContents columns from plain item text only: bold items and widget cells (chips, rank bars,
        # names) get cut. Size every non-stretch column ourselves once the cells are polished.
        if not getattr(self, "_refit_due", False):
            self._refit_due = True
            QTimer.singleShot(0, self._refit_later)
        return r

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, self._refit_later)          # fonts and style sheets are final once the table is on screen

    def _refit_later(self):
        try:
            self._refit_due = False
            self._refit()
        except RuntimeError:        # the page (and this table) was closed before the timer fired
            pass

    def _refit(self):
        """Columns with widget cells get a fixed width from the polished widgets (text columns stay ResizeToContents).
        A stretch column keeps at least what its widest cell needs: when the table is too narrow it stops stretching
        and the table scrolls sideways instead of cutting names off."""
        hh = self.horizontalHeader()
        self._need = {}
        for i, c in enumerate(self.cols):
            ws = [self.cellWidget(r, i) for r in range(self.rowCount())]
            ws = [x for x in ws if x is not None]
            if not ws and i not in getattr(self, "_fonted", ()):
                continue
            w = 0 if hh.isHidden() else hh.sectionSizeHint(i)
            for cw in ws:
                cw.ensurePolished()
                for ch in cw.findChildren(QWidget):
                    ch.ensurePolished()
                if cw.layout() is not None:
                    cw.layout().invalidate()
                w = max(w, cw.sizeHint().width() + 24)       # + the item padding the style sheet puts around cell widgets
            w = max(w, self.sizeHintForColumn(i))            # the text cells, as Qt itself measures them (item fonts, padding)
            if len(c) > 2 and c[2]:
                self._need[i] = w
                continue
            hh.setSectionResizeMode(i, QHeaderView.Fixed)
            self.setColumnWidth(i, w)
        self._stretch_or_scroll()
        self._fit()

    def _stretch_or_scroll(self):
        need = getattr(self, "_need", None)
        if not need:
            return
        hh = self.horizontalHeader()
        others = sum(self.columnWidth(i) for i in range(self.columnCount()) if i not in need)
        room = self.viewport().width() - others
        tight = room < sum(need.values())
        for i, w in need.items():
            if tight:
                hh.setSectionResizeMode(i, QHeaderView.Fixed)
                self.setColumnWidth(i, w)
            else:
                hh.setSectionResizeMode(i, QHeaderView.Stretch)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._stretch_or_scroll()


class BareTable(Table):
    """A Table without the header row (the old <table><tbody> lists)."""

    def __init__(self, columns, row_h=None):
        super().__init__(columns, row_h)
        self.horizontalHeader().hide()

    def _fit(self):
        h = sum(self.rowHeight(i) for i in range(self.rowCount())) + 4
        if self.horizontalScrollBar().isVisible():
            h += self.horizontalScrollBar().height()
        self.setFixedHeight(h)


def rank_head(p, big=30):
    """The medal heading of the Play page and the profile: 'Crusader 4  2060 MMR' or 'Uncalibrated' + placements."""
    box = QWidget()
    col = W.vbox(spacing=2)
    box.setLayout(col)
    if p.get("ranked"):
        m = W.label(p.get("medal_name") or "", bold=True, size=big, color=medal_color(p.get("medal"), C["text"]), wrap=False)
        col.addLayout(W.hbox(m, W.label(f"{p.get('mmr')} MMR", muted=True, wrap=False), None, spacing=8, align=Qt.AlignBaseline))
    else:
        col.addWidget(W.label("Uncalibrated", bold=True, size=26))
        done = (p.get("placements_total") or 0) - (p.get("placements_left") or 0)
        col.addWidget(W.label(f"{done} of {p.get('placements_total')} placement games played", muted=True))
    return box


def head_card(small, title=None):
    """The red cut panel at the top of the profile pages: a small muted line, then a big name."""
    p = W.Panel(kind="red", cut=True, spacing=6)
    p.add(W.label(small, muted=True, small=True))
    if title is not None:
        t = W.label(title, display=True, size=34)
        p.add(t)
    return p


def match_rows(table, matches, go):
    """dotaMatchRows: Result, Hero, Role, MMR change, MMR, Length, When. Click a row for its score screen."""
    for m in matches:
        o = m.get("outcome")
        if o == "void":
            change, mmr = "", ""
        elif m.get("cup"):
            change, mmr = "cup", ""
        elif m.get("tmatch"):
            change, mmr = "team", ""
        elif m.get("placement"):
            change, mmr = "placement", ""
        else:
            change, mmr = W.signed(m.get("delta")), str(round(m.get("mmr_after") or 0))
        dcol = "win" if (m.get("delta") or 0) >= 0 else "loss"
        table.add([(outcome_word(o), outcome_color(o)), m.get("hero_name") or "?", (m.get("role_name") or "", "mute"),
                   (change, dcol), mmr, (W.fmt_dur(m.get("duration") or 0), "mute"), (W.ago(m.get("ts")), "mute")],
                  on_click=lambda mid=m.get("id"): go(f"dmatch/{mid}"), bold={0}, small={2, 5, 6})
    return table


def match_table(matches, go, header=True):
    cols = [("Result", ""), ("Hero", "", 1 if header else 0), ("Role", ""), ("MMR change", "r"), ("MMR", "r"), ("Length", "r"), ("When", "r")]
    t = Table(cols) if header else BareTable(cols)
    return match_rows(t, matches, go)


def split_panel(title, col, rows):
    """dotaSplit: games, record, win rate and average K/D/A by hero or by role."""
    p = W.Panel(title)
    if not rows:
        p.add(W.empty("Play a game first."))
        return p
    t = Table([(col, "", 1), ("Games", "r"), ("Record", "r"), ("Win rate", "r"), ("Average K/D/A", "r")])
    for r in rows:
        g = r.get("games") or 0
        w = r.get("wins") or 0
        avg = " / ".join(f"{(r.get(k) or 0) / g:.1f}" for k in ("k", "d", "a")) if g else "–"
        t.add([r.get("name") or "", str(g), f"{w}–{g - w}", W.pct(w, g - w), avg], bold={0})
    p.add(t)
    return p


def compare_panel(L):
    """dotaCompare: you against the median real player of each medal, one row per number."""
    rows = L.get("compare") or []
    p = W.Panel("How you compare", extra=f"position {L.get('role')}, medians from real ranked games")
    if not rows:
        p.add(W.empty("No reference numbers."))
        return p
    medals = rows[0].get("medals") or []
    t = Table([("", "", 1), ("You", "r")] + [(m.get("name"), "r") for m in medals])
    for r in rows:
        name = bold(r.get("label"))
        if r.get("like"):
            name += " " + W.color_span(f"closest to {r['like']}", C["mute"])
        you = "–" if r.get("you") is None else _num(r["you"])
        t.add([name, you] + [("–" if m.get("v") is None else _num(m["v"]), "mute") for m in r.get("medals") or []], rich={0}, bold={1})
    p.add(t)
    sample = ", ".join(f"{k} {n}" for k, n in (L.get("sample") or {}).items())
    p.add(W.label(f"{L.get('source', '')}. Games read per medal: {sample}.", muted=True, small=True))
    return p


def _num(v):
    """Numbers as the old page printed them (JS: 48 not 48.0)."""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def ready(page, then):
    """dotaReady: load /dota; if the Dota profile is not set up yet, show the 'set up first' panel instead."""
    def ok(v):
        if not (v.get("profile") or {}).get("onboarded"):
            page.clear()
            p = W.Panel("Set up your Dota 2 ladder first")
            p.add(W.label("Pick a name and how much Dota you have played.", muted=True))
            p.add(W.hbox(W.Button("Set up", lambda: page.go("dota"), kind="red"), None))
            page.add(p)
            page.finish()
            return
        then(v)
    page.fetch("dota", None, ok=ok)


# ---------------------------------------------------------------- yes / no
def ask(parent, text):
    """confirm(): a dark Yes / No question. Returns True for Yes. Tests replace ASK to answer without a dialog."""
    if ASK is not None:
        return ASK(text)
    box = QMessageBox(parent)
    box.setWindowTitle("Confirm")
    box.setTextFormat(Qt.PlainText)
    box.setText(str(text))
    box.setIcon(QMessageBox.NoIcon)
    box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
    box.setDefaultButton(QMessageBox.No)
    box.setStyleSheet(f"QMessageBox {{ background:{C['panel']}; }} QLabel {{ color:{C['text']}; }}")
    return box.exec() == QMessageBox.Yes


ASK = None


def name_link(text, on_click, color=None):
    """A clickable bold name (the old <a href="#/dbot/7"><b>name</b></a>)."""
    b = W.link_button(text, on_click, color)
    f = b.font()
    f.setBold(True)
    b.setFont(f)
    return b


def row_widget(*items, spacing=6):
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(spacing)
    for it in items:
        if it is None:
            lay.addStretch(1)
        else:
            lay.addWidget(it)
    return w


def rich_label(html, small=False, muted=False):
    l = QLabel()
    l.setTextFormat(Qt.RichText)
    l.setText(html)
    l.setWordWrap(True)
    if small:
        l.setProperty("small", True)
    if muted:
        l.setProperty("muted", True)
    return l


def link(text, route):
    """An in-text link for link_label: <a href="route">text</a>, in the app's link colour."""
    return f'<a href="{W.esc(route)}" style="color:{C["violet2"]}; text-decoration:none;">{W.esc(text)}</a>'


def link_label(html, go, small=False, muted=False):
    """Rich text whose links open app routes (the old href="#/dfriends")."""
    l = rich_label(html, small=small, muted=muted)
    l.setTextInteractionFlags(Qt.LinksAccessibleByMouse)
    l.linkActivated.connect(lambda href: go(href))
    return l


def banner(text, kind="alert", buttons=(), rich=False):
    """W.Banner whose text takes the free width (so a short line does not wrap)."""
    b = W.Banner(text, kind=kind, buttons=buttons, rich=rich)
    row = b.body.itemAt(0).layout()
    row.setStretch(0, 1)
    row.setStretch(row.count() - 1, 0)
    return b


def hscroll(widget):
    """A row (e.g. the medal tabs) that scrolls sideways instead of making the page wider than the window."""
    from PySide6.QtWidgets import QFrame, QScrollArea
    sa = QScrollArea()
    sa.setWidget(widget)
    sa.setWidgetResizable(True)
    sa.setFrameShape(QFrame.NoFrame)
    sa.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
    sa.setFixedHeight(widget.sizeHint().height() + 12)
    return sa
