"""StarCraft II Tournaments (the old pageEvents) and one tournament with its bracket (pageEvent, bracketHtml).

Routes: events, event/<id>. The bracket is drawn with Qt widgets: one column per round, each match a box of two lines
(winner bold, loser dim, you in red), the columns spread like the old flex 'space-around' so later rounds sit between
the matches that feed them. It scrolls sideways when the window is narrow."""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from .. import widgets as W
from ..shell import Page
from ..theme import C
from . import page
from .social_kit import ask, b, banner, esc, queue, rich, zone_cell

PRO = '<span style="color:#f3cd62">★</span>'


# ============================================================================ the bracket
class MatchBox(QFrame):
    def __init__(self, e, m, best_of=None):
        super().__init__()
        self.setObjectName("mbox")
        self.setStyleSheet(f"QFrame#mbox {{ border:1px solid {C['line2']}; background:{C['night']}; }}")
        col = QVBoxLayout(self)
        col.setContentsMargins(1, 1, 1, 1)
        col.setSpacing(0)
        ents = e.get("entrants") or []
        games = m.get("games") or []
        wins = m.get("wins") or [0, 0]
        win = m.get("winner")
        forfeited = m.get("forfeit")
        # Older saves settled abandoned series without a forfeit flag.
        if forfeited is None and win is not None and best_of and max(wins) < best_of // 2 + 1:
            forfeited = m.get("b") if win == m.get("a") else m.get("a")
        for k, (i, w) in enumerate(((m.get("a"), wins[0]), (m.get("b"), wins[1]))):
            line = QWidget()
            line.setObjectName("mline")
            if k:
                line.setStyleSheet(f"QWidget#mline {{ border-top:1px solid {C['line']}; }}")
            row = QHBoxLayout(line)
            row.setContentsMargins(10, 6, 10, 6)
            row.setSpacing(8)
            color = C["red2"] if (i is not None and i == e.get("player")) else (C["dim"] if (win is not None and win != i) else C["text"])
            weight = 900 if (win is not None and win == i) else 500
            if i is None:
                name = W.label("to be decided", dim=True, wrap=False)
            else:
                name = W.label(ents[i].get("name") if i < len(ents) else "?", wrap=False)
                name.setStyleSheet(f"color:{color};")
            name.setFont(W.font(14, weight))
            row.addWidget(name, 1)
            score = "" if (win is None and not games) else str(w)
            if forfeited is not None:
                score = "FF" if i == forfeited else "W"
            sc = W.label(score, wrap=False)
            sc.setFont(W.font(14, weight))
            sc.setStyleSheet(f"color:{color if i is not None else C['dim']};")
            row.addWidget(sc)
            col.addWidget(line)


class Bracket(QScrollArea):
    """bracketHtml(e) as widgets."""

    def __init__(self, e):
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        inner = QWidget()
        row = QHBoxLayout(inner)
        row.setContentsMargins(0, 0, 0, 8)
        row.setSpacing(22)
        rounds, bo = e.get("rounds") or [], e.get("bo") or []
        for r, rnd in enumerate(e.get("bracket") or []):
            colw = QWidget()
            colw.setMinimumWidth(210)
            col = QVBoxLayout(colw)
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(12)
            title = (rounds[r] if r < len(rounds) else "") + (f" (best of {bo[r]})" if r < len(bo) and bo[r] > 1 else "")
            items = [W.h3(title)] + [MatchBox(e, m, bo[r] if r < len(bo) else None) for m in rnd]
            col.addStretch(1)
            for k, it in enumerate(items):
                col.addWidget(it)
                col.addStretch(2 if k < len(items) - 1 else 1)
            row.addWidget(colw, 1)
        row.addStretch(0)
        self.setWidget(inner)
        self.inner = inner

    def resizeEvent(self, e):
        super().resizeEvent(e)
        h = self.inner.sizeHint().height() + (self.horizontalScrollBar().height() if self.horizontalScrollBar().isVisible() else 0)
        if self.height() != h:
            self.setFixedHeight(h)

    def showEvent(self, e):
        super().showEvent(e)
        self.setFixedHeight(self.inner.sizeHint().height() + 4)


class KwcPanel(W.Panel):
    """The World Cup card: a gold edge and a warm gradient (.kwc)."""

    def paintEvent(self, e):
        p = QPainter(self)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        g = QLinearGradient(r.topLeft(), r.topRight())
        g.setColorAt(0, QColor("#2a1f0a"))
        g.setColorAt(0.55, QColor(C["panel"]))
        p.setBrush(g)
        p.setPen(QPen(QColor("#6b5320"), 1))
        p.drawRect(r)


def race_name(r, html_name, badge=None):
    w = QWidget()
    row = QHBoxLayout(w)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(6)
    row.addWidget(W.race_chip(r))
    row.addWidget(rich(html_name, wrap=False))
    if badge:
        row.addWidget(W.badge(badge))
    return w


def note(text):
    l = rich(text, muted=True, small=True)
    l.setContentsMargins(0, 8, 0, 0)
    return l


# ============================================================================ Tournaments
@page("events")
class EventsPage(Page):
    def load(self):
        self.busy()
        self.fetch("events", None, ok=self.render)

    def render(self, d):
        self.clear()
        a, c = d.get("active"), d.get("circuit") or {}
        lg = c.get("legend") or {}
        self.add(W.h1("Tournaments"))
        self.add(W.sub("Your own series are real games. Everyone else's are played out by the ladder. Tournament and Legend League "
                       "games never change MMR."))
        if a:
            p = W.Panel(a.get("name"), kind="red")
            if a.get("waiting"):
                tail = f", best of {a['bo']}, series {a['score'][0]}–{a['score'][1]}" if (a.get("bo") or 1) > 1 else ""
                p.add(W.hbox(rich(f"{esc(a.get('round'))}: you play {b(a.get('opponent'))}", wrap=False), W.race_chip(a.get("opp_race")),
                             rich(esc(tail) + ".", wrap=False), None, spacing=3))
                p.add(W.hbox(W.Button("Play this match", lambda: queue(self, "event", {}), kind="red"),
                             W.Button("Bracket", lambda: self.go(f"event/{a['id']}")),
                             W.Button("Withdraw", self.withdraw, kind="ghost"), None))
            else:
                p.add(W.label("Waiting for the bracket.", muted=True))
            self.add(p)

        sat = W.strftime(c["next_week"], "%A %-I:%M %p") if c.get("next_week") else None
        mv = c.get("movers") or 4
        t1, t2 = c.get("t1_size") or 16, c.get("t2_size") or 32
        chl_line = (f"<b>Challengers forms at the end of this act from the Legend League top {t2}.</b>" if c.get("stage") == "legend" else
                    f"Challengers has {len(c.get('challengers') or [])} members. When the act ends the bottom {mv} drop back to the Legend "
                    "League and the best of the Legend League who are not members take their places.")
        if c.get("stage") == "pro":
            pro_line = f"The Pro League has its {t1} pros. When the act ends the top {mv} of Challengers move up and the bottom {mv} of the Pro League drop down."
        elif c.get("pro_due"):
            pro_line = f"<b>The Pro League is not formed yet.</b> It forms at the end of this act from the Challengers top {t1}."
        else:
            pro_line = f"<b>The Pro League is not formed yet.</b> It forms after Challengers has played a full act, from its top {t1}."
        tier = c.get("tier")
        if tier == "t1":
            you = (f"{PRO} <b>You are a pro this act.</b> Your Pro League bracket opens every Saturday at 20:00 and waits for you until "
                   f"the next one. Finish in the bottom {mv} at the act's end and you drop to Challengers.")
        elif tier == "t2":
            you = ("<b>You are in Challengers.</b> Every Saturday at 20:00 the members play a Challengers Week in two brackets of 16. "
                   "Yours waits for you until the next one." + (f" Finish in the top {mv} at the act's end to move up to the Pro League."
                                                                if c.get("stage") == "pro" else ""))
        elif not lg.get("ranked"):
            you = f"The Legend League is open from Platinum 1 up. Finish your placements, then reach {lg.get('line')} MMR on any race to play it."
        elif (lg.get("best") or 0) < (lg.get("line") or 0) and not lg.get("games"):
            you = (f"The Legend League is open from Platinum 1 up: reach {lg.get('line')} MMR on any race (you are at {lg.get('best')}) "
                   "to play it and climb toward Challengers.")
        else:
            where = f", place {lg['place']} of {lg.get('of')}" if lg.get("place") else \
                f", {(lg.get('min_games') or 0) - (lg.get('games') or 0)} games from being placed" if lg.get("games") else ""
            you = (f"You are in the Legend League{where}. " + (f"Finish the act in its top {t2} to be in Challengers next act."
                                                               if c.get("stage") == "legend" else "Finish the act near its top to move up to Challengers."))
        p = W.Panel("Your pro path", kind="violet")
        p.add(rich(you))
        p.add(rich(f"{chl_line} {pro_line}", muted=True, small=True))
        p.add(note("Legend League → Challengers (tier 2) → Pro League (tier 1) → Kuro World Cup. Every tier is earned."
                   + (f" Next circuit week: {esc(sat)}." if sat else "")))
        self.add(p)

        # ---- the Legend League
        p = W.Panel(kind="violet")
        ok = bool(lg.get("can_play")) and not a
        btn = W.Button(("Finish your current tournament first" if a else "Play a Legend League game") if lg.get("can_play") else "Not open to you yet",
                       lambda: queue(self, "legend", {}), kind="red" if ok else "")
        btn.setEnabled(ok)
        p.add(W.hbox(W.h2("Legend League"), None, btn))
        p.add(rich(esc("The open ladder that leads to Challengers. It has its own rating: everyone starts each act at the same one, and you "
                       f"play real games against players near yours. Placed after {lg.get('min_games') or 10} games. Legend games never change MMR.")
                   + (f" <b>{esc(lg['why'])}</b>" if lg.get("why") else ""), muted=True))
        place_k = (f"of {lg.get('of')} placed" if lg.get("place") else
                   f"{(lg.get('min_games') or 0) - (lg.get('games') or 0)} more to be placed" if lg.get("games") else "not placed yet")
        p.add(W.tiles([(str(lg["rating"]) if lg.get("rating") is not None else "–", "your Legend rating"),
                       (f"#{lg['place']}" if lg.get("place") else "–", place_k),
                       (f"{lg.get('wins') or 0}–{lg.get('losses') or 0}", "this act")]))
        top = lg.get("top") or []
        if top:
            t = W.Table([("#", ""), ("Player", "", 1), ("Rating", "r"), ("W–L", "r")])
            for i, r in enumerate(top):
                dim = None if r.get("placed") else "dim"
                num = (lg["place"] if (r.get("me") and lg.get("place")) else i + 1) if r.get("placed") else "–"
                t.add([(num, dim) if dim else num, race_name(r.get("race"), W.name_html(r), "Challengers" if r.get("chl") else None), (r.get("rating"), dim) if dim else b(r.get("rating")),
                       (f"{r.get('wins', 0)}–{r.get('losses', 0)}", dim) if dim else f"{r.get('wins', 0)}–{r.get('losses', 0)}"],
                      on_click=lambda pid=r.get("pid"): self.go(f"profile/{pid}"), me=bool(r.get("me")), rich=set() if dim else {2})
            p.add(t)
        else:
            p.add(W.empty("Nobody has played the Legend League yet this act."))
        p.add(note(esc(f"{lg.get('members') or 0} players this act. ") + esc(f"The top {t2} when the act ends form Challengers." if c.get("stage") == "legend"
                                                                           else "The best who are not in Challengers move up when the act ends.")))
        last = lg.get("last") or {}
        if last.get("rows"):
            p.add(note(esc(f"Last act ({last.get('key')}): " + ", ".join(str(r.get("name")) for r in last["rows"][:3]) + " on top.")))
        self.add(p)

        # ---- the Kuro Cup card
        cards = W.Columns((1, 1))
        card = W.Panel("Kuro Cup")
        t = W.label("Casual. 8 players around your MMR, single elimination, best of 1. Play as many as you like for small trophies.", muted=True)
        t.setMinimumHeight(66)
        t.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        card.add(t)
        self.cup_btn = W.Button("Finish your current tournament first" if a else "Enter", lambda: self.start("cup"), kind="" if a else "red")
        self.cup_btn.setEnabled(not a)
        card.add(W.hbox(self.cup_btn, None))
        cards.cols[0].addWidget(card)
        self.add(cards.finish())

        # ---- the World Cup
        k = c.get("kwc") or {}
        if not k.get("pro_league"):
            kt = "Played once the Pro League exists: in an episode's last act its 16 pros play for the biggest title there is. The Pro League is not formed yet."
        elif k.get("played"):
            kt = "This episode's World Cup has been played. The results are in the list below."
        elif k.get("final_act"):
            kt = (f"The 16 pros play it in the last 7 days of this act, seeded by their Pro League points this episode. It opens "
                  f"{W.strftime(k.get('at') or 0, '%B %-d')}.")
        else:
            kt = "Once an episode, in its last act, the 16 pros play for the biggest title there is. Be a pro by then to play in it."
        kp = KwcPanel()
        h = W.label(f"Kuro World Cup E{k.get('episode') or 1}", display=True, size=19)
        h.setStyleSheet(f"color:{W.LEAGUE['gold']};")
        kp.add(W.hbox(W.trophy("kwc", "Champion", 44), W.vbox(h, W.label(kt, muted=True), spacing=4), spacing=10))
        self.add(kp)

        # ---- standings
        cols = W.Columns((1, 1))

        def table(rows, mark, empty):
            if not rows:
                return W.empty(empty)
            t = W.Table([("#", ""), ("Player", "", 1), ("Points", "r"), ("Events", "r"), ("Wins", "r")])
            for i, r in enumerate(rows):
                z = mark(i, len(rows))
                mu = "mute" if z == "drop" else None
                t.add([zone_cell(i + 1, z), race_name(r.get("race"), W.name_html(r)), b(r.get("points")),
                       (r.get("events"), mu) if mu else r.get("events"), (r.get("titles"), mu) if mu else r.get("titles")],
                      on_click=lambda pid=r.get("pid"): self.go(f"profile/{pid}"), me=bool(r.get("me")), rich={2})
            return t
        p = W.Panel("Pro League standings")
        p.add(table(c.get("league") or [], lambda i, n: "drop" if i >= n - mv else None,
                    f"The Pro League is not formed yet. It forms at the end of this act from the Challengers top {t1}." if c.get("pro_due")
                    else "The Pro League is not formed yet. It forms after Challengers has played a full act."))
        if c.get("stage") == "pro":
            p.add(note(esc(f"The bottom {mv} drop to Challengers when the act ends.")))
        cols.cols[0].addWidget(p)
        p = W.Panel("Challengers standings")
        p.add(table(c.get("challengers") or [], lambda i, n: "up" if (c.get("stage") == "pro" and i < mv) else "drop" if i >= n - mv else None,
                    f"Challengers forms at the end of this act from the Legend League top {t2}."))
        if c.get("stage") != "legend":
            p.add(note(esc((f"The top {mv} move up to the Pro League when the act ends. " if c.get("stage") == "pro" else "")
                           + f"The bottom {mv} drop back to the Legend League.")))
        log = (c.get("log") or [])[:3]
        if log:
            h3 = W.h3("Last moves")
            h3.setContentsMargins(0, 8, 0, 0)
            p.add(h3)

            def names(xs):
                return ", ".join(esc(x.get("name")) for x in (xs or []))
            for l in log:
                if l.get("formed") == "challengers":
                    txt = f"Challengers formed from the Legend League's top {len(l.get('chl_up') or [])}."
                elif l.get("formed") == "pro":
                    txt = f"the Pro League formed: {names(l.get('up'))}." + (f" Up to Challengers: {names(l.get('chl_up'))}." if l.get("chl_up") else "")
                else:
                    txt = (f"up to the Pro League {names(l.get('up')) or 'nobody'}; down {names(l.get('down')) or 'nobody'}. Up to Challengers "
                           f"{names(l.get('chl_up')) or 'nobody'}; back to the Legend League {names(l.get('chl_down')) or 'nobody'}.")
                p.add(rich(f"<b>{esc(l.get('key'))}</b>: {txt}", small=True))
        cols.cols[1].addWidget(p)
        self.add(cols.finish())

        # ---- every tournament
        p = W.Panel("Past and running tournaments")
        lst = d.get("list") or []
        if lst:
            t = W.Table([("Tournament", "", 1), ("Winner", ""), ("You", ""), ("When", "r")])
            for e in lst:
                t.add([e.get("name"), e.get("champion") or ("in progress", "mute"),
                       (e.get("player_place") or "still in") if e.get("player") else ("–", "dim"),
                       (W.ago(e.get("finished") or e.get("created")), "dim")], on_click=lambda i=e.get("id"): self.go(f"event/{i}"))
            p.add(t)
        else:
            p.add(W.empty("No tournaments played yet."))
        self.add(p)
        self.finish()

    def start(self, kind):
        def ok(r):
            self.win.refresh_state(then=lambda: self.go(f"event/{r['event']['id']}"))
        self.post("event_start", dict(kind=kind), ok=ok)

    def withdraw(self):
        if ask(self, "Withdraw from this tournament? Your current series counts as a loss."):
            self.post("event_leave", {}, ok=lambda r: self.win.refresh_state(then=self.load))


# ============================================================================ one tournament
@page("event")
class EventPage(Page):
    def load(self):
        self.busy()
        try:
            eid = int(self.arg or 0)
        except ValueError:
            eid = 0
        self.fetch("event", dict(id=eid), ok=self.render)

    def render(self, e):
        self.clear()
        st = self.state
        mine_ev = st.get("event") or {}
        mine = mine_ev.get("id") == e.get("id") and mine_ev.get("waiting")
        ents = e.get("entrants") or []
        self.add(W.h1(e.get("name")))
        champ = e.get("champion")
        sub = (f"Won by <b>{esc(ents[champ].get('name'))}</b>." if e.get("status") == "finished" and champ is not None and champ < len(ents)
               else "In progress.") + (f" You finished: <b>{esc(e['player_place'])}</b>." if e.get("player_place") else "")
        self.add(W.sub(sub, rich=True))
        if mine:
            tail = f", series {mine_ev['score'][0]}–{mine_ev['score'][1]}" if (mine_ev.get("bo") or 1) > 1 else ""
            self.add(banner(f"{esc(mine_ev.get('round'))}: you play <b>{esc(mine_ev.get('opponent'))}</b>{esc(tail)}.", kind="violet", rich=True,
                              buttons=[W.Button("Play this match", lambda: queue(self, "event", {}), kind="red")]))
        p = W.Panel()
        p.add(Bracket(e))
        self.add(p)
        p = W.Panel("Players")
        t = W.Table([("Seed", ""), ("Player", "", 1), ("MMR", "r")])
        t.horizontalHeader().hide()
        for x in ents:
            t.add([(f"Seed {x.get('seed')}", "mute"), race_name(x.get("race"), W.name_html(x)), x.get("mmr")],
                  on_click=lambda pid=x.get("pid"): self.go(f"profile/{pid}"), me=x.get("pid") == 0)
        p.add(t)
        self.add(p)
        self.finish()
