"""Dev tools (owner's copy only, the old pageDev): call off a ranked game on the shared ladder (dev_games / dev_void)
and call off one of your own Dota 2 games (dota_matches / dota_void). "Call off" asks once more ("Sure? Click again")."""
from PySide6.QtCore import QTimer

from .. import widgets as W
from ..common import mem
from ..shell import Page
from ..theme import C
from . import page
from .social_kit import HScroll, Rows, b, banner, esc, rich


def sure_button(on_sure, revert_ms=4000):
    """A small 'Call off' button that turns red and asks 'Sure? Click again' before it acts."""
    bt = W.Button("Call off")
    bt.setFont(W.font(13, 700))
    bt.sure = False

    def click():
        if not bt.sure:
            bt.sure = True
            bt.setText("Sure? Click again")
            bt.kind = "red"
            bt.updateGeometry()
            bt.update()
            if revert_ms:
                def back():
                    try:
                        if bt.isEnabled():
                            bt.sure = False
                            bt.setText("Call off")
                            bt.kind = ""
                            bt.updateGeometry()
                            bt.update()
                    except RuntimeError:
                        pass
                QTimer.singleShot(revert_ms, back)
            return
        bt.setEnabled(False)
        on_sure(bt)
    bt.clicked.connect(lambda *_: click())
    return bt


def race_letter(r):
    return f' <span style="color:{C["mute"]};font-size:13px;">({esc((r or "?")[0].upper())})</span>'


@page("dev")
class DevPage(Page):
    def load(self):
        D = mem(self.win, "dev", q="")
        self.fetch("dev_games", dict(name=D["q"]), ok=self.render, fail=self.failed)

    def failed(self, msg):
        self.clear()
        self.add(W.h1("Dev tools"))
        self.add(banner(msg))
        self.finish()

    def render(self, d):
        self.clear()
        D = mem(self.win, "dev")
        self.add(W.h1("Dev tools"))
        self.add(W.sub("Only in your copy."))
        self.add(W.h2("StarCraft II: shared ladder"))
        self.add(W.sub("Ranked games people played against ladder bots on the shared ladder, newest first. Calling one off gives both sides "
                       "back the rating, the win or loss and the placement game; it stays in the history marked \"called off\". It cannot be "
                       "undone from here."))
        self.q = W.line_edit("Player name", D["q"], width=220)
        self.q.returnPressed.connect(self.search)
        self.add(W.hbox(self.q, W.Button("Search", self.search), W.Button("Everyone", self.everyone, kind="ghost"), None, spacing=6))
        p = W.Panel(pad=(8, 6, 8, 6))
        games = d.get("games") or []
        if games:
            t = Rows(["r", "", "", "", "", "r", "", "r", "r"], stretch=[2, 3],
                     head=["Game", "When", "Player", "Opponent", "Map", "Length", "Result", "MMR", ""])
            for g in games:
                off = g.get("called_off")
                res = W.color_span("called off", C["mute"]) if off else W.color_span("won", C["win"]) if g.get("won") else W.color_span("lost", C["red2"])
                delta = "–" if off else W.signed(g.get("delta"))
                t.add([str(g.get("id")), (W.ago(g.get("ts")), "mute"), rich(b(g.get("player")) + race_letter(g.get("race")), wrap=False),
                       rich(esc(g.get("opponent")) + race_letter(g.get("opp_race")), wrap=False), (g.get("map") or "", "mute"),
                       W.fmt_dur(g.get("dur")), rich(res, wrap=False), delta,
                       "" if off else sure_button(lambda bt, gid=g.get("id"): self.void(bt, gid))])
            p.add(HScroll(t))
        else:
            p.add(W.empty("No games found."))
        self.add(p)
        self.finish()
        if self.state.get("dota"):
            self.fetch("dota_matches", dict(limit=30), ok=self.dota, fail=lambda e: None)

    def dota(self, r):
        self.lay.takeAt(self.lay.count() - 1)          # the stretch from finish()
        h = W.h2("Dota 2: your games")
        h.setContentsMargins(0, 18, 0, 0)
        self.add(h)
        self.add(W.sub("Calling one off gives you back the MMR, the win or loss and the placement game. The bots keep what they got from it."))
        p = W.Panel(pad=(8, 6, 8, 6))
        ms = (r or {}).get("matches") or []
        if ms:
            t = Rows(["r", "", "", "r", "", "r", "r"], stretch=2, head=["Game", "When", "Hero", "Length", "Result", "MMR", ""])
            for g in ms:
                o = g.get("outcome")
                rated = o in ("win", "loss")
                res = W.color_span("won", C["win"]) if o == "win" else \
                    W.color_span("lost" + (" (left)" if g.get("status") == "abandoned" else ""), C["red2"]) if o == "loss" else W.color_span("no result", C["mute"])
                t.add([str(g.get("id")), (W.ago(g.get("ts")), "mute"), g.get("hero_name") or "", W.fmt_dur(g.get("duration")),
                       rich(res, wrap=False), W.signed(g.get("delta") or 0) if rated else "–",
                       sure_button(lambda bt, gid=g.get("id"): self.dvoid(bt, gid), revert_ms=0) if rated else ""])
            p.add(HScroll(t))
        else:
            p.add(W.empty("No Dota 2 games yet."))
        self.add(p)
        self.finish()

    def search(self):
        mem(self.win, "dev")["q"] = self.q.text().strip()
        self.load()

    def everyone(self):
        mem(self.win, "dev")["q"] = ""
        self.load()

    def void(self, bt, gid):
        def fail(e):
            self.toast(e)
            try:
                bt.setEnabled(True)
            except RuntimeError:
                pass
        self.post("dev_void", dict(id=int(gid)), ok=lambda r: (self.toast(f"Called off: {r.get('player')} against {r.get('opponent')}. "
                                                                         f"Rating back to {round(r.get('mmr') or 0)}."), self.load()), fail=fail)

    def dvoid(self, bt, gid):
        def fail(e):
            self.toast(e)
            try:
                bt.setEnabled(True)
            except RuntimeError:
                pass
        self.post("dota_void", dict(id=int(gid)), ok=lambda r: (self.toast(f"Called off. Dota MMR back to {round(r.get('mmr') or 0)}."), self.load()),
                  fail=fail)
