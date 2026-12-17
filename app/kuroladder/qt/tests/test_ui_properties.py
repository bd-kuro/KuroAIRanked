"""Generated Qt regression checks. Run with QT_QPA_PLATFORM=offscreen."""
import base64
import io
import unittest
from copy import deepcopy
from datetime import datetime
from itertools import product
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QStackedWidget, QWidget
from kuroladder.qt import sc2common, shell, widgets


class InterfaceProperties(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_dates_no_leading_zero(self):
        # a305ce6. Include midnight, noon, leap day and December.
        for month, day, hour in product(range(1, 13), (1, 9, 10, 29), range(24)):
            dt = datetime(2024, month, day, hour, 7)
            expected = f"{month}/{day} {hour}:07 {hour % 12 or 12}"
            self.assertEqual(widgets.strftime(dt, "%-m/%-d %-H:%M %-I"), expected)

    def test_avatar_fetch_uses_url_authority_and_caches_only_valid_images(self):
        # ed1f103. All requests terminate in the fake below.
        png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")
        api = SimpleNamespace(base="http://localhost:5566/", _run=lambda fetch, ok, fail, owner: ok(fetch()))
        for prefix, invalid in product(("", "/", "https://ladder.invalid/", "https://other.invalid:99/"),
                                       (b"", b"<html>", png[:4])):
            url = prefix + "avatar?id=9&v=2"
            seen = []
            with patch.object(shell, "app_window", return_value=SimpleNamespace(api=api)), \
                    patch.object(widgets, "_IMG_CACHE", {}), \
                    patch("urllib.request.urlopen", side_effect=[io.BytesIO(invalid), io.BytesIO(png)]) as fetch:
                widgets._load_image(url, seen.append)
                self.assertNotIn(url, widgets._IMG_CACHE)
                widgets._load_image(url, seen.append)
                widgets._load_image(url, seen.append)
                self.assertEqual([img.width() for img in seen], [1, 1])
                self.assertEqual(fetch.call_count, 2)
                for call in fetch.call_args_list:
                    req = call.args[0]
                    self.assertEqual(req.full_url, url if prefix.startswith("https") else api.base + url.lstrip("/"))
                    self.assertFalse(req.has_header("Host"))

    def test_minute_refresh_interleavings(self):
        # 838caab. Every mixture of stale epoch, navigation, picture edit and response type.
        for route, stale, left, pending, reply in product(("profile", "stats"), (0, 1), (0, 1), (0, 1),
                                                        ("success", "empty", "failure")):
            page = QWidget()
            page.pid, page.page_no = 7, 2
            page._rating_catalog, page._rating_epoch = {}, object()
            page.win = SimpleNamespace(page=page, area=Mock(), isAncestorOf=lambda _: False)
            page.fetch, page.render, page.toast, page.every = Mock(), Mock(), Mock(), Mock()
            sc2common.watch_ratings(page, route)
            sc2common.watch_ratings(page, route)
            page.every.assert_called_once()
            interval, tick = page.every.call_args.args
            self.assertEqual(interval, 60000)
            page._rating_timer.setTimerType.assert_called_once_with(Qt.PreciseTimer)
            tick()
            tick()
            page.fetch.assert_called_once()
            args, callbacks = page.fetch.call_args
            self.assertEqual(args, (route, {"id": 7, "page": 2} if route == "profile" else None))
            if stale:
                page._rating_epoch = object()
            if left:
                page.win.page = None
            page.win._picture_pending = pending
            if reply == "failure":
                callbacks["fail"]("offline")
            else:
                callbacks["ok"]({"games": 3} if reply == "success" else {})
            self.assertFalse(page._rating_busy)
            self.assertEqual(page.render.call_count, int(reply == "success" and not (stale or left or pending)))
            tick()
            self.assertEqual(page.fetch.call_count, 1 if left or pending else 2)
            self.app.processEvents()
            page.deleteLater()

    def test_history_tabs_never_fabricate_a_match_or_change_queue(self):
        # ed1f103, 838caab. Fresh readings are represented by a separate dashed segment.
        races = ("protoss", "random", "terran", "zerg")
        for active, count, current in product(races, range(4), (None, 3090, 4200)):
            data = dict(graph_race=active, rating_by_race={r: current for r in races},
                        graphs_by_race={r: [dict(mmr=2000, placement=True)] +
                                        [dict(mmr=3090, ts=1700000000+i) for i in range(count)] for r in races})
            before = deepcopy(data)
            page = SimpleNamespace()
            panel = sc2common.history_panel({}, data, page)
            stack = panel.findChild(QStackedWidget)
            self.assertEqual(stack.currentIndex(), races.index(active))
            for index, race in enumerate(races):
                panel.findChild(widgets.Seg).changed.emit(race)
                self.assertEqual((stack.currentIndex(), page._graph_race), (index, race))
                dashed = [s["points"] for chart in stack.currentWidget().findChildren(widgets.LineChart)
                          for s in chart.series if s.get("dashed")]
                self.assertEqual(dashed, [[(count-1, 3090), (count, current)]] if count and current == 4200 else [])
            self.assertEqual(data, before)
            panel.deleteLater()


if __name__ == "__main__":
    unittest.main()
