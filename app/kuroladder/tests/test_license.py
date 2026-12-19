"""Client license gating: fingerprint, persist, lockout messages, no production bypass."""
import json
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(ROOT, "app"))

DATA = tempfile.mkdtemp(prefix="kllic_")
os.environ["KL_DATA"] = DATA
os.environ.pop("KL_LICENSE_KEY", None)

from kuroladder import license as lic  # noqa: E402


class Fake(BaseHTTPRequestHandler):
    state = dict(paid_until=2_000_000_000, revoked=False, device=None, session=None, key="KURO-AAAA-BBBB-CCCC-DDDD")

    def log_message(self, *a):
        pass

    def _read(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n).decode() or "{}") if n else {}

    def _send(self, code, obj):
        raw = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        body = self._read()
        st = Fake.state
        if self.path == "/license/activate":
            if body.get("key") != st["key"]:
                return self._send(403, dict(error="A monthly Ko-fi subscription is required.", code="subscription_required"))
            if st["revoked"]:
                return self._send(403, dict(error="This license has been revoked.", code="revoked"))
            st["device"] = body.get("fingerprint")
            st["session"] = "sess-" + (body.get("fingerprint") or "")[:8]
            return self._send(200, dict(ok=True, key=st["key"], session=st["session"], fingerprint=st["device"], paid_until=st["paid_until"], email="buyer@example.com"))
        if self.path == "/license/claim":
            if body.get("email") != "buyer@example.com":
                return self._send(403, dict(error="No active subscription was found for that email.", code="subscription_required"))
            st["device"] = body.get("fingerprint")
            st["session"] = "sess-claim"
            return self._send(200, dict(ok=True, key=st["key"], session=st["session"], fingerprint=st["device"], paid_until=st["paid_until"], email="buyer@example.com"))
        if self.path == "/license/status":
            if st["revoked"]:
                return self._send(403, dict(error="revoked", code="revoked"))
            if body.get("session") != st["session"] or body.get("fingerprint") != st["device"]:
                return self._send(403, dict(error="device", code="device_limit_reached"))
            return self._send(200, dict(ok=True, paid_until=st["paid_until"], active=True))
        return self._send(404, dict(error="no"))


def main():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    os.environ["KL_ONLINE_URL"] = "http://127.0.0.1:%d" % httpd.server_address[1]
    # SERVICE is read at import; point the module at the fake server
    import kuroladder.online as online
    online.SERVICE = os.environ["KL_ONLINE_URL"]

    fp = lic.fingerprint()
    assert len(fp) == 64, fp
    assert lic.fingerprint() == fp, "fingerprint must be stable"

    missing = lic.check()
    assert missing["ok"] is False and missing["code"] == "subscription_required", missing
    assert "ko-fi.com/xkuroge" in (missing.get("kofi") or lic.KOFI_URL)

    try:
        lic.activate("KURO-WRON-GKEY-XXXX-YYYY")
        raise SystemExit("bad key should fail")
    except lic.LicenseError as e:
        assert e.code == "subscription_required"

    got = lic.activate(Fake.state["key"])
    assert got["ok"] and got["key"] == Fake.state["key"]
    saved = json.load(open(os.path.join(DATA, "license.json"), encoding="utf-8"))
    assert saved["key"] == Fake.state["key"] and saved["session"]
    h = lic.headers()
    assert h["X-Kuro-License"] == Fake.state["key"] and h["X-Kuro-Session"] == saved["session"]

    ok = lic.check()
    assert ok["ok"] is True, ok

    Fake.state["revoked"] = True
    bad = lic.check(force=True)
    assert bad["ok"] is False and bad["code"] == "revoked", bad

    Fake.state["revoked"] = False
    claimed = lic.claim("buyer@example.com")
    assert claimed["ok"] and claimed["email"] == "buyer@example.com"

    # a second device taking the slot invalidates this session
    Fake.state["session"] = "someone-else"
    Fake.state["device"] = "other-device-fingerprint"
    lost = lic.check(force=False)
    # force=False with existing session uses /license/status
    assert lost["ok"] is False and lost["code"] == "device_limit_reached", lost

    view = lic.view()
    assert view["kofi"] == "https://ko-fi.com/xkuroge"
    assert view["ok"] is False

    httpd.shutdown()
    print("test_license: all checks passed")


if __name__ == "__main__":
    main()
