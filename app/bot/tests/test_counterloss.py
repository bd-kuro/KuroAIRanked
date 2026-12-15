"""A costly counterattack invalidates the old 'go for the kill' cue."""
import pytest
import kurobot as kb
from fakes import FakeBot


def just_won(monkeypatch):
    monkeypatch.setattr(kb, "close_notice", lambda mmr: 1)
    bot = FakeBot(3700)
    bot.note_fights()
    bot._t += 6
    bot.score.killed_minerals_army += 4000
    bot.score.lost_minerals_army += 500
    bot.note_fights()
    assert bot.lead_reason(2500, 40) == "won a fight"
    bot.close_at = bot.time + 12
    return bot


def test_counterattack_undoes_prior_confidence(monkeypatch):
    b = just_won(monkeypatch)
    b._t += 6
    b.score.lost_minerals_army += 650
    b.note_fights()
    b._t += 6
    b.score.lost_vespene_army += 500
    b.note_fights()
    assert b.lead_reason(2500, 40) is None
    assert b.close_at is None
    b._t += 6
    b.note_fights()
    assert b.lead_reason(2500, 40) is None
    b._t += 6
    b.score.killed_minerals_army += 2200
    b.note_fights()
    assert b.lead_reason(2500, 40) == "won a fight"


@pytest.mark.parametrize("killed, lost", [(0, 500), (1100, 1100), (800, 1400)])
def test_small_losses_or_even_trades_keep_momentum(monkeypatch, killed, lost):
    b = just_won(monkeypatch)
    b._t += 6
    b.score.killed_minerals_army += killed
    b.score.lost_minerals_army += lost
    b.note_fights()
    assert b.lead_reason(2500, 40) == "won a fight"
