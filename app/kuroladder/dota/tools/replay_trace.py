"""Read the KuroLadder bot trace back out of a Dota 2 replay (test games only).

The bots can leave a trace two ways (knobs in the lineup file):
  trace = 1       all-chat lines ("KL1 ...", "KLR ...", "KLH ...") - the replay parser shows no bot chat, so
                  this tool also looks for the BotChat and SayText2 user messages that bot chat may travel in;
  trace_ping = 1  each event as a danger ping off the west edge of the map, which every replay keeps with the
                  pinging player and the exact spot (x = -8200 + 50 x kind, y = -8200 + 25 x value).

usage: python3 -I replay_trace.py REPLAY.dem [--all-pings] [--json]
Needs gem-dota (pip). A .dem.zst / zstd-compressed replay is decompressed to a temp file first.

Verified on test game M1 (script 1.6): bots' trace pings are in the replay as LocationPing messages, and bot all-chat
travels as DOTA_UM_BotChat (which gem's own chat list ignores; this tool reads it). The engine keeps one ping per
player per second, so from the script after 1.6 each bot queues its trace pings and sends one every 1.1 s
(knob trace_ping_gap): a ping's tick can be a second or two after the event it reports (the chat line has the
event's own tick). Events of one bot keep their order.
"""
import json
import os
import sys
import tempfile

# Must match M.PING in overlay/bots/kuro/skill.lua.
KINDS = {1: "rosh_call", 2: "rosh_start", 3: "rosh_end", 4: "rosh_lapsed", 5: "hg_go", 6: "hg_no", 7: "hg_out",
         8: "close_lane", 9: "end_target", 10: "group", 11: "lh10", 12: "lh20", 13: "lh30", 14: "farm_walk", 15: "plan"}
LANES = {1: "top", 2: "mid", 3: "bot"}
X0, Y0, DX, DY = -8200, -8200, 50, 25


# The engine's own events (bots/kl/util.lua U.code): kinds 16..24 share the columns of kinds 1..9 and sit half a row
# higher (y = -8200 + 25 x value + 12), so they stay off the map and the older kinds decode as before.
ENGINE_KINDS = {16: "kl_lh_seen", 17: "kl_lh_tried", 18: "kl_lh_miss", 19: "kl_deny_chances", 20: "kl_denies", 21: "kl_fights_joined",
                22: "kl_fights_won", 23: "kl_intent", 24: "kl_engine_error"}
ENGINE_DY = 12


def decode(x, y):
    """(kind name, value) for a trace ping, or None for an ordinary ping."""
    col = int(round((x - X0) / float(DX)))
    row = int(round((y - Y0 - ENGINE_DY) / float(DY)))
    if 1 <= col <= 9 and 0 <= row <= 599 and abs((x - X0) - col * DX) <= 2 and abs((y - Y0 - ENGINE_DY) - row * DY) <= 2:
        return ENGINE_KINDS[col + 15], row
    if x > X0 + DX * 15 + DX / 2 or x < X0 + DX / 2:
        return None
    kind = int(round((x - X0) / float(DX)))
    value = int(round((y - Y0) / float(DY)))
    if kind not in KINDS or not 0 <= value <= 599 or abs((x - X0) - kind * DX) > 2 or abs((y - Y0) - value * DY) > 2:
        return None
    return KINDS[kind], value


def explain(kind, value):
    """A readable line for one decoded event."""
    if kind == "rosh_call":
        return "Roshan called, alive %dv%d%s" % (value % 100 // 10, value % 10, " (misread)" if value >= 100 else "")
    if kind == "rosh_start":
        return "Roshan latch: %d hitting, alive %dv%d" % (value // 100, value % 100 // 10, value % 10)
    if kind == "rosh_end":
        return "Roshan latch ended after %d s" % value
    if kind == "rosh_lapsed":
        return "Roshan call lapsed (%d in a row)" % value
    if kind in ("hg_go", "hg_no"):
        return "high ground %s: lead %d, lasts %d s" % ("allowed" if kind == "hg_go" else "refused", value // 100, value % 100)
    if kind == "hg_out":
        return "high ground left: nothing taken after %d s" % value
    if kind == "close_lane":
        return "close-out lane %s, lead %d" % (LANES.get(value // 100, "?"), value % 100)
    if kind == "end_target":
        return "end: %s, %d of theirs dead" % ("ancient" if value >= 100 else "base tower", value % 100)
    if kind == "group":
        return "group up %s" % LANES.get(value, "?")
    if kind in ("lh10", "lh20", "lh30"):
        return "last hits at %s:00: %d" % (kind[2:], value)
    if kind == "plan" and value >= 110:
        goal = {11: "tower", 12: "highground", 13: "roshan", 14: "defend", 15: "farm"}.get(value // 10, "?")
        return "team objective: %s%s" % (goal, (" " + LANES.get(value % 10, "?")) if value % 10 else "")
    if kind == "plan":
        goal = {1: "roshan", 2: "push", 3: "tempo", 4: "siege", 5: "gank", 6: "smoke", 7: "defend"}.get(value // 10, "?")
        return "team plan: %s%s" % (goal, (" " + LANES.get(value % 10, "?")) if value % 10 else "")
    if kind == "farm_walk":
        return "share of farm-loop time walking or waiting: %d%%" % value
    return "%s %d" % (kind, value)


def _open(path):
    with open(path, "rb") as f:
        head = f.read(8)
    if head.startswith(b"PBDEMS2"):
        return path, None
    import zstandard
    fd, tmp = tempfile.mkstemp(suffix=".dem")
    with open(path, "rb") as f, os.fdopen(fd, "wb") as o:
        zstandard.ZstdDecompressor().copy_stream(f, o)
    return tmp, tmp


def handle(out, tick, type_id, payload, all_pings=False):
    """Take one user message into `out` (pings, botchat, chat, say, counts). Messages of other types are ignored."""
    from gem.proto import dota_usermessages_pb2 as u
    from gem.proto import usermessages_pb2 as um
    try:
        if type_id == u.DOTA_UM_LocationPing:
            m = u.CDOTAUserMsg_LocationPing()
            m.ParseFromString(payload)
            lp = m.location_ping
            d = decode(lp.x, lp.y)
            if d is not None or all_pings:
                out["pings"].append(dict(tick=tick, player=m.player_id, x=lp.x, y=lp.y, kind=d[0] if d else None,
                                         value=d[1] if d else None))
            out["counts"]["LocationPing"] = out["counts"].get("LocationPing", 0) + 1
        elif type_id == u.DOTA_UM_BotChat:
            # CDOTAUserMsg_BotChat: player_id, message, target, team_only (there is no `format` field: reading it
            # dropped every bot chat line into `errors` until script 1.6's first replay showed it)
            m = u.CDOTAUserMsg_BotChat()
            m.ParseFromString(payload)
            out["botchat"].append(dict(tick=tick, player=m.player_id, message=m.message, target=m.target,
                                       team_only=m.team_only))
        elif type_id == u.DOTA_UM_ChatMessage:
            m = u.CDOTAUserMsg_ChatMessage()
            m.ParseFromString(payload)
            out["chat"].append(dict(tick=tick, player=m.source_player_id, message=m.message_text))
        elif type_id == um.UM_SayText2:
            m = um.CUserMessageSayText2()
            m.ParseFromString(payload)
            out["say"].append(dict(tick=tick, text=" ".join(x for x in (m.param1, m.param2, m.messagename) if x)))
    except Exception as e:            # one bad message must not lose the rest
        out["counts"]["errors"] = out["counts"].get("errors", 0) + 1
        out["counts"]["last_error"] = repr(e)


def new_out():
    return dict(pings=[], botchat=[], say=[], chat=[], counts={})


def read(path, all_pings=False):
    """Parse a replay. Returns dict(pings=[...], botchat=[...], say=[...], chat=[...], counts={...})."""
    import gem.parser as P
    real, tmp = _open(path)
    out = new_out()
    cls = P.ReplayParser
    old = cls._dispatch_inner

    def hook(self, type_id, payload):
        handle(out, self.tick, type_id, payload, all_pings)
        return old(self, type_id, payload)

    cls._dispatch_inner = hook
    try:
        p = cls(real)
        p.parse()
    finally:
        cls._dispatch_inner = old
        if tmp:
            os.remove(tmp)
    return out


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    res = read(argv[1], all_pings="--all-pings" in argv)
    if "--json" in argv:
        print(json.dumps(res))
        return 0
    print("trace pings: %d (of %d pings in the replay); bot chat messages: %d; chat messages: %d; say: %d"
          % (sum(1 for p in res["pings"] if p["kind"]), res["counts"].get("LocationPing", 0), len(res["botchat"]),
             len(res["chat"]), len(res["say"])))
    for p in res["pings"]:
        if p["kind"]:
            print("tick %7d  player %d  %s" % (p["tick"], p["player"], explain(p["kind"], p["value"])))
    for c in res["botchat"]:
        print("tick %7d  player %d  BOTCHAT %s" % (c["tick"], c["player"], c["message"]))
    for c in res["chat"]:
        print("tick %7d  player %d  CHAT %s" % (c["tick"], c["player"], c["message"]))
    for c in res["say"]:
        print("tick %7d  SAY %s" % (c["tick"], c["text"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
