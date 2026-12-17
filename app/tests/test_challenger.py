"""An exclusive ranked draw must reach the engine and cannot leak into other modes."""
from contextlib import ExitStack
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from kuroladder import game
from kuroladder.online import OnlineLadder


class LaunchProperties(TestCase):
    def test_ranked_dispatch(self):
        class StopAtLaunch(Exception):
            pass

        with TemporaryDirectory() as folder, ExitStack() as stack:
            stack.enter_context(patch.dict(game.os.environ, KL_RUNNER="fixture"))
            stack.enter_context(patch.object(game, "data_dir", return_value=folder))
            for method in ("find_sc2", "variables_path", "python_exe", "no_window_flags"):
                stack.enter_context(patch.object(game.winutil, method, return_value="fixture"))
            # Intercept before any process can start, even on PCs with the game installed.
            stack.enter_context(patch.object(game.subprocess, "Popen", side_effect=StopAtLaunch("fixture")))
            for key in (6666, 1):
                bot = dict(id=key, name="Lucifer Morningstar", race="random", mmr=6000,
                           style="standard", manner="neutral", talk=0, panic=0, tilt=0, gg="never")
                for flag in (True, False, None, "true", 1):
                    net = Mock()
                    net.call.return_value = dict(bot=bot, level=6500, bot_race="zerg", elite_v1=flag)
                    ladder = SimpleNamespace(net=net, account=lambda: {"token": "test"},
                                             sim=SimpleNamespace(bots={}), lock=RLock(),
                                             player=lambda: dict(name="Test", race="terran"),
                                             settings=lambda: dict(display_mode="windowed", gamma=1, window_size="800x600"),
                                             match_dir=lambda token: folder)
                    OnlineLadder.pick_opponent(ladder, ladder.player())
                    self.assertIs(net.call.call_args.args[1]["elite_v1"], True)
                    for mode in ("ranked", "unranked", "event", "test"):
                        ladder.current = dict(token="local", bot_id=key, phase="found", level=6500,
                                              mode=mode, race="terran", bot_race="zerg", map="AutomatonAIE")
                        with self.assertRaisesRegex(ValueError, "fixture"):
                            game.Ladder.launch(ladder)
                        cfg = json.loads((Path(folder) / "cfg.json").read_bytes())
                        self.assertIs(cfg["bot"]["profile"]["morningstar"],
                                      mode == "ranked" and flag is True and key == 6666)
