"""Every page module imports, and every route in the menu has a page."""
from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])


def test_pages_import():
    from kuroladder.qt import pages
    pages.import_all()
    assert not pages.BROKEN, pages.BROKEN


def test_widgets_build():
    from kuroladder.qt import theme, widgets as W
    theme.load_fonts()
    for w in (W.Panel("x"), W.Button("b", kind="red"), W.tiles([("1", "a")]), W.emblem("gold", 2), W.trophy("cup", "Champion"),
              W.mmr_chart([dict(mmr=1000, ts=1, win=True), dict(mmr=1040, ts=2, win=True, delta=40)])):
        w.grab()


def test_every_rank_has_a_painted_crest():
    from kuroladder.qt import widgets as W
    ranks = [(lg, t) for lg in ("bronze", "silver", "gold", "platinum", "diamond", "masters") for t in (1, 2, 3)]
    for league, tier in ranks + [("grandmaster", None), ("unranked", 0), (None, None)]:
        crest = W.emblem(league, tier, 34)
        assert isinstance(crest, W.RankCrest), (league, tier)
        assert not W._rank_pixmap(crest.path, 34).isNull(), crest.path
