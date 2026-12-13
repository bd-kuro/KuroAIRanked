"""APM from the 2017 ladder pack, an order budget from measured commands, and the rest of the APM spent on
actions the opponent cannot see. No StarCraft II needed:  python3 -m pytest -q app/bot/tests"""
import asyncio

import pytest

import kurobot as kb
from fakes import FakeBot

# (MMR, measured median APM) at band middles
MEASURED = [(2200, 55), (2600, 75), (3000, 93), (3400, 118), (3800, 146), (4200, 179), (4600, 211),
            (5000, 237), (5400, 261), (5800, 278), (6200, 291), (6600, 323)]


@pytest.mark.parametrize("mmr, median", MEASURED)
def test_median_draw_is_the_measured_median(mmr, median):
    b = FakeBot(mmr)
    b.hands_u = 0.5
    assert b.apm_target() == pytest.approx(median, abs=0.5)
    b.hands_u = 0.0
    lo = b.apm_target()
    b.hands_u = 1.0
    assert lo < median < b.apm_target()


def test_low_ranks_slower_high_ranks_faster_than_before():
    b = FakeBot(2200)
    assert b.apm_target() < 81 * 0.75          # was 81 (old table) against 55 measured
    b = FakeBot(5000)
    assert b.apm_target() > 190 * 1.15         # was 190 against 237


def test_orders_follow_measured_commands_and_never_exceed_the_apm():
    for league, mmr in kb.LEAGUE_ANCHORS:
        b = FakeBot(mmr)
        assert b.orders_target() == pytest.approx(kb.ORDERS_PM[league], rel=1e-6)
        assert b.order_apm() <= b.apm_target() + 1e-9
    gm = FakeBot(5500)
    assert gm.apm_target() - gm.order_apm() > 60            # most of a GM's surplus goes to invisible actions
    silver = FakeBot(2000)
    assert silver.apm_target() - silver.order_apm() < 20


class Recorder(FakeBot):
    def __init__(self, mmr):
        super().__init__(mmr)
        self.sent = 0

    async def send_ui_recall(self, n):
        self.sent += n


def play_hands(b, seconds, orders_per_s):
    step = 4 / 22.4
    for i in range(int(seconds / step)):
        b._t += step
        b.action_count = getattr(b, "action_count", 0) + 2 * orders_per_s * step
        asyncio.run(b.invisible_actions())


@pytest.mark.parametrize("mmr", [2000, 2920, 3680, 4600, 5500, 6500])
def test_invisible_actions_fill_the_apm_up_to_the_target(mmr):
    b = Recorder(mmr)
    orders = b.orders_target() / 60
    play_hands(b, 600, orders)
    total_per_min = (2 * orders * 600 + b.sent) / 10
    # (pass 6: per real minute, Blizzard's figure / BLIZZARD_APM_SCALE: pass 5 replays measured the 1.4)
    want = b.apm_target() / kb.BLIZZARD_APM_SCALE
    assert total_per_min == pytest.approx(max(want, 2 * b.orders_target()), rel=0.03)
    assert b.sent / 10 == pytest.approx(max(0.0, want - 2 * b.orders_target()), rel=0.05, abs=1)


def test_no_invisible_actions_when_orders_already_use_the_apm():
    b = Recorder(2000)
    play_hands(b, 300, b.apm_target() / 60)            # orders alone at twice the APM
    assert b.sent == 0


def test_a_refused_control_group_action_switches_them_off():
    b = FakeBot(5500)

    async def refuse(n):
        raise RuntimeError("not allowed")
    b.send_ui_recall = refuse
    play_hands(b, 5, 0)
    assert b.ui_broken and any("invisible actions off" in line for line in b.lines)


def test_switch():
    b = Recorder(5500)
    kb_before = kb.INVISIBLE_ACTIONS
    try:
        kb.INVISIBLE_ACTIONS = False
        play_hands(b, 60, 0)
        assert b.sent == 0
    finally:
        kb.INVISIBLE_ACTIONS = kb_before
