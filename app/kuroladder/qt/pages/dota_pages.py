"""Dota 2 Matches (dmatches), Stats (dstats), Learn (dlearn), your Dota profile (dprofile) and a bot's profile (dbot/<id>,
with Add friend / Accept / Whisper / Invite to party / Remove from party / Remove friend).
Old app: pageDotaMatches, pageDotaStats (+ dota_tuning), pageDotaLearn, pageDotaProfile, pageDotaBot, inviteToast."""
from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QDesktopServices

from ... import brand
from .. import dota_common as D
from .. import widgets as W
from ..common import page_head
from ..shell import Page
from ..theme import C
from . import page


# ============================================================================ matches
@page("dmatches")
class DotaMatchesPage(Page):
    def load(self):
        self.busy()
        D.ready(self, lambda v: self.fetch("dota_matches", dict(limit=200), ok=self.render))

    def render(self, d):
        self.clear()
        self.add(page_head("Dota 2 matches", f"Every Dota game you played through {brand.NAME}. Click one for its score screen."))
        p = W.Panel(pad=(8, 6, 8, 6))
        ms = d.get("matches") or []
        if ms:
            self.table = D.match_table(ms, self.go)
            p.add(self.table)
        else:
            p.add(W.empty("No Dota games yet."))
        self.add(p)
        self.finish()


# ============================================================================ stats
@page("dstats")
class DotaStatsPage(Page):
    def load(self):
        self.busy()
        D.ready(self, lambda v: self.fetch("dota_stats", None, ok=self.render))

    def render(self, s):
        self.clear()
        a = s.get("avg") or {}
        g = s.get("games") or 0
        self.add(page_head("Dota 2 stats", "Your own numbers, read from the replays of the games you played here."))
        self.add(W.tiles([(str(g), "games"), (W.pct(s.get("wins", 0), s.get("losses", 0)), "win rate"),
                          (f"{D._num(a.get('k'))} / {D._num(a.get('d'))} / {D._num(a.get('a'))}" if g else "–", "average K/D/A"),
                          (D._num(a.get("gpm")) if g else "–", "gold per minute"),
                          ("–" if a.get("lh10") is None else D._num(a["lh10"]), "last hits at 10:00"),
                          (W.fmt_dur(a.get("dur")) if g else "–", "average game")], min_w=150))
        cols = W.Columns()
        cols.cols[0].addWidget(D.split_panel("By hero", "Hero", s.get("heroes") or []))
        cols.cols[1].addWidget(D.split_panel("By role", "Role", s.get("roles") or []))
        cols.finish()
        self.add(cols)
        # the comparison and what the bots learned come after, each on its own (a missing one just stays empty)
        self.compare_box = W.wrap(W.vbox())
        self.tuning_box = W.wrap(W.vbox())
        self.add(self.compare_box)
        self.add(self.tuning_box)
        self.finish()
        self.fetch("dota_tuning", None, ok=self.tuning, fail=lambda e: None)
        self.fetch("dota_learn", None, ok=lambda L: self.compare_box.layout().addWidget(D.compare_panel(L)), fail=lambda e: None)

    def tuning(self, t):
        p = W.Panel()
        p.add(W.h3("What the bots have learned"))
        p.add(W.label("After every game you finish, each bot core is compared with real players of its medal (last hits at 10:00, farm "
                      "over the whole game) and its skill band is nudged toward them. 100% means the bots of that band farmed exactly like "
                      f"real players. Bot script {t.get('script', '')}.", muted=True, small=True))
        tb = D.Table([("Skill band", "", 1), ("Bot games seen", "r"), ("Last hits at 10 vs real", "r"), ("Last-hit chance change", "r"),
                      ("Whole-game farm vs real", "r"), ("Farming time", "r")])
        for b in t.get("bands") or []:
            n = b.get("samples") or 0
            sh = round((b.get("lh_shift") or 0) * 100)
            tb.add([b.get("name") or "", str(n), f"{round((b.get('lh_ratio') or 0) * 100)}%" if n else "–",
                    (("+" if sh > 0 else "") + f"{sh} pts") if n else "–", f"{round((b.get('farm_ratio') or 0) * 100)}%" if n else "–",
                    f"x{(b.get('farm_mult') or 0):.2f}" if n else "–"])
        p.add(tb)
        self.tuning_box.layout().addWidget(p)


# ============================================================================ learn
@page("dlearn")
class DotaLearnPage(Page):
    def load(self):
        self.busy()
        D.ready(self, lambda v: self.fetch("dota_learn", None, ok=self.render))

    def render(self, L):
        self.clear()
        self.L = L
        self.add(page_head("Learn Dota 2", "A short course for someone new, with real numbers from ranked games at every medal."))
        self.lessons = {}
        self.show_me = None
        if L.get("focus"):
            f = L["focus"]
            self.show_me = W.Button("Show me", lambda: self.scroll_to(f.get("lesson")))
            self.add(D.banner(f"<b>Work on this next:</b> {W.esc(f.get('text'))}", kind="violet", buttons=[self.show_me], rich=True))
        elif not L.get("games"):
            self.add(D.banner("Play a game and this page starts comparing your numbers with each medal.", kind=""))
        self.links = []
        for x in L.get("links") or []:
            b = W.Button("Open", lambda u=x.get("url"): QDesktopServices.openUrl(QUrl(u)))
            self.links.append(b)
            self.add(D.banner(f"<b>{W.esc(x.get('title'))}</b>", kind="", buttons=[b], rich=True))
        for i, l in enumerate(L.get("lessons") or []):
            p = W.Panel(f"{i + 1}. {l.get('title', '')}")
            for t in l.get("text") or []:
                p.add(W.label(t))
            if l.get("metric"):
                b = self.bench(l["metric"])
                if b:
                    p.add(b)
            self.lessons[l.get("id")] = p
            self.add(p)
        self.add(D.compare_panel(L))
        self.finish()

    def bench(self, key):
        r = next((x for x in self.L.get("compare") or [] if x.get("key") == key), None)
        if not r:
            return None
        parts = [f"{W.esc(m.get('name'))} <b>{W.esc(D._num(m.get('v')))}</b>" for m in r.get("medals") or []]
        if r.get("you") is not None:
            parts.append(f"you <b style=\"color:{C['red2']}\">{W.esc(D._num(r['you']))}</b>")
        return D.rich_label(f"Real medians, position {self.L.get('role')}: " + " · ".join(parts), small=True, muted=True)

    def scroll_to(self, lesson):
        p = self.lessons.get(lesson)
        if p is not None:
            self.win.area.ensureWidgetVisible(p, 0, 40)


# ============================================================================ your profile
@page("dprofile")
class DotaProfilePage(Page):
    def load(self):
        self.busy()
        D.ready(self, lambda v: self.fetch("dota_stats", None, ok=lambda s: self.render(v, s)))

    def render(self, v, s):
        self.clear()
        p = v.get("profile") or {}
        card = D.head_card("Dota 2 profile", p.get("name") or "")
        card.add(D.rank_head(p))
        card.add(W.tiles([("#" + str(p["rank"]) if p.get("rank") else "–", f"of {p.get('ranked_players')} ranked" if p.get("rank") else "rank"),
                          (f"{p.get('wins', 0)}–{p.get('losses', 0)}", "record"), (W.pct(p.get("wins", 0), p.get("losses", 0)), "win rate"),
                          (str(p.get("peak") or "–"), "peak MMR"), (p.get("role_name") or "", "role")], min_w=120))
        self.add(card)
        cols = W.Columns()
        cols.cols[0].addWidget(D.split_panel("Your heroes", "Hero", s.get("heroes") or []))
        last = W.Panel("Last games")
        if v.get("recent"):
            last.add(D.match_table(v["recent"], self.go, header=False))
        else:
            last.add(W.empty("No Dota games yet."))
        cols.cols[1].addWidget(last)
        cols.finish()
        self.add(cols)
        self.finish()


# ============================================================================ a bot's profile
def invite_text(v, bid):
    """inviteToast: what an invite did, in words (the answer comes back with the party list)."""
    party = v.get("party") or []
    f = next((x for x in party if x.get("id") == bid), None) or next((x for x in v.get("friends") or [] if x.get("id") == bid), None) or {}
    name = f.get("name") or "They"
    if any(x.get("id") == bid for x in party):
        return f"{name} joined your party ({len(party)} of {v.get('max_party')})."
    return f"{name} did not join. Their answer is in your whispers."


@page("dbot")
class DotaBotPage(Page):
    def load(self):
        try:
            self.bid = int(self.arg or 0)
        except ValueError:
            self.bid = 0
        self.busy()
        self.fetch("dota_bot", dict(id=self.bid), ok=self.render)

    def refresh(self):
        self.fetch("dota_bot", dict(id=self.bid), ok=self.render)

    def render(self, b):
        y = self.win.area.verticalScrollBar().value()
        self.clear()
        if not b:
            return self.fail("Player not found.")
        st = b.get("state")
        where = "in your party" if st == "party" else "in a game" if b.get("in_game") else "online" if b.get("online") else "offline"
        card = D.head_card(f"Dota 2 · {b.get('role_name', '')} · {where}", b.get("name") or "")
        medal = W.label(b.get("medal") or "", bold=True, size=26, wrap=False, color=D.medal_color(b.get("medal_key"), C["text"]))
        row = [medal]
        if b.get("mmr") is not None:
            row.append(W.label(f"{b['mmr']} MMR", muted=True, wrap=False))
        card.add(W.hbox(*row, None, spacing=8))
        card.add(W.tiles([("#" + str(b["rank"]) if b.get("rank") else "–", "rank"), (f"{b.get('wins', 0)}–{b.get('losses', 0)}", "record"),
                          (W.pct(b.get("wins", 0), b.get("losses", 0)), "win rate"), (str(b.get("peak") or "–"), "peak MMR")], min_w=120))
        card.add(W.label(f"Plays {', '.join(h.get('hero_name', '') for h in b.get('heroes') or [])}. Known for: {b.get('habit', '')}.",
                         muted=True, small=True))
        self.buttons = {}
        btns = []
        fr = b.get("friend")
        if fr == "friend":
            btns.append(self._btn("whisper", "Whisper", lambda: self.go(f"dchat/w:{b['id']}"), "red"))
            if st == "party":
                btns.append(self._btn("kick", "Remove from party", lambda: self.act("kick")))
            elif st == "online":
                btns.append(self._btn("invite", "Invite to party", self.invite))
            else:
                btns.append(W.label("In a game: invite them when it ends" if st == "game" else "Offline", muted=True, small=True, wrap=False))
            btns.append(self._btn("remove", "Remove friend", lambda: self.act("remove"), "ghost"))
        elif fr == "outgoing":
            btns.append(W.label("Friend request sent", muted=True, wrap=False))
        else:
            inc = fr == "incoming"
            btns.append(self._btn("add", "Accept friend request" if inc else "Add friend",
                                  lambda: self.act("request", "You are now friends." if inc else "Friend request sent."), "red"))
        card.add(W.hbox(*btns, None))
        self.add(card)

        cols = W.Columns()
        lp = W.Panel("Last ladder games")
        if b.get("recent"):
            t = D.Table([("Result", ""), ("Hero", "", 1), ("MMR change", "r"), ("Length", "r"), ("When", "r")])
            for g in b["recent"]:
                d = g.get("delta")
                t.add([("Win", "win") if g.get("won") else ("Loss", "loss"), g.get("hero_name") or "",
                       ("placement" if d is None else W.signed(d), "win" if (d or 0) >= 0 else "loss"),
                       (W.fmt_dur(g["dur"]) if g.get("dur") else "", "mute"), (W.ago(g.get("ts")), "mute")], bold={0}, small={3, 4})
            lp.add(t)
        else:
            lp.add(W.empty("No games yet."))
        cols.cols[0].addWidget(lp)
        yp = W.Panel("Games with you")
        if b.get("with_you"):
            t = D.BareTable([("Side", ""), ("Result", "", 1), ("When", "r")])
            for m in b["with_you"]:
                o = m.get("outcome")
                t.add(["On your team" if m.get("side") == "team" else "Against you",
                       ("You won" if o == "win" else "You lost" if o == "loss" else "No result", D.outcome_color(o)),
                       (W.ago(m.get("ts")), "mute")], on_click=lambda mid=m.get("id"): self.go(f"dmatch/{mid}"), bold={1}, small={2})
            yp.add(t)
        else:
            yp.add(W.empty(f"You haven't played with or against {b.get('name', '')} yet."))
        cols.cols[1].addWidget(yp)
        cols.finish()
        self.add(cols)
        self.finish()
        QTimer.singleShot(0, lambda: self.win.area.verticalScrollBar().setValue(y))

    def _btn(self, key, text, fn, kind=""):
        b = W.Button(text, fn, kind=kind)
        self.buttons[key] = b
        return b

    def act(self, what, msg=None):
        def ok(_):
            if msg:
                self.toast(msg)
            self.refresh()
        self.post("dota_social", dict(what=what, id=self.bid), ok=ok)

    def invite(self):
        def ok(v):
            self.toast(invite_text(v, self.bid))
            self.refresh()
        self.post("dota_social", dict(what="invite", id=self.bid), ok=ok)
