"""What a finished game counts as, through the runner's own run_match with stand-ins for the two StarCraft II clients.
A win is a win even when the bot's client is slow to see the end; a bot client that broke still voids the game.

Run from app/bot:  python -m pytest -q tests/test_match_outcome.py
"""
import asyncio
import os
import sys
from types import SimpleNamespace as NS

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sc2_main = pytest.importorskip("sc2.main")
import sc2.client  # noqa: E402
import sc2.portconfig  # noqa: E402
import sc2.sc2process  # noqa: E402
from sc2.data import Result  # noqa: E402

import match_runner as mr  # noqa: E402
from kuroladder import packs  # noqa: E402


class Process:
    def __init__(self, **kw):
        self._arguments, self._process = {}, None

    async def __aenter__(self):
        created = NS(create_game=NS(HasField=lambda name: False))

        async def ping():
            pass

        async def create_game(*a):
            return created
        return NS(ping=ping, create_game=create_game, _ws=None)

    def _clean(self, verbose=False):
        pass

    async def _close_connection(self):
        pass


class Client:
    def __init__(self, ws):
        pass

    async def join_game(self, *a, **k):
        return 1

    async def get_game_data(self):
        return None

    async def quit(self):
        pass


def outcome(monkeypatch, tmp_path, human, bot, left=False, seconds=600):
    """human / bot: the Result that side's client reports, an exception it dies with, or "hangs"."""
    async def side(what):
        if what == "hangs":
            await asyncio.sleep(60)
        if isinstance(what, Exception):
            raise what
        return what

    async def play_human(client, pid, collector, realtime, bot_ai=None):
        collector.last_t = seconds
        return await side(human)

    async def play_bot(*a):
        return await side(bot)
    ai = NS(samples=[], race=None, chat_sent=0, left_game=left, error_count=0)
    monkeypatch.setattr(sc2.sc2process, "SC2Process", Process)
    monkeypatch.setattr(sc2.client, "Client", Client)
    monkeypatch.setattr(sc2.portconfig, "Portconfig", lambda: None)
    monkeypatch.setattr(sc2_main, "_play_game_ai", play_bot)
    monkeypatch.setattr(sc2.sc2process.KillSwitch, "kill_all", lambda: None)
    monkeypatch.setattr(packs, "load", lambda **k: None)
    monkeypatch.setattr(packs, "create_match_bot", lambda cfg: ai)
    # Bot() only takes a real BotAI; the runner needs nothing from it but its name and race
    monkeypatch.setattr("sc2.player.Bot", lambda race, bot, name=None: NS(race=race, ai=bot, name=name))
    monkeypatch.setattr("sc2.maps.Map", lambda path: path)           # Map looks for an installed StarCraft II
    monkeypatch.setattr(mr, "play_human", play_human)
    monkeypatch.setattr(mr, "END_WAIT", 0.05)
    monkeypatch.setattr(mr, "CFG", dict(mode="human", human=dict(race="zerg"), bot=dict(race="terran"), map_path=str(tmp_path / "x.SC2Map"),
                                        log_dir=str(tmp_path)))
    r = asyncio.run(mr.run_match())
    return r["outcome"], r["reason"]


def test_a_win_counts_when_the_bots_client_is_slow_to_see_the_end(monkeypatch, tmp_path):
    assert outcome(monkeypatch, tmp_path, Result.Victory, "hangs") == ("win", "victory")


@pytest.mark.parametrize("human, bot, left, seconds, want", [
    (Result.Victory, Result.Defeat, False, 600, "win"),
    (Result.Victory, ConnectionError("gone"), False, 600, "void"),       # the bot's client broke: not the player's win
    (Result.Victory, ConnectionError("gone"), True, 600, "win"),         # the bot left on purpose
    (Result.Defeat, "hangs", False, 600, "loss"),
    (ConnectionError("gone"), "hangs", False, 600, "void"),
    (ConnectionError("gone"), Result.Victory, False, 600, "loss"),
    (mr.BOT_FROZEN, "hangs", False, 600, "void"),
])
def test_every_other_ending_counts_as_before(monkeypatch, tmp_path, human, bot, left, seconds, want):
    assert outcome(monkeypatch, tmp_path, human, bot, left, seconds)[0] == want
