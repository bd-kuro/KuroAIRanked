"""Dota 2 Teams (route dteams): the path Team Ranked → Challengers → Pro League, tryout offers (Accept / Decline), your
team (Team queue, league fixtures with Play, Leave / Disband) or Found a team / Join a team, the league tables with the
move-up and drop zones, Team Ranked standings, moves, champions and news. A team's own page: dteam/<id>.
Old app: pageDotaTeams, pageDotaTeam, teamRoster, teamRecent, teamTiles, teamName."""
import re
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QVBoxLayout, QWidget

from .. import dota_common as D
from .. import widgets as W
from ..common import page_head
from ..shell import Page
from ..theme import C
from . import page


# ---------------------------------------------------------------- pieces both pages use
def team_tiles(t):
    items = [(str(t.get("mmr")) if t.get("placed") else "–", f"team MMR · {t.get('medal', '')}"),
             (f"{t.get('wins', 0)}–{t.get('losses', 0)}", "Team Ranked record")]
    if t.get("tier") == "ranked":
        items.append((str(t.get("act_games", 0)), "team games this act"))
    else:
        items.append((str(t.get("pts", 0)), f"{t.get('tier_name', '')} points ({t.get('lw', 0)}–{t.get('ll', 0)})"))
    if t.get("rank"):
        items.append((f"#{t['rank']}", f"in {t.get('tier_name', '')}"))
    return W.tiles(items, min_w=120)


def roster(t, go):
    """teamRoster: role, name (yours in red with 'you'; a bot's row opens its profile), medal."""
    tb = D.BareTable([("Role", ""), ("Name", "", 1), ("Medal", "r")])
    for p in t.get("players") or []:
        if p.get("me"):
            name = D.row_widget(W.label(p.get("name"), bold=True, color=C["red2"], wrap=False), W.badge("you", "red"), None)
            tb.add([(p.get("role"), "mute"), name, (p.get("medal"), "mute")], small={0, 2})
        else:
            tb.add([(p.get("role"), "mute"), p.get("name") or "", (p.get("medal"), "mute")], bold={1}, small={0, 2},
                   on_click=lambda i=p.get("id"): go(f"dbot/{i}"))
    return tb


def recent(t):
    """teamRecent: Win / Loss, the opponent, which league, the team MMR change, when."""
    rows = t.get("recent") or []
    if not rows:
        return W.empty("No matches yet.")
    tb = D.BareTable([("Result", ""), ("Opponent", ""), ("League", ""), ("Change", "r"), ("When", "r")])
    for r in rows:
        d = r.get("delta")
        tb.add([("Win", "win") if r.get("won") else ("Loss", "loss"), f"vs {r.get('opp', '')}",
                ((r.get("league") or "Team Ranked") + (", you played" if r.get("mine") else ""), "mute"),
                ("" if d is None else W.signed(round(d)), "text" if d is None else "win" if d >= 0 else "loss"),
                (W.ago(r.get("ts")), "mute")], bold={0}, small={2, 3, 4})
    return tb


def team_name(r):
    """teamName: bold name, muted tag, 'you' on yours; extra: e.g. the org."""
    items = [W.label(r.get("name"), bold=True, wrap=False), W.label(r.get("tag") or "", muted=True, small=True, wrap=False)]
    if r.get("mine"):
        items.append(W.badge("you", "red"))
    return items


def zone_cell(text, zone):
    """The first cell of a standings row with the old inset bar: green for move-up, red for drop."""
    l = W.label(str(text), wrap=False)
    col = C["win"] if zone == "up" else C["loss"] if zone == "drop" else "transparent"
    l.setStyleSheet(f"border-left:4px solid {col}; padding-left:8px;" + (f"color:{C['mute']};" if zone == "drop" else ""))
    return l


def team_head(t, small):
    card = W.Panel(kind="red", cut=True, spacing=6)
    card.add(W.label(small, muted=True, small=True))
    card.add(W.hbox(W.label(t.get("name"), display=True, size=34, wrap=False), W.label(t.get("tag") or "", muted=True, small=True, wrap=False),
                    None, spacing=8, align=Qt.AlignBaseline))
    card.add(team_tiles(t))
    return card


def rows_box():
    """A plain list of interactive rows (a table whose cells hold real buttons and links)."""
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(0)
    return w, lay


def add_row(lay, *items):
    f = QFrame()
    f.setObjectName("trow")
    f.setStyleSheet(f"QFrame#trow {{ border-bottom:1px solid {C['line']}; }}")
    row = W.hbox(*items, margins=(10, 8, 10, 8))
    f.setLayout(row)
    lay.addWidget(f)
    return f


def long_day(ts):
    """'December 31' (toLocaleDateString month long, day numeric)."""
    d = datetime.fromtimestamp(ts or 0)
    return f"{d:%B} {d.day}"


def weekday_time(ts):
    """'Monday 1:00 AM' (toLocaleString weekday long, hour numeric, minute 2-digit)."""
    d = datetime.fromtimestamp(ts or 0)
    return f"{d:%A} {d.hour % 12 or 12}:{d:%M} {'AM' if d.hour < 12 else 'PM'}"


# ---------------------------------------------------------------- all teams
@page("dteams")
class DotaTeamsPage(Page):
    def load(self):
        self.busy()
        D.ready(self, lambda _v: self.fetch("dota_teams", None, ok=self.render))

    def refresh(self):
        self.fetch("dota_teams", None, ok=self.render)

    def act(self, what, extra=None, then=None):
        body = dict(what=what)
        body.update(extra or {})
        self.post("dota_teams", body, ok=lambda _: self.go(then) if then else self.refresh())

    def render(self, v):
        y = self.win.area.verticalScrollBar().value()
        self.clear()
        self.v = v
        self.btns = {}
        m = v.get("mine")
        act_ = v.get("act") or {}
        mv, sizes = v.get("movers", 0), v.get("sizes") or {}
        chal_on, pro_on = (v.get("formed") or {}).get("chal"), (v.get("formed") or {}).get("pro")
        self.add(page_head("Dota 2 teams", f"{act_.get('name', '')}: {act_.get('days_left', 0)} days left, ends {long_day(act_.get('end'))}. "
                                           "Team Ranked → Challengers → Pro League. Teams move between them at the end of each act. "
                                           "Team games never move your solo MMR."))
        # news: a tryout offer first, then your two latest
        off = v.get("offer")
        if off:
            self.btns["tyes"] = W.Button("Accept", self.tryout_yes, kind="red")
            self.btns["tno"] = W.Button("Decline", lambda: self.act("tryout_decline"), kind="ghost")
            self.add(D.banner(f"<b>Tryout:</b> {W.esc(off.get('text'))} " + W.color_span(f"Open until {W.date_str(off.get('until'))}.", C["mute"]),
                              kind="violet", buttons=[self.btns["tyes"], self.btns["tno"]], rich=True))
        mine_news = [n for n in v.get("news") or [] if n.get("mine") and not (off and n.get("kind") == "tryout" and n.get("text") == off.get("text"))]
        for n in mine_news[:2]:
            self.add(D.banner(W.esc(n.get("text")) + "&nbsp;&nbsp;&nbsp;" + W.color_span(W.ago(n.get("ts")), C["mute"]), kind="violet", rich=True))
        # the path
        path = W.Columns((1, 1, 1))
        steps = [("Team Ranked", f"{v.get('ranked', {}).get('teams', 0)} teams",
                  f"Open to anyone. A ranked ladder for five-player teams: team MMR, {v.get('placements')} placement games, medals. Join a team "
                  "near your level or found your own.", True),
                 ("Challengers", f"{sizes.get('chal')} teams",
                  (f"Formed. Two league matches a week for points. When the act ends the top {mv} move up to the Pro League"
                   + ("" if pro_on else f" (or the top {sizes.get('pro')} form it)") + f" and the bottom {mv} drop back to Team Ranked.")
                  if chal_on else v.get("chal_note") or "", chal_on),
                 ("Pro League", f"{sizes.get('pro')} teams",
                  f"Formed. Two league matches a week for points. When the act ends the bottom {mv} drop to Challengers and Challengers' top "
                  f"{mv} come up." if pro_on else v.get("pro_note") or "", pro_on)]
        for i, (title, size, body, on) in enumerate(steps):
            p = W.Panel(title, extra=size, kind="" if on else "violet")
            p.add(W.label(body, muted=True))
            path.cols[i].addWidget(p)
        path.finish()
        self.add(path)
        sig = v.get("signals") or []
        if sig and not off:
            self.add(W.label("What teams see in your results: " + "; ".join(x.get("text", "") for x in sig) + "."
                             + (" One more and a top-32 Team Ranked team will ask you to try out." if len(sig) < 2 else ""), muted=True, small=True))
        self.add(self.mine_section(v, m, mv, sizes, chal_on) if m else self.join_section(v, m))

        # league tables
        g = W.Columns()
        pp = W.Panel("Pro League")
        pp.add(self.league_table(v.get("pro") or [], "pro", mv, sizes, pro_on))
        if pro_on:
            pp.add(W.label(f"The bottom {mv} drop to Challengers when the act ends.", muted=True, small=True))
        cp = W.Panel("Challengers")
        cp.add(self.league_table(v.get("chal") or [], "chal", mv, sizes, pro_on))
        if chal_on:
            cp.add(W.label(f"The top {mv} move up to the Pro League and the bottom {mv} drop to Team Ranked when the act ends." if pro_on
                           else f"The top {sizes.get('pro')} form the Pro League when this act ends.", muted=True, small=True))
        g.cols[0].addWidget(pp)
        g.cols[1].addWidget(cp)
        g.finish()
        self.add(g)

        # Team Ranked and the moves
        g2 = W.Columns()
        rk = v.get("ranked") or {}
        rp = W.Panel("Team Ranked")
        if rk.get("rows"):
            t = D.Table([("#", ""), ("Team", "", 1), ("Medal", ""), ("W–L", "r"), ("This act", "r"), ("Team MMR", "r")])
            for r in rk["rows"]:
                up = (r.get("rank") or 0) <= (mv if chal_on else sizes.get("chal", 0))
                tn = team_name(r)
                if r.get("org"):
                    tn.insert(2, W.label(f"· {r['org']}", muted=True, small=True, wrap=False))
                t.add([zone_cell(r.get("rank"), "up" if up else ""), D.row_widget(*tn, None), (r.get("medal"), "mute"),
                       f"{r.get('wins', 0)}–{r.get('losses', 0)}", (str(r.get("act_games", 0)), "text" if r.get("act_games", 0) >= v.get("qualify_games", 0) else "mute"),
                       str(r.get("mmr"))], on_click=lambda i=r.get("id"): self.go(f"dteam/{i}"), me=bool(r.get("mine")), bold={5}, small={2})
            rp.add(t)
        else:
            rp.add(W.empty("No team has finished its placements yet."))
        note = f"At the act's end the top {mv} move up to Challengers." if chal_on else f"Challengers: {v.get('chal_note', '')}"
        rp.add(W.label(f"{note} To move up a team needs its placements done and {v.get('qualify_games')} team games this act. "
                       f"{rk.get('placed', 0)} of {rk.get('teams', 0)} teams are placed.", muted=True, small=True))
        g2.cols[0].addWidget(rp)
        g2.cols[1].addWidget(self.moves_panel(v))
        g2.finish()
        self.add(g2)
        self.finish()
        if y:
            from PySide6.QtCore import QTimer
            QTimer.singleShot(0, lambda: self.win.area.verticalScrollBar().setValue(y))

    # -------------------------------------------------- your team
    def mine_section(self, v, m, mv, sizes, chal_on):
        league = m.get("tier") != "ranked"
        cols = W.Columns()
        card = W.Panel(kind="red", cut=True, spacing=8)
        card.add(W.label(m.get("tier_name", "") + (f" · signed by {m['org']}" if m.get("org") else ""), muted=True, small=True))
        card.add(W.hbox(W.label(m.get("name"), display=True, size=34, wrap=False), W.label(m.get("tag") or "", muted=True, small=True, wrap=False),
                        None, spacing=8, align=Qt.AlignBaseline))
        card.add(team_tiles(m))
        if m.get("tier") == "ranked":
            if m.get("rank"):
                note = v.get("chal_note") or ""
                where = (f"#{m['rank']} in Team Ranked. {f'The top {mv}' if chal_on else 'The top %s' % sizes.get('chal')} with "
                         f"{v.get('qualify_games')}+ team games this act {'move up to Challengers' if chal_on else 'form Challengers'} when "
                         f"{'this act ends' if chal_on or not re.search('next act', note) else 'next act ends'}.")
            else:
                where = f"Play your {v.get('placements')} placement games to get a team MMR and a place on the ladder."
        elif m.get("tier") == "chal":
            where = f"#{m.get('rank')} in Challengers."
        else:
            where = f"#{m.get('rank')} in the Pro League."
        card.add(W.label(where, small=True))
        tr = m.get("trial")
        if tr:
            card.add(D.rich_label(f"<b>Tryout</b> until {W.esc(W.date_str(tr.get('until')))}: {tr.get('games')} of "
                                  f"{(v.get('tryout') or {}).get('games')} team games played, {tr.get('wins')} won. Win half to keep the seat.", small=True))
        card.add(roster(m, self.go))
        btns = []
        if not league:
            self.btns["tplay"] = W.Button("Team queue", lambda: self.act("play", {}, "dota"), kind="big")
            btns.append(self.btns["tplay"])
        self.btns["tleave"] = W.Button("Disband the team" if m.get("founded") and not league else "Leave the team", self.leave, kind="ghost")
        btns.append(self.btns["tleave"])
        card.add(W.hbox(*btns, None, align=Qt.AlignVCenter))
        if not m.get("seat_ok"):
            card.add(W.label("Your role on the Play page doesn't match your seat here. Change it back to play team games.", small=True, color=C["loss"]))
        card.add(W.label(("League teams play their weekly matches instead of team queue." if league else
                          "Team queue: a Team Ranked game against a team near your team MMR, with the same four teammates.")
                         + f" Team games move your team's standing, not your solo MMR. You've played {m.get('my_games', 0)} with them "
                           f"({m.get('my_wins', 0)} won).", muted=True, small=True))
        cols.cols[0].addWidget(card)

        title = "This week" + ((" in " + ("the " if m.get("tier") == "pro" else "") + m.get("tier_name", "")) if league else "")
        wk = W.Panel(title)
        fx = v.get("fixtures") or []
        self.fx_buttons = []
        if fx:
            box, lay = rows_box()
            for f in fx:
                opp = D.link_label("vs " + D.link(f.get("opp", ""), f"dteam/{f.get('opp_id')}").replace("text-decoration:none;", "text-decoration:none; font-weight:700;"),
                                   self.go)
                if f.get("done"):
                    right = W.label("played", muted=True, wrap=False)
                else:
                    right = W.Button("Play", lambda i=f.get("i"): self.act("play", dict(fixture=i), "dota"), kind="red")
                    self.fx_buttons.append(right)
                add_row(lay, W.label(f.get("league") or "", wrap=False), (opp, 1), right)
            wk.add(box)
            wk.add(W.label(f"A league match you don't play before {weekday_time(v.get('week_end'))} is played by your stand-in.", muted=True, small=True))
        else:
            wk.add(W.empty("Your league matches come with the next league week." if league else
                           "Team Ranked has no fixtures: play team queue whenever you like."))
        cols.cols[1].addWidget(wk)
        rp = W.Panel("Recent matches")
        rp.add(recent(m))
        cols.cols[1].addWidget(rp)
        cols.finish()
        return cols

    def join_section(self, v, m):
        cols = W.Columns()
        fp = W.Panel("Found a team", kind="red", cut=True)
        fp.add(W.label("You and four ladder players near your MMR, one in each other role. It starts in Team Ranked with its placements to play.", muted=True))
        self.tname = W.line_edit("Team name", max_len=24, width=220)
        self.btns["tfound"] = W.Button("Found team", lambda: self.act("found", dict(name=self.tname.text())), kind="red")
        fp.add(W.hbox(self.tname, self.btns["tfound"], None, spacing=6))
        cols.cols[0].addWidget(fp)
        jp = W.Panel("Join a team")
        jp.add(W.label("Team Ranked teams near your level. Challengers and Pro League teams can't be joined: a team gets there by qualifying.", muted=True))
        box, lay = rows_box()
        self.join_buttons = {}
        add_row(lay, W.h3("Team"), None, W.h3("Medal"), 12, W.h3("Players' MMR"), 70)
        for t in v.get("open") or []:
            name = D.link_label(D.link(t.get("name", ""), f"dteam/{t.get('id')}").replace("text-decoration:none;", "text-decoration:none; font-weight:700;")
                                + " " + W.color_span(t.get("tag", ""), C["mute"]), self.go)
            who = W.label(", ".join(p.get("name", "") for p in t.get("players") or []), muted=True, small=True)
            b = W.Button("Join", lambda i=t.get("id"): self.join(i), kind="red")
            self.join_buttons[t.get("id")] = b
            add_row(lay, (W.wrap(W.vbox(name, who, spacing=2)), 1), W.label(t.get("medal", ""), muted=True, small=True, wrap=False), 12,
                    W.label(str(t.get("avg", "")), wrap=False), b)
        jp.add(box)
        cols.cols[1].addWidget(jp)
        cols.finish()
        return cols

    # -------------------------------------------------- tables
    def league_table(self, rows, tier, mv, sizes, pro_on):
        if not rows:
            return W.empty(self.v.get("pro_note") if tier == "pro" else self.v.get("chal_note") or "")
        t = D.Table([("#", ""), ("Team", "", 1), ("Played", "r"), ("W–L", "r"), ("Points", "r")])
        n = len(rows)
        for i, r in enumerate(rows):
            if tier == "pro":
                zone = "drop" if i >= n - mv else ""
            else:
                zone = "up" if ((pro_on and i < mv) or (not pro_on and i < sizes.get("pro", 0))) else "drop" if pro_on and i >= n - mv else ""
            t.add([zone_cell(r.get("rank"), zone), D.row_widget(*team_name(r), None), str(r.get("played", 0)),
                   f"{r.get('lw', 0)}–{r.get('ll', 0)}", str(r.get("pts", 0))], on_click=lambda i=r.get("id"): self.go(f"dteam/{i}"),
                  me=bool(r.get("mine")), bold={4})
        return t

    def moves_panel(self, v):
        p = W.Panel("Moves and champions")
        mvs = v.get("moves")
        champs = list(reversed(v.get("champions") or []))
        if mvs:
            parts = [f"{t}: {', '.join(mvs.get(k) or [])}" for k, t in (("up_pro", "up to the Pro League"), ("down_pro", "down to Challengers"),
                                                                     ("up_chal", "up to Challengers"), ("down_chal", "back to Team Ranked"))
                     if mvs.get(k)]
            p.add(D.rich_label(f"<b>{W.esc(mvs.get('name'))}</b>: {W.esc('; '.join(parts) or 'nobody moved')}.", small=True))
        for c in champs:
            bits = ("Pro League " + c["pro"] if c.get("pro") else "") + (", " if c.get("pro") and c.get("chal") else "") + \
                   ("Challengers " + c["chal"] if c.get("chal") else "")
            p.add(D.rich_label(f"<b>{W.esc(c.get('name'))}</b>: {W.esc(bits)}.", small=True))
        if not mvs and not champs:
            p.add(W.empty(f"No act has ended since teams started. {v.get('chal_note') or ''}"))
        news = v.get("news") or []
        if news:
            p.add(W.h3("News"))
            for n in news:
                txt = W.color_span(n.get("text"), C["text"] if n.get("mine") else C["mute"]) + " " + W.color_span(W.ago(n.get("ts")), C["dim"])
                p.add(D.rich_label(txt, small=True))
        return p

    # -------------------------------------------------- actions with a question first
    def join(self, tid):
        m = self.v.get("mine")
        if not m or D.ask(self, f"Leave {m.get('name')} and join this team?"):
            self.act("join", dict(id=tid))

    def tryout_yes(self):
        m = self.v.get("mine")
        q = f"Accepting disbands {m.get('name')}. Go?" if m and m.get("founded") and m.get("tier") == "ranked" else f"Leave {(m or {}).get('name')} for the tryout?"
        if not m or D.ask(self, q):
            self.act("tryout_accept")

    def leave(self):
        m = self.v.get("mine") or {}
        q = f"Disband {m.get('name')}? It leaves Team Ranked for good." if m.get("founded") and m.get("tier") == "ranked" else f"Leave {m.get('name')}?"
        if D.ask(self, q):
            self.act("leave")


# ---------------------------------------------------------------- one team
@page("dteam")
class DotaTeamPage(Page):
    def load(self):
        try:
            tid = int(self.arg or 0)
        except ValueError:
            tid = 0
        self.busy()
        self.fetch("dota_teams", dict(id=tid), ok=self.render)

    def render(self, v):
        self.clear()
        t = (v or {}).get("team")
        if not t:
            return self.fail("Team not found.")
        self.back = W.Button("All teams", lambda: self.go("dteams"))
        self.add(W.hbox(self.back, None))
        cols = W.Columns()
        small = t.get("tier_name", "") + (f" · signed by {t['org']}" if t.get("org") else "") + (f" · {t['region']}" if t.get("region") else "")
        card = team_head(t, small)
        card.add(roster(t, self.go))
        cols.cols[0].addWidget(card)
        rp = W.Panel("Recent matches")
        rp.add(recent(t))
        cols.cols[1].addWidget(rp)
        cols.finish()
        self.add(cols)
        self.finish()
