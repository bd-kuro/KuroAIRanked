"""The desktop launcher (desktop.py): when it falls back to the browser window, how it reads the server it starts,
and one full open-and-close with a stand-in for pywebview and a real server child.
Run:  python -m pytest -q app/kuroladder/tests/test_desktop.py"""
import os, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import pytest
from kuroladder import desktop, update


# ---------------------------------------------------------------- browser fallback
def test_browser_when_asked_never_probes():
    def probe():
        raise AssertionError("asked for the browser: nothing to check")
    assert desktop.choose_mode(["--browser"], {}, probe) == ("browser", "")
    assert desktop.choose_mode([], {"KL_BROWSER": "1"}, probe) == ("browser", "")


def test_desktop_when_the_window_can_open():
    assert desktop.choose_mode([], {}, lambda: (True, "")) == ("desktop", "")


def test_browser_with_a_reason_when_the_window_cannot_open():
    mode, why = desktop.choose_mode([], {}, lambda: (False, "WebView2 is missing"))
    assert mode == "browser" and why == "WebView2 is missing"
    mode, why = desktop.choose_mode([], {}, lambda: (False, ""))
    assert mode == "browser" and why           # always some reason to show


def test_a_broken_probe_falls_back_instead_of_crashing():
    def probe():
        raise OSError("registry says no")
    mode, why = desktop.choose_mode([], {}, probe)
    assert mode == "browser" and "registry says no" in why


class Mod:
    def __init__(self, renderer):
        self.renderer = renderer


def importer(missing=(), renderer="edgechromium"):
    def imp(name):
        if name in missing:
            raise ImportError("No module named " + name)
        return Mod(renderer)
    return imp


def test_probe_reasons():
    ok, why = desktop.probe_webview("linux", importer())
    assert not ok and "Windows" in why
    ok, why = desktop.probe_webview("win32", importer(missing=("webview",)))
    assert not ok and "pywebview" in why
    ok, why = desktop.probe_webview("win32", importer(missing=("webview.platforms.winforms",)))
    assert not ok and ".NET" in why
    ok, why = desktop.probe_webview("win32", importer(renderer="mshtml"))       # pywebview would fall back to old IE
    assert not ok and "WebView2" in why
    assert desktop.probe_webview("win32", importer()) == (True, "")


def test_fallback_message_once_per_reason(tmp_path):
    seen = str(tmp_path / "seen.txt")
    assert not desktop.should_tell("", seen)
    assert desktop.should_tell("WebView2 is missing", seen)
    assert not desktop.should_tell("WebView2 is missing", seen)
    assert desktop.should_tell("pywebview is missing", seen)
    assert desktop.should_tell("WebView2 is missing", seen)        # a different reason came in between


# ---------------------------------------------------------------- the server it starts
def test_server_status():
    assert desktop.server_status(None, 10, False) == "wait"
    assert desktop.server_status(None, 10, True) == "failed"
    assert desktop.server_status(dict(ok=True, pid=10), 10, False) == "ours"
    # an older copy answers while our child may be asking it to stop: keep waiting
    assert desktop.server_status(dict(ok=True, pid=99), 10, False) == "wait"
    # our child found a copy that was already running and left it to it
    assert desktop.server_status(dict(ok=True, pid=99), 10, True) == "other"
    assert desktop.server_status(dict(ok=True), 10, True) == "other"           # a copy from before pings had a pid


def test_server_command_is_a_desktop_server():
    cmd = desktop.server_command("pythonw.exe")
    assert cmd[:3] == ["pythonw.exe", "-m", "kuroladder"] and "--no-window" in cmd and "--desktop" in cmd


def test_update_restart_keeps_a_desktop_server_a_desktop_server(monkeypatch):
    calls = []
    monkeypatch.setattr(update.subprocess, "Popen", lambda cmd, **kw: calls.append(cmd))
    monkeypatch.setattr(update.time, "sleep", lambda s: None)

    def gone(code):
        raise SystemExit(code)
    monkeypatch.setattr(update.os, "_exit", gone)
    for argv, desk in ((["x", "--no-window", "--desktop"], True), (["x"], False)):
        monkeypatch.setattr(update.sys, "argv", argv)
        with pytest.raises(SystemExit):
            update._restart()
        assert ("--desktop" in calls[-1]) == desk and ("--no-window" in calls[-1]) == desk and "--restart" in calls[-1]


@pytest.mark.skipif(sys.platform == "win32", reason="the lock-file guard is the non-Windows one")
def test_one_copy_at_a_time(tmp_path):
    a, b = desktop.SingleInstance("t", str(tmp_path)), desktop.SingleInstance("t", str(tmp_path))
    assert a.acquire()
    assert not b.acquire()
    a.release()
    assert b.acquire()
    b.release()


# ---------------------------------------------------------------- open and close, with a stand-in window
class Event:
    def __init__(self):
        self.handlers = []

    def __iadd__(self, f):
        self.handlers.append(f)
        return self

    def fire(self):
        for f in self.handlers:
            f()


class Window:
    def __init__(self):
        self.events = type("E", (), {})()
        self.events.shown, self.events.closed = Event(), Event()
        self.native, self.url, self.html, self.done = None, None, None, threading.Event()

    def load_url(self, url):
        self.url = url
        self.done.set()

    def load_html(self, html):
        self.html = html
        self.done.set()


class FakeWebview:
    """pywebview's create_window/start: shows the window, waits for the app (or an error page), then closes."""
    settings = {"OPEN_EXTERNAL_LINKS_IN_BROWSER": False}

    def __init__(self, keep_open=1.0):
        self.keep_open, self.win, self.pong = keep_open, None, None

    def create_window(self, title, **kw):
        assert title == "KuroLadder" and kw["background_color"] == desktop.INK
        self.win = Window()
        return self.win

    def start(self, func, **kw):
        assert kw["private_mode"] is False and kw["storage_path"]
        self.win.events.shown.fire()
        threading.Thread(target=func, daemon=True).start()
        assert self.win.done.wait(90), "the app never showed up in the window"
        if self.win.url:
            self.pong = desktop.ping(self.win.url)
        time.sleep(self.keep_open)
        self.win.events.closed.fire()


@pytest.fixture
def app_env(tmp_path, monkeypatch):
    data, root = tmp_path / "data", tmp_path / "root"
    data.mkdir(), root.mkdir()
    for k, v in dict(KL_DATA=str(data), KL_ROOT=str(root), KL_NO_DISCORD="1", KL_NO_WORLD="1",
                     KL_UPDATE_API="http://127.0.0.1:9/version.json", PYTHONDONTWRITEBYTECODE="1").items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(desktop, "HEARTBEAT", 0.2)
    desktop.SHOWN.clear()
    return data


def test_open_and_close_starts_and_stops_its_server(app_env):
    wv = FakeWebview()
    assert desktop.run_desktop(wv) == 0
    assert wv.win.url and wv.pong and wv.pong.get("pid"), "the window should show the server it started"
    assert desktop.ping(wv.win.url) is None, "closing the window should stop the server"
    log = open(os.path.join(str(app_env), "logs", "desktop.log")).read()
    assert "window closed: stopped" in log
    assert wv.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] is True


def test_a_server_that_dies_while_starting_shows_why(app_env, monkeypatch):
    stale = os.path.join(str(app_env), "startup_error.txt")
    with open(stale, "w") as f:
        f.write("an error from some other day")
    os.utime(stale, (time.time() - 3600, time.time() - 3600))
    code = ("import os, sys; open(os.path.join(os.environ['KL_DATA'], 'startup_error.txt'), 'w')"
            ".write('Traceback\\nValueError: the save is locked'); sys.exit(3)")
    monkeypatch.setattr(desktop, "server_command", lambda exe=None: [sys.executable, "-c", code])
    wv = FakeWebview(keep_open=0)
    assert desktop.run_desktop(wv) == 0
    assert wv.win.url is None and "the save is locked" in wv.win.html and "other day" not in wv.win.html


@pytest.mark.skipif(sys.platform == "win32", reason="uses the non-Windows lock and probe")
def test_main_falls_back_or_raises_the_open_window(app_env, monkeypatch):
    seen = []
    def browser(reason, inst):
        seen.append((reason, inst))
        if inst:
            inst.release()          # as the real one does: the browser window has its own one-copy rule
        return 7
    monkeypatch.setattr(desktop, "run_browser", browser)
    assert desktop.main(["--browser"]) == 7 and seen[-1] == ("", None)           # asked: no lock, no message
    assert desktop.main([]) == 7 and "Windows" in seen[-1][0] and seen[-1][1]      # cannot open the window here
    first = desktop.SingleInstance(lock_dir=str(app_env))
    assert first.acquire()
    raised = []
    monkeypatch.setattr(desktop, "focus_existing", lambda: raised.append(1) or True)
    assert desktop.main([]) == 0 and raised == [1], "a second start should only bring the first window forward"
    first.release()
