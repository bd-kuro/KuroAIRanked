"""Dota 2 Tournaments (route dcups): enter a cup (with your party), the bracket, play your round, leave the cup,
Done when it is over, and your past cups. Old app: pageDotaCups."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from .. import dota_common as D
from .. import widgets as W
from ..common import page_head
from ..shell import Page
from ..theme import C
from . import page


def bracket(c):
    """The .dbracket: one column per round, each match a box with both teams (yours red, the winner bright, the loser faded)."""
    T = c.get("teams") or []
    box = QWidget()
    row = QHBoxLayout(box)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(26)
    for r in c.get("rounds") or []:
        col = QVBoxLayout()
        col.setSpacing(14)
        col.addWidget(W.label(r.get("name", ""), muted=True, small=True))
        col.addStretch(1)
        for m in r.get("matches") or []:
            mb = QFrame()
            mb.setObjectName("bm")
            mb.setStyleSheet(f"QFrame#bm {{ border:1px solid {C['line']}; background:{C['panel2']}; }}")
            ml = QVBoxLayout(mb)
            ml.setContentsMargins(0, 0, 0, 0)
            ml.setSpacing(0)
            for k, i in enumerate((m.get("a"), m.get("b"))):
                t = T[i] if i is not None and 0 <= i < len(T) else {}
                w = m.get("winner")
                won, lost = w is not None and w == i, w is not None and w != i
                l = QLabel()
                l.setTextFormat(Qt.PlainText)
                l.setText(str(t.get("name", "")))
                col_ = C["red2"] if t.get("mine") else C["text"] if won else C["mute"]
                l.setStyleSheet(f"color:{col_}; font-weight:700; padding:7px 10px;"
                                + (f"border-bottom:1px solid {C['line']};" if k == 0 else "")
                                + ("background:rgba(255,255,255,8);" if won else ""))
                if lost:
                    eff = QGraphicsOpacityEffect(l)
                    eff.setOpacity(0.45)
                    l.setGraphicsEffect(eff)
                ml.addWidget(l)
            col.addWidget(mb)
            col.addStretch(1)
        holder = QWidget()
        holder.setLayout(col)
        holder.setMinimumWidth(200)
        row.addWidget(holder)
    row.addStretch(1)
    return box


@page("dcups")
class DotaCupsPage(Page):
    def load(self):
        self.busy()
        D.ready(self, lambda _v: self.fetch("dota_cup", None, ok=self.render))

    def refresh(self):
        self.fetch("dota_cup", None, ok=self.render)

    def render(self, v):
        self.clear()
        self.v = v
        c = v.get("cup")
        n = v.get("trophies") or 0
        self.add(page_head("Dota 2 tournaments", (f"{n} cup{'' if n == 1 else 's'} won. " if n else "") + "A cup can be entered any time."))
        self.btns = {}
        if not c:
            p = W.Panel("Enter a cup", kind="red", cut=True)
            party = v.get("party")
            p.add(W.label("Eight teams, single elimination, one game per round. Your team is you"
                          + (f", the {party} in your party," if party else "")
                          + " and ladder players near your level to fill the five. Your matches are real games in Dota; the others are "
                            "decided from the teams' skill. Cup games don't move MMR.", muted=True))
            self.btns["enter"] = W.Button("Enter", self.act("enter"), kind="big")
            items = [self.btns["enter"]]
            if not party:
                items.append(W.label("Want friends on your team? Invite them to your party first.", muted=True, small=True))
            p.add(W.hbox(*items, None, align=Qt.AlignVCenter))
            self.add(p)
        else:
            rounds = c.get("rounds") or []
            if c.get("done"):
                champ = c.get("place") == "Champion"
                text = ("You won the cup." if champ else f"You went out: {c.get('place')}.")
                if c.get("champion") and not champ:
                    text += f" {c['champion']} took it."
                self.btns["done"] = W.Button("Done", self.act("leave"), kind="red")
                self.add(D.banner(text, kind="violet" if champ else "", buttons=[self.btns["done"]]))
            else:
                rnd = rounds[c.get("round", 0)]["name"].lower() if v.get("waiting") and c.get("round", 0) < len(rounds) else ""
                btns = []
                if v.get("waiting"):
                    self.btns["play"] = W.Button("Play it", self.act("play", "dota"), kind="red")
                    btns.append(self.btns["play"])
                self.btns["quit"] = W.Button("Leave the cup", self.quit, kind="ghost")
                btns.append(self.btns["quit"])
                self.add(D.banner(f"Your {rnd} is ready." if v.get("waiting") else "Waiting for the round.", kind="violet", buttons=btns))
            bp = W.Panel()
            bp.add(bracket(c))
            self.add(bp)
            mine = next((t for t in c.get("teams") or [] if t.get("mine")), None)
            if mine:
                tp = W.Panel(mine.get("name"))
                ppl = ", ".join(f"{D.link(p.get('name', ''), 'dbot/%s' % p.get('id'))} ({W.esc(p.get('medal', ''))})" for p in mine.get("players") or [])
                tp.add(D.link_label("You, " + ppl, self.go, small=True, muted=True))
                self.add(tp)
        hp = W.Panel("Your cups")
        hp.setMaximumWidth(520)
        if v.get("history"):
            t = D.BareTable([("Place", "", 1), ("When", "r")])
            for h in v["history"]:
                t.add([(h.get("place"), "win" if h.get("place") == "Champion" else "text"), (W.ago(h.get("ts")), "mute")], bold={0}, small={1})
            hp.add(t)
        else:
            hp.add(W.empty("No cups played yet."))
        self.add(hp)
        self.finish()

    def act(self, what, then=None):
        def run():
            self.post("dota_cup", dict(what=what), ok=lambda _: self.go(then) if then else self.refresh())
        return run

    def quit(self):
        if D.ask(self, "Leave the cup? That counts as going out in this round."):
            self.act("leave")()
