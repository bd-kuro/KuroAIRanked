"""SC2 Play (old pagePlay): the banners, the 'brand new ladder' panel, your rank, ranked / unranked and the race,
Find match, your last games, ladder news, who is in a game and who just finished. Refreshes every 20 seconds.

Also hangs the app-wide moments on the window (old render()): the onboarding box when the player is not onboarded
yet (whatever page the app opens on), the act recap, and the 'you are a pro' moment."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSpinBox, QWidget

from ... import brand
from .. import widgets as W
from ..common import mem
from ..flow import banner, queue, start_flow, update_banner
from ..popups import maybe_turned_pro, show_onboarding, show_recap
from ..shell import Page, hooks
from ..theme import C
from . import page

RACES = ("terran", "zerg", "protoss", "random")
STYLES = [("", "Any"), ("standard", "Standard"), ("macro", "Greedy macro"), ("allin", "All-in"), ("turtle", "Turtle"),
          ("harass", "Harasser"), ("cheese", "Cheeser"), ("timing", "Timing attacks")]


# ============================================================================ small pieces
def link(text, route, win, bold=True):
    """A name that opens a page (old <span class="link" onclick="go(...)">)."""
    l = QLabel()
    l.setTextFormat(Qt.RichText)
    w = "700" if bold else "500"
    l.setText(f'<a href="{W.esc(route)}" style="color:{C["text"]};text-decoration:none;font-weight:{w};">{W.esc(text)}</a>')
    l.setCursor(Qt.PointingHandCursor)
    l.linkActivated.connect(lambda r: win.go(r))
    l.setToolTip("")
    return l


class FeedRow(QFrame):
    """One line of a feed (.feed .it): items left to right, a dim time on the right, a line under it."""

    def __init__(self, items, right="", last=False, grow=False):
        super().__init__()
        self.setObjectName("feedit")
        if not last:
            self.setStyleSheet(f"QFrame#feedit {{ border-bottom: 1px solid {C['line']}; }}")
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 8, 0, 8)
        row.setSpacing(8)
        for it in items:
            row.addWidget(it, 1 if grow else 0)
        if not grow:
            row.addStretch(1)
        if right:
            row.addWidget(W.label(right, dim=True, small=True, wrap=False))


def feed_panel(title, rows, empty_text, grow=False):
    p = W.Panel(title, spacing=0)
    if not rows:
        p.add(W.empty(empty_text))
    for i, (items, right) in enumerate(rows):
        p.add(FeedRow(items, right, last=i == len(rows) - 1, grow=grow))
    return p


def news_panel(win, news):
    if not news:
        return None
    rows = []
    for n in news[:6]:
        if n.get("link"):
            it = link(n.get("text"), n["link"], win)
        elif n.get("ids") and n["ids"][0] is not None:
            it = link(n.get("text"), f"profile/{n['ids'][0]}", win)
        else:
            it = W.label(n.get("text"))
        it.setWordWrap(True)
        rows.append(([it], W.ago(n.get("ts"))))
    return feed_panel("Ladder news", rows, "", grow=True)


def match_cells(m):
    """One row of 'Your last games' (old matchRow): result, the matchup, map, length, MMR change, when."""
    o = m.get("outcome") or ""
    res = ("WIN", "win") if o == "win" else ("LOSS", "loss") if o == "loss" else (o.upper(), "mute")
    mu = W.wrap(W.hbox(W.race_chip(m.get("my_race")), W.label("vs", dim=True, wrap=False), W.race_chip(m.get("opp_race")),
                       W.label(m.get("opp_name") or "", bold=True, size=14, wrap=False), None, spacing=5))
    delta = m.get("delta") or 0
    num = (W.signed(delta), "win" if delta >= 0 else "loss")
    k = m.get("kind")
    if k == "friend":
        d = ("placement, friend", "mute") if m.get("placement") else ((num[0] + " friend", num[1]) if m.get("delta") else ("friend, not rated", "mute"))
    elif k == "ranked" and o in ("win", "loss"):
        d = ("placement", "mute") if m.get("placement") else num
    else:
        d = ("tournament" if k == "event" else "Legend League" if k == "legend" else str(k or ""), "mute")
    return [res, mu, (m.get("map_name") or "", "mute"), (W.fmt_dur(m.get("duration")), "mute"), d, (W.ago(m.get("ts")), "dim")]


def matches_table(win, rows):
    t = W.Table([("", ""), ("", "", 1), ("", ""), ("", ""), ("", "r"), ("", "r")])
    t.horizontalHeader().hide()
    for m in rows:
        r = t.add(match_cells(m), on_click=lambda mid=m.get("id"): win.go(f"match/{mid}"))
        for c in (0, 2, 3, 4, 5):
            t.item(r, c).setFont(W.font(13 if c == 5 else 14, 700 if c == 0 else 500))
    return t


# ============================================================================ the rank block
def rank_block(st, p):
    w = QWidget()
    row = QHBoxLayout(w)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(22)
    col = W.vbox(spacing=0)
    if not p.get("ranked"):
        total, left = p.get("placements_total") or 5, p.get("placements_left") or 0
        done = total - left
        row.addWidget(W.emblem("unranked", 0, 104), 0, Qt.AlignVCenter)
        col.addWidget(W.label("Unranked", display=True, size=40, color=W.LEAGUE["unranked"]))
        m = W.label(f"Placement {done} of {total}", display=True, size=22, color="mute")
        m.setContentsMargins(0, 8, 0, 0)
        col.addWidget(m)
        pips = W.Pips(["done" if i < done else "" for i in range(total)])
        pips.setContentsMargins(0, 10, 0, 0)
        col.addSpacing(10)
        col.addWidget(pips)
        n = W.label(f"Play {left} more ranked game{'' if left == 1 else 's'} to get your league and MMR.", muted=True, small=True)
        n.setContentsMargins(0, 8, 0, 0)
        col.addWidget(n)
        row.addLayout(col, 1)
        return w
    row.addWidget(W.emblem(p.get("league"), p.get("tier"), 104), 0, Qt.AlignVCenter)
    col.addWidget(W.label(p.get("league_name") or "", display=True, size=40, color=W.league_color(p.get("league"))))
    mm = QLabel()
    mm.setTextFormat(Qt.RichText)
    from .. import theme as T
    mm.setText(f'<span style="font-family:\'{T.DISPLAY}\';font-size:22px;color:{C["mute"]};">{p.get("mmr")} MMR </span>'
               f'<span style="font-family:\'{T.DISPLAY}\';font-size:15px;color:{C["dim"]};">rank {p.get("rank")} of {p.get("total")}</span>')
    mm.setContentsMargins(0, 8, 0, 0)
    col.addWidget(mm)
    if p.get("band_hi"):
        lo, hi, mmr = p.get("band_lo") or 0, p["band_hi"], p.get("mmr") or 0
        f = max(0.0, min(1.0, (mmr - lo) / ((hi - lo) or 1)))
        col.addSpacing(14)
        col.addWidget(W.Bar(f))
        col.addSpacing(6)
        col.addLayout(W.hbox(W.label(str(lo), muted=True, small=True, wrap=False), None,
                             W.label(f"{max(0, hi - mmr)} MMR to the next step up", muted=True, small=True, wrap=False), None,
                             W.label(str(hi), muted=True, small=True, wrap=False)))
    else:
        t = f"Grandmaster is the top 50 players who have reached Masters. You need {p.get('gm_cut')} MMR to get in right now."
        if (st.get("shared") or {}).get("on"):
            t += (" On the shared ladder the list is drawn once a day and an empty seat goes to whoever reaches Masters next; to stay "
                  "on it you play 15 ranked games every three weeks.")
        n = W.label(t, muted=True, small=True)
        n.setContentsMargins(0, 8, 0, 0)
        col.addWidget(n)
    row.addLayout(col, 1)
    return w


def race_standing(r):
    """Rich text: a race's league and MMR, its placements, or 'new'."""
    if r.get("ranked"):
        return W.color_span(r.get("league_name"), W.league_color(r.get("league"))) + " " + W.esc(r.get("mmr"))
    if r.get("played"):
        return W.color_span(f"placements {5 - (r.get('placements_left') or 0)}/5", C["mute"])
    return W.color_span("new", C["dim"])


def race_strip(rs):
    if not rs:
        return None
    box = QWidget()
    col = W.vbox(spacing=2)
    box.setLayout(col)
    items = []
    for r in rs:
        l = QLabel()
        l.setTextFormat(Qt.RichText)
        txt = race_standing(r)
        l.setText(f"<b>{txt}</b>" if r.get("active") else txt)
        l.setProperty("small", True)
        items.append(W.wrap(W.hbox(W.race_chip(r.get("race")), l, spacing=5)))
    fl = W.flow(items, spacing=14)
    col.addWidget(fl)
    col.addWidget(W.label("Each race has its own MMR and placements. Random counts as a race of its own.", dim=True, small=True))
    box.setContentsMargins(0, 8, 0, 0)
    return box


# ============================================================================ the page
@page("play")
class PlayPage(Page):
    def alive(self):
        """refresh_state's callback is not tied to the page: skip it when the person already moved on."""
        import shiboken6
        return shiboken6.isValid(self) and self.win.page is self

    def load(self, quiet=False):
        if not quiet and not self.win.state:
            self.busy()
        self.win.refresh_state(then=lambda: self.alive() and self.render())

    def render(self):
        win, st = self.win, self.win.state or {}
        if not st:
            return
        p = st.get("player") or {}
        c = st.get("current")
        S = mem(win, "play", mode="ranked", custom={})
        if c and c.get("phase") in ("found", "launching", "playing"):
            start_flow(win, c)
        y = win.area.verticalScrollBar().value()
        self.clear()
        sc2 = st.get("sc2") or {}
        sh = st.get("shared") or {}
        # ---- banners
        ub = update_banner(win)
        if ub:
            self.add(ub)
        if sh.get("on") and not sh.get("ok"):
            self.add(banner("The shared ladder can't be reached right now" + (f": {sh['error']}" if sh.get("error") else ".")
                              + " Ranked games can't start until it is back.", buttons=[W.Button("Try again", self.refresh)]))
        if sh.get("on") and sh.get("pending"):
            self.add(banner("Your last result has not reached the shared ladder yet. It is being sent again automatically.", kind="violet"))
        if sh.get("on") and sh.get("notice"):
            self.add(banner(sh["notice"], buttons=[W.Button("OK", self._dismiss)]))
        if not sc2.get("found"):
            self.add(banner("StarCraft II was not found on this PC.", buttons=[W.Button("Open settings", lambda: self.go("settings"))]))
        if (sc2.get("maps") or 0) < 3:
            self.add(banner(f"Map files are missing from the app's maps folder ({sc2.get('maps', 0)} found). Reinstall {brand.NAME} to get them back."))
        if c and c.get("phase") == "review":
            bs = [W.Button("Close it now", self._close_sc2)]
            if c.get("result_id"):
                bs.append(W.Button("Score screen", lambda rid=c["result_id"]: self.go(f"match/{rid}")))
            self.add(banner("Your StarCraft II window from the last game is still open, so you can look around. It closes when you start the next game.",
                              kind="violet", buttons=bs))
        if c and c.get("phase") == "done" and c.get("error"):
            self.add(banner(c["error"], buttons=[W.Button("OK", self._dismiss)]))
        ev = st.get("event") or {}
        if ev.get("waiting"):
            t = f"<b>{W.esc(ev.get('name'))}</b>, {W.esc(ev.get('round'))}: you play <b>{W.esc(ev.get('opponent'))}</b>"
            if (ev.get("bo") or 0) > 1:
                sc = ev.get("score") or [0, 0]
                t += f" (best of {ev['bo']}, {sc[0]}–{sc[1]})"
            pe = W.Button("Play this match", lambda: queue(win, "event", {}), kind="red")
            pe.setObjectName("playevent")
            self.add(banner(t + ".", kind="violet", rich=True, buttons=[pe, W.Button("Bracket", lambda: self.go(f"event/{ev.get('id')}"))]))
        win.sc2_race = p.get("race")
        # ---- a brand new ladder
        if (st.get("ranked_count") or 0) < 60:
            f = W.Panel("A brand new ladder")
            f.add(W.label(f"Everyone starts {(st.get('season') or {}).get('name', '').split(' (')[0]} unranked, bots included. "
                          f"{st.get('ranked_count', 0)} of {st.get('ladder_size', 0)} players have finished placements so far. Leagues fill "
                          "in as games get played, in real time, so the top of the ladder takes days to take shape.", muted=True))
            self.add(f)
        cols = W.Columns((1.45, 1), breakpoint=1000)
        L, R = cols.cols
        # ---- rank + record
        rk = W.Panel(kind="red", cut=True)
        rk.add(rank_block(st, p))
        sk = p.get("streak") or 0
        rec = W.tiles([(f"{p.get('s_wins', 0)}–{p.get('s_losses', 0)}", "this act"), (W.pct(p.get("s_wins", 0), p.get("s_losses", 0)), "win rate"),
                       (f"W{sk}" if sk > 0 else f"L{-sk}" if sk < 0 else "–", "streak", C["win"] if sk > 0 else C["loss"] if sk < 0 else None),
                       (str(p.get("season_peak")) if p.get("ranked") else "–", "act peak")], min_w=120)
        rec.setContentsMargins(0, 8, 0, 0)
        rk.add(rec)
        L.addWidget(rk)
        # ---- ranked / unranked, race, find match
        fp = W.Panel()
        modes = W.Seg([("ranked", "Ranked"), ("unranked", "Unranked")], S["mode"], self._mode)
        modes.setObjectName("modes")
        races = W.Seg([(r, W.cap(r)) for r in RACES], p.get("race"), self._race)
        races.setObjectName("races")
        self.races = races
        fp.add(W.wrap(W.hbox(modes, None, W.label("Play as", muted=True, small=True, wrap=False), races, spacing=8)))
        rs = race_strip(p.get("races"))
        if rs:
            fp.add(rs)
        self.custom = None
        if S["mode"] == "unranked":
            fp.add(self._custom(p, S))
        sub = ("Ranked games move your MMR. Your league follows your MMR straight away, up or down." if p.get("ranked") else "Ranked placement game.") \
            if S["mode"] == "ranked" else "Practice game."
        se = st.get("settings") or {}
        dm = se.get("display_mode")
        where = (f"in a {str(se.get('window_size') or '').replace('x', ' x ')} window" if dm == "windowed"
                 else "in windowed fullscreen" if dm == "borderless" else f"in fullscreen ({sc2.get('display') or 'your saved settings'})")
        find = W.Button("Find match", self._find, kind="big")
        find.setObjectName("find")
        self.find_btn = find
        fp.add(W.hbox(find, (W.label(f"{sub}\nOpens StarCraft II {where}.", muted=True, small=True), 1), spacing=20, margins=(0, 14, 0, 0)))
        L.addWidget(fp)
        # ---- your last games
        lg = W.Panel()
        lg.add(W.hbox(W.h2("Your last games"), None, W.link_button("All matches", lambda: self.go("matches"), color="mute")))
        recent = st.get("recent") or []
        lg.add(matches_table(win, recent) if recent else W.empty("You have not played yet. Pick a race and find a match."))
        L.addWidget(lg)
        # ---- right column
        np_ = news_panel(win, st.get("news"))
        if np_:
            R.addWidget(np_)
        live = []
        for g in (st.get("live") or [])[:7]:
            items = [W.race_chip(g.get("a_race")), link(g.get("a"), f"profile/{g.get('a_id')}", win), W.label("vs", dim=True, wrap=False),
                     W.race_chip(g.get("b_race")), link(g.get("b"), f"profile/{g.get('b_id')}", win)]
            if g.get("friend"):
                items.append(W.badge("friend", "red"))
            live.append((items, f"{g.get('map')} {W.fmt_dur(g.get('elapsed'))}"))
        R.addWidget(feed_panel("In a game right now", live, "Nobody is in a game right now."))
        feed = []
        for g in (st.get("feed") or [])[:9]:
            items = [W.race_chip(g.get("w_race")), link(g.get("winner"), f"profile/{g.get('winner_id')}", win), W.label("beat", dim=True, wrap=False),
                     link(g.get("loser"), f"profile/{g.get('loser_id')}", win)]
            if g.get("note"):
                items.append(W.badge(g["note"], "red"))
            feed.append((items, f"{W.fmt_dur(g.get('dur'))}, {W.ago(g.get('ts'))}"))
        R.addWidget(feed_panel("Just finished", feed, "No finished games yet. Give it a few minutes."))
        cols.finish()
        self.add(cols)
        self.finish()
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, lambda: win.area.verticalScrollBar().setValue(y))
        if not self.timers:
            self.every(20000, self._auto)

    def _auto(self):
        if self.win.flow is None and self.win.isVisible() and not self.win.isMinimized():
            self.load(quiet=True)

    def _custom(self, p, S):
        cu = S["custom"]
        box = QWidget()
        col = W.vbox(spacing=8)
        box.setLayout(col)
        mmr = QSpinBox()
        mmr.setRange(1200, 6500)
        mmr.setSingleStep(50)
        mmr.setValue(int(cu.get("mmr") or p.get("mmr") or 2700))
        mmr.setFixedWidth(120)
        race = W.combo([("", "Any"), ("terran", "Terran"), ("zerg", "Zerg"), ("protoss", "Protoss")], cu.get("race", ""))
        style = W.combo(STYLES, cu.get("style", ""))
        maps = W.combo([("", "Any")] + [(m.get("key"), m.get("name")) for m in (self.win.maps or [])], cu.get("map", ""))
        self.custom = dict(mmr=mmr, race=race, style=style, map=maps)
        fs = [W.field(t, w) for t, w in (("Opponent MMR", mmr), ("Their race", race), ("Playstyle", style), ("Map", maps))]
        for f in fs:
            f.layout().setContentsMargins(0, 0, 0, 0)
        col.addWidget(W.flow(fs, spacing=12))
        col.addWidget(W.label("Unranked games never change MMR. Use them to practice against a specific kind of opponent.", muted=True, small=True))
        box.setContentsMargins(0, 10, 0, 0)
        return box

    # -------------------------------------------------- controls
    def _mode(self, m):
        mem(self.win, "play")["mode"] = m
        self.render()

    def _race(self, r):
        p = (self.state.get("player") or {})
        if not r or r == p.get("race"):
            return

        def ok(state):
            self.win.sc2_race = r
            self.win.state = state
            self.load(quiet=True)

        def fail(e):
            self.toast(e)
            self.races.set(p.get("race"))
        self.post("me", dict(race=r), ok=ok, fail=fail)

    def _find(self):
        S = mem(self.win, "play")
        opts = {}
        if S["mode"] == "unranked" and self.custom:
            cu = self.custom
            opts = dict(mmr=cu["mmr"].value(), race=cu["race"].currentData() or "", style=cu["style"].currentData() or "",
                        map=cu["map"].currentData() or "")
            S["custom"] = opts
        queue(self.win, S["mode"], opts)

    def _close_sc2(self):
        self.post("close_sc2", {}, ok=lambda _r: self.load(quiet=True))

    def _dismiss(self):
        self.post("dismiss", {}, ok=lambda _r: self.load(quiet=True))

    def refresh(self):
        self.load(quiet=True)


# ============================================================================ app-wide moments (old render())
def _moments(win):
    st = win.state
    if not st:
        return
    if not (st.get("player") or {}).get("onboarded"):
        show_onboarding(win)
    if st.get("recap") and not getattr(win, "_recap_shown", False):
        show_recap(win, st["recap"])
    else:
        maybe_turned_pro(win)


def _after_state(win):
    if not getattr(win, "_play_hooked", False):
        win._play_hooked = True
        win.route_changed.connect(lambda _r: _moments(win))
    _moments(win)


hooks.state_hooks.append(_after_state)
