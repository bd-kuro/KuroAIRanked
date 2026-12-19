"""Small checks of the local server's own helpers: request cleaning, and one Dota ladder however many pages ask at once."""
import sys, threading
from common import Report, use_app_in_process

use_app_in_process()
from kuroladder import server      # noqa: E402

R = Report("server helpers")


def refused(fn, *a):
    try:
        fn(*a)
    except ValueError as e:
        return str(e)
    return None


for v, want in [(None, 0), ("", 0), ("7", 7), (" 7 ", 7), (7.0, 7), (-3, -3), ("0", 0)]:
    R.ok(server.num(v) == want, "num(%r) should be %r, got %r" % (v, want, server.num(v)))
for v in ["abc", "1.5", "NaN", [], {}, True, float("inf"), float("nan"), 10 ** 30, "9" * 40, "w:1"]:
    msg = refused(server.num, v)
    R.ok(msg in ("That is not a number.", "That number is too big."), "num(%r) should be refused in plain words, got %r" % (v, msg))
R.ok(server.clean(None) == {} and server.clean([1]) == {} and server.clean("x") == {}, "a request body that is not an object should count as empty")
R.ok(server.clean(dict(id="5", name=7, text=None, opts={"a": 1})) == dict(id=5, name="7", text=None, opts={"a": 1}), "clean should turn ids into numbers and numbers into text")
for body in [dict(id=[]), dict(id={}), dict(name=[]), dict(text={}), dict(channel=True), dict(role="x")]:
    R.ok(refused(server.clean, dict(body)) is not None, "clean(%r) should be refused" % body)
R.ok(server.clean(dict(id="first_win"), "title") == dict(id="first_win"), "a title is picked by its name: the title route must take a text id")
R.ok(refused(server.clean, dict(id="first_win"), "show_replay") is not None, "other routes take a number as id")
# every request the window itself makes must get through the cleaning unchanged in meaning
import re
js = open(server.WEB + "/app.js", encoding="utf-8").read()
samples = dict(id=3, role=2, what="say", name="Kuro", start="new", kind="cup", league="3200", mmr=3200, code="ABC123", remove=True, which="logs", where="desktop", online=False, matchup="zvt",
               build="", race="zerg", region="NA", mode="ranked", opts={"mmr": 3000}, clear=True, key="KURO-TEST", email="a@b.c",
               kofi_transaction_id="tx-1", transaction_id="tx-1")
for route, keys in sorted(set(re.findall(r'api\("(\w+)", \{([^}]*)\}', js))):
    body = {}
    for part in [k.strip() for k in keys.split(",") if k.strip()]:
        key = part.split(":")[0].strip()
        if re.fullmatch(r"\w+", key):
            body[key] = "turn_pro" if (route, key) == ("title", "id") else samples.get(key, "x")
    R.ok(refused(server.clean, dict(body), route) is None, "the window's own request %s %s is refused by the cleaning: %s" % (route, body, refused(server.clean, dict(body), route)))
for ch in [None, "", "general", "party", "w:12"]:
    R.ok(refused(server.channel_ok, ch) is None, "channel %r should be allowed" % ch)
for ch in ["w:", "w:abc", "w:-1", "w:1 OR 1=1", "nochannel", "w:" + "9" * 40]:
    R.ok(refused(server.channel_ok, ch) == "Unknown channel.", "channel %r should be refused" % ch)

# many pages ask for the Dota ladder at the same moment (first open): there must be exactly one
gate, got = threading.Barrier(8), []
ths = [threading.Thread(target=lambda: (gate.wait(), got.append(server.dota()))) for _ in range(8)]
[t.start() for t in ths]; [t.join() for t in ths]
R.ok(len({id(x) for x in got}) == 1, "%d Dota ladders were started on one save" % len({id(x) for x in got}))
clocks = [t for t in threading.enumerate() if t.name == "kl-dota-clock"]
R.ok(len(clocks) == 1, "%d Dota ladder clocks are running" % len(clocks))
sys.exit(R.done())
