"""SC2 Matches (every game, the replays folder) and the match score screen (result, rating line, checkpoints table,
supply graph, tiles, build check, fights, both builds, promotion / trophy reveals)."""
import re

from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter, QColor
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from .. import sc2common as S
from .. import widgets as W
from ..common import mem
from ..common import page_head
from ..shell import Page
from ..theme import C
from . import page


@page("matches")
class MatchesPage(Page):
    def load(self):
        self.busy()
        self.fetch("matches", {"limit": 100}, ok=self.render)

    def render(self, d):
        self.clear()
        n = d.get("total") or 0
        self.add(page_head("Matches", f"{n} game{'' if n == 1 else 's'} played. Every game's replay is saved with its date."))
        self.openrep = W.Button("Open the replays folder", lambda: self.post("open_folder", {"which": "replays"}))
        self.add(W.hbox(self.openrep, None))
        p = W.Panel(pad=(8, 6, 8, 6))
        rows = d.get("rows") or []
        if rows:
            self.table = S.match_table()
            for m in rows:
                S.match_row(self.table, m, self.go)
            p.add(self.table)
        else:
            p.add(W.empty("No games yet."))
        self.add(p)
        self.finish()


def cell_color(v, other, lower_better=False):
    if v is None or other is None or v == other:
        return None
    return "win" if ((v < other) if lower_better else (v > other)) else None


class FightBar(QWidget):
    def __init__(self, killed, lost):
        super().__init__()
        self.k, self.l = killed or 0, lost or 0
        self.setFixedHeight(10)

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(C["line"]))
        tot = max(1, self.k + self.l)
        wk = int(self.width() * self.k / tot)
        wl = int(self.width() * self.l / tot)
        p.fillRect(0, 0, wk, self.height(), QColor(C["win"]))
        p.fillRect(wk, 0, wl, self.height(), QColor(C["loss"]))


def split_camel(s):
    return re.sub(r"([a-z])([A-Z])", r"\1 \2", str(s or ""))


def build_list(b):
    """A player's build order: time, supply, what (unit / structure / research colour)."""
    if not b:
        return W.empty("No build order recorded.")
    inner = QWidget()
    g = QGridLayout(inner)
    g.setContentsMargins(0, 0, 0, 0)
    g.setHorizontalSpacing(10)
    g.setVerticalSpacing(2)
    g.setColumnMinimumWidth(0, 44)
    g.setColumnMinimumWidth(1, 34)
    g.setColumnStretch(2, 1)
    col = dict(s=C["text"], u=C["violet2"], r=S.GOLD)
    for i, x in enumerate(b):
        t = W.label(W.fmt_dur(x[0]), muted=True, wrap=False)
        sup = W.label(x[2] if len(x) > 2 else "", dim=True, wrap=False)
        what = W.label(split_camel(x[1]))
        cls = x[3] if len(x) > 3 else "s"
        for l in (t, sup, what):
            l.setStyleSheet(l.styleSheet() + "font-size:13.5px;")
        what.setStyleSheet(f"font-size:13.5px; color:{col.get(cls, C['text'])};")
        g.addWidget(t, i, 0)
        g.addWidget(sup, i, 1)
        g.addWidget(what, i, 2)
    return S.scroll_box(inner, 360)


def score_table(s):
    """The checkpoints table: each time has your row, their row and (when there is one) the reference row."""
    pts = list(s.get("checkpoints") or [])
    if s.get("final"):
        pts.append(dict(s["final"], end=True))
    if not pts:
        return W.empty("No numbers were recorded for this game.")
    w = QWidget()
    g = QGridLayout(w)
    g.setContentsMargins(0, 0, 0, 0)
    g.setHorizontalSpacing(0)
    g.setVerticalSpacing(0)
    g.setColumnStretch(1, 1)
    heads = ["Time", "", "Supply", "Workers", "Income", "Unspent", "Army value", "Army lost"]
    for i, h in enumerate(heads):
        l = W.label(h, wrap=True, align=(Qt.AlignLeft if i < 2 else Qt.AlignRight) | Qt.AlignVCenter)   # may break in a narrow window
        l.setStyleSheet(f"font-size:12px; font-weight:700; color:{C['mute']};")
        l.setContentsMargins(10, 7, 10, 7)
        g.addWidget(l, 0, i)
    g.addWidget(S.Line(C["line2"]), 1, 0, 1, 8)
    r = 2
    me_name, opp_name = (s.get("me") or {}).get("name", ""), (s.get("opp") or {}).get("name", "")
    ref_rows = (s.get("ref") or {}).get("rows") or {}

    def num(v, color=None, size=None, dim=False):
        l = W.label("–" if v is None else W.fmt_num(v), wrap=False, align=Qt.AlignRight | Qt.AlignVCenter)
        st = f"color:{C.get(color, color)};" if color else (f"color:{C['dim']};" if dim else "")
        if size:
            st += f"font-size:{size}px;"
        l.setStyleSheet(st)
        l.setContentsMargins(10, 7, 10, 7)
        return l

    for c in pts:
        a, b = c.get("me") or {}, c.get("opp") or {}
        ref = None if c.get("end") else ref_rows.get(str(c.get("t")))
        tl = QLabel()
        tl.setTextFormat(Qt.RichText)
        f = f"font-family:'{W.theme.DISPLAY}'; font-size:16px;"
        tl.setText(f'<span style="{f}">End</span><br><span style="{f} font-size:13px; color:{C["mute"]}">{W.fmt_dur(c.get("t"))}</span>'
                   if c.get("end") else f'<span style="{f}">{W.fmt_dur(c.get("t"))}</span>')
        tl.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        tl.setContentsMargins(10, 9, 10, 7)
        g.addWidget(tl, r, 0, 5 if ref else 3, 1)
        nm = W.label(me_name, bold=True, wrap=False)
        nm.setContentsMargins(10, 7, 10, 7)
        g.addWidget(nm, r, 1)
        for i, (k, low) in enumerate((("sup", 0), ("wrk", 0), ("inc", 0), ("unsp", 1), ("army", 0), ("lost", 1))):
            g.addWidget(num(a.get(k), cell_color(a.get(k), b.get(k), low)), r, 2 + i)
        r += 1
        on = W.label(opp_name, muted=True, wrap=False)
        on.setContentsMargins(10, 7, 10, 7)
        g.addWidget(on, r, 1)
        for i, k in enumerate(("sup", "wrk", "inc", "unsp", "army", "lost")):
            g.addWidget(num(b.get(k), "mute"), r, 2 + i)
        r += 1
        g.addWidget(S.Line(), r, 1, 1, 7)
        r += 1
        if ref:
            rl = W.label(s["ref"].get("label", ""), dim=True, wrap=True)
            rl.setStyleSheet(f"color:{C['dim']}; font-size:13px;")
            rl.setContentsMargins(10, 7, 10, 7)
            g.addWidget(rl, r, 1)
            for i, v in enumerate((ref.get("sup"), ref.get("wrk"), "–", ref.get("unsp"), "–", "–")):
                if v == "–":
                    l = num(None, dim=True, size=13)
                else:
                    l = num(v, dim=True, size=13)
                g.addWidget(l, r, 2 + i)
            r += 1
            g.addWidget(S.Line(C["line2"], 2), r, 1, 1, 7)
            r += 1
    return w


def game_chart(gr):
    """Supply over time: you solid red, the opponent dashed grey."""
    me, opp = gr.get("me") or [], gr.get("opp") or []
    allp = me + opp
    if len(allp) < 4:
        return None
    tmax = max(p[0] for p in allp) or 1
    smax = max([40] + [p[1] or 0 for p in allp])
    xl = [(m * 60, f"{m}:00") for m in range(2, 10000, 2) if m * 60 < tmax]
    ch = W.LineChart([dict(points=[(p[0], p[1] or 0) for p in opp], color=C["mute"], dashed=True, width=2),
                      dict(points=[(p[0], p[1] or 0) for p in me], color=C["red2"], width=2)],
                     height=220, xlabels=xl, y_min=0, y_max=smax, y_step=50)
    ch.x0, ch.x1 = 0, tmax
    box = QWidget()
    c = QVBoxLayout(box)
    c.setContentsMargins(0, 12, 0, 0)
    c.addWidget(ch)
    c.addWidget(W.label("Supply over time. Solid red is you, dashed grey is your opponent.", muted=True, small=True))
    return box


@page("match")
class MatchPage(Page):
    def load(self, chk_override=...):
        self._chk = chk_override
        if not hasattr(self, "m"):
            self.busy()
        mid = int(re.sub(r"\D", "", self.arg) or 0)

        def got_learn(_lc):
            S.get_catalog(self.win, lambda cat: self.fetch("match", {"id": mid}, ok=lambda m: self.render(m, cat)))
        S.get_learn(self.win, got_learn)

    def refresh(self):
        self.load(self._chk if hasattr(self, "_chk") else ...)

    def render(self, m, cat):
        self.m = m
        self.clear()
        s = m.get("score") or {}
        rt = s.get("rating") or {}
        cur = self.state.get("current") or {}
        o = m.get("outcome")
        word = "VICTORY" if o == "win" else "DEFEAT" if o == "loss" else "TIE" if o == "tie" else "NO RESULT"
        delta = m.get("delta") or 0
        dcol = "win" if delta >= 0 else "loss"
        big, small, big_col, small_rich = None, None, None, False
        kind = m.get("kind")
        if kind == "ranked" and rt.get("pending"):
            big, small = "Result saved", "The shared ladder could not be reached. Your MMR updates as soon as it is back."
        elif kind == "ranked" and rt.get("not_counted"):
            big, small = "Not counted", "This result reached the shared ladder too late, or the ladder no longer had the game. Your MMR did not change."
        elif kind == "ranked" and o in ("win", "loss"):
            if rt.get("placement") and not rt.get("ranked"):
                big, small = f"Placement {5 - (rt.get('placements_left') or 0)} of 5", f"{rt.get('placements_left')} more to get your league"
            elif rt.get("placement") and rt.get("ranked"):
                big, small = f"Placed in {rt.get('league')}", f"{rt.get('after')} MMR, rank {rt.get('rank')}"
            else:
                big, big_col = f"{W.signed(delta)} MMR", dcol
                small = W.esc(f"{rt.get('before')} to {rt.get('after')}" + (f", {rt['league']}" if rt.get("league") else ""))
                if rt.get("league_before") and rt.get("league") and rt["league_before"] != rt["league"]:
                    small += " " + W.color_span(f"({'up' if delta >= 0 else 'down'} from {rt['league_before']})", C[dcol], True)
                small_rich = True
        elif kind == "friend":
            if not rt.get("rated"):
                big, big_col, small = "Friend game, not rated", "mute", f"Played before you added {m.get('opp_name')}, so it is history only."
            elif rt.get("placement"):
                big = f"Friend game, placement {5 - (rt.get('placements_left') or 0)} of 5"
                small = f"Placed in {rt.get('league')}, {rt.get('after')} MMR" if rt.get("ranked") else f"{rt.get('placements_left')} more to get your league"
            else:
                big, big_col = f"{W.signed(delta)} MMR", dcol
                small = (f"Friend game. You {rt.get('before')} to {rt.get('after')}" + (f", {rt['league']}" if rt.get("league") else "")
                         + f". {m.get('opp_name')} {rt.get('friend_before')} to {rt.get('friend_after')} on your side.")
        elif kind == "event":
            ser = s.get("series") or {}
            big = ser.get("event") or "Tournament"
            small = W.esc(ser.get("round") or "") + (f". You finished: <b>{W.esc(s['event'].get('place'))}</b>" if s.get("event") else "")
            small_rich = True
        elif kind == "unranked":
            big, big_col, small = "Unranked", "mute", "No MMR change"
        elif kind == "legend":
            lg = s.get("legend")
            if lg:
                big, big_col = f"{W.signed(lg.get('delta'))} Legend rating", "win" if (lg.get("delta") or 0) >= 0 else "loss"
                small = (f"Legend League, {lg.get('before')} to {lg.get('after')}. "
                         + (f"Place {lg.get('place')} of {lg.get('of')}." if lg.get("place") else
                            f"{lg.get('need')} more game{'' if lg.get('need') == 1 else 's'} to be placed.") + " No MMR change.")
            else:
                big, big_col, small = "Legend League", "mute", "No MMR change"

        if cur.get("phase") == "review" and cur.get("result_id") == m.get("id"):
            self.closesc2 = W.Button("Close it now", self._close_sc2)
            self.add(W.Banner("StarCraft II is still open on this game so you can look around. It closes when you start the next one.",
                              kind="violet", buttons=[self.closesc2]))

        # ---- the result line
        parts = []
        wcol = {"win": C["win"], "loss": C["loss"], "void": C["mute"]}.get(o, C["text"])
        wl = W.label(word, display=True, size=68, color=wcol, wrap=False)
        wl.setObjectName("word")
        parts.append(wl)
        if big:
            rc = QVBoxLayout()
            rc.setSpacing(4)
            bl = W.label(big, display=True, size=30, color=big_col, wrap=False)
            bl.setObjectName("delta")
            rc.addWidget(bl)
            rc.addWidget(W.label(small, muted=True, rich=small_rich))
            parts.append(W.wrap(rc))
        right = QVBoxLayout()
        right.setSpacing(2)
        top = QHBoxLayout()
        top.setSpacing(6)
        top.addStretch(1)
        top.addWidget(W.race_chip(m.get("my_race")))
        top.addWidget(W.label("vs", dim=True, wrap=False))
        top.addWidget(W.race_chip(m.get("opp_race")))
        target = "friends" if kind == "friend" else f"profile/{m.get('opp_id')}"
        self.opplink = S.ClickLabel(m.get("opp_name", ""), lambda: self.go(target), wrap=False)
        top.addWidget(self.opplink)
        if S.is_rival(self.state, m.get("opp_id")):
            top.addWidget(W.badge("rival", "violet2"))
        right.addLayout(top)
        right.addWidget(W.label(f"{m.get('map_name', '')}, {W.fmt_dur(m.get('duration'))}, {W.date_str(m.get('ts'))}", muted=True, small=True,
                                wrap=False, align=Qt.AlignRight))
        parts.append(W.wrap(right))
        self.add(ResultHead(parts))

        oi = s.get("opp_info") or {}
        why = (m.get("reason") if o == "void" else f"{m.get('opp_name')} rage quit at {W.fmt_dur(m.get('duration'))}." if oi.get("ragequit")
               else f"{m.get('opp_name')} left the game." if oi.get("left") else "You left the game." if m.get("reason") == "left the game" else "")
        if why:
            self.add(W.label(why, muted=True))
        ep = S.earned_panel(rt.get("progress"), cat)
        if ep:
            self.add(ep)

        # ---- buttons
        show_graph = mem(self.win, "match", graph=False)
        self.again = W.Button("Next match", lambda: self.go("play"), kind="red")
        self.showrep = W.Button("Show the replay file", lambda: self.post("show_replay", {"id": m.get("id")}))
        self.showrep.setEnabled(bool(m.get("has_replay")))
        self.tg = W.Button(("Hide" if show_graph["graph"] else "Show") + " supply graph", self._toggle_graph, kind="ghost")
        row = [self.again, self.showrep, self.tg]
        if oi.get("style_name"):
            html = f'Opponent\'s style: <b>{W.esc(oi["style_name"])}</b>' + (f", opened with {W.esc(oi['cheese'].replace('_', ' ', 1))}" if oi.get("cheese") else "")
            row.append(W.label(html, muted=True, small=True, rich=True, wrap=False))
        self.add(W.hbox(*row, None))

        # ---- the table (+ graph)
        tp = W.Panel()
        tp.add(S.HScroll(score_table(s)))
        if show_graph["graph"] and s.get("graph"):
            gc = game_chart(s["graph"])
            if gc:
                tp.add(gc)
        self.add(tp)

        # ---- tiles
        me, op, ex = s.get("me") or {}, s.get("opp") or {}, s.get("extras") or {}
        items = []

        def tile(v, k):
            if v is not None:
                items.append((str(v), k))
        tile(me.get("apm"), "your APM")
        tile(op.get("apm"), "their APM")
        tile(W.fmt_dur(me["supply_block_s"]) if me.get("supply_block_s") is not None else None, "supply blocked")
        tile(W.fmt_num(me.get("avg_unspent")), "average unspent")
        tile(W.fmt_dur(ex["idle_production_s"]) if ex.get("idle_production_s") is not None else None, "idle production")
        tile(f"{ex['mule_energy_banked_pct']}%" if ex.get("mule_energy_banked_pct") is not None else None, "time with a MULE banked")
        tile(f"{ex['inject_uptime_pct']}%" if ex.get("inject_uptime_pct") is not None else None, "inject uptime")
        tile(f"{ex['chrono_energy_banked_pct']}%" if ex.get("chrono_energy_banked_pct") is not None else None, "time with 2 chronos banked")
        tile(W.fmt_num(me.get("peak_army")), "your biggest army")
        tile(W.fmt_num(op.get("peak_army")), "their biggest army")
        if items:
            self.add(W.tiles(items))

        # ---- build check
        chk = m.get("build_check") if self._chk is ... else self._chk
        bc = self.build_check_panel(m, chk)
        if bc:
            self.add(bc)

        # ---- fights, builds
        cols = W.Columns((1, 1, 1))
        fp = W.Panel("Fights")
        fights = s.get("fights") or []
        for f in fights:
            fw = QWidget()
            fg = QGridLayout(fw)
            fg.setContentsMargins(0, 8, 0, 8)
            fg.setHorizontalSpacing(10)
            fg.addWidget(W.label(W.fmt_dur(f.get("t")), wrap=False), 0, 0, 2, 1)
            fg.setColumnMinimumWidth(0, 54)
            fg.addWidget(FightBar(f.get("killed"), f.get("lost")), 0, 1)
            fg.addWidget(W.label(f"you killed {W.fmt_num(f.get('killed'))}, lost {W.fmt_num(f.get('lost'))}", muted=True, small=True), 1, 1)
            v = f.get("verdict") or ""
            fg.addWidget(W.label(v, bold=True, color="win" if v == "won" else "loss" if v == "lost" else "mute", wrap=False), 0, 2, 2, 1)
            fg.setColumnStretch(1, 1)
            fp.add(fw)
            fp.add(S.Line())
        if not fights:
            fp.add(W.empty("No big fights."))
        blocks = ", ".join(f"{W.fmt_dur(b[0])} ({b[1]}s)" for b in (me.get("supply_blocks") or [])[:8])
        if blocks:
            fp.add(W.h3("Supply blocks"))
            fp.add(W.label(blocks, muted=True, small=True))
        cols.cols[0].addWidget(fp)
        yb = W.Panel("Your build")
        yb.add(build_list(me.get("build")))
        cols.cols[1].addWidget(yb)
        ob = W.Panel(f"{op.get('name') or 'Opponent'}'s build")
        ob.add(build_list(op.get("build")))
        cols.cols[2].addWidget(ob)
        self.add(cols.finish())
        self.finish()

        if not S.maybe_trophy(self, m, s.get("event")):
            S.maybe_promotion(self, m, rt)

    # -------------------------------------------------- build check (old buildCheckPanel)
    def build_check_panel(self, m, chk):
        lc = getattr(self.win, "learn_c", None)
        my_race, opp_race = m.get("my_race") or "?", m.get("opp_race") or "?"
        mu = my_race[0] + "v" + opp_race[0]
        opts = [(k, b) for k, b in ((lc or {}).get("builds") or {}).items() if b.get("race") == my_race and opp_race[0] in (b.get("vs") or [])]
        if not chk and not opts:
            return None
        self.bcsel = None
        sel = None
        if opts:
            sel = W.combo([("", "Grade against a build…")] + [(k, b["name"]) for k, b in opts], (chk or {}).get("id") or "",
                          on_change=self._pick_build)
            self.bcsel = sel
        p = W.Panel()
        title = f"Build check: {chk.get('name')}" if chk and chk.get("ok") else "Build check"
        p.add(W.hbox(W.h2(title), None, *( [sel] if sel else [])))
        if not chk:
            p.add(W.label(f"Pick a build to see how this game's opening compared. To grade every {mu.upper()} game automatically, "
                          "choose a build on the Learn tab.", muted=True, small=True))
            return p
        if not chk.get("ok"):
            p.add(W.label(chk.get("error", ""), muted=True))
            return p
        eb = chk.get("early_blocks") or 0
        p.add(W.label(f"{chk.get('on_time')} of {chk.get('total')} steps on time and in order. "
                      + (f"Supply blocked {eb} time{'s' if eb > 1 else ''} before 7:00 ({chk.get('early_block_s')}s)." if eb else "No supply blocks before 7:00.")
                      + " Timing uses the supply when each building was placed, within 2 either side.", muted=True, small=True))
        benches = [("not reached" if b.get("t") is None else W.fmt_dur(b["t"]), b.get("label", "") + (f" (target {W.fmt_dur(b['ref'])})" if b.get("ref") else ""))
                   for b in chk.get("benches") or []]
        if benches:
            tw = W.tiles(benches, min_w=170)
            tw.setMaximumWidth(max(1, len(benches)) * 232)
            p.add(tw)
        word = dict(ok="on time", late="late", early="early", missing="not built")
        colr = dict(ok=C["win"], late=S.GOLD, early=S.GOLD, missing=C["loss"])
        for i in chk.get("items") or []:
            stt = i.get("status")
            target = f"at {i['target']}" if i.get("target") is not None else f"by {W.fmt_dur(i['target_t'])}" if i.get("target_t") is not None else ""
            got = "" if stt == "missing" else f"{W.fmt_dur(i.get('t'))}, {i.get('supply')} supply"
            diff = ""
            if i.get("diff") is not None and stt != "ok":
                diff = f" ({W.signed(i['diff'])} supply)" if i.get("target") is not None else f" ({W.signed(round(i['diff']))}s)"
            ooo = i.get("order") is False
            p.add(BcRow(i.get("label", ""), target, got, word.get(stt, stt) + diff + (", out of order" if ooo else ""),
                        colr.get(stt, C["line2"]), S.GOLD if ooo else colr.get(stt, C["text"])))
        link = S.ClickLabel("Open this build order", lambda: S.learn_build(self, chk.get("id")))
        link.setStyleSheet(link.styleSheet() + "font-size:13px;")
        self.openbuild = link
        p.add(link)
        return p

    def _pick_build(self, v):
        if not v:
            self.load(None)
            return
        mid = self.m.get("id")
        self.fetch("build_check", {"id": mid, "build": v}, ok=lambda chk: self.load(chk), fail=self.toast)

    def _toggle_graph(self):
        g = mem(self.win, "match", graph=False)
        g["graph"] = not g["graph"]
        self.load(self._chk)

    def _close_sc2(self):
        def ok(_r):
            self.win.refresh_state(then=lambda: self.load(self._chk))
        self.post("close_sc2", {}, ok=ok)


class ResultHead(QWidget):
    """VICTORY, the rating line and (pushed right) the matchup; wraps onto more lines when the page is narrow."""

    def __init__(self, parts, gap=26):
        super().__init__()
        self.parts, self.gap = parts, gap
        self.g = QGridLayout(self)
        self.g.setContentsMargins(0, 0, 0, 0)
        self.g.setHorizontalSpacing(gap)
        self.g.setVerticalSpacing(10)
        self._mode = None
        self._place(10000)

    def _place(self, width):
        ws = [p.sizeHint().width() for p in self.parts]
        if sum(ws) + self.gap * len(ws) <= width:
            mode = "row"
        elif ws[0] + (ws[1] if len(ws) > 2 else 0) + self.gap <= width:
            mode = "two"
        else:
            mode = "col"
        if mode == self._mode:
            return
        self._mode = mode
        for p in self.parts:
            self.g.removeWidget(p)
        for i in range(5):
            self.g.setColumnStretch(i, 0)
        last = self.parts[-1]
        first = self.parts[:-1]
        if mode == "row":
            for i, p in enumerate(first):
                self.g.addWidget(p, 0, i, Qt.AlignBottom | Qt.AlignLeft)
            self.g.setColumnStretch(len(first), 1)
            self.g.addWidget(last, 0, len(first) + 1, Qt.AlignBottom | Qt.AlignRight)
        elif mode == "two":
            for i, p in enumerate(first):
                self.g.addWidget(p, 0, i, Qt.AlignBottom | Qt.AlignLeft)
            self.g.setColumnStretch(len(first), 1)
            self.g.addWidget(last, 1, 0, 1, len(first), Qt.AlignLeft)
        else:
            for i, p in enumerate(self.parts):
                self.g.addWidget(p, i, 0, Qt.AlignLeft)
            self.g.setColumnStretch(1, 1)

    def resizeEvent(self, e):
        self._place(e.size().width())
        super().resizeEvent(e)


class BcRow(QWidget):
    """One build-check step: label, target, what you did, verdict; a coloured edge on the left."""

    def __init__(self, label, target, got, verdict, edge, vcol):
        super().__init__()
        self.edge = QColor(edge)
        g = QGridLayout(self)
        g.setContentsMargins(15, 7, 12, 7)
        g.setHorizontalSpacing(10)
        g.addWidget(W.label(label, bold=True), 0, 0)
        g.addWidget(W.label(target, muted=True, small=True), 0, 1)
        g.addWidget(W.label(got, small=True), 0, 2)
        v = W.label(verdict, bold=True, align=Qt.AlignRight | Qt.AlignVCenter)
        v.setStyleSheet(f"color:{vcol}; font-size:13px;")
        g.addWidget(v, 0, 3)
        for i, st in enumerate((13, 7, 10, 11)):
            g.setColumnStretch(i, st)

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(C["night"]))
        p.fillRect(0, 0, 3, self.height(), self.edge)
