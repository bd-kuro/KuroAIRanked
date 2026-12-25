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

REAL_TIME = time.time
KEY = "KURO-AAAA-BBBB-CCCC-DDDD"


class Service(BaseHTTPRequestHandler):
    raw = None                  # (status, body): answer everything with this
    until = None                # paid_until the service gives (default: a day from now)
    denied = None               # a license code to refuse with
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
        if S.raw:
            return self.send(*S.raw)
        if S.denied:
            return self.send(403, json.dumps(dict(error="No.", code=S.denied)).encode())
        if self.path == "/license/activate":
            S.session = "s%d" % len(S.calls)
        elif body.get("session") != S.session:
            return self.send(403, json.dumps(dict(error="Another device took it.", code="device_limit_reached")).encode())
        self.send(200, json.dumps(dict(ok=True, key=KEY, session=S.session, fingerprint=body["fingerprint"], paid_until=S.until or REAL_TIME() + 86400)).encode())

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
    Service.raw = Service.until = Service.denied = None
    monkeypatch.setattr(lic, "_confirmed", None, raising=False)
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


@pytest.mark.parametrize("raw", [(429, b"<html>Too many requests</html>"), (403, b"<html>Access denied</html>"), (404, b"{}"), (400, b"[1]"),
                                 (403, b'{"error": "nope", "code": "something_else"}'), (200, b"<html>Sign in to the hotel</html>"), (200, b"[]"), (200, b"{}")])
def test_an_answer_that_is_not_a_denial_does_not_lock(service, raw):
    lic.activate(KEY)
    service.raw = raw
    recheck_due()
    assert lic.view()["ok"] is True
    lic.require()
    service.raw = None
    lic.save(dict(key=KEY))                             # nor does it unlock a PC that never had an answer
    service.raw = raw
    assert lic.view()["ok"] is False


@pytest.mark.parametrize("code", lic.LICENSE_CODES)
def test_a_real_denial_locks(service, code):
    lic.activate(KEY)
    service.denied = code
    recheck_due()
    v = lic.view()
    assert v["ok"] is False and v["code"] == code


def test_waking_after_a_renewal_asks_before_it_says_expired(service):
    lic.activate(KEY)
    lic.save(dict(lic.load(), paid_until=time.time() - 5))          # slept past the old date; checked just now by the clock
    n = len(service.calls)
    v = lic.view()
    assert v["ok"] is True and v["paid_until"] > time.time() and len(service.calls) == n + 1


def test_waking_with_no_network_asks_again_soon(service, monkeypatch):
    lic.activate(KEY)
    lic.save(dict(lic.load(), paid_until=time.time() - 5))
    service.down = True
    assert lic.view()["code"] == "subscription_expired"
    service.down = False
    later = time.time() + 31
    monkeypatch.setattr(lic.time, "time", lambda: later)
    assert lic.view()["ok"] is True


def test_offline_ends_at_paid_until_and_turning_the_clock_back_does_not_help(service, monkeypatch):
    lic.activate(KEY)
    service.down = True
    end = lic.load()["paid_until"]
    now = [end - 5]
    monkeypatch.setattr(lic.time, "time", lambda: now[0])
    assert lic.view()["ok"] is True
    now[0] = end + 5
    assert lic.view()["code"] == "subscription_expired"
    now[0] = end - 3600
    assert lic.view()["ok"] is False
    with pytest.raises(lic.LicenseError):
        lic.require()


def test_a_clock_far_ahead_does_not_overrule_the_service(service, monkeypatch):
    ahead = [400 * 86400]
    monkeypatch.setattr(lic.time, "time", lambda: REAL_TIME() + ahead[0])
    service.until = REAL_TIME() + 86400
    lic.activate(KEY)
    assert lic.view()["ok"] is True
    n = len(service.calls)
    assert lic.view()["ok"] is True and len(service.calls) == n, "must not ask on every page"
    ahead[0] += 1000
    assert lic.view()["ok"] is True and len(service.calls) == n + 1
    monkeypatch.setattr(lic, "_confirmed", None)         # the app is started again
    assert lic.view()["ok"] is True
    service.down = True                                  # no service to ask: the clock is all there is
    ahead[0] += 1000
    assert lic.view()["code"] == "subscription_expired"
    service.down, ahead[0] = False, 0                    # the clock is put right
    assert lic.view()["ok"] is True


def test_saving_from_several_threads_at_once(service):
    """The window's requests and the ladder's own sync both save the license: neither may trip over the other's file."""
    lic.activate(KEY)
    bad = []

    def work():
        for _ in range(200):
            try:
                lic.save(lic.load())
                if lic.load().get("key") != KEY:
                    bad.append("read an empty license")
            except Exception as e:
                bad.append(repr(e))
    ts = [threading.Thread(target=work) for _ in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not bad, bad[0]
