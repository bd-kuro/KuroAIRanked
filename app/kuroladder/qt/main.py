"""Start the native app.

    runtime\\pythonw.exe -m kuroladder.qt                 what the installed shortcuts run
    python -m kuroladder.qt --attach http://127.0.0.1:N   show a running engine (tests, development)
    python -m kuroladder.qt --route ladder                open on a page

The engine (python -m kuroladder --no-window --desktop) runs as a hidden child process: an in-app update restarts it
while the window stays open. The window pings it every few seconds; closing the window asks it to quit unless a game
is in progress (then it finishes the game and stops by itself). One copy at a time: a second start brings the open
window to the front."""
import os
import sys
import threading
import time
import traceback

from .. import brand
from ..core import VERSION, data_dir


def log(*a):
    try:
        os.makedirs(os.path.join(data_dir(), "logs"), exist_ok=True)
        with open(os.path.join(data_dir(), "logs", "window.log"), "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + " ".join(str(x) for x in a) + "\n")
    except Exception:
        pass


def _arg(argv, name):
    if name in argv:
        i = argv.index(name)
        return argv[i + 1] if i + 1 < len(argv) else None
    return None


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    attach = _arg(argv, "--attach")
    first_route = _arg(argv, "--route") or "play"
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(brand.APP_ID)
        except Exception:
            pass

    from PySide6.QtCore import QTimer, Qt
    from PySide6.QtGui import QIcon
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    from PySide6.QtWidgets import QApplication

    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv[:1])
    app.setApplicationName(brand.NAME)
    app.setApplicationDisplayName(brand.NAME)
    app.setOrganizationName("Kuro")

    # ---- one copy at a time (the installer also checks the named mutex before replacing files)
    sock_name = brand.SLUG + ".window"
    instance = None
    if not attach:
        s = QLocalSocket()
        s.connectToServer(sock_name)
        if s.waitForConnected(400):
            s.write(b"front")
            s.flush()
            s.waitForBytesWritten(400)
            log("already open: asked it to come to the front")
            return 0
        from ..desktop import SingleInstance
        instance = SingleInstance(name=brand.SLUG + ".Desktop")
        if not instance.acquire():
            log("another copy holds the lock; exiting")
            return 0

    from . import theme
    theme.load_fonts()
    app.setFont(theme.app_font())
    app.setStyleSheet(theme.qss())
    icon = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "icon.ico")
    if os.path.exists(icon):
        app.setWindowIcon(QIcon(icon))
    log(f"start {brand.NAME} {VERSION} python {sys.version.split()[0]}")

    from .api import Api
    from .shell import MainWindow
    from .startup import Splash

    state = dict(url=attach, owned=False, child=None, hb=None)
    win_holder = {}

    def open_window(url):
        api = Api(url.rstrip("/"))
        win = MainWindow(api, data_dir=data_dir())
        win_holder["win"] = win
        win.show()
        win.go(first_route, push=False)

    if instance is not None:
        server = QLocalServer()
        QLocalServer.removeServer(sock_name)
        server.listen(sock_name)

        def front():
            c = server.nextPendingConnection()
            if c:
                c.readyRead.connect(lambda c=c: c.readAll())
            w = win_holder.get("win") or win_holder.get("splash")
            if w is not None:
                w.showNormal() if w.isMinimized() else None
                w.raise_()
                w.activateWindow()
        server.newConnection.connect(front)

    if attach:
        open_window(attach)
    else:
        from ..desktop import Heartbeat, start_server, wait_for_server
        splash = Splash()
        win_holder["splash"] = splash
        splash.show()
        closed = threading.Event()
        result = {}

        def bring_up():
            child = start_server()
            state["child"] = child
            url, owned = wait_for_server(child, closed)
            result.update(url=url, owned=owned)

        th = threading.Thread(target=bring_up, daemon=True)
        th.start()

        def check():
            if th.is_alive():
                QTimer.singleShot(200, check)
                return
            url = result.get("url")
            if not url:
                splash.failed(str(result.get("owned") or "The engine did not start."))
                return
            state.update(url=url, owned=result.get("owned"))
            hb = Heartbeat(url, on_moved=lambda new: _moved(new))
            hb.start()
            state["hb"] = hb
            splash.close()
            open_window(url)

        def _moved(new):
            w = win_holder.get("win")
            if w is not None:
                w.api.base = new.rstrip("/")
        QTimer.singleShot(200, check)
        app.aboutToQuit.connect(closed.set)

    code = app.exec()
    if state.get("hb"):
        state["hb"].stop.set()
    if not attach and state.get("child") is not None:
        from ..desktop import stop_server
        url = state["hb"].url if state.get("hb") else state.get("url")
        try:
            log("closing:", stop_server(url + ("" if not url or url.endswith("/") else "/"), state.get("owned"), state["child"]))
        except Exception:
            log("closing failed:", traceback.format_exc())
    if instance is not None:
        instance.release()
    return code


def qt_missing():
    """Why this copy cannot show the native window, or None. Copies unzipped from an old release have no Qt in
    their runtime until they install the new version: they keep the old browser window instead of failing."""
    try:
        import PySide6.QtWidgets  # noqa: F401
        import PySide6.QtSvg  # noqa: F401
        import PySide6.QtNetwork  # noqa: F401
        return None
    except Exception as e:
        return f"{type(e).__name__}: {e}"


def run():
    why = qt_missing()
    if why:
        log("no native window in this copy (" + why + "); opening the browser window")
        from ..__main__ import run as engine_run
        engine_run()
        return
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except BaseException:
        try:
            with open(os.path.join(data_dir(), "startup_error.txt"), "w", encoding="utf-8") as f:
                f.write(traceback.format_exc())
        except Exception:
            pass
        raise
