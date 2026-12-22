"""The app works out what a ranked game is worth (the match page, the whole private ladder) with the same rules as the
shared ladder's service. The two numbers below are the ones server/test/rating-properties.mjs holds the service to."""
import pytest

from kuroladder import core


def test_far_apart_opponents_move_you_as_much_as_on_the_shared_ladder():
    assert core.human_delta(4007.7, 2224.8, True, 6, 1, False, 5) == pytest.approx(48, abs=0.01)
    assert core.human_delta(2224.8, 4007.7, False, 6, 1, False, -2) == pytest.approx(-34.5, abs=0.01)
