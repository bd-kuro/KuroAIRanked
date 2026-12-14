"""StarCraft II organizations (the old pageSc2Orgs) and the Scene feed for both games (pageScene).

Routes: orgs; scene, scene/sc2, scene/dota, scene/mine."""
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget

from .. import widgets as W
from ..shell import Page
from ..theme import C
from . import page
from .social_kit import FeedItem, a, ask, b, banner, esc, name_row, rich

KIND_NAME = dict(trial="Trial offer", academy="Academy offer", main="Call-up")


@page("orgs")
class OrgsPage(Page):
    def load(self):
        self.busy()
        self.fetch("sc2_orgs", None, ok=self.render)

    def act(self, what):
        self.post("sc2_orgs", dict(what=what), ok=lambda r: self.load())

    def who(self, w):
        tr = f' <span style="color:{C["mute"]};font-size:13px;">trial to {esc(W.date_str(w["end"]))}</span>' if (w.get("kind") == "trial" and w.get("end")) else ""
        if w.get("me"):
            row = name_row(f'<b style="color:{C["red2"]}">{esc(w.get("name"))}</b>', [("you", "red")], self)
            if tr:
                row.layout().insertWidget(2, rich(tr, wrap=False))
            return row
        form = ""
        if w.get("form") is not None:
            form = f' <span style="color:{C["win"] if w["form"] >= 0 else C["loss"]};font-size:13px;">{esc(W.signed(w["form"]))}</span>'
        return name_row(a(w.get("name"), f"profile/{w.get('id')}") + f' <span style="color:{C["mute"]};font-size:13px;">{esc(w.get("league"))}</span>'
                        + form + tr, (), self)

    def people(self, panel, ws):
        box = QWidget()
        col = W.vbox(spacing=2)
        box.setLayout(col)
        for w in ws or []:
            col.addWidget(self.who(w))
        if not ws:
            col.addWidget(W.label("open seats", muted=True))
        panel.add(box)

    def render(self, v):
        self.clear()
        r = v.get("rules") or {}
        orgs = v.get("orgs") or []
        self.add(W.h1("Organizations"))
        self.add(W.sub(f"{len(orgs)} orgs. Each has a main roster ({r.get('main')} seats: Pro League players"
                       + ("" if v.get("circuit_started") else "; until the Pro League forms, the top of the ladder")
                       + f"), an academy ({r.get('academy')}: Challengers members, then the Legend League's best) and room for a trialist. "
                       f"Contracts run to the end of an act; the first {r.get('transfer_days')} days of an act are the transfer window. "
                       "A contract never changes a rating or a tier."))
        o = v.get("offer")
        if o:
            self.add(banner(f"<b>{esc(KIND_NAME.get(o.get('kind'), 'Offer'))}:</b> {esc(o.get('text'))} "
                            f'<span style="color:{C["mute"]};font-size:13px;">Open until {esc(W.date_str(o.get("until")))}.</span>',
                            kind="violet", rich=True, buttons=[W.Button("Accept", lambda: self.act("accept"), kind="red"),
                                                               W.Button("Decline", lambda: self.act("decline"), kind="ghost")]))
        win = v.get("window") or {}
        if win.get("open"):
            self.add(banner(f"<b>Transfer window open</b> until {esc(W.date_str(win.get('until')))}: orgs can sign players under contract elsewhere.",
                            kind="violet", rich=True))
        me = v.get("me")
        if me:
            p = W.Panel(kind="red", cut=True)
            p.add(W.label("Your contract", muted=True, small=True))
            p.add(rich(f'<span style="font-size:34px;">{esc(me.get("org"))}</span> <span style="color:{C["mute"]};font-size:13px;">{esc(me.get("tag"))}</span>'))
            kind = me.get("kind")
            k = "Main roster" if kind == "main" else (
                f"On trial with the academy until {W.date_str(me.get('end'))}: play {r.get('trial_games')} games (ranked or Legend League) "
                "and hold your MMR or win half of them") if kind == "trial" else "Academy"
            p.add(W.label(f"{k} · since {W.date_str(me.get('since'))}" + (f" · contract runs through {me.get('until')}" if kind != "trial" else "") + ".",
                          muted=True))
            p.add(W.label("A contract is a tag, a roster place and news. Your tier in the circuit is still yours to earn: Legend League, "
                          "then Challengers, then the Pro League.", muted=True, small=True))
            p.add(W.hbox(W.Button("Leave the org", self.leave, kind="ghost"), None))
            self.me = me
        else:
            p = W.Panel("No contract")
            sc = v.get("scout")
            txt = (f"Scouts from <b>{esc(sc.get('org'))}</b> are watching your games. " if sc else "")
            if v.get("tier") == "t2":
                txt += "You earned a place in Challengers, so the academies are watching."
            elif v.get("tier") == "t1":
                txt += "You're a pro. A main roster will call."
            else:
                txt += esc(f"Orgs scout results: a climb of {r.get('rise')}+ MMR in a week, reaching Diamond or Masters, a top-32 place in the "
                           f"Legend League, and wins over players {r.get('giant_gap')}+ MMR above you. Two of those and an org offers a "
                           f"{r.get('trial_days')}-day trial.")
            p.add(rich(txt, muted=True))
            sig = v.get("signals") or []
            if sig:
                p.add(W.label("What a scout sees in your results right now:", muted=True, small=True))
                p.add(rich("<ul style='margin:0'>" + "".join(f"<li>{esc(x.get('text'))}</li>" for x in sig) + "</ul>", small=True))
        self.add(p)

        cols = W.Columns((1.6, 1))
        grid = W.Columns((1, 1), breakpoint=520)
        for i, og in enumerate(orgs):
            q = W.Panel(og.get("name"), extra=og.get("tag"))
            q.add(W.label("Main roster", muted=True, small=True))
            self.people(q, og.get("main"))
            q.add(W.label("Academy", muted=True, small=True))
            self.people(q, og.get("academy"))
            if og.get("trial"):
                q.add(W.label("On trial", muted=True, small=True))
                self.people(q, og["trial"])
            grid.cols[i % 2].addWidget(q)
        cols.cols[0].addWidget(grid.finish())
        f = W.Panel("Recent moves")
        log = (v.get("log") or [])[:25]
        if log:
            for i, x in enumerate(log):
                ids = x.get("ids") or []
                txt = a(x.get("text"), f"profile/{ids[0]}") if ids and ids[0] is not None else esc(x.get("text"))
                f.add(FeedItem(txt, W.ago(x.get("ts")), self, last=i == len(log) - 1))
        else:
            f.add(W.empty("No moves yet."))
        f.add(rich(a("The whole scene", "scene/sc2", bold=False), self, small=True))
        cols.cols[1].addWidget(f)
        self.add(cols.finish())
        self.finish()

    def leave(self):
        if ask(self, "Leave " + str(self.me.get("org")) + "?"):
            self.act("leave")


SCENE_KIND = dict(org_sign="Signing", org_trial="Trial", org_trial_pass="Signing", org_trial_fail="Trial", org_release="Release",
                  org_transfer="Transfer", org_promote="Promotion", org_move="Roster", org_window="Window", org_new="New org",
                  org_fold="Org folds", org_scout="Scouting", org_leave="Roster", upset="Upset", streak="Streak", streak_end="Streak",
                  cup="GM Cup", clan="Clan", result="Result", top1="Number one", gm="Grandmaster", masters="Masters", circuit="Circuit",
                  team_league="League", team_roster="Roster", team_disband="Disband", team_new="New team", team_transfer="Transfer",
                  team_window="Window", team_act="Act", team_tryout="Tryout", team_news="Teams")
SCENE_HOT = {"upset", "org_transfer", "cup", "result", "team_transfer", "org_fold", "org_new", "top1"}


@page("scene")
class ScenePage(Page):
    def load(self):
        self.tab = self.arg if self.arg in ("sc2", "dota", "mine") else "all"
        self.busy()
        self.fetch("scene", dict(game=self.tab, limit=150), ok=self.render)

    def render(self, v):
        self.clear()
        tab = self.tab
        self.add(W.h1("Scene"))
        self.add(W.sub("What is happening around the ladders: signings, trials and releases, transfers, upsets, streaks, league and cup "
                       "results" + (", and the Dota teams' moves" if v.get("dota") else "") + ". Every line comes from games that were played"
                       + (" (upsets, streaks and Grandmaster Cups come from the shared ladder)" if v.get("shared") else "") + "."))
        opts = [("all", "Everything"), ("sc2", "StarCraft II")] + ([("dota", "Dota 2")] if v.get("dota") or tab == "dota" else []) + [("mine", "About you")]
        self.add(W.tabs(opts, tab, lambda k: self.go("scene" if k == "all" else f"scene/{k}")))
        p = W.Panel()
        items = v.get("items") or []
        last = ""
        for i, x in enumerate(items):
            d = datetime.fromtimestamp(x.get("ts") or 0).strftime("%A, %B %-d")
            if d != last:
                h = W.h3(d)
                h.setContentsMargins(0, 8, 0, 4)
                p.add(h)
                last = d
            ids = x.get("ids") or []
            route = x.get("link") or ((("dteams" if x.get("game") == "dota" else f"profile/{ids[0]}")) if ids and ids[0] is not None else "")
            label = SCENE_KIND.get(x.get("kind"), "News")
            hot = x.get("kind") in SCENE_HOT
            bd = W.badge(label, "red" if hot else None)
            bd.setMinimumWidth(74)
            bd.setAlignment(Qt.AlignCenter)
            row = QWidget()
            lay = W.hbox(bd, spacing=8)
            if tab == "all":
                lay.addWidget(W.label("Dota 2" if x.get("game") == "dota" else "SC2", muted=True, small=True, wrap=False))
            lay.addWidget(rich(a(x.get("text"), route) if route else esc(x.get("text")), self), 1)
            row.setLayout(lay)
            nxt = items[i + 1] if i + 1 < len(items) else None
            end = nxt is None or datetime.fromtimestamp(nxt.get("ts") or 0).strftime("%A, %B %-d") != d
            p.add(FeedItem(row, W.ago(x.get("ts")), self, mine=bool(x.get("mine")), last=end))
        if not items:
            p.add(W.empty("Nothing about you yet. Climb, win against players above you or make the Legend League's top 32 and the orgs will notice."
                          if tab == "mine" else "Quiet so far. Give the ladder a little while."))
        self.add(p)
        self.finish()
