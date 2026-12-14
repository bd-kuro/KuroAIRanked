"""Screenshot pages of the native app against a running engine, without a screen (Qt offscreen).

    python3 tools/qt_shots.py --url http://127.0.0.1:47815 --out /tmp/shots ladder profile/0 dota ...
    python3 tools/qt_shots.py --url ... --out ... --all            every route in qt/shell.NAV plus the detail pages
    --size 1400x900 (default)   --wait 6 (seconds max per page)   --errors (exit 1 if a page shows an error panel)

Writes <out>/<route with / -> _>.png and prints one line per page: route, time to load, any error text seen."""
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "app"))

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

DETAIL = ["match/1", "profile/5", "event/1", "dmatch/1", "dbot/7", "dteam/1", "chat/general", "dchat/party",
          "learn/builds", "bfriends", "clan/1"]


def arg(name, default=None):
    if name in sys.argv:
        i = sys.argv.index(name)
        return sys.argv[i + 1]
    return default


def pump(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def main():
    url = arg("--url")
    out = arg("--out", "/tmp/qt_shots")
    w, h = map(int, arg("--size", "1400x900").split("x"))
    wait = float(arg("--wait", "6"))
    os.makedirs(out, exist_ok=True)
    skip = {url, out, arg("--size"), arg("--wait")}
    routes = [a for a in sys.argv[1:] if not a.startswith("--") and a not in skip]
    app = QApplication(sys.argv[:1])
    from kuroladder.qt import theme
    theme.load_fonts()
    app.setFont(theme.app_font())
    app.setStyleSheet(theme.qss())
    from kuroladder.qt.api import Api
    from kuroladder.qt.shell import MainWindow, NAV
    if "--all" in sys.argv:
        routes = [k for k, _ in NAV if k] + DETAIL
    win = MainWindow(Api(url), data_dir=None)
    win.resize(w, h)
    win.show()
    bad = 0
    for r in routes:
        t0 = time.time()
        win.go(r)
        pump(150)
        while time.time() - t0 < wait:
            pump(100)
            spin = win.page is not None and win.page._spinner is not None
            if win.api.pending() == 0 and not spin:
                break
        pump(350)
        texts = [l.text() for l in win.findChildren(QLabel) if l.isVisible()]
        errs = [t for t in texts if "Something went wrong" in t or "not built yet" in t.lower() or "Not built yet" in t]
        if errs:
            bad += 1
        name = r.replace("/", "_").replace(":", "-") or "home"
        win.grab().save(os.path.join(out, name + ".png"))
        print(f"{r:16s} {time.time() - t0:5.1f}s {'ERROR: ' + ' | '.join(errs)[:200] if errs else ''}", flush=True)
    return 1 if (bad and "--errors" in sys.argv) else 0


if __name__ == "__main__":
    sys.exit(main())
