"""SC2 Learn: Start here, League path, Build orders (pick a build to practise per matchup, your graded games),
Attack timings, Answers and the Climb guide, for the race picked on the right. Based on PiG's Bronze to GM series."""
from PySide6.QtCore import QUrl, Qt
from PySide6.QtGui import QColor, QDesktopServices, QLinearGradient, QPainter
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from ... import brand
from .. import sc2common as S
from .. import widgets as W
from ..common import mem
from ..shell import Page
from ..theme import C
from . import page

LEARN_TABS = [("start", "Start here"), ("path", "League path"), ("builds", "Build orders"), ("timings", "Attack timings"),
              ("answers", "Answers"), ("climb", "Climb guide")]
VS_NAME = dict(t="Terran", z="Zerg", p="Protoss", any="anyone")


def learn_mem(win):
    return mem(win, "learn", race=None, build=None, vs="any", tvs="any")


class BuildItem(QFrame):
    """One build in the list on the left; the open one has a red edge."""

    def __init__(self, name, used, on, click):
        super().__init__()
        self.on, self.click = on, click
        self.setCursor(Qt.PointingHandCursor)
        row = QHBoxLayout(self)
        row.setContentsMargins(18, 8, 18, 8)
        row.setSpacing(8)
        self.name = W.label(name, bold=True)
        self.name.setStyleSheet(f"color:{C['text'] if on else C['mute']};")
        row.addWidget(self.name, 1)
        if used:
            row.addWidget(W.badge(used, "red2"))
        self.setAttribute(Qt.WA_Hover, True)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.click()

    def enterEvent(self, e):
        self.name.setStyleSheet(f"color:{C['text']};")
        self.update()

    def leaveEvent(self, e):
        self.name.setStyleSheet(f"color:{C['text'] if self.on else C['mute']};")
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        if self.on:
            g = QLinearGradient(0, 0, self.width() * 0.8, 0)
            g.setColorAt(0, QColor(224, 25, 62, 28))
            g.setColorAt(1, QColor(0, 0, 0, 0))
            p.fillRect(self.rect(), g)
            p.fillRect(0, 0, 3, self.height(), QColor(C["red2"]))
        elif self.underMouse():
            p.fillRect(self.rect(), QColor(255, 255, 255, 6))


def heading_row(title_widget, right=()):
    return W.hbox(title_widget, None, *right)


def rich_p(html, muted=False, small=False):
    l = S.rich(html, small=small, muted=muted)
    return l


@page("learn")
class LearnPage(Page):
    def load(self):
        if not hasattr(self, "me"):
            self.busy()

        def got_c(lc):
            if not lc:
                self.fail("The Learn pages could not be loaded.")
                return
            self.fetch("learn_me", ok=lambda me: self.render(lc, me))
        S.get_learn(self.win, got_c, fail=self.fail)

    def render(self, lc, me):
        self.lc, self.me = lc, me
        L = learn_mem(self.win)
        if L["race"] is None:
            L["race"] = me.get("race")
        if L["race"] not in (lc.get("races") or {}):
            L["race"] = "terran"
        tab = self.arg if self.arg in dict(LEARN_TABS) else "start"
        self.tab = tab
        race = L["race"]
        R = lc["races"][race]
        y = self.win.area.verticalScrollBar().value()
        same_page = getattr(self, "_drawn", None) == (tab,)
        self.clear()
        self._drawn = (tab,)
        self.raceseg = W.Seg([(r, W.cap(r)) for r in ("terran", "zerg", "protoss")], race, self._set_race)
        hl = QVBoxLayout()
        hl.setSpacing(4)
        hl.addWidget(W.h1("Learn"))
        hl.addWidget(W.label(f"Build orders, answers and a league-by-league plan, based on PiG's Bronze to GM series. "
                             f"Patch {(lc.get('patch') or {}).get('name', '')}.", muted=True))
        head = QHBoxLayout()
        head.setSpacing(20)
        head.addLayout(hl, 1)
        head.addWidget(self.raceseg, 0, Qt.AlignTop)
        self.add(head)
        self.tabs = W.tabs(LEARN_TABS, tab, lambda k: self.go(f"learn/{k}"))
        self.add(self.tabs)
        my_league = me.get("league") or "bronze"
        getattr(self, "tab_" + tab)(lc, me, R, race, my_league, L)
        credit = lc.get("credit") or {}
        cw = QWidget()
        cl = QVBoxLayout(cw)
        cl.setContentsMargins(0, 12, 0, 0)
        cl.setSpacing(14)
        cl.addWidget(S.Line())
        links = ", ".join(f'<a href="{W.esc(u)}" style="color:{C["violet2"]}; text-decoration:none;">{W.esc(t)}</a>'
                          for t, u in (credit.get("links") or [])[:3])
        ct = S.rich(W.esc(credit.get("text", "")) + " " + links + ".", small=True, muted=True)
        ct.setOpenExternalLinks(False)
        ct.linkActivated.connect(lambda u: QDesktopServices.openUrl(QUrl(u)))
        ct.setMaximumWidth(900)
        self.credit = ct
        cl.addWidget(ct)
        self.add(cw)
        self.finish()
        if same_page:
            from PySide6.QtCore import QTimer
            QTimer.singleShot(0, lambda: self.win.area.verticalScrollBar().setValue(y))

    # -------------------------------------------------- tabs
    def tab_start(self, lc, me, R, race, my_league, L):
        p = W.Panel(f"{R.get('name')}: the plan")
        p.add(S.md(R.get("style")))
        self.add(p)
        panels = []
        for b in (lc.get("basics") or []) + (R.get("basics") or []):
            bp = W.Panel(b.get("title"))
            bp.add(S.md(b.get("text")))
            bp.body.addStretch(1)
            panels.append(bp)
        self.add(S.Grid(panels, 2))
        pt = lc.get("patch") or {}
        cp = W.Panel("What changed since the videos")
        cp.add(S.md(pt.get("note")))
        cp.add(S.md("\n".join("- " + x for x in (pt.get("changes") or {}).get(race, []))))
        self.add(cp)

    def tab_path(self, lc, me, R, race, my_league, L):
        self.stage_buttons = []
        for st in R.get("stages") or []:
            here = my_league in (st.get("leagues") or [])
            p = W.Panel(kind="red" if here else "")
            p.add(heading_row(W.h2(st.get("title")), [W.badge("You are here", "red2")] if here else []))
            p.add(S.rich(" ".join(f'<b style="color:{W.league_color(l)}">{W.esc(W.LNAME.get(l, l))}</b>' for l in st.get("leagues") or []), small=True))
            p.add(S.md("\n".join("- " + f for f in st.get("focus") or [])))
            builds = [b for b in st.get("builds") or [] if b in (lc.get("builds") or {})]
            if builds:
                p.add(W.h3("Builds for this stage"))
                bs = []
                for b in builds:
                    btn = W.Button(lc["builds"][b]["name"], lambda b=b: S.learn_build(self, b), kind="ghost")
                    bs.append(btn)
                    self.stage_buttons.append(btn)
                p.add(W.flow(bs, spacing=6))
            ans = [a for a in st.get("answers") or [] if a in (lc.get("answers") or {})]
            if ans:
                p.add(W.h3("Answers to learn here"))
                p.add(W.flow([W.badge(lc["answers"][a]["title"]) for a in ans], spacing=6))
            self.add(p)

    def tab_builds(self, lc, me, R, race, my_league, L):
        B = lc.get("builds") or {}
        ids = [k for k, b in B.items() if b.get("race") == race]
        picks = me.get("picks") or {}
        if L["build"] not in ids:
            L["build"] = next((k for k in ids if k in picks.values()), ids[0] if ids else None)
        bid = L["build"]
        if not bid:
            self.add(W.empty("No build orders for this race."))
            return
        b = B[bid]
        rl = race[0]
        cols = W.Columns((0.42, 1))
        lp = W.Panel(pad=(0, 8, 0, 14), spacing=0)
        self.build_items = {}
        for st in R.get("stages") or []:
            own = [k for k in ids if B[k].get("stage") == st.get("id")]
            if not own:
                continue
            h = W.h3(st.get("title", "").split(":")[0])
            h.setContentsMargins(18, 16, 18, 6)
            lp.add(h)
            for k in own:
                used = ", ".join(mu.upper() for mu, v in picks.items() if v == k)
                it = BuildItem(B[k]["name"], used, k == bid, lambda k=k: S.learn_build(self, k))
                self.build_items[k] = it
                lp.add(it)
        cols.cols[0].addWidget(lp)

        top = W.Panel()
        top.add(heading_row(W.h2(b.get("name")), [W.label(b.get("source") or "", muted=True, small=True, wrap=False)]))
        top.add(S.rich(S.inline_md(b.get("summary")), muted=True))
        self.pick_buttons = {}
        pb = []
        for v in b.get("vs") or []:
            mu = rl + "v" + v
            on = picks.get(mu) == bid
            btn = W.Button(("Practising" if on else "Practise") + f" vs {VS_NAME.get(v, v)}", lambda mu=mu, on=on: self._pick(mu, on),
                           kind="red" if on else "")
            self.pick_buttons[mu] = btn
            pb.append(btn)
        top.add(W.flow(pb, spacing=6))
        cols.cols[1].addWidget(top)

        bo = W.Panel("Build order")
        steps = QWidget()
        g = QGridLayout(steps)
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(0)
        g.setVerticalSpacing(0)
        g.setColumnStretch(1, 1)
        r = 0
        for s in b.get("steps") or []:
            wl = W.label(s[0], wrap=False)
            wl.setStyleSheet(f"color:{C['violet2']}; font-weight:700;")
            wl.setContentsMargins(10, 8, 10, 8)
            wl.setMinimumWidth(120)
            wl.setAlignment(Qt.AlignLeft | Qt.AlignTop)
            g.addWidget(wl, r, 0)
            html = f'<b style="color:{C["text"]}">{S.inline_md(s[1])}</b>'
            if len(s) > 2 and s[2]:
                html += (f'<br><span style="font-size:13px; color:{C["mute"]}">'
                         + f'<span style="color:{C["dim"]}"> then </span>'.join(S.inline_md(x) for x in s[2]) + "</span>")
            sl = S.rich(html)
            sl.setContentsMargins(10, 8, 10, 8)
            g.addWidget(sl, r, 1)
            g.addWidget(S.Line(), r + 1, 0, 1, 2)
            r += 2
        bo.add(steps)
        if b.get("attack"):
            bo.add(W.h3("When to attack"))
            bo.add(S.rich(S.inline_md(b["attack"])))
        if b.get("scout"):
            bo.add(W.h3("Scouting"))
            bo.add(S.rich(S.inline_md(b["scout"])))
        if b.get("notes"):
            bo.add(W.h3("Notes"))
            bo.add(S.md("\n".join("- " + n for n in b["notes"])))
        bench = b.get("bench") or []
        if bench:
            bo.add(W.h3("Benchmarks"))
            for x in bench:
                html = f'<b>{W.esc(x.get("label"))}</b>' + (f" by {W.fmt_dur(x['ref'])}" if x.get("ref") else "")
                if x.get("note"):
                    html += f'<span style="color:{C["mute"]}">. {W.esc(x["note"])}</span>'
                bo.add(S.rich(html, small=True))
        cols.cols[1].addWidget(bo)

        hp = W.Panel("Your games with this build")
        h = (me.get("history") or {}).get(bid)
        if not h:
            hp.add(W.label("Pick a matchup above and play. Every game in that matchup gets graded against this build on its score screen, "
                           "and your best times show up here.", muted=True, small=True))
        else:
            items = [(str(h.get("games")), "games graded"), (f"{round(100 * (h.get('on_time') or 0) / max(1, h.get('total') or 0))}%", "steps on time")]
            items += [(W.fmt_dur(v), "best: " + k) for k, v in (h.get("best") or {}).items()]
            hp.add(W.tiles(items))
            t = W.Table([("", ""), ("", "", 1), ("", ""), ("", "r")])
            t.horizontalHeader().hide()
            for gm in h.get("last") or []:
                o = gm.get("outcome")
                t.add([("Win" if o == "win" else "Loss", "win" if o == "win" else "loss"), f"{gm.get('on_time')} of {gm.get('total')} on time",
                       (", ".join(f"{l} {'not reached' if tt is None else W.fmt_dur(tt)}" for l, tt in gm.get("benches") or []), "mute"),
                       (W.ago(gm.get("ts")), "mute")], on_click=lambda mid=gm.get("id"): self.go(f"match/{mid}"))
            hp.add(t)
            self.hist_table = t
        cols.cols[1].addWidget(hp)
        self.add(cols.finish())

    def tab_timings(self, lc, me, R, race, my_league, L):
        T = lc.get("timings") or {"note": "", "races": {}}
        p = W.Panel()
        p.add(S.md(T.get("note")))
        self.add(p)
        self.tvs = W.Seg([("any", "Every matchup"), ("terran", "vs Terran"), ("zerg", "vs Zerg"), ("protoss", "vs Protoss")], L["tvs"] or "any",
                         lambda v: self._set(tvs=v))
        self.add(W.hbox(self.tvs, None))
        lst = [x for x in (T.get("races") or {}).get(race, []) if (L["tvs"] or "any") == "any" or L["tvs"] in (x.get("vs") or [])]
        self.timing_buttons = []
        for x in lst:
            tp = W.Panel()
            badges = [W.badge(x.get("hits", ""), "red2"), W.badge(x.get("kind", ""))] + [W.badge(f"vs {v[0].upper()}") for v in x.get("vs") or []]
            tp.add(heading_row(W.h2(x.get("name")), [W.wrap(W.hbox(*badges, spacing=6))]))
            left = QWidget()
            lc_ = QVBoxLayout(left)
            lc_.setContentsMargins(0, 0, 0, 0)
            lc_.addWidget(W.h3("What you leave with"))
            lc_.addWidget(W.label(x.get("army", "")))
            lc_.addWidget(W.label(f"Supply {x.get('supply')}. Needs: {x.get('needs')}.", muted=True, small=True))
            lc_.addStretch(1)
            right = QWidget()
            rc = QVBoxLayout(right)
            rc.setContentsMargins(0, 0, 0, 0)
            rc.addWidget(W.h3("How you get there"))
            rc.addWidget(S.md("\n".join("- " + t for t in x.get("steps") or [])))
            rc.addStretch(1)
            tp.add(S.Grid([left, right], 2))
            tp.add(W.h3("The attack"))
            tp.add(W.label(x.get("goal", "")))
            tp.add(S.rich(f'<b>If it does not work:</b> {W.esc(x.get("fails"))}', small=True, muted=True))
            if x.get("build") and x["build"] in (lc.get("builds") or {}):
                btn = W.Button(f"Full build order: {lc['builds'][x['build']]['name']}", lambda b=x["build"]: S.learn_build(self, b), kind="ghost")
                self.timing_buttons.append(btn)
                tp.add(W.hbox(btn, None))
            self.add(tp)
        if not lst:
            self.add(W.empty("No timing listed for that matchup."))

    def tab_answers(self, lc, me, R, race, my_league, L):
        vs = L["vs"]
        A = lc.get("answers") or {}
        ids = [k for k, a in A.items() if a.get("race") == race and (vs == "any" or a.get("vs") == vs or a.get("vs") == "any")]
        self.lvs = W.Seg([(v, "All" if v == "any" else "vs " + VS_NAME[v]) for v in ("any", "t", "z", "p")], vs, lambda v: self._set(vs=v))
        self.add(W.hbox(self.lvs, None))
        rl = race[0]
        panels = []
        self.practice_buttons = []
        for k in ids:
            a = A[k]
            vsr = "" if a.get("vs") == "any" else dict(t="terran", z="zerg", p="protoss").get(a.get("vs"), "")
            ap = W.Panel()
            ap.add(heading_row(W.h2(a.get("title")), [W.badge("any matchup" if a.get("vs") == "any" else rl.upper() + "v" + str(a.get("vs")).upper())]))
            ap.add(S.rich(f'<b style="color:{C["text"]}">How you spot it:</b> {S.inline_md(a.get("tell"))}', muted=True))
            ap.add(S.md("\n".join("- " + d for d in a.get("do") or [])))
            if a.get("style") and a["style"] in (lc.get("practice") or {}):
                btn = W.Button(f"Practise against {lc['practice'][a['style']].split(':')[0].lower()}",
                               lambda s=a["style"], r=vsr: S.learn_practice(self, s, r), kind="ghost")
                self.practice_buttons.append(btn)
                ap.add(W.hbox(btn, None))
            ap.body.addStretch(1)
            panels.append(ap)
        self.add(S.Grid(panels, 2))

    def tab_climb(self, lc, me, R, race, my_league, L):
        mine = me.get("mine") or {}
        ref = (me.get("ref") or {}).get(race) or []
        n = lambda v: "–" if v is None else W.fmt_num(v)
        p = W.Panel(f"Your numbers next to real {R.get('name')} players")
        p.add(W.label("Medians from real ranked games at each league. These are the regular NA/EU leagues. "
                      f"{brand.NAME}'s MMR comes only from results on its own ladder, so early in an episode a league here is easier to reach "
                      f"than the table suggests, and later on it can be harder. Where there weren't enough {R.get('name')} games to trust, the row uses "
                      "every race together. Workers at 6:00 and supply at 8:00 are where most climbing comes from.", muted=True, small=True))
        t = S.GridTable([("", ""), ("Workers at 6:00", "r"), ("Supply at 8:00", "r"), ("Unspent at 6:00", "r")])
        you = f'<b>You</b> <span style="color:{C["mute"]}; font-size:13px">(your last {mine.get("games") or 0} games, any race)</span>'
        t.row([(you, "rich"), (f"<b>{n(mine.get('wrk6'))}</b>", "rich"), (f"<b>{n(mine.get('sup8'))}</b>", "rich"),
               (f"<b>{n(mine.get('unspent'))}</b>" + W.color_span(" avg", C["dim"]), "rich")])
        for r in ref:
            lab = W.color_span(r.get("label"), W.league_color(r.get("league"))) + ("" if r.get("same_race") else " " + W.color_span("all races", C["dim"]))
            t.row([(lab, "rich"), n(r.get("wrk6")), n(r.get("sup8")), n(r.get("unsp6"))])
        p.add(t)
        self.add(p)
        self.climb_buttons = []
        for c in lc.get("climb") or []:
            here = c.get("league") == my_league or (my_league == "grandmaster" and c.get("league") == "masters")
            cp = W.Panel(kind="red" if here else "")
            title = S.rich(f'<span style="font-family:\'{W.theme.DISPLAY}\'; font-size:19px;">'
                           f'{W.color_span(W.LNAME.get(c.get("league"), ""), W.league_color(c.get("league")))} '
                           f'{W.color_span("to", C["dim"])} {W.color_span(W.LNAME.get(c.get("to"), ""), W.league_color(c.get("to")))}</span>', wrap=False)
            cp.add(heading_row(title, [W.badge("You are here", "red2")] if here else []))
            cp.add(S.rich(S.inline_md(c.get("why")), muted=True))
            cp.add(S.md("\n".join("- " + f for f in c.get("fix") or [])))
            row = [W.label("Practise against:", muted=True, small=True, wrap=False)]
            for pr in c.get("practice") or []:
                if pr in (lc.get("practice") or {}):
                    btn = W.Button(lc["practice"][pr].split(":")[0], lambda s=pr: S.learn_practice(self, s, ""), kind="ghost")
                    self.climb_buttons.append(btn)
                    row.append(btn)
            cp.add(W.flow(row, spacing=6))
            self.add(cp)

    # -------------------------------------------------- actions
    def _set(self, **kw):
        learn_mem(self.win).update(kw)
        self.render(self.lc, self.me)

    def _set_race(self, r):
        learn_mem(self.win).update(race=r, build=None)
        self.render(self.lc, self.me)

    def _pick(self, mu, on):
        L = learn_mem(self.win)
        self.post("learn_pick", {"matchup": mu, "build": "" if on else L["build"]}, ok=lambda _r: self.load())
