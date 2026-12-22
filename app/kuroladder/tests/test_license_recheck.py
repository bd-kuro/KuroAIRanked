"""The five-minute license recheck against a stand-in service: an outage must not lock a paying player out, and an
idle PC must not take the license back from the PC in use.

Run:  python -m pytest -q app/kuroladder/tests/test_license_recheck.py
"""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from kuroladder import license as lic
from kuroladder import online

KEY = "KURO-AAAA-BBBB-CCCC-DDDD"


class Service(BaseHTTPRequestHandler):
    down = False                # answer like Cloudflare does when the Worker or D1 is having trouble
    session = ""
    calls = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        S = Service
        S.calls.append(self.path)
        if S.down:
            return self.send(502, b"<html>Bad gateway</html>")
        if self.path == "/license/activate":
            S.session = "s%d" % len(S.calls)
        elif body.get("session") != S.session:
            return self.send(403, json.dumps(dict(error="Another device took it.", code="device_limit_reached")).encode())
        self.send(200, json.dumps(dict(ok=True, key=KEY, session=S.session, fingerprint=body["fingerprint"], paid_until=time.time() + 86400)).encode())

    def send(self, code, raw):
        self.send_response(code)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.setenv("KL_DATA", str(tmp_path))
    monkeypatch.delenv("KL_LICENSE_KEY", raising=False)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Service)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    monkeypatch.setattr(online, "SERVICE", "http://127.0.0.1:%d" % httpd.server_address[1])
    monkeypatch.setattr(lic, "license_path", lambda: str(tmp_path / "license.json"))
    Service.down, Service.session, Service.calls = False, "", []
    yield Service
    httpd.shutdown()
    httpd.server_close()


def recheck_due():
    lic.save(dict(lic.load(), checked=time.time() - 1000))


def test_a_service_error_does_not_lock_out_a_paid_player(service):
    lic.activate(KEY)
    service.down = True
    recheck_due()
    assert lic.view()["ok"] is True
    lic.require()


def test_no_connection_does_not_lock_out_a_paid_player(service, monkeypatch):
    lic.activate(KEY)
    monkeypatch.setattr(online, "SERVICE", "http://127.0.0.1:9")
    recheck_due()
    assert lic.view()["ok"] is True


def test_an_outage_never_unlocks_anything(service):
    service.down = True
    lic.save(dict(ok=False, code="revoked", key=KEY, session="old", fingerprint=lic.fingerprint(), paid_until=time.time() + 86400, checked=0))
    v = lic.view()
    assert v["ok"] is False and v["code"] == "revoked"
    lic.save(dict(ok=True, key=KEY, session="old", fingerprint=lic.fingerprint(), paid_until=time.time() - 5, checked=0))
    v = lic.view()
    assert v["ok"] is False and v["code"] == "subscription_expired"


def test_the_recheck_does_not_steal_the_license_back(service):
    lic.activate(KEY)
    service.session = "the-laptop"                      # activated on a second PC
    recheck_due()
    v = lic.view()
    assert service.session == "the-laptop" and v["ok"] is False and v["code"] == "device_limit_reached"
    recheck_due()
    lic.view()
    assert service.session == "the-laptop"
    lic.activate(KEY)                                   # only pressing Activate takes it back
    assert lic.view()["ok"] is True


def test_a_renewal_unlocks_without_typing_the_key_again(service):
    lic.activate(KEY)
    lic.save(dict(lic.load(), paid_until=time.time() - 5))
    lic.require()                                       # the service says it is paid again
    assert lic.view()["ok"] is True
