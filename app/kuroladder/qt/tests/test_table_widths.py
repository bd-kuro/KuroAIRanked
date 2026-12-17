"""Offscreen checks for 0fb0363, including very unequal text lengths."""
from itertools import product
from unittest import TestCase

from PySide6.QtWidgets import QApplication
from kuroladder.qt.widgets import Table


class TableWidths(TestCase):
    def test_columns_fit_after_resize(self):
        app = QApplication.instance() or QApplication([])
        for n, stretch, size in product((3, 5, 9), (True, False), (18, 180)):
            table = Table([("A", "", stretch and i == 0) for i in range(n)])
            table.add(["X" * size] + ["X" * 9] * (n - 1))
            table.show()
            try:
                for width in (500, 198, 350, 1600, 500):
                    table.resize(width, 180)
                    app.processEvents()
                    table._squeeze()
                    app.processEvents()
                    room = table.viewport().width()
                    widths = [table.columnWidth(i) for i in range(n)]
                    self.assertLessEqual(sum(widths), room, (widths, room))
                    self.assertGreaterEqual(min(widths), min(40, room // n))
            finally:
                table.hide()
