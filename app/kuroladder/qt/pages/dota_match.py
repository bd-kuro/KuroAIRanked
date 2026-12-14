"""Dota 2 score screen (route dmatch/<id>): VICTORY / DEFEAT, the MMR change (or placement, cup, team match, why it
did not count), both teams' stats, Next match / Back, and the owner's "Dev: call off this game". Old app: pageDotaMatch."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QBoxLayout, QLabel, QWidget

from .. import dota_common as D
from .. import widgets as W
from ..shell import Page
from ..theme import C
from . import page

COLS = [("Player", ""), ("Hero", "r"), ("K/D/A", "r"), ("Last hits", "r"), ("LH @10", "r"), ("Denies", "r"), ("Net worth", "r"),
        ("GPM", "r"), ("XPM", "r"), ("Hero dmg", "r"), ("Wards", "r")]


class TopRow(QWidget):
    """The .result row (VICTORY, the rating, the hero and date on the right); it stacks when the page is narrow (flex-wrap)."""

    def __init__(self):
        super().__init__()
        self.row = QBoxLayout(QBoxLayout.LeftToRight, self)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(26)

    def resizeEvent(self, e):
        wide = e.size().width() >= 950
        self.row.setDirection(QBoxLayout.LeftToRight if wide else QBoxLayout.TopToBottom)
        self.row.setSpacing(26 if wide else 8)
        for i in range(self.row.count()):
            w = self.row.itemAt(i).widget()
            if w is not None:
                self.row.setAlignment(w, (Qt.AlignBottom if wide else Qt.AlignLeft))
                if i == self.row.count() - 1:
                    for l in w.findChildren(QLabel):
                        l.setAlignment(Qt.AlignRight if wide else Qt.AlignLeft)
        super().resizeEvent(e)


@page("dmatch")
class DotaMatchPage(Page):
    def load(self):
        self.busy()
        try:
            mid = int(self.arg or 0)
        except ValueError:
            mid = 0
        self.mid = mid
        self.fetch("dota_match", dict(id=mid), ok=self.render)

    def render(self, m):
        self.clear()
        if not m:
            return self.fail("That game was not found.")
        o = m.get("outcome")
        word = "VICTORY" if o == "win" else "DEFEAT" if o == "loss" else "NO RESULT"
        topw = TopRow()
        top = topw.row
        w = W.label(word, display=True, size=68, wrap=False, color=C["win"] if o == "win" else C["loss"] if o == "loss" else C["mute"])
        top.addWidget(w, 0, Qt.AlignBottom)
        rate = W.vbox(spacing=2)
        if o == "void":
            rate.addWidget(W.label(m.get("reason") or "", muted=True))
        elif m.get("tmatch"):
            tm = m["tmatch"]
            rate.addWidget(W.label(tm.get("league") or "Team Ranked", display=True, size=30))
            rate.addWidget(W.label(f"{tm.get('team', '')} against {tm.get('opp_name', '')}. Team games move your team's standing, not your solo MMR.", muted=True))
        elif m.get("cup"):
            rate.addWidget(W.label(f"Cup {str(m['cup'].get('round_name', '')).lower()}", display=True, size=30))
            rate.addWidget(W.label(f"against {m['cup'].get('opp', '')}. Cup games don't move MMR.", muted=True))
        elif m.get("placement"):
            rate.addWidget(W.label("Placement game", display=True, size=30))
            rate.addWidget(W.label("MMR stays hidden until placements are done", muted=True))
        else:
            d = m.get("delta") or 0
            rate.addWidget(W.label(f"{W.signed(d)} MMR", display=True, size=30, color=C["win"] if d >= 0 else C["loss"]))
            rate.addWidget(W.label(f"{round(m.get('mmr_before') or 0)} to {round(m.get('mmr_after') or 0)}, {m.get('medal_after', '')}", muted=True))
        top.addWidget(W.wrap(rate), 1, Qt.AlignBottom)
        right = W.vbox(spacing=2)
        right.addWidget(D.rich_label(f"<b>{W.esc(m.get('hero_name') or '?')}</b> " + W.color_span(m.get("role_name") or "", C["mute"])))
        right.addWidget(W.label(f"{W.fmt_dur(m.get('duration') or 0)}, {W.date_str(m.get('ts'))}, bots on {m.get('difficulty') or '?'}",
                                muted=True, small=True))
        for i in range(right.count()):
            right.itemAt(i).widget().setAlignment(Qt.AlignRight)
        top.addWidget(W.wrap(right), 0, Qt.AlignBottom)
        self.add(topw)

        back = "dcups" if m.get("cup") else "dteams" if m.get("tmatch") else "dota"
        text = "Back to the cup" if m.get("cup") else "Back to your team" if m.get("tmatch") else "Next match"
        self.next_btn = W.Button(text, lambda: self.go(back), kind="red")
        self.add(W.hbox(self.next_btn, None))
        for team, title in (("radiant", "Radiant (your team)"), ("dire", "Dire")):
            p = W.Panel(title)
            t = D.Table(COLS)
            for x in [x for x in m.get("players") or [] if x.get("team") == team]:
                t.add([self.player_cell(x), x.get("hero_name") or "", f"{x.get('k')}/{x.get('d')}/{x.get('a')}", W.fmt_num(x.get("lh")),
                       "–" if x.get("lh10") is None else D._num(x["lh10"]), W.fmt_num(x.get("dn")), W.fmt_num(x.get("nw")),
                       W.fmt_num(x.get("gpm")), W.fmt_num(x.get("xpm")), W.fmt_num(x.get("hero_damage")), W.fmt_num(x.get("wards"))],
                      on_click=(lambda b=x["bot_id"]: self.go(f"dbot/{b}")) if x.get("bot_id") else None)
            p.add(t)
            self.add(p)
        # owner's copy: call off one of your own games (a bug, a bot in your lane, you had to leave)
        self.void_btn = None
        if self.state.get("dev") and o in ("win", "loss"):
            self.void_btn = W.Button("Dev: call off this game", self._void, kind="ghost")
            self._sure = False
            self.add(W.hbox(self.void_btn, None))
        self.finish()

    def player_cell(self, x):
        items = [W.label(x.get("player") or "", bold=True, wrap=False)]       # a bot's row opens its profile
        if x.get("medal"):
            items.append(W.label(x["medal"], muted=True, small=True, wrap=False))
        return D.row_widget(*items, None)

    def _void(self):
        if not self._sure:
            self._sure = True
            self.void_btn.setText("Sure? Click again")
            self.void_btn.updateGeometry()
            return

        def ok(r):
            self.toast(f"Called off. MMR back to {round(r.get('mmr') or 0)}.")
            self.load()
        self.post("dota_void", dict(id=self.mid), ok=ok)
