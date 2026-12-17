"""Calendar, updater and replay properties using only synthetic inputs."""
import hashlib
import io
import json
import random
import sys
import time
import unittest
from itertools import product
from types import SimpleNamespace
from unittest.mock import Mock, patch

from kuroladder import core, replay, update


class OfflineProperties(unittest.TestCase):
    def test_calendar_epoch_and_month_boundaries(self):
        # A timestamp just above zero is still December 1969 west of UTC.
        for ts in (0, 1, 60, 3600, 86400):
            key, start, end = core.season_bounds(ts)
            self.assertEqual(key, time.strftime("%Y-%m", time.localtime(ts)))
            self.assertLessEqual(start, ts)
            self.assertLess(ts, end)
            self.assertEqual(core.season_bounds(end)[1], end)
        for year, month in product((1999, 2000, 2024, 2025), range(1, 13)):
            ts = time.mktime((year, month, 15, 12, 0, 0, 0, 0, -1))
            result = core.season_bounds(ts)
            key, start, end = result
            self.assertEqual(key, f"{year:04}-{month:02}")
            self.assertEqual(core.season_bounds(start - 1)[2], start)
            self.assertEqual(core.season_bounds(end - 1), result)
            self.assertEqual(core.season_bounds(end)[1], end)

    def test_update_check_compares_numeric_versions_and_respects_cache(self):
        # cf324bc and 1a6af31. Four-component releases must compare numerically.
        base = "https://updates.invalid/main/"
        for prefix, patch_no, build in product(("", "v", "V"), (0, 1, 2), (0, 2, 3, 4, 10)):
            tag = f"{prefix}2.0.{patch_no}.{build}"
            body = json.dumps(dict(version=tag, file="update/archive.zip", notes="n"*2000))
            with patch.object(update, "API", base + "version.json"), patch.object(update, "VERSION", "2.0.1.3"), \
                    patch.object(update, "STATE", dict(update.STATE)), \
                    patch.object(update, "_get", return_value=io.BytesIO(body.encode())) as fetch:
                result = update.check(force=True)
                self.assertEqual(result["available"], (patch_no, build) > (1, 3))
                self.assertEqual(result["url"], base + "update/archive.zip")
                self.assertEqual(len(result["notes"]), 1500)
                result["available"] = None
                self.assertIsNotNone(update.check()["available"])
                fetch.assert_called_once_with(base + "version.json")

    def test_corrupt_download_always_releases_busy_without_touching_app(self):
        pristine = b"example payload" * 100
        state = dict(available=True, busy=False, url="https://updates.invalid/example.zip",
                     sha256=hashlib.sha256(pristine).hexdigest())
        for size in (0, 1, 999, 1000, len(pristine)):
            data = b"!" * size
            with patch.object(update, "STATE", state.copy()), patch.object(update, "_get", return_value=io.BytesIO(data)), \
                    patch.object(update, "app_root", side_effect=AssertionError("accessed app")):
                with self.assertRaisesRegex(ValueError, "size" if size < 1000 else "checksum"):
                    update.apply(restart=False)
                self.assertEqual(update.status(), state)

    def test_build_supply_interpolates_only_within_short_sample_gaps(self):
        for gap, slope in product((1, 2, 5, 10, 20, 21, 30), (-1, 0, 1)):
            steps = [[t, "Depot", 7] for t in range(9, 12 + gap)]
            samples = [dict(t=10, sup=40), dict(t=10 + gap, sup=40 + slope * gap)]
            replay._fix_build_supply(dict(samples=samples, build=steps))
            for t, _, actual in steps:
                expected = 40 + slope * (t - 10) if 10 <= t < 10 + gap and gap <= 20 else 7
                self.assertEqual(actual, expected)

    def test_apm_counts_retargets_but_not_camera_or_sync_events(self):
        # 24ec333. Stub the decoder only. Exercise parse, peek and their player mappings.
        counted = ("Cmd", "CmdUpdateTargetPoint", "CmdUpdateTargetUnit", "SelectionDelta", "ControlGroupUpdate")
        ignored = ("CameraUpdate", "TriggerMouseClicked", "SelectionSyncCheck")
        proto = Mock()
        proto.decode_replay_tracker_events.return_value = []
        proto.decode_replay_header.return_value = dict(m_version={"m_baseBuild": 42}, m_elapsedGameLoops=5376)
        proto.decode_replay_details.return_value = dict(m_playerList=[
            dict(m_name=b"<Clan>Alpha", m_result=1, m_race=b"Zerg", m_control=2),
            dict(m_name=b"Bravo", m_result=2, m_race=b"Terran", m_control=3)])
        proto.decode_replay_initdata.side_effect = KeyError("old replay")
        versions = SimpleNamespace(latest=lambda: proto, build=lambda _: proto)
        files = {"mpyq": SimpleNamespace(MPQArchive=Mock()),
                 "s2protocol": SimpleNamespace(versions=versions)}
        files["mpyq"].MPQArchive.return_value.header = {"user_data_header": {"content": b""}}
        rng = random.Random(240333)
        with patch.dict(sys.modules, files), patch.object(replay, "_ensure_imp"):
            header = replay.peek("synthetic")
            self.assertIsNone(header["seed"])
            self.assertEqual([p["human"] for p in header["players"]], [True, False])
            self.assertEqual([p["name"] for p in header["players"]], ["Alpha", "Bravo"])
            # Exact half-second boundaries are vulnerable to double rounding.
            proto.decode_replay_game_events.return_value = []
            for loops in range(56, 5600, 112):
                proto.decode_replay_header.return_value["m_elapsedGameLoops"] = loops
                seconds = round(loops * 5 / 112)
                self.assertEqual(replay.peek("synthetic")["duration"], seconds)
                self.assertEqual(replay.parse("synthetic")["duration"], seconds)
            proto.decode_replay_header.return_value["m_elapsedGameLoops"] = 5376
            for _ in range(30):
                events = []
                expected = [[0]*5, [0]*5]
                for _ in range(120):
                    uid = rng.randrange(2)
                    kind = rng.choice(counted + ignored)
                    loop = rng.choice((0, 1343, 1344, 2687, 2688, 5375))
                    events.append(dict(_userid={"m_userId": uid}, _gameloop=loop,
                                       _event=f"NNet.Game.S{kind}Event"))
                    if kind in counted:
                        expected[uid][loop // 1344] += 1
                proto.decode_replay_game_events.return_value = sorted(events, key=lambda e: e["_gameloop"])
                result = replay.parse("synthetic")
                self.assertNotIn("error", result)
                self.assertEqual(len(result["players"]), 2)
                for player, bins in zip(result["players"], expected):
                    self.assertEqual(player["apm_by_min"], bins)
                    self.assertEqual(player["actions"], sum(bins))
                    self.assertEqual(player["apm"], round(sum(bins) / 4))


if __name__ == "__main__":
    unittest.main()
