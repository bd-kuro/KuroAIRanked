"""Talks to the app's engine (the local server started by the launcher) without ever blocking the window.

    api.get("ladder", dict(page=0), ok=lambda d: ..., fail=lambda msg: ..., owner=self)
    api.post("queue", dict(mode="ranked"), ok=...)
    api.many([("state", None), ("ladder", {...})], ok=lambda results: ...)   # several at once, one callback

Calls run on a thread pool; the callbacks run on the window's thread. A callback whose owner widget has been
deleted (the person already moved to another page) is dropped. Errors arrive as the readable message the engine
sends ("Player not found.") or a plain sentence when the engine does not answer."""
import json
import threading
import urllib.error
import urllib.parse
import urllib.request

import shiboken6
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot

NOT_RESPONDING = "The app's engine is not responding. It may still be starting; if this stays, close the app and open it again."


class ApiError(Exception):
    pass


def call(base, name, params=None, body=None, timeout=60):
    """One request, on the calling thread. Returns the decoded answer or raises ApiError with a readable message."""
    url = base.rstrip("/") + "/api/" + name
    if params:
        q = {k: ("1" if v is True else "0" if v is False else v) for k, v in params.items() if v is not None}
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(q)
    data = None
    headers = {"Host": "127.0.0.1"}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if body is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
    except urllib.error.HTTPError as e:
        raw = e.read()
    except Exception:
        raise ApiError(NOT_RESPONDING)
    try:
        out = json.loads(raw.decode("utf-8") or "{}")
    except Exception:
        raise ApiError("Bad answer from the app's engine.")
    if isinstance(out, dict) and out.get("error"):
        raise ApiError(str(out["error"]))
    return out


class _Bridge(QObject):
    done = Signal(object, object, object)     # job id, result or None, error message or None


class _Job(QRunnable):
    def __init__(self, fn, jid, bridge):
        super().__init__()
        self.fn, self.jid, self.bridge = fn, jid, bridge
        self.setAutoDelete(True)

    def run(self):
        try:
            res, err = self.fn(), None
        except ApiError as e:
            res, err = None, str(e)
        except Exception as e:      # a bug in the window code must not kill the pool thread
            res, err = None, f"Something went wrong: {e}"
        try:
            self.bridge.done.emit(self.jid, res, err)
        except RuntimeError:
            pass


class Api(QObject):
    error = Signal(str)        # every failure, for the toast when a call has no fail callback

    def __init__(self, base, parent=None):
        super().__init__(parent)
        self.base = base
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(6)
        self._bridge = _Bridge()
        self._bridge.done.connect(self._done)
        self._jobs = {}
        self._n = 0
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ public
    def get(self, name, params=None, ok=None, fail=None, owner=None):
        self._run(lambda: call(self.base, name, params=params), ok, fail, owner)

    def post(self, name, body=None, ok=None, fail=None, owner=None):
        self._run(lambda: call(self.base, name, body=body if body is not None else {}), ok, fail, owner)

    def many(self, calls, ok=None, fail=None, owner=None):
        """calls: [(name, params)] (GETs) or [(name, params, "post")]. ok gets the answers in the same order.
        If any call fails, fail gets the first error and ok is not called."""
        def run():
            out = []
            for c in calls:
                name, params = c[0], c[1]
                if len(c) > 2 and c[2] == "post":
                    out.append(call(self.base, name, body=params or {}))
                else:
                    out.append(call(self.base, name, params=params))
            return out
        self._run(run, ok, fail, owner)

    def sync(self, name, params=None, body=None, timeout=60):
        """Blocking call, for tests and the launcher only."""
        return call(self.base, name, params=params, body=body, timeout=timeout)

    def pending(self):
        return len(self._jobs)

    # ------------------------------------------------------------------ inside
    def _run(self, fn, ok, fail, owner):
        with self._lock:
            self._n += 1
            jid = self._n
            self._jobs[jid] = (ok, fail, owner)
        self.pool.start(_Job(fn, jid, self._bridge))

    @Slot(object, object, object)
    def _done(self, jid, res, err):
        ok, fail, owner = self._jobs.pop(jid, (None, None, None))
        if owner is not None and not shiboken6.isValid(owner):
            return
        if err is not None:
            if fail:
                fail(err)
            else:
                self.error.emit(err)
            return
        if ok:
            try:
                ok(res)
            except Exception as e:       # a bug drawing the answer: say so on the page instead of leaving it half drawn
                import traceback
                traceback.print_exc()
                show = getattr(owner, "fail", None)
                if callable(show) and shiboken6.isValid(owner):
                    try:
                        show(f"Something went wrong: {e}")
                        return
                    except Exception:
                        pass
                self.error.emit(f"Something went wrong: {e}")
