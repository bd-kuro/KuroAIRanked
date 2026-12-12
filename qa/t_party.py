"""Dota parties end to end, through the same calls the pages make (social_do / find_match / launch / poll):
friends, invites, party chat, finding a match as a party of 2 to 5, results for everyone, leaving, restarts,
cups and team matches while in a party."""
import json, os, sys, tempfile, time
from common import Report, use_app_in_process, fake_dota_root, play_dota

use_app_in_process()
from kuroladder.dota import ladder as L, social as dsocial          # noqa: E402
from kuroladder import social as base                                # noqa: E402

R = Report("dota parties")
tmp = tempfile.mkdtemp(prefix="klqa_party_")
root = fake_dota_root(tmp)
path = os.path.join(tmp, "dota.db")


def open_ladder():
    D = L.DotaLadder(path)
    D._ticker = None
    return D


def raises(fn, *a, **k):
    try:
        fn(*a, **k)
    except ValueError as e:
        return str(e)
    return None


D = open_ladder()
now = time.time()
with D.lock:
    D.set_kv("dota_path", root); D.set_kv("ladder_start", now - 86400); D.set_kv("sim_time", now - 86400)
D.tick(now)
D.onboard("Kuro", "some"); D.set_role(2)
S = D.social
hour = int(time.time() // 3600)
will_join = lambda b: (b["id"] * 13) % 10 < 9 and all((b["id"] * 7 + h) % 12 for h in (hour, hour + 1))
on = [b for b in S._online() if b["id"] not in D.sim.busy and will_join(b)]
busy = [b for b in S._online() if b["id"] in D.sim.busy and will_join(b)]
off = [b for b in D.sim.bots.values() if b["id"] not in D.sim.sessions and will_join(b)]
R.ok(len(on) >= 8 and busy and off, "not enough bots online to test with (%d online, %d in games)" % (len(on), len(busy)))
same_role = [b for b in on if b["role"] == 2][:1]            # someone who plays my role
pals = same_role + [b for b in on if b not in same_role][:5]
for b in pals + busy[:1] + off[:1]:
    D.social_do("request", id=b["id"])
v = D.social_view()
R.ok(len(v["outgoing"]) == len(pals) + 2 and not v["friends"], "friend requests should wait for an answer first")
R.ok("only whisper friends" in (raises(D.social_do, "say", channel="w:%d" % pals[0]["id"], text="hi") or ""), "whispering someone who is not a friend yet should be refused")
R.ok("only invite friends" in (raises(D.social_do, "invite", id=pals[0]["id"]) or ""), "inviting someone who is not a friend yet should be refused")
D.db.execute("UPDATE friends SET ts=ts-500"); S.tick()
v = D.social_view()
R.ok(len(v["friends"]) == len(pals) + 2, "all requests should be accepted by now, got %d" % len(v["friends"]))
R.ok({f["state"] for f in v["friends"]} == {"online", "game", "offline"}, "friends list should show online, in a game and offline: %s" % {f["state"] for f in v["friends"]})

# ---- friend requests that come to you: accept one, decline one
strangers = [b for b in D.sim.bots.values() if b["id"] not in {f["id"] for f in v["friends"]}][:3]
for b in strangers:
    S.incoming(b, "gg, add me")
inc = D.social_view()["incoming"]
R.ok({f["id"] for f in inc} == {b["id"] for b in strangers} and D.social_view()["unread"] >= 3, "incoming friend requests should be listed and counted")
D.social_do("accept", id=strangers[0]["id"]); D.social_do("decline", id=strangers[1]["id"]); D.social_do("request", id=strangers[2]["id"])
v2 = D.social_view()
R.ok({strangers[0]["id"], strangers[2]["id"]} <= {f["id"] for f in v2["friends"]}, "Accept (or adding them back) should make a friend")
R.ok(strangers[1]["id"] not in {f["id"] for f in v2["friends"] + v2["incoming"] + v2["outgoing"]}, "Decline should drop the request")
R.ok(not v2["incoming"], "no requests should be left waiting")
D.social_do("accept", id=999999); D.social_do("decline", id=999999)          # answering a request that is not there is harmless
R.ok("not found" in (raises(D.social_do, "request", id=999999) or ""), "adding someone who does not exist should say so")
for b in strangers[:1] + strangers[2:]:
    D.social_do("remove", id=b["id"])
# ---- invites
R.ok("offline" in (raises(D.social_do, "invite", id=off[0]["id"]) or ""), "inviting an offline friend should say they are offline")
D.social_do("invite", id=busy[0]["id"])
R.ok(busy[0]["id"] not in S.party, "a friend who is in a game must not join the party")
msgs = D.social_view("w:%d" % busy[0]["id"])["messages"]
R.ok(msgs and "min" in msgs[-1]["text"], "a friend in a game should answer with how long they have left")
R.ok("not in a party" in (raises(D.social_do, "say", channel="party", text="hello?") or ""), "party chat with no party should be refused")

for size in (1, 2, 3, 4):                       # a party of 2, 3, 4 and 5 counting you
    D.social_do("leave")
    for b in pals[:size]:
        D.social_do("invite", id=b["id"])
    R.ok(S.party == [b["id"] for b in pals[:size]], "party of %d friends did not form: %s" % (size, S.party))
    fv = D.social_view()
    R.ok([p["id"] for p in fv["party"]] == S.party and all(f["state"] == "party" for f in fv["friends"] if f["id"] in S.party), "friends page should show who is in the party")
    R.ok(D.view()["social"]["party_names"] == [b["name"] for b in pals[:size]], "play page should be told who is in the party")
    before = {b["id"]: (b["wins"], b["losses"], b["mmr"]) for b in pals[:size]}
    me_before = dict(D.player())
    D.dismiss(); D.find_match(); c = D.current
    team = {b["id"]: b for b in c["team"]}
    R.ok(set(S.party) <= set(team), "party of %d: not every party member is on the team" % (size + 1))
    R.ok(sorted([b["role"] for b in c["team"]] + [c["my_role"]]) == [1, 2, 3, 4, 5], "party of %d: roles on the team are not 1 to 5 once each: %s" % (size + 1, [b["role"] for b in c["team"]]))
    R.ok(len({b["hero"] for b in c["team"] + c["enemy"]}) == 9, "party of %d: a hero was picked twice" % (size + 1))
    R.ok(not set(team) & {b["id"] for b in c["enemy"]}, "someone is on both teams")
    R.ok([b["id"] for b in D.current_view()["team"] if b["party"]] and {b["id"] for b in D.current_view()["team"] if b["party"]} == set(S.party), "the lineup should mark party members")
    R.ok("already set" in (raises(D.social_do, "invite", id=pals[5]["id"]) or ""), "inviting while a match is found should be refused with a reason")
    exp_avg = (me_before["mmr"] + sum(b["mmr"] for b in pals[:size])) / (1 + size)
    R.ok(abs(c["avg_enemy"] - exp_avg) < 450, "party of %d: opponents (%.0f) are far from the party average (%.0f)" % (size + 1, c["avg_enemy"], exp_avg))
    win = size % 2 == 1
    m = play_dota(D, root, win, find=False)
    R.ok(m["outcome"] == ("win" if win else "loss"), "party game result was not recorded")
    me = D.player()
    R.ok((me["mmr"] > me_before["mmr"]) == win and me["games"] == me_before["games"] + 1, "your MMR did not move with the party game")
    for b in pals[:size]:
        w, l, mmr = before[b["id"]]
        R.ok((b["wins"], b["losses"]) == (w + win, l + (not win)), "%s's record did not move with the party game" % b["name"])
        R.ok((b["mmr"] > mmr) == win and b["mmr"] != mmr, "%s's MMR did not move with the party game (%s -> %s)" % (b["name"], mmr, b["mmr"]))
        R.ok(b["recent"][0][1] == int(win), "%s's last game is not the party game" % b["name"])
    R.ok(S.party == [b["id"] for b in pals[:size]], "the party should stay together after a game")
    R.ok(not [f for f in D.social_view()["incoming"] if f["id"] in S.party], "a party member sent a friend request")

# ---- full party, chat, kick, remove
R.ok("full" in (raises(D.social_do, "invite", id=pals[4]["id"]) or ""), "a fifth friend should be told the party is full")
D.dismiss()
# nobody in two games at once: the ladder moves on while a party match is open (a long game), and while idle in the party
D.find_match(); c = D.current
party4 = list(S.party)
for step in range(1, 9):
    D.tick(time.time() + step * 900)                # two hours, a step at a time, as the app's own clock does
live = {i for g in D.sim.live for i in g["r"] + g["d"]}
R.ok(not live & ({b["id"] for b in c["team"] + c["enemy"]}), "a bot in your game was put in a ladder game at the same time")
R.ok(S.party == party4, "party members left in the middle of your game (a game longer than an hour): %s" % S.party)
m = play_dota(D, root, True, find=False)
R.ok(all(D.sim.bots[i]["recent"][0][1] == 1 for i in party4), "the long party game was not recorded for the party")
D.dismiss()
D.set_kv("party_touch", time.time() + 8 * 900)     # (the game ended just now on the test's fast clock)
D.tick(time.time() + 8 * 900 + 1800)
live = {i for g in D.sim.live for i in g["r"] + g["d"]}
R.ok(S.party == party4 and not live & set(S.party), "a party member was put in a ladder game while waiting in your party")
R.ok(all(S.state_of(i) == "party" and i in D.sim.sessions for i in S.party), "party members should stay online while in your party")
D.social_do("say", channel="party", text="gg, one more?")
for q in S.queue:
    q[0] = 0
pm = D.social_view("party")["messages"]
R.ok(any(x["sender"] == 0 for x in pm) and pm[-1]["sender"] in S.party, "party chat: a party member should answer")
kicked = pals[0]["id"]
D.social_do("kick", id=kicked)
R.ok(kicked not in S.party and kicked in D.sim.ready, "a removed party member should go back to queueing for their own games")
R.ok(S.state_of(kicked) == "online", "a removed party member should show as online")
gone = pals[1]["id"]
D.social_do("remove", id=gone)
R.ok(gone not in S.party and gone not in [f["id"] for f in D.social_view()["friends"]], "removing a friend should also take them out of the party")
json.dumps(D.social_view("party")); json.dumps(D.view())

# ---- the app is closed and opened again
left = list(S.party)
D.sim.save(); D.db.close()
D = open_ladder(); S = D.social
R.ok(S.party == left, "the party should still be there right after a restart: %s" % S.party)
saved = D.sim.bots[left[0]]
R.ok(saved["wins"] + saved["losses"] >= 1 and saved["recent"], "a party member's result was not saved to disk")
D.set_kv("party_touch", time.time() - 3 * 3600); D.db.close()
D = open_ladder(); S = D.social
R.ok(S.party == [] and D.kv("party") == [], "after hours away the party should have broken up, still has %s" % S.party)
R.ok(any(x["sender"] in left for x in D.social_view("party")["messages"][-len(left):]), "party chat should show them leaving")
R.ok(all(S.state_of(i) != "party" for i in left), "nobody should show as in your party after it broke up")

# ---- cups and team matches with a party
with D.lock:
    D.set_kv("dota_path", root)
for b in pals[2:4]:
    R.ok(b["id"] not in D.sim.busy and b["id"] in D.sim.ready, "%s should be back in the queue for their own games after the party broke up" % b["name"])
    D.social_do("invite", id=b["id"])
R.ok(len(S.party) == 2, "could not rebuild a party of 3 for the cup: %s" % S.party)
D.cups.enter()
cup = D.cups.current()
R.ok(set(S.party) <= set(cup["teams"][0]["bots"]) and len(cup["teams"][0]["bots"]) == 4, "the cup team should be you, your party and ladder players")
msg = raises(D.find_match) or ""
R.ok("cup" in msg.lower(), "queueing for a ladder game while in a cup should be refused with a reason, got: %r" % msg)
mmr0 = D.player()["mmr"]
D.cups.play()
R.ok(set(S.party) <= {b["id"] for b in D.current["team"]}, "cup game: the party is not on the team")
m = play_dota(D, root, False, find=False)
R.ok(D.player()["mmr"] == mmr0 and m["delta"] == 0, "a cup game moved your MMR")
R.ok(D.cups.current()["done"], "losing a cup game should end your cup")
D.cups.leave(); D.dismiss()
m = play_dota(D, root, True)
R.ok(m["outcome"] == "win" and D.player()["mmr"] > mmr0, "after the cup, a normal party game should count again")
T = D.teams
tv = T.view()
joined = False
for t in tv["open"]:
    if raises(T.join, t["id"]) is None:
        joined = True
        break
if joined:
    D.dismiss()
    mine = T.mine(); seat_role = mine["seat"] + 1
    D.set_role(seat_role)
    mmr1 = D.player()["mmr"]
    err = raises(T.play)
    R.ok(err is None, "team queue with a party should work, got: %s" % err)
    if err is None:
        R.ok(D.current["tmatch"] and len(D.current["team"]) == 4, "team match lineup is wrong")
        m = play_dota(D, root, True, find=False)
        R.ok(D.player()["mmr"] == mmr1, "a team match moved your ladder MMR")
        R.ok(len(S.party) == 2, "a team match should not break up your party")
else:
    R.ok(False, "no open team could be joined; team match with a party not exercised")

# ---- friend requests after games never touch people you already know
D.dismiss()
known = {r["bot_id"]: r["state"] for r in D.db.execute("SELECT bot_id, state FROM friends").fetchall()}
for i in range(200):
    S.after_match(list(S.party) + [pals[4]["id"]], [off[0]["id"], busy[0]["id"]] + [b["id"] for b in on[10:13]], True, dict(k=20, d=1, a=10), "Axe")
now_states = {r["bot_id"]: r["state"] for r in D.db.execute("SELECT bot_id, state FROM friends").fetchall()}
R.ok(all(now_states.get(i) == st for i, st in known.items()), "a friend's state was changed by an after-game request")
R.ok(any(st == "incoming" for i, st in now_states.items() if i not in known), "nobody from 200 good wins sent a friend request")
S.queue.clear()
D.social_do("leave")
R.ok(S.party == [] and D.view()["social"]["party"] == 0, "Disband should empty the party")
json.dumps(D.social_view("general")); json.dumps(D.cups.view()); json.dumps(D.teams.view())
if D.gsi:
    D.gsi.stop()
sys.exit(R.done())
