"""Regression: inactive /api/license is structured data, so the Qt client can open the lockout page."""
import json
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "qa"))

DATA = tempfile.mkdtemp(prefix="kllicapi_")
os.environ["KL_DATA"] = DATA
os.environ.pop("KL_LICENSE_KEY", None)


class Engine(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.startswith("/api/license") or self.path.startswith("/api/state"):
            body = dict(ok=False, code="subscription_required",
                        lockout_reason="A monthly Ko-fi subscription is required to use Kuro's AI Ranked System.",
                        message="A monthly Ko-fi subscription is required to use Kuro's AI Ranked System.",
                        kofi="https://ko-fi.com/xkuroge")
            if self.path.startswith("/api/state"):
                body = dict(player=dict(onboarded=False, race="terran"), license=body)
            raw = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        self.send_response(404)
        self.end_headers()


def parse_like_qt(payload):
    """Same rule as qt/api.py::call(): a nonempty top-level error is an API failure."""
    if isinstance(payload, dict) and payload.get("error"):
        raise AssertionError("inactive license must not use a top-level error field: %r" % payload)
    return payload


def main():
    from kuroladder import license as lic
    lic.check()
    view = lic.view()
    parse_like_qt(view)
    assert view["ok"] is False and view.get("lockout_reason")

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Engine)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % httpd.server_address[1]
    try:
        from kuroladder.qt.api import call, ApiError
        got = call(base, "license")
        assert got["ok"] is False and got.get("lockout_reason"), got
        st = call(base, "state")
        assert st["license"]["ok"] is False
    except ImportError:
        import urllib.request
        got = json.loads(urllib.request.urlopen(base + "/api/license").read().decode())
        parse_like_qt(got)
        assert got["ok"] is False and got.get("lockout_reason")
    httpd.shutdown()
    print("test_license_lockout_api: all checks passed")


if __name__ == "__main__":
    main()
