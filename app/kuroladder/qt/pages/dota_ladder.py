"""Dota 2 Ladder (route dladder): medal tabs, region filter, search, Find me, the standings, pages.
Click a row for that bot's profile (yours opens your Dota profile). Old app: pageDotaLadder, medalText, streakTd."""
from .. import dota_common as D
from .. import widgets as W
from ..common import mem, page_head, pager
from ..shell import Page
from . import page


@page("dladder")
class DotaLadderPage(Page):
    def load(self):
        L = mem(self.win, "dladder", medal="", q="", page=0, region="")
        self.busy()
        self.fetch("dota_ladder", dict(medal=L["medal"], q=L["q"], page=L["page"], region=L["region"]), ok=lambda d: self.render(d, L))

    def render(self, d, L):
        L["page"] = d.get("page", 0)
        self.clear()
        s = d.get("season")
        if s:
            when = (f"<b>{W.esc(str(s.get('name', '')).split(' (')[0])}</b>, {s.get('days_left', 0)} days left, then "
                    f"{'a new episode' if s.get('next_hard') else 'a soft reset'}: the same world and calendar as the StarCraft II ladder, "
                    f"opened {W.esc(W.ago(d.get('opened')))}.")
        else:
            when = f"This ladder opened {W.esc(W.ago(d.get('opened')))}."
        text = (f"{d.get('ranked', 0)} ranked, {d.get('uncalibrated', 0)} still in placements. {d.get('online', 0)} online, "
                f"{d.get('playing', 0)} in a game. {when} Everyone started unranked at the same MMR; the first 20 games calibrate, reading "
                "how well you played as well as who won, so medals spread out fast. One ladder for every region. Bot games here are worked "
                "out from each bot's hidden skill; only your own games run in Dota.")
        head = page_head("Dota 2 ladder")
        head.layout().addWidget(W.sub(text, rich=True))
        self.add(head)

        opts = [("", f"Everyone  {d.get('ranked', 0)}")]
        opts += [(m.get("key"), f"{m.get('name')}  {m.get('count', 0)}") for m in reversed(d.get("medals") or [])]
        opts.append(("uncalibrated", f"Placements  {d.get('uncalibrated', 0)}"))
        self.tabs = W.tabs(opts, L["medal"], lambda v: self._set(medal=v, page=0))
        self.add(D.hscroll(self.tabs))
        self.regions = W.Seg([("", "All"), ("NA", "NA"), ("EU", "EU"), ("CN", "CN"), ("KR", "KR")], L["region"],
                             lambda v: self._set(region=v, page=0))
        self.q = W.line_edit("Search a name", L["q"], width=190)
        self.q.returnPressed.connect(lambda: self._set(q=self.q.text().strip(), page=0))
        self.q.editingFinished.connect(lambda: self.q.text().strip() != L["q"] and self._set(q=self.q.text().strip(), page=0))
        self.findme = W.Button("Find me", lambda: self._set(medal="", q="", page=-1))
        self.add(W.hbox(self.regions, self.q, self.findme, None))

        panel = W.Panel(pad=(8, 6, 8, 6))
        rows = d.get("rows") or []
        if not rows:
            panel.add(W.empty("Nobody matches that search." if L["q"] else "Nobody here yet."))
        else:
            self.table = t = D.Table([("Rank", ""), ("Player", "", 1), ("Server", ""), ("Role", ""), ("Medal", ""), ("MMR", "r"),
                                      ("Record", "r"), ("Win rate", "r"), ("Streak", "r")])
            for r in rows:
                medal = ((r.get("medal") or "", D.medal_color(r.get("medal_key"))) if r.get("ranked")
                         else (f"Placements {r.get('wins', 0) + r.get('losses', 0)}/5", W.LEAGUE["unranked"]))
                t.add([r.get("rank") or "–", self.player(r), W.region_tag(r.get("region")), (r.get("role_name") or "", "mute"), medal,
                       "–" if r.get("mmr") is None else str(r["mmr"]), f"{r.get('wins', 0)}–{r.get('losses', 0)}",
                       (W.pct(r.get("wins", 0), r.get("losses", 0)), "mute"), D.streak_cell(r.get("streak"))],
                      on_click=lambda r=r: self.go("dprofile" if r.get("me") else f"dbot/{r.get('id')}"), me=bool(r.get("me")),
                      bold={4, 5} if r.get("ranked") else {5}, small={3})
            panel.add(t)
        self.add(panel)
        pages = max(1, -(-(d.get("total") or 0) // max(1, d.get("per") or 1)))
        self.add(pager(d.get("page", 0), pages, lambda p: self._set(page=p)))
        self.finish()

    def player(self, r):
        items = [D.dot_tip(r), W.label(r.get("name") or "", wrap=False)]
        if r.get("me"):
            items.append(W.badge("you", "red"))
        return D.row_widget(*items, None, spacing=7)

    def _set(self, **kw):
        mem(self.win, "dladder").update(kw)
        self.load()
