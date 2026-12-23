"""The robot for the window people actually get (Qt): opens every page, presses every button, ticks every box and
walks every list on it, and reports exceptions, engine errors and "Something went wrong" pages. Runs offscreen.

  python qt_robot.py friend | shared
"""
import os, re, sys, time, traceback

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from common import APP, App, Report, start_service

sys.path.insert(0, APP)
import webbrowser

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QAbstractButton, QApplication, QComboBox, QFileDialog, QInputDialog, QLabel, QLineEdit, QMessageBox

import shiboken6

ROUTES = ["play", "ladder", "chat", "chat/general", "bfriends", "friends", "matches", "match/1", "stats", "learn", "learn/start", "learn/path",
          "learn/builds", "learn/timings", "learn/answers", "learn/climb", "events", "event/1", "orgs", "clans", "clan/1", "profile/0", "profile/5",
          "inbox", "settings", "lockout"]
BAD_ROUTES = ["match/999999", "match/abc", "profile/99999999", "profile/abc", "event/999999", "clan/999999", "nosuchpage"]     # "not found" is right here
# things that end the app or leave the ladder under test
SKIP = re.compile(r"quit|update now|install|restart|shared ladder|private ladder|go online|shortcut|folder|replay", re.I)
MAX_PER_PAGE = 70

app = QApplication.instance() or QApplication([])
problems = []


def pump(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def hook(kind, e, tb):
    problems.append("exception: " + "".join(traceback.format_exception(kind, e, tb))[-700:])


sys.excepthook = hook


def print_exc(*a, **k):          # the window catches some of its own errors and prints them: those count too
    problems.append("caught exception: " + traceback.format_exc()[-700:])


traceback.print_exc = print_exc
QDesktopServices.openUrl = staticmethod(lambda u: True)
webbrowser.open = lambda *a, **k: True
QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: ("", ""))
QMessageBox.exec = lambda self: QMessageBox.Yes
QInputDialog.getText = staticmethod(lambda *a, **k: ("qa", True))


class Walker:
    def __init__(self, R, a, mode):
        from kuroladder.qt import api as api_mod, theme
        from kuroladder.qt.shell import MainWindow
        self.R, self.mode = R, mode
        real = api_mod.call

        def call(base, name, params=None, body=None, timeout=60):
            try:
                return real(base, name, params=params, body=body, timeout=timeout)
            except api_mod.ApiError as e:
                if "went wrong" in str(e) or "Unknown request" in str(e) or "not responding" in str(e) or "Bad answer" in str(e):
                    problems.append("/api/%s %s %s: %s" % (name, params, body, e))
                raise
        api_mod.call = call
        theme.load_fonts()
        app.setStyleSheet(theme.qss())
        self.w = MainWindow(api_mod.Api("http://127.0.0.1:%d" % a.port), data_dir=None)
        self.w.resize(1400, 900)
        self.w.show()

    def settle(self, secs=12):
        t = time.time()
        pump(25)
        while time.time() - t < secs and (self.w.api.pending() or getattr(self.w.page, "_spinner", None) is not None):
            pump(25)
        if time.time() - t >= secs:
            problems.append("still loading after %d s" % secs)
        pump(15)

    def drain(self, what):
        got, problems[:] = list(problems), []
        self.R.ok(not got, "[%s] %s: %s" % (self.mode, what, " || ".join(got)[:900]))

    def labels(self):
        return [l.text() for l in self.w.findChildren(QLabel) if l.isVisible()]

    def close_popups(self):
        from kuroladder.qt.popups import close_modal
        flow = self.w.flow
        if flow is not None:
            for route in ("cancel", "dismiss"):
                try:
                    self.w.api.sync(route, body={})
                except Exception:
                    pass
            self.settle()
        close_modal(self.w)

    def open(self, route):
        self.close_popups()
        self.w.go(route)
        self.settle()

    def controls(self):
        out = []
        for c in self.w.page.findChildren(QAbstractButton) + self.w.page.findChildren(QComboBox):
            if c.isVisible() and c.isEnabled():
                text = c.text() if isinstance(c, QAbstractButton) else "list"
                out.append((c, (type(c).__name__, c.objectName(), text[:40])))
        return out

    def walk(self, route):
        self.open(route)
        self.drain(route)
        self.R.ok(route in BAD_ROUTES or not any("Something went wrong" == t for t in self.labels()), "[%s] %s says 'Something went wrong': %s" % (self.mode, route, self.labels()[-6:]))
        done, n = set(), 0
        while n < MAX_PER_PAGE:
            here = [(c, k) for c, k in self.controls()]
            seen, pick = {}, None
            for c, k in here:                        # the third "Add" button is not the first one
                seen[k] = seen.get(k, 0) + 1
                key = k + (min(seen[k], 3),)
                if key not in done and not SKIP.search(k[2]):
                    pick = (c, key)
                    break
            if not pick:
                break
            c, key = pick
            done.add(key)
            n += 1
            for f in self.w.page.findChildren(QLineEdit):
                if f.isVisible() and f.isEnabled() and not f.text() and not f.isReadOnly():
                    f.setText("qa %d" % n)
            if isinstance(c, QComboBox):
                c.setCurrentIndex((c.currentIndex() + 1) % max(1, c.count()))
            else:
                c.click()
            self.settle()
            self.drain("%s > %s" % (route, key))
            if (self.w.route != route and self.w.route != route.split("/")[0]) or self.w.flow is not None or not shiboken6.isValid(self.w.page):
                self.open(route)
        return n


def run(mode):
    R = Report("qt robot (%s)" % mode)
    a = App(mode).start()
    try:
        a.onboard()
        a.post("settings", dict(search_feel=False))
        a.play_sc2(3)
        a.play_sc2(1, outcome="loss")
        a.post("event_start", dict(kind="cup"))
        W = Walker(R, a, mode)
        W.open("play")
        only = [x[9:].split(",") for x in sys.argv if x.startswith("--routes=")]
        for r in (only[0] if only else ROUTES + BAD_ROUTES):
            t = time.time()
            n = W.walk(r)
            R.note("%s: pressed %d in %.0fs" % (r, n, time.time() - t))
        W.w.close()
    finally:
        a.stop()
    return R.done()


if __name__ == "__main__":
    start_service()
    code = run(next((x for x in sys.argv[1:] if not x.startswith("--")), "friend"))
    sys.stdout.flush()
    os._exit(1 if code else 0)
