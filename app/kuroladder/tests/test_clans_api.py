"""POST /api/sc2_clans: creating a clan through the local app server, and refusing bad input.

Run:  python -m pytest -q app/kuroladder/tests/test_clans_api.py
      python app/kuroladder/tests/test_clans_api.py
"""
import json
import os
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
os.environ["KL_DATA"] = tempfile.mkdtemp(prefix="klclansapi_")
os.environ["KL_ROOT"] = tempfile.mkdtemp(prefix="klclansroot_")
os.environ["KL_NO_WORLD"] = "1"
os.environ["KL_NO_DISCORD"] = "1"
os.environ["KL_LICENSE_KEY"] = "KURO-TEST-TEST-TEST-TEST"

from kuroladder import server as S  # noqa: E402
from kuroladder.game import Ladder  # noqa: E402


def _http(base, ep, body=None):
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        base + "api/" + ep,
        data=data,
        method="GET" if body is None else "POST",
        headers={"Content-Type": "application/json", "Host": "127.0.0.1"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            parsed = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            parsed = {"error": raw}
        return e.code, parsed


def _serve():
    S.LADDER = Ladder(os.path.join(tempfile.mkdtemp(), "ladder.db"))
    S.LADDER.onboard("Tester", "gold", "zerg", "NA")
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), S.Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    host, port = httpd.server_address
    return httpd, "http://%s:%d/" % (host, port)


def test_create_clan_post_valid_and_invalid():
    httpd, base = _serve()
    try:
        status, listed = _http(base, "sc2_clans")
        assert status == 200 and listed.get("ok") is True and listed.get("can_act") is True
        assert listed.get("mine", {}).get("clan") in (None, {})
        taken = listed["clans"][0]

        status, short = _http(base, "sc2_clans", dict(what="create", name="ab", tag="NS"))
        assert status == 400 and "at least 3" in (short.get("error") or ""), short
        assert "Unknown request" not in (short.get("error") or "")

        status, bad_tag = _http(base, "sc2_clans", dict(what="create", name="Night Shift", tag="N"))
        assert status == 400 and "tag" in (bad_tag.get("error") or "").lower(), bad_tag

        status, taken_name = _http(base, "sc2_clans", dict(what="create", name=taken["name"], tag="NS"))
        assert status == 400 and "name" in (taken_name.get("error") or "").lower(), taken_name

        status, bad_what = _http(base, "sc2_clans", dict(what=["create"], name="Night Shift", tag="NS"))
        assert status == 400 and bad_what.get("error"), bad_what

        status, bad_who = _http(base, "sc2_clans", dict(what="kick", who={"a": 1}))
        assert status == 400 and bad_who.get("error"), bad_who

        status, unknown = _http(base, "sc2_clans", dict(what="nope"))
        assert status == 400 and "Unknown clan action" in (unknown.get("error") or ""), unknown

        status, created = _http(base, "sc2_clans", dict(what="create", name="Night Shift", tag="NS", about="Day jobs, night queues."))
        assert status == 200, created
        assert "Unknown request" not in json.dumps(created)
        clan_id = (created.get("did") or {}).get("clan")
        assert isinstance(clan_id, int) and clan_id > 0, created

        status, mine = _http(base, "sc2_clans")
        assert status == 200 and mine["mine"]["clan"]["tag"] == "NS" and mine["mine"]["clan"]["name"] == "Night Shift"

        status, detail = _http(base, "sc2_clan?id=%d" % clan_id)
        assert status == 200 and detail["clan"]["name"] == "Night Shift" and detail["clan"]["mine"] is True

        status, again = _http(base, "sc2_clans", dict(what="create", name="Second Clan", tag="SC"))
        assert status == 400 and "Leave your clan" in (again.get("error") or ""), again
    finally:
        httpd.shutdown()
        httpd.server_close()


if __name__ == "__main__":
    test_create_clan_post_valid_and_invalid()
    print("clans api: all checks passed")
