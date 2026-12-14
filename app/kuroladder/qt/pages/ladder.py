"""SC2 Ladder: league tabs, region filter, search, Find me, the standings table, pages. Refreshes every minute."""
from .. import widgets as W
from ..common import mem, page_head, pager, player_cell, streak_cell
from ..shell import Page
from . import page

LEAGUES = ["grandmaster", "masters", "diamond", "platinum", "gold", "silver", "bronze"]


@page("ladder")
class LadderPage(Page):
    def load(self, keep_scroll=False):
        L = mem(self.win, "ladder", league="", q="", page=0, region="", around=False)
        params = dict(league=L["league"], q=L["q"], page=L["page"], region=L["region"])
        if L["around"]:
            params["around"] = "1"
        if not keep_scroll:
            self.busy()
        self.fetch("ladder", params, ok=lambda d: self.render(d, L, keep_scroll))

    def render(self, d, L, keep_scroll):
        y = self.win.area.verticalScrollBar().value()
        L["around"] = False
        L["page"] = d.get("page", 0)
        self.clear()
        counts = d.get("counts") or {}
        self.add(page_head("Ladder", f"{d.get('size', 0)} ranked, {counts.get('unranked', 0)} still in placements. "
                                     f"{d.get('online', 0)} online, {d.get('in_game', 0)} in a game. Leagues are set MMR lines, "
                                     "the same for everyone. Grandmaster is the top 50 players who have reached Masters, so early in "
                                     "an act it can hold fewer than 50. One ladder for every region. Standings refresh every minute."))
        opts = [("", f"Everyone  {d.get('size', 0)}")]
        if counts.get("friends") or L["league"] == "friends":
            opts.append(("friends", f"Friends  {counts.get('friends', 0)}"))
        opts += [(k, f"{W.LNAME[k]}  {counts.get(k, 0)}") for k in LEAGUES] + [("unranked", f"Unranked  {counts.get('unranked', 0)}")]
        self.add(W.tabs(opts, L["league"], lambda v: self._set(league=v, page=0)))

        regs = W.Seg([("", "All"), ("NA", "NA"), ("EU", "EU"), ("KR", "KR"), ("CN", "CN")], L["region"],
                     lambda v: self._set(region=v, page=0))
        q = W.line_edit("Search a name or clan", L["q"], width=220)
        self.q = q
        q.returnPressed.connect(lambda: self._set(q=q.text().strip(), page=0))
        q.editingFinished.connect(lambda: q.text().strip() != L["q"] and self._set(q=q.text().strip(), page=0))
        me = W.Button("Find me", self._find_me)
        self.add(W.hbox(regs, q, me, None))

        panel = W.Panel(pad=(8, 6, 8, 6))
        rows = d.get("rows") or []
        st = self.state.get("shared") or {}
        if L["league"] == "grandmaster" and not d.get("gm_open"):
            panel.add(W.empty("No Grandmasters yet. Grandmaster is the top 50 players who have reached the Masters line, so it opens when "
                              "the first player gets to Masters and can hold fewer than 50 early in an act."
                              + (" On the shared ladder the list is drawn once a day, and an empty seat goes to whoever reaches Masters next."
                                 if st.get("on") else "")))
        elif not rows:
            panel.add(W.empty("Nobody matches that search." if L["q"] else "Nobody here yet."))
        else:
            t = W.Table([("Rank", ""), ("Player", "", 1), ("Server", ""), ("Race", ""), ("League", ""), ("MMR", "r"),
                         ("This act", "r"), ("Win rate", "r"), ("Streak", "r")])
            for r in rows:
                league = W.league_html(r) if r.get("ranked") else W.color_span(f"Placements {r.get('placements', 0)}/5", W.LEAGUE["unranked"])
                t.add([r.get("rank") or "–", player_cell(r), W.region_tag(r.get("region")), W.race_chip(r.get("race")), league,
                       "–" if r.get("mmr") is None else str(r["mmr"]), f"{r.get('wins', 0)}–{r.get('losses', 0)}",
                       (W.pct(r.get("wins", 0), r.get("losses", 0)), "mute"), streak_cell(r.get("streak"))],
                      on_click=lambda rid=r.get("id"): self.go(f"profile/{rid}"), me=bool(r.get("is_player")), rich={4})
            panel.add(t)
        self.add(panel)
        pages = max(1, -(-(d.get("total") or 0) // max(1, d.get("per") or 1)))
        self.add(pager(d.get("page", 0), pages, lambda p: self._set(page=p)))
        self.finish()
        if keep_scroll:
            self.win.area.verticalScrollBar().setValue(y)
        if not self.timers:
            self.every(60000, self._auto)

    def _auto(self):
        # old: the minute refresh waits while you are typing in the search box (it would wipe what you typed)
        try:
            if self.q.hasFocus():
                return
        except RuntimeError:
            pass
        self.load(keep_scroll=True)

    def _set(self, **kw):
        mem(self.win, "ladder").update(kw)
        self.load()

    def _find_me(self):
        ranked = ((self.state.get("player") or {}).get("ranked"))
        self._set(league="" if ranked else "unranked", q="", around=True)
