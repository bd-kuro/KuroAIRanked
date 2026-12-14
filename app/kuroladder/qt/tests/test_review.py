"""Checks from the independent review of the Qt app: things that broke once and must not come back."""
import ast
import glob
import os
import time
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

app = QApplication.instance() or QApplication([])

from kuroladder.qt import theme, widgets as W  # noqa: E402

QT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POISON = "<img src=x><b>B</b>"


def test_no_dash_flags_in_strftime():
    """Windows' strftime refuses %-d / %-I (ValueError): every such format must go through W.strftime."""
    bad = []
    for f in glob.glob(QT + "/*.py") + glob.glob(QT + "/pages/*.py"):
        for n in ast.walk(ast.parse(open(f, encoding="utf-8").read())):
            if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "strftime" and not (
                    isinstance(n.func.value, ast.Name) and n.func.value.id == "W"):
                for a in n.args:
                    if isinstance(a, ast.Constant) and isinstance(a.value, str) and "%-" in a.value:
                        bad.append(f"{os.path.basename(f)}:{n.lineno}")
    assert not bad, bad


def test_strftime_portable():
    dt = datetime(2026, 3, 5, 8, 7)
    assert W.strftime(dt, "%A, %B %-d") == "Thursday, March 5"
    assert W.strftime(dt, "%-I:%M %p") == "8:07 AM"
    assert W.strftime(time.mktime(dt.timetuple()), "%b %-d, %Y") == "Mar 5, 2026"


def test_engine_text_is_plain_in_badges_toasts_and_questions():
    assert W.badge(POISON).textFormat() == Qt.PlainText
    from kuroladder.qt.shell import Toast
    holder = QWidget()
    t = Toast(holder)
    t.show_text(POISON)
    assert t.textFormat() == Qt.PlainText and t.text() == POISON


def test_own_row_is_painted():
    theme.load_fonts()
    app.setStyleSheet(theme.qss())
    w = QWidget()
    lay = QVBoxLayout(w)
    t = W.Table([("Seed", ""), ("Player", "", 1), ("MMR", "r")])
    t.add(["Seed 1", "Me", "3974"], me=True)
    t.add(["Seed 2", "Other", "2600"])
    lay.addWidget(t)
    w.setStyleSheet("background:#0b0910")
    w.resize(600, 200)
    w.show()
    app.processEvents()
    img = w.grab().toImage()
    y0 = t.y() + t.horizontalHeader().height()
    mine = img.pixelColor(t.x() + 200, y0 + t.rowHeight(0) // 2)
    other = img.pixelColor(t.x() + 200, y0 + t.rowHeight(0) + t.rowHeight(1) // 2)
    assert mine.red() > other.red() + 10
    w.close()


def test_tabs_wrap_instead_of_widening():
    tabs = W.tabs([(str(i), f"League number {i}  1001") for i in range(12)], "0")
    assert tabs.minimumSizeHint().width() < 400


def test_tiles_shrink_to_one_column():
    t = W.tiles([(str(i), "key") for i in range(6)], min_w=120)
    assert t.minimumSizeHint().width() <= 120
