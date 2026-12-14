"""Things that cover the window: the modal box (onboarding, the act recap, promotion / trophy / turned-pro moments) and
the base the match flow overlay is built on (qt/flow.py). Same as the old #modal and #overlay.

Other pages use:
    from ..popups import maybe_trophy, maybe_promotion        # the match page, right after a game (old pageMatch)
    if not maybe_trophy(win, m, s.get("event")): maybe_promotion(win, m, rt)
    modal_open(win)                                         # a modal is on screen

Each moment shows once: the old app kept that in localStorage; here it is kept in the window prefs (window.json)."""
import time

from PySide6.QtCore import QEasingCurve, QPointF, QPropertyAnimation, Qt, QEvent, QObject
from PySide6.QtGui import QColor, QPainter, QRadialGradient
from PySide6.QtWidgets import (QFrame, QGraphicsDropShadowEffect, QGraphicsOpacityEffect, QHBoxLayout,
                               QScrollArea, QVBoxLayout, QWidget)

from .. import brand
from . import widgets as W
from .theme import C, font

PRO_MARK_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" width="{s}" height="{s}" viewBox="0 0 16 16"><defs><linearGradient id="pmg" x1="0" y1="0" x2="1" y2="1">'
                '<stop offset="0" stop-color="#ffe08a"/><stop offset="1" stop-color="#b07a1a"/></linearGradient></defs>'
                '<path d="M8 .8 14.6 3v5.1c0 3.6-2.7 6.2-6.6 7.4C4.1 14.3 1.4 11.7 1.4 8.1V3z" fill="url(#pmg)"/>'
                '<path d="M8 3.6l1.3 2.7 3 .4-2.2 2.1.5 3L8 10.4l-2.6 1.4.5-3-2.2-2.1 3-.4z" fill="#3a2606"/></svg>')
LEAGUE_UP = ["bronze", "silver", "gold", "platinum", "diamond", "masters", "grandmaster"]


# ============================================================================ the cover
class _Follow(QObject):
    """Keeps a cover the size of the window's central widget."""

    def __init__(self, cover):
        super().__init__(cover)
        self.cover = cover

    def eventFilter(self, obj, e):
        if e.type() == QEvent.Resize:
            self.cover.setGeometry(obj.rect())
        return False


class Cover(QWidget):
    """A dark layer over the whole window (sidebar included) with a centred box. Clicks do not go through."""

    def __init__(self, win, alpha=0xe6, box_width=560, panel=True):
        root = win.centralWidget()
        super().__init__(root)
        self.win, self.alpha, self.box_width = win, alpha, box_width
        self.setAttribute(Qt.WA_StyledBackground, False)
        root.installEventFilter(_Follow(self))
        self.setGeometry(root.rect())
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 20, 20, 20)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet("QScrollArea { background: transparent; } QScrollArea > QWidget > QWidget { background: transparent; }")
        self.scroll.viewport().setAutoFillBackground(False)
        self.box = W.Panel(cut=True, pad=(32, 30, 32, 30), spacing=10) if panel else QWidget()
        if not panel:
            self.box.body = QVBoxLayout(self.box)
            self.box.body.setContentsMargins(0, 0, 0, 0)
            self.box.body.setSpacing(12)
        holder = QWidget()
        hl = QHBoxLayout(holder)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.addStretch(1)
        hl.addWidget(self.box, 100)
        hl.addStretch(1)
        self.scroll.setWidget(holder)
        outer.addStretch(1)
        outer.addWidget(self.scroll, 0)
        outer.addStretch(1)
        self.body = self.box.body
        self.hide()

    def _fit(self, later=True):
        w = max(200, min(self.box_width, int(self.width() * 0.92)))
        self.box.setFixedWidth(w)
        lay = self.box.layout()
        if lay is not None:
            lay.invalidate()
            lay.activate()
        h = self.box.sizeHint().height()
        if lay is not None and lay.hasHeightForWidth():
            h = max(h, lay.totalHeightForWidth(w))
        self.scroll.setFixedHeight(min(int(self.height() * 0.92), h + 4))
        if later:
            from PySide6.QtCore import QTimer
            QTimer.singleShot(0, lambda: self._fit(False) if self.isVisible() else None)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit(False)

    def clear(self):
        while self.body.count():
            it = self.body.takeAt(0)
            if it.widget() is not None:
                it.widget().hide()
                it.widget().deleteLater()
            elif it.layout() is not None:
                _drop(it.layout())

    def add(self, w):
        if hasattr(w, "addWidget") and not isinstance(w, QWidget):
            self.body.addLayout(w)
        else:
            self.body.addWidget(w)
        return w

    def open(self):
        self.setGeometry(self.parentWidget().rect())
        self.show()
        self.raise_()
        self._fit()

    def paintEvent(self, e):
        p = QPainter(self)
        c = QColor("#050408")
        c.setAlpha(self.alpha)
        p.fillRect(self.rect(), c)

    def mousePressEvent(self, e):
        e.accept()


def _drop(lay):
    while lay.count():
        it = lay.takeAt(0)
        if it.widget() is not None:
            it.widget().deleteLater()
        elif it.layout() is not None:
            _drop(it.layout())
    lay.deleteLater()


# ============================================================================ the modal
def _modal(win):
    m = getattr(win, "_modal", None)
    if m is None:
        m = win._modal = Cover(win, alpha=0xe6, box_width=560)
    return m


def modal_open(win):
    m = getattr(win, "_modal", None)
    return bool(m is not None and m.isVisible())


def close_modal(win):
    m = getattr(win, "_modal", None)
    if m is not None:
        m.hide()
        m.clear()


def show_modal(win, build, width=560):
    """build(cover) fills the box; the box is shown over everything (the match flow included)."""
    m = _modal(win)
    m.box_width = width
    m.clear()
    build(m)
    m.open()
    return m


def _seen(win, key):
    seen = win.prefs.setdefault("seen", {})
    if seen.get(key):
        return True
    seen[key] = 1
    win.save_prefs()
    return False


def _centered(w):
    return W.hbox(None, w, None)


class Shine(QWidget):
    """The soft glow behind a trophy or the pro mark (.trophy-reveal .shine)."""

    def __init__(self, child, size=340, color="#f3cd62"):
        super().__init__()
        self.color = QColor(color)
        self.setFixedSize(size, int(child.height() + 40))
        child.setParent(self)
        child.move((size - child.width()) // 2, 20)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QPointF(self.width() / 2, self.height() / 2)
        g = QRadialGradient(c, self.width() / 2)
        a = QColor(self.color)
        a.setAlpha(70)
        g.setColorAt(0, a)
        a2 = QColor(self.color)
        a2.setAlpha(0)
        g.setColorAt(1, a2)
        p.setBrush(g)
        p.setPen(Qt.NoPen)
        p.drawEllipse(c, self.width() / 2, self.height() / 2)


def _glow(w, color="#a78bfa", alpha=0x88):
    eff = QGraphicsDropShadowEffect(w)
    c = QColor(color)
    c.setAlpha(alpha)
    eff.setColor(c)
    eff.setBlurRadius(44)
    eff.setOffset(0, 0)
    w.setGraphicsEffect(eff)
    return w


def _fade_in(w, delay=0, ms=600):
    eff = QGraphicsOpacityEffect(w)
    eff.setOpacity(0.0)
    w.setGraphicsEffect(eff)
    a = QPropertyAnimation(eff, b"opacity", w)
    a.setDuration(ms)
    a.setStartValue(0.0)
    a.setEndValue(1.0)
    a.setEasingCurve(QEasingCurve.OutCubic)
    from PySide6.QtCore import QTimer
    QTimer.singleShot(delay, a.start)
    w._fade = a
    return w


def _promo_box(m, art, word, league, league_color, text, buttons):
    """.promo: the art, a small spaced word, the big league line, a muted sentence, the buttons."""
    m.add(_centered(art))
    wl = W.label(word.upper(), muted=True, align=Qt.AlignCenter, size=13)
    f = wl.font()
    f.setLetterSpacing(f.SpacingType.AbsoluteSpacing, 4)
    wl.setFont(f)
    m.add(_fade_in(wl, 500))
    ll = W.label(league, bold=True, size=34, align=Qt.AlignCenter, color=league_color)
    ll.setFont(font(34, 800))
    m.add(_fade_in(ll, 700))
    m.add(_fade_in(W.label(text, muted=True, align=Qt.AlignCenter), 900))
    m.add(W.hbox(None, *buttons, None, spacing=10))


# ============================================================================ the moments
def maybe_promotion(win, m, rt):
    """A promotion gets its own moment, once, right after the game that earned it. m: the match, rt: its rating info."""
    if not rt or not rt.get("league"):
        return
    placed = bool(rt.get("placement") and rt.get("ranked"))
    frm, to = W.league_key(rt.get("league_before")), W.league_key(rt.get("league"))
    up = placed or bool(rt.get("league_before") and (LEAGUE_UP.index(to) if to in LEAGUE_UP else -1) > (LEAGUE_UP.index(frm) if frm in LEAGUE_UP else -1))
    if not up or time.time() - (m.get("ts") or 0) > 900 or _seen(win, "kl_promo_%s" % m.get("id")):
        return
    import re
    t = re.search(r"(\d)$", str(rt["league"]))
    tier = int(t.group(1)) if t else 1

    def build(c):
        text = (f"Your placements are done. {rt.get('after')} MMR, rank {rt.get('rank')}." if placed
                else f"Up from {rt.get('league_before')}. {rt.get('after')} MMR, rank {rt.get('rank')}.")
        ok = W.Button("Nice", lambda: close_modal(win), kind="red")
        _promo_box(c, _glow(W.emblem(to, tier, 150)), "Placed" if placed else "Promoted", str(rt["league"]),
                   W.league_color(to), text, [ok])
    show_modal(win, build)


def maybe_trophy(win, m, e):
    """A trophy gets a reveal, once, right after the game that won it. Returns True when it was shown."""
    if not e or not e.get("place") or not e.get("kind"):
        return False
    if time.time() - (m.get("ts") or 0) > 900 or _seen(win, "kl_trophy_%s" % m.get("id")):
        return False
    champ = e["place"] == "Champion"

    def build(c):
        if champ:
            text = ("You are the Kuro World Cup champion. The trophy is on your shelf." if e["kind"] == "kwc"
                    else "You won it. The trophy is on your shelf.")
        else:
            text = f"You finished {e['place']}. It is on your trophy shelf."

        def shelf():
            close_modal(win)
            win.go("profile/0")
        art = Shine(_glow(W.Svg(W.trophy_svg(e["kind"], e["place"], 170), 170)))
        _promo_box(c, art, "Champion" if champ else "Trophy earned", str(e.get("name") or ""), C["text"], text,
                   [W.Button("Nice", lambda: close_modal(win), kind="red"), W.Button("See my shelf", shelf)])
    show_modal(win, build)
    return True


def maybe_turned_pro(win):
    """Once per act, the first time the app opens as a pro: a moment for making the Pro League."""
    st = win.state or {}
    if not (st.get("player") or {}).get("pro") or modal_open(win):
        return
    if _seen(win, "kl_pro_" + str((st.get("season") or {}).get("key") or "")):
        return

    def build(c):
        def events():
            close_modal(win)
            win.go("events")
        art = Shine(_glow(W.Svg(PRO_MARK_SVG.format(s=150), 150)))
        _promo_box(c, art, "You are a pro", "Pro League, tier 1", C["text"],
                   "Your bracket opens every Saturday at 20:00. Stay out of the bottom 4 this act to keep your spot, and be a pro "
                   "in an episode's last act to play the Kuro World Cup.",
                   [W.Button("Let's go", lambda: close_modal(win), kind="red"), W.Button("Tournaments", events)])
    show_modal(win, build)


def show_recap(win, r):
    """The act that just ended, once, the first time the app opens in the new act."""
    win._recap_shown = True
    if modal_open(win):
        return

    def done():
        close_modal(win)
        if win.state:
            win.state["recap"] = None
        win.api.post("recap_done", {}, ok=lambda _r: None, fail=lambda _e: None)    # (shown again next time)

    def build(c):
        name = (r.get("name") or "").split(" (")[0] if r.get("name") else "Last act"
        c.add(W.h2(f"{name} is over"))
        txt = f"{r.get('games', 0)} rated games, {r.get('wins', 0)} wins and {r.get('losses', 0)} losses."
        if r.get("final"):
            txt += f" You finished {r['final']}" + (f", rank {r['rank']}" if r.get("rank") else "") + "."
        c.add(W.label(txt, muted=True))
        t = W.Table([("Race", "", 1), ("W–L", "r"), ("Best MMR", "r"), ("Best league", "")])
        for x in r.get("races") or []:
            chip = W.wrap(W.hbox(W.race_chip(x.get("race")), W.label(W.cap(x.get("race") or ""), wrap=False), None, spacing=6))
            lg = W.color_span(x["league"], W.league_color(x.get("league_key"))) if x.get("league") else W.color_span("Unranked", C["mute"])
            t.add([chip, f"{x.get('wins', 0)}–{x.get('games', 0) - x.get('wins', 0)}", x.get("peak") or "–", lg], rich={3})
        c.add(t)
        items = []
        if r.get("best_streak"):
            items.append((f"W{r['best_streak']}", "best streak"))
        if r.get("best_win"):
            items.append((str(r["best_win"].get("mmr")), f"best win, {r['best_win'].get('name')}"))
        if r.get("rival"):
            items.append((f"{r['rival'].get('w')}–{r['rival'].get('l')}", f"vs {r['rival'].get('name')}"))
        if items:
            c.add(W.tiles(items, min_w=120))
        c.add(W.hbox(W.Button("On to the new act", done, kind="red"), None))
    show_modal(win, build)


# ============================================================================ onboarding
def show_onboarding(win):
    """The first-run box (old showOnboarding): name, race, server. On the shared ladder: join with a name for good."""
    if modal_open(win):
        return
    st0 = win.state or {}
    sel = dict(race="terran", league="unsure", region=(st0.get("player") or {}).get("region") or "NA", typed=None)

    def draw(c):
        st = win.state or {}
        shared = bool((st.get("shared") or {}).get("on"))
        if sel["typed"] is None:
            nm = (st.get("player") or {}).get("name")
            sel["typed"] = nm if shared and nm != "Player" else ""
        if shared:
            c.add(W.h1("Join the shared ladder"))
            c.add(W.label("One ladder for you and your friends: the same 1,500 bots, the same standings, and you can see each other's "
                          "rank and games. It has its own save, so your private ladder is untouched.", muted=True))
            title = "Your name on the shared ladder"
        else:
            c.add(W.h1(f"Welcome to {brand.NAME}"))
            c.add(W.label("A private ranked ladder against 1,000 bots that play, tilt and type like people. Episode 1, Act 1 starts now "
                          "and everybody is unranked.", muted=True))
            title = "Your name"
        name = W.line_edit("KuRo", sel["typed"], max_len=16)
        name.setObjectName("oname")
        name.textChanged.connect(lambda t: sel.__setitem__("typed", t))
        c.add(W.field(title, name))
        if shared:
            c.add(W.label("Everyone on the shared ladder sees this name, and it can't be changed later.", muted=True, small=True))
        race = W.Seg([(r, W.cap(r)) for r in ("terran", "zerg", "protoss", "random")], sel["race"],
                     lambda v: sel.__setitem__("race", v))
        race.setObjectName("orace")
        c.add(W.field("Your race", W.wrap(W.hbox(race, None))))
        for t in ("Everyone starts on the same hidden MMR, bots included. Your five placement games are worth 300 to 500 MMR each, so "
                  "your results alone decide where you land. Bots start from that same line and unlock their skill only by playing.",
                  "Each league is a set MMR line, the same for everyone. Grandmaster is the top 50 players who have reached the Masters "
                  "line. MMR comes only from results against the rest of the ladder, so the same league takes more skill as everyone improves.",
                  "The ladder runs in acts and episodes. An act is a calendar month and ends in a soft reset: every MMR moves a quarter of "
                  "the way back to the start, then five small placement games. Every third act opens a new episode, a hard reset with "
                  "everyone back on the starting MMR."):
            c.add(W.label(t, muted=True, small=True))
        reg = W.Seg([(k, n) for k, n in W.RNAME.items()], sel["region"], lambda v: sel.__setitem__("region", v))
        reg.setObjectName("oregion")
        c.add(W.field("Which server do you usually play on?", W.wrap(W.hbox(reg, None))))

        def go_():
            import re
            nm = name.text().strip()
            # on the shared ladder the name is for good: never join under a default one because the box was left empty
            if shared and len(re.sub(r"[^\w\- ]", "", nm).strip()) < 2:
                win.toast("Type the name you want on the shared ladder first (2 letters or more).")
                name.setFocus()
                return
            gob.setEnabled(False)

            def ok(state):
                win.state = state
                close_modal(win)
                win.refresh_state(then=lambda: win.go(win.route or "play", push=False))

            def fail(e):
                gob.setEnabled(True)
                win.toast(e)
            win.api.post("onboard", dict(name=nm or "Player", race=sel["race"], league=sel["league"], region=sel["region"]), ok=ok, fail=fail)

        def back():
            def after(*_):
                close_modal(win)
                win.state = None
                win.refresh_state(then=lambda: win.go(win.route or "play", push=False))
            win.api.post("mode", dict(online=False), ok=after, fail=lambda e: (win.toast(e), after()))
        gob = W.Button("Join" if shared else "Start", go_, kind="red")
        gob.setObjectName("ogo")
        row = [gob]
        if shared:
            bb = W.Button("Back to my private ladder", back, kind="ghost")
            bb.setObjectName("oback")
            row.append(bb)
        c.add(W.hbox(*row, None))
        name.returnPressed.connect(go_)
    show_modal(win, draw)
