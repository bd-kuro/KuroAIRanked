"""Inbox: what happened on the ladder that has to do with you, and the ladder news."""
from .. import sc2common as S
from .. import widgets as W
from ..common import page_head
from ..shell import Page
from . import page


@page("inbox")
class InboxPage(Page):
    def load(self):
        self.busy()
        self.fetch_many([("inbox", None), ("news", {"limit": 30})], ok=self.render)

    def render(self, res):
        d, news = res[0] or {}, (res[1] or {}).get("items") or []
        if self.win.state:
            self.win.state["inbox_unread"] = 0
            self.win.rail.draw()
        self.clear()
        self.add(page_head("Inbox", "What happened on the ladder that has to do with you."))
        cols = W.Columns((1.45, 1))
        mine = W.Panel("For you")
        items = d.get("items") or []
        for n in items:
            mine.add(S.news_line(self, n))
        if not items:
            mine.add(W.empty("Nothing yet. Your rivals passing you, friends going up a league, tournament wins and the end of the act show up here."))
        cols.cols[0].addWidget(mine)
        np = W.Panel("Ladder news")
        for n in news:
            np.add(S.news_line(self, n))
        if not news:
            np.add(W.empty("No news yet. Give the ladder a few minutes."))
        cols.cols[1].addWidget(np)
        self.add(cols.finish())
        self.finish()
