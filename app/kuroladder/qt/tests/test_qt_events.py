"""Offscreen event, response delivery and layout invariants."""
from itertools import product
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import shiboken6
from PySide6.QtCore import QSize
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QApplication, QWidget
from kuroladder.qt.api import Api
from kuroladder.qt.pages.ladder import LadderPage
from kuroladder.qt.widgets import Columns, Table


class QtProperties(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_column_threshold(self):
        # 0fb0363. Never force two columns into less than their combined minima.
        for n, spacing, bp in product(range(2, 6), (0, 7, 22), (100, 420, 1000)):
            panel = Columns((1,) * n, spacing, bp)
            widths = [130 + i * 35 for i in range(n)]
            for column, width in zip(panel.cols, widths):
                item = QWidget()
                item.setMinimumWidth(width)
                column.addWidget(item)
            limit = max(bp, sum(widths) + spacing * (n - 1))
            for width in (limit - 1, limit, limit + 1, limit - 1):
                panel.resizeEvent(QResizeEvent(QSize(width, 500), panel.size()))
                for i, holder in enumerate(panel._holders):
                    position = panel.grid.getItemPosition(panel.grid.indexOf(holder))
                    self.assertEqual(position[:2], (0, i) if width >= limit else (i, 0))
                self.assertEqual(panel.minimumSizeHint().width(), max(widths))

    def test_render_delivery(self):
        # ca6d0e4. Delivery is terminal and each rendering error reaches exactly one sink.
        api = Api("offline")
        errors = []
        api.error.connect(errors.append)
        for i, (owner_kind, raises, error) in enumerate(product(
                ("none", "closed", "page", "broken"), (True, False), (None, "service failure"))):
            errors.clear()
            owner = QWidget() if owner_kind != "none" else None
            shown = Mock(side_effect=ValueError() if owner_kind == "broken" else None)
            if owner is not None:
                owner.fail = shown
                if owner_kind == "closed":
                    shiboken6.delete(owner)
            render = Mock(side_effect=ValueError("draw") if raises else None)
            api._jobs[i] = (render, None, owner)
            with patch("traceback.print_exc"):
                api._done(i, {}, error)
                api._done(i, {}, None)
            valid = owner_kind != "closed"
            self.assertEqual(api.pending(), 0)
            self.assertEqual(render.call_count, int(valid and not error))
            self.assertEqual(shown.call_count, int(not error and raises and owner_kind in ("page", "broken")))
            expected = []
            if valid and error:
                expected = [error]
            elif valid and raises and owner_kind != "page":
                expected = ["Something went wrong: draw"]
            self.assertEqual(errors, expected)

    def test_focus_interleavings(self):
        # d4c1d5f. Never reload while typing. Deleted controls must not wedge refresh.
        for events in product(("typing", "blur", "removed"), repeat=5):
            page = SimpleNamespace(q=Mock(), load=Mock())
            expected = 0
            for event in events:
                page.q.hasFocus.side_effect = RuntimeError() if event == "removed" else None
                page.q.hasFocus.return_value = event == "typing"
                LadderPage._auto(page)
                expected += event != "typing"
                self.assertEqual(page.load.call_count, expected)
                if expected:
                    page.load.assert_called_with(keep_scroll=True)
