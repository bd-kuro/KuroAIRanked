"""KuroLadder as a desktop app: the same app, in its own window instead of a browser.

    runtime\\pythonw.exe -m kuroladder.desktop            (what the installed app's shortcuts run)
    runtime\\pythonw.exe -m kuroladder.desktop --browser  (browser window, same as KuroLadder.bat)

How it works. The app's server (python -m kuroladder) runs as a child process started with
--no-window --desktop, and this process shows it in a pywebview window (Microsoft Edge WebView2). The
server stays a separate process because an in-app update restarts it (update.py starts the new code and
ends the old process); the window stays open through that and reloads, as the browser window always has.
While the window is open this process pings the server every few seconds. Closing the window asks the
server to quit, unless a game is in progress: then the server finishes the game and stops by itself
about a minute later (server.py stops a --desktop server that has not been pinged for DESKTOP_GRACE).
If this process dies, the server stops the same way.

One copy at a time: a second start brings the open window to the front.
If pywebview or WebView2 is missing, the app opens in the browser window instead (exactly what
KuroLadder.bat does) and says why, once per reason."""

import hashlib
import importlib
import json
import os
import subprocess
import sys
import threading
import time
import traceback
import urllib.request

from . import brand
from .core import VERSION, app_root, data_dir

APP_ID = "Kuro.KuroLadder"           # same taskbar identity as the browser window and the installer's shortcuts
MUTEX_NAME = "KuroLadder.Desktop"    # the installer's AppMutex has the same name
TITLE = "KuroLadder"
INK, NIGHT, TEXT, MUTE, RED = "#060508", "#0c0a11", "#ece6f3", "#9a90ab", "#e0193e"     # style.css colours
HEARTBEAT = 5.0                      # seconds between pings while the window is open
START_LIMIT = 20 * 60                # a start after days away can take minutes (the ladder catches up)
WEBVIEW2_URL = "https://developer.microsoft.com/microsoft-edge/webview2/"


def log(*a):
    try:
        os.makedirs(os.path.join(data_dir(), "logs"), exist_ok=True)
        with open(os.path.join(data_dir(), "logs", "desktop.log"), "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + " ".join(str(x) for x in a) + "\n")
    except Exception:
        pass


# --------------------------------------------------------------------------- which window
def probe_webview(platform=None, importer=importlib.import_module):
    """Can this PC show the desktop window? (ok, reason the player can read)."""
    platform = platform or sys.platform
    if platform != "win32":
        return False, "The desktop window is made for Windows."
    try:
        importer("webview")
    except Exception as e:
        return False, ("This copy of KuroLadder does not have the parts for its own window (pywebview). "
                       "Install KuroLadder with its installer to get them. (" + _short(e) + ")")
    try:
        wf = importer("webview.platforms.winforms")
    except Exception as e:
        return False, "The window could not start .NET on this PC (" + _short(e) + ")."
    if getattr(wf, "renderer", "") != "edgechromium":
        return False, ("Microsoft Edge WebView2 Runtime is not installed (Windows 11 has it built in). "
                       "Install it from " + WEBVIEW2_URL + " and start KuroLadder again.")
    return True, ""


def choose_mode(argv, env, probe):
    """('desktop', '') or ('browser', reason). reason is '' when the browser was asked for (no message then).
    probe() -> (ok, reason) is only called when it matters."""
    if "--browser" in argv or env.get("KL_BROWSER") == "1":
        return "browser", ""
    try:
        ok, reason = probe()
    except Exception as e:          # a probe must never stop the app from opening
        ok, reason = False, "The desktop window could not be checked (" + _short(e) + ")."
    return ("desktop", "") if ok else ("browser", reason or "The desktop window is not available.")


def should_tell(reason, seen_file):
    """Say why we fell back once per reason, not on every start. True if this reason is new (and records it)."""
    if not reason:
        return False
    key = hashlib.sha1(reason.encode("utf-8")).hexdigest()[:16]
    try:
        with open(seen_file, "r", encoding="utf-8") as f:
            if f.read().strip() == key:
                return False
    except OSError:
        pass
    try:
        with open(seen_file, "w", encoding="utf-8") as f:
            f.write(key)
    except OSError:
        pass
    return True


def _short(e):
    return (type(e).__name__ + ": " + str(e))[:200]


def message_box(text, title=TITLE, wait=False):
    """A plain Windows message (pythonw has no console). wait=False shows it beside the app starting up."""
    log("message:", text.replace("\n", " "))
    if sys.platform != "win32":
        return

    def show():
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, text, title, 0x40 | 0x10000 | 0x40000)  # INFORMATION|SETFOREGROUND|TOPMOST
        except Exception:
            pass
    if wait:
        show()
    else:
        threading.Thread(target=show, daemon=True).start()


# --------------------------------------------------------------------------- one copy at a time
class SingleInstance:
    """A named mutex on Windows (the installer checks it before replacing files), a lock file elsewhere."""

    def __init__(self, name=MUTEX_NAME, lock_dir=None):
        self.name, self.lock_dir, self.handle, self.fd = name, lock_dir, None, None

    def acquire(self):
        if sys.platform == "win32":
            import ctypes
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.CreateMutexW.restype = ctypes.c_void_p
            h = k32.CreateMutexW(None, False, self.name)
            if not h:
                return True                      # cannot tell: better two windows than none
            if ctypes.get_last_error() == 183:   # ERROR_ALREADY_EXISTS
                k32.CloseHandle(ctypes.c_void_p(h))
                return False
            self.handle = h
            return True
        import fcntl
        path = os.path.join(self.lock_dir or data_dir(), self.name + ".lock")
        self.fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            os.close(self.fd)
            self.fd = None
            return False

    def release(self):
        if self.handle:
            import ctypes
            ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(self.handle))
            self.handle = None
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


def pid_file():
    return os.path.join(data_dir(), "desktop.pid")


def focus_existing(wait=20.0):
    """Bring the first copy's window to the front (restoring it if minimized). True if it was found."""
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32")              # our own copy: argtypes here do not touch anyone else's
    H = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [H, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowTextW.argtypes = [H, wintypes.LPWSTR, ctypes.c_int]
    for fn in ("IsWindowVisible", "IsIconic", "SetForegroundWindow"):
        getattr(user32, fn).argtypes = [H]
    user32.ShowWindow.argtypes = [H, ctypes.c_int]
    end = time.time() + wait
    while time.time() < end:
        try:
            with open(pid_file(), "r") as f:
                pid = int(f.read().strip())
        except (OSError, ValueError):
            pid = None
        found = []
        if pid:
            @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
            def cb(hwnd, _):
                wpid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
                if wpid.value == pid and (user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd)):
                    buf = ctypes.create_unicode_buffer(256)
                    user32.GetWindowTextW(hwnd, buf, 256)
                    if TITLE.lower() in buf.value.lower():
                        found.append(hwnd)
                return True
            user32.EnumWindows(cb, 0)
        if found:
            hwnd = found[0]
            user32.ShowWindow(hwnd, 9 if user32.IsIconic(hwnd) else 5)       # SW_RESTORE / SW_SHOW
            user32.SetForegroundWindow(hwnd)
            return True
        time.sleep(0.5)                          # the first copy may still be opening its window
    return False


# --------------------------------------------------------------------------- the server
def server_command(exe=None):
    return [exe or sys.executable, "-m", "kuroladder", "--no-window", "--desktop"]


def start_server():
    env = dict(os.environ)
    pkg_parent = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))     # app/ (the runtime's ._pth has it too)
    env["PYTHONPATH"] = pkg_parent + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    flags = 0x08000000 if sys.platform == "win32" else 0                        # CREATE_NO_WINDOW
    return subprocess.Popen(server_command(), cwd=app_root(), env=env, creationflags=flags,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def current_url():
    """The address the server last wrote down (it may not be up)."""
    try:
        with open(os.path.join(data_dir(), "app.port"), "r") as f:
            return f"http://127.0.0.1:{int(f.read().strip())}/"
    except (OSError, ValueError):
        return None


def ping(url, timeout=1.5):
    if not url:
        return None
    try:
        with urllib.request.urlopen(url + "api/ping", timeout=timeout) as r:
            out = json.loads(r.read().decode("utf-8"))
            return out if out.get("ok") else None
    except Exception:
        return None


def server_status(pong, child_pid, child_exited):
    """What the server we are waiting for is doing.
    'ours'   our child answers: show it, and quit it when the window closes.
    'other'  another copy answers and our child has gone (it found that copy and left it running): show that one.
    'wait'   nobody answers yet, or an older copy answers while our child is still deciding (it may be asking
             that copy to stop so the newer code on disk can start).
    'failed' nobody answers and our child has gone."""
    if pong:
        if pong.get("pid") == child_pid:
            return "ours"
        return "other" if child_exited else "wait"
    return "failed" if child_exited else "wait"


def wait_for_server(child, closed, limit=START_LIMIT):
    """(url, owned) once a server answers; (None, why) if it does not."""
    started = time.time()
    end = started + limit
    gone_since = None
    while time.time() < end and not closed.is_set():
        url = current_url()
        pong = ping(url)
        st = server_status(pong, child.pid, child.poll() is not None)
        if st in ("ours", "other"):
            return url, st == "ours"
        if st == "failed":
            # the port file may lag a moment behind a copy our child found; look twice before giving up
            gone_since = gone_since or time.time()
            if time.time() - gone_since > 3:
                return None, startup_error(since=started - 2)
        time.sleep(0.25)
    return None, f"{brand.NAME} did not start in time." if not closed.is_set() else "closed"


def startup_error(since=0.0):
    """The end of startup_error.txt, if the server wrote it since `since` (an older one is about another start)."""
    try:
        if os.path.getmtime(os.path.join(data_dir(), "startup_error.txt")) < since:
            raise OSError("older")
        with open(os.path.join(data_dir(), "startup_error.txt"), "r", encoding="utf-8") as f:
            lines = f.read().strip().splitlines()
        if lines:
            return "\n".join(lines[-6:])
    except OSError:
        pass
    return f"{brand.NAME} stopped while starting."


def _get_json(url, timeout=2):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def game_in_progress(url):
    for ep in ("current", "dota"):           # dota answers 400 when Dota is not turned on: that is "no game"
        try:
            c = (_get_json(url + "api/" + ep) or {}).get("current") or {}
            if c.get("phase") in ("launching", "playing"):
                return True
        except Exception:
            pass
    return False


def stop_server(url, owned, child, wait=15.0):
    """Close the server the window was showing. Returns what happened (for the log)."""
    if not url:
        return "no server (it stops by itself once it has started and nobody pings it)"
    if not owned:
        return "left running: it belongs to another copy"
    if game_in_progress(url):
        return "left running: a game is in progress; it stops by itself after the game"
    try:
        req = urllib.request.Request(url + "api/quit", data=b"{}", method="POST", headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=3).read()
    except Exception as e:
        log("quit request failed:", _short(e))
    end = time.time() + wait
    while time.time() < end:
        if child.poll() is not None and not ping(url, timeout=0.5):
            return "stopped"
        time.sleep(0.25)
    if child.poll() is None:
        child.terminate()
        return "did not stop in time; ended it"
    return "asked to stop"         # an update restarted it as another process; it saves and stops on its own


class Heartbeat(threading.Thread):
    """Keeps the server alive while the window is open, and follows it if an update restart moved it."""

    def __init__(self, url, on_moved=None):
        super().__init__(daemon=True, name="kl-heartbeat")
        self.url, self.on_moved, self.stop = url, on_moved, threading.Event()
        self.down_since = None

    def run(self):
        last_pid = None
        while not self.stop.wait(HEARTBEAT):
            pong = ping(self.url)
            if pong:
                self.down_since = None
                if last_pid and pong.get("pid") != last_pid:
                    log("server restarted (update?)", last_pid, "->", pong.get("pid"), "version", pong.get("version"))
                last_pid = pong.get("pid")
                continue
            self.down_since = self.down_since or time.time()
            cand = current_url()
            if cand and cand != self.url and ping(cand) and time.time() - self.down_since > 15:
                log("server moved", self.url, "->", cand)
                self.url = cand
                if self.on_moved:
                    try:
                        self.on_moved(cand)
                    except Exception:
                        pass


# --------------------------------------------------------------------------- the window
def page(body):
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>{TITLE}</title><style>
html,body{{height:100%;margin:0;background:{INK};color:{TEXT};font:500 15px/1.5 "Segoe UI",system-ui,sans-serif}}
.c{{height:100%;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:14px;padding:24px;box-sizing:border-box;text-align:center}}
h1{{margin:0;font-size:26px;letter-spacing:.04em}} p{{margin:0;color:{MUTE};max-width:640px}}
pre{{background:{NIGHT};color:{TEXT};padding:12px 14px;max-width:820px;white-space:pre-wrap;text-align:left;font-size:12px;border-left:3px solid {RED}}}
.dot{{width:10px;height:10px;background:{RED};transform:rotate(45deg);animation:p 1.1s ease-in-out infinite}}
@keyframes p{{50%{{opacity:.25}}}}</style></head><body><div class="c">{body}</div></body></html>"""


SPLASH = page('<div class="dot"></div><h1>KuroLadder</h1><p>Starting. After a few days away the ladder catches up first, '
              'which can take a minute.</p>')


def error_page(why):
    import html
    return page('<h1>KuroLadder could not start</h1><pre>' + html.escape(why) + '</pre><p>Close this window and start '
                'KuroLadder again. If it keeps happening, run "KuroLadder (show errors).bat" in the KuroLadder folder '
                'and send what it prints.</p>')


def icon_path():
    return os.path.join(app_root(), "app", "kuroladder", "web", "icon.ico")


def dark_title_bar(hwnd):
    """Dark title bar in the app's own colours (Windows 11; Windows 10 1809+ gets the plain dark one)."""
    import ctypes
    dwm = ctypes.windll.dwmapi

    def setattr_(attr, value):
        v = ctypes.c_int(value)
        return dwm.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), attr, ctypes.byref(v), 4)
    if setattr_(20, 1) != 0:                     # DWMWA_USE_IMMERSIVE_DARK_MODE
        setattr_(19, 1)                          # its number before Windows 10 20H1

    def colorref(hex_):
        r, g, b = int(hex_[1:3], 16), int(hex_[3:5], 16), int(hex_[5:7], 16)
        return r | (g << 8) | (b << 16)
    setattr_(35, colorref(NIGHT))                # DWMWA_CAPTION_COLOR (Windows 11)
    setattr_(36, colorref(TEXT))                 # DWMWA_TEXT_COLOR


SHOWN = threading.Event()             # the desktop window appeared at least once


def run_desktop(webview):
    closed = threading.Event()
    state = dict(url=None, owned=False, child=None, heartbeat=None)
    child = start_server()
    state["child"] = child
    log("server child", child.pid)
    try:                                         # keep the title bar dark even if Windows is set to light
        from webview.platforms import winforms
        winforms.BrowserView.BrowserForm.is_dark_theme = lambda self: True
    except Exception as e:
        log("dark theme patch:", _short(e))

    win = webview.create_window(TITLE, html=SPLASH, width=1360, height=860, min_size=(960, 620),
                                background_color=INK, text_select=True, zoomable=True)

    def on_shown():
        SHOWN.set()
        try:
            hwnd = int(win.native.Handle.ToInt64())
            dark_title_bar(hwnd)
            from . import winutil
            log("window branding:", winutil.brand_window(None, app_root(), hwnd=hwnd, args="-m kuroladder.desktop"))
        except Exception as e:
            log("window setup:", _short(e))

    def on_closed():
        closed.set()

    win.events.shown += on_shown
    win.events.closed += on_closed

    def connect():
        url, owned_or_why = wait_for_server(child, closed)
        if closed.is_set():
            return
        if not url:
            log("server did not start:", owned_or_why)
            win.load_html(error_page(owned_or_why))
            return
        state.update(url=url, owned=owned_or_why)
        log("showing", url, "owned" if owned_or_why else "another copy's server")
        hb = Heartbeat(url, on_moved=lambda u: win.load_url(u))
        state["heartbeat"] = hb
        hb.start()
        win.load_url(url)

    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
    storage = os.path.join(data_dir(), "webview")
    os.makedirs(storage, exist_ok=True)
    try:
        webview.start(connect, private_mode=False, storage_path=storage, icon=icon_path())
    finally:
        closed.set()
        hb = state["heartbeat"]
        if hb:
            hb.stop.set()
            url = hb.url
        else:
            url = state["url"]
        if url or SHOWN.is_set():
            log("window closed:", stop_server(url, state["owned"], child))
        elif child.poll() is None:
            child.terminate()          # the window never opened: do not leave a server behind the browser fallback
            log("window never opened; server child ended")
    if not SHOWN.is_set():
        raise RuntimeError("the window closed before it was shown")      # main() opens the browser window instead
    return 0


def run_browser(reason, instance):
    """The browser window, exactly as KuroLadder.bat opens it."""
    if instance:
        instance.release()      # the browser mode has its own one-copy rule (server.already_running)
    if reason:
        log("browser window instead:", reason)
        if should_tell(reason, os.path.join(data_dir(), "desktop_fallback.txt")):
            message_box("KuroLadder opens in a browser window this time instead of its own window.\n\n" + reason +
                        "\n\nEverything else works the same.")
    from .server import main as server_main
    return server_main(open_window=True)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        except Exception:
            pass
    instance = None
    if "--browser" not in argv and os.environ.get("KL_BROWSER") != "1":
        # only a desktop window holds this; checked before anything slow so a second start just raises the window
        instance = SingleInstance()
        if not instance.acquire():
            log("already open; bringing it to the front:", focus_existing())
            return 0
    mode, reason = choose_mode(argv, os.environ, probe_webview)
    log(f"start KuroLadder {VERSION} python {sys.version.split()[0]} root {app_root()} mode {mode}")
    if mode == "browser":
        return run_browser(reason, instance)
    try:
        with open(pid_file(), "w") as f:
            f.write(str(os.getpid()))
    except OSError:
        pass
    import webview
    try:
        return run_desktop(webview)
    except Exception as e:
        log("desktop window failed:", traceback.format_exc())
        if SHOWN.is_set():
            raise
        return run_browser("The desktop window failed to open (" + _short(e) + ").", instance)
    finally:
        instance.release()


def run():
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


if __name__ == "__main__":
    run()
