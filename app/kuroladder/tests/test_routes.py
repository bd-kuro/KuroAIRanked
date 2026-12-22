"""Every request the two windows send must have a route on the local server, with the same method.

The Dota strip in 2.0.1.4 removed three routes the StarCraft II pages still used (clans, teams, bot friends), and
nothing noticed: the buttons only answered "Unknown request.". This reads the calls out of the pages themselves.

Run:  python -m pytest -q app/kuroladder/tests/test_routes.py
"""
import re
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
SERVER = (APP / "server.py").read_text(encoding="utf-8")
ROUTE = re.compile(r'if name == "(\w+)"')
GETS = set(ROUTE.findall(SERVER[SERVER.index("def api_get"):SERVER.index("def api_post")]))
POSTS = set(ROUTE.findall(SERVER[SERVER.index("def api_post"):SERVER.index("def make_ladder")]))


def web_calls():
    """api("name") is a GET; api("name", body) is a POST."""
    for f in sorted((APP / "web").glob("*.js")):
        src = f.read_text(encoding="utf-8")
        for m in re.finditer(r"""\bapi\(\s*(["'`])(\w+)(\1\s*,)?""", src):
            yield f.name, "POST" if m[3] else "GET", m[2]


def qt_calls():
    for f in sorted((APP / "qt").rglob("*.py")):
        if "tests" in f.parts:
            continue
        src = f.read_text(encoding="utf-8")
        for m in re.finditer(r"""\bapi\.(get|post)\(\s*["'](\w+)["']""", src):
            yield f.name, m[1].upper(), m[2]
        for m in re.finditer(r"""\bself\.(fetch|post)\(\s*["'](\w+)["']""", src):
            yield f.name, "POST" if m[1] == "post" else "GET", m[2]


def missing(calls):
    return sorted({(where, how, name) for where, how, name in calls if name not in (POSTS if how == "POST" else GETS)})


def test_the_scan_sees_the_calls():
    assert len(set(web_calls())) > 40 and len(set(qt_calls())) > 25


def test_every_web_call_has_a_route():
    assert missing(web_calls()) == []


def test_every_qt_call_has_a_route():
    assert missing(qt_calls()) == []
