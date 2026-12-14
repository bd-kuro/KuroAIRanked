"""The small window shown while the engine starts (after days away it can take a minute: the ladder catches up)."""
from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget, QApplication

from .. import brand
from .theme import C, font


class Splash(QWidget):
    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint)
        self.setFixedSize(520, 260)
        self.setWindowTitle(brand.NAME)
        self.msg, self.err, self.n = "Starting the ladder", None, 0
        self.t = QTimer(self)
        self.t.timeout.connect(self._tick)
        self.t.start(400)
        scr = QApplication.primaryScreen()
        if scr:
            g = scr.availableGeometry()
            self.move(g.center().x() - 260, g.center().y() - 130)

    def _tick(self):
        self.n = (self.n + 1) % 4
        if self.n == 0 and self.t.interval() == 400:
            self.msg = "Catching up on what happened while the app was closed"
        self.update()

    def failed(self, why):
        self.err = why
        self.t.stop()
        self.setWindowFlags(Qt.Window)
        self.show()
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(C["night"]))
        p.setPen(QColor(C["line2"]))
        p.drawRect(self.rect().adjusted(0, 0, -1, -1))
        p.fillRect(QRectF(0, 34, 6, 82), QColor(C["red"]))
        p.setFont(font(26, display=True))
        y = 58
        for i, line in enumerate(brand.LOGO):
            p.setPen(QColor(C["red2"] if i == 1 else C["text"]))
            p.drawText(28, y, line)
            y += 28
        p.setFont(font(14))
        if self.err:
            p.setPen(QColor(C["loss"]))
            p.drawText(QRectF(28, 150, 470, 100), Qt.TextWordWrap, "The app could not start.\n" + self.err)
        else:
            p.setPen(QColor(C["mute"]))
            p.drawText(QRectF(28, 190, 470, 40), Qt.AlignLeft, self.msg + "." * self.n)
