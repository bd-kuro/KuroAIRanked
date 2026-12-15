"""SC2 Stats: the MMR graph, averages (last 20 / this act / all time), by opponent race, by map, by game length,
past acts and trophies."""
import math

from PySide6.QtWidgets import QHBoxLayout, QWidget

from .. import sc2common as S
from .. import widgets as W
from ..common import page_head
from ..shell import Page
from . import page


def n1(v):
    if v is None:
        return "–"
    x = math.floor(v * 10 + 0.5) / 10       # Math.round, not banker's rounding
    return f"{x:,.1f}".rstrip("0").rstrip(".") if x != int(x) else f"{int(x):,}"


def tm(v):
    return "–" if v is None else W.fmt_dur(v)


def race_label(k):
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(6)
    h.addWidget(W.race_chip(k))
    h.addWidget(W.label(W.cap(k), wrap=False))
    return w


def split_table(obj, label_fn):
    t = S.GridTable([("", ""), ("Games", "r"), ("W–L", "r"), ("Win rate", "r")])
    for k, v in obj:
        g = v.get("games") or 0
        t.row([label_fn(k), str(g), f"{v.get('wins')}–{v.get('losses')}" if g else "–", f"{n1(v.get('winrate'))}%" if g else "–"])
    return t


@page("stats")
class StatsPage(Page):
    def load(self):
        self._rating_epoch = object()
        self.busy()
        self.fetch("stats", ok=self.render)

    def render(self, d):
        S.watch_ratings(self, "stats")
        self.clear()
        a, r, se = d.get("all") or {}, d.get("recent") or {}, d.get("season") or {}
        if not a.get("games"):
            self.add(page_head("Stats"))
            p = (S.history_panel(self.state, d, self) if d.get("rating_by_race") else W.Panel())
            p.add(W.empty("Match stats appear after you play on this PC."))
            self.add(p)
            self.finish()
            return
        self.add(page_head("Stats", f"Peak {d.get('peak') or '–'} MMR. Best win streak {d.get('best_streak')}, worst losing streak {d.get('worst_streak')}."))
        self.add(S.history_panel(self.state, d, self))

        avg = S.GridTable([("", ""), ("Last 20 games", "r"), ("This act", "r"), ("All time", "r")])

        def row(label, k, f):
            avg.row([label, (f"<b>{W.esc(f(r.get(k)))}</b>", "rich"), f(se.get(k)), (f(a.get(k)), "mute")])
        row("Games", "games", n1)
        row("Win rate", "winrate", lambda v: "–" if v is None else f"{n1(v)}%")
        row("APM", "apm", n1)
        row("Workers at 6:00", "wrk6", n1)
        row("Supply at 8:00", "sup8", n1)
        row("Average unspent", "unspent", n1)
        row("Supply blocked per game", "block_s", tm)
        row("Idle production per game", "idle_s", tm)
        row("Biggest army (value)", "peak_army", n1)
        row("Army killed for each 1 lost", "trade", n1)
        row("Game length", "avg_len", tm)
        cols = W.Columns((1.45, 1))
        ap = W.Panel("Averages")
        ap.add(avg)
        cols.cols[0].addWidget(ap)
        rp = W.Panel("By opponent race")
        rp.add(split_table((d.get("by_race") or {}).items(), race_label))
        cols.cols[1].addWidget(rp)
        mp = W.Panel("By map")
        mp.add(split_table((d.get("by_map") or {}).items(), lambda k: W.label(k)))
        cols.cols[1].addWidget(mp)
        self.add(cols.finish())

        cols2 = W.Columns((1, 1))
        lp = W.Panel("By game length")
        lp.add(split_table([(b.get("label"), b) for b in d.get("length_buckets") or []], lambda k: W.label(k)))
        cols2.cols[0].addWidget(lp)
        pp = W.Panel("Past acts")
        if d.get("seasons"):
            t = S.GridTable([("Act", ""), ("Finished", ""), ("MMR", "r"), ("Rank", "r"), ("W–L", "r")])
            for s in d["seasons"]:
                t.row([s.get("name", ""), s.get("league") if s.get("league") else ("Unranked", "mute"), str(s.get("mmr") or "–"),
                       str(s.get("rank") or "–"), f"{s['wins']}–{s.get('losses')}" if s.get("wins") is not None else "–"])
            pp.add(t)
        else:
            pp.add(W.empty("Finished seasons are listed here."))
        tro = S.trophy_badges(d.get("trophies"))
        if tro:
            pp.add(W.h3("Trophies"))
            pp.add(tro)
        cols2.cols[1].addWidget(pp)
        self.add(cols2.finish())
        self.finish()
