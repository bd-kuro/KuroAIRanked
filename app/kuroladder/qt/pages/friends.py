"""StarCraft II Friends: real friends (the old pageFriends).

Private ladder: friends by StarCraft II name, their MMR as you told it, friend games picked up from the replay folder.
Shared ladder: friends by friend code (net_friends / net_friend), ranked friend games reported by both apps."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QIntValidator
from PySide6.QtWidgets import QApplication, QHBoxLayout, QWidget

from .. import widgets as W
from ..shell import Page
from ..theme import C
from . import page
from .social_kit import Rows, ask, ask_text, b, banner, esc, rich, FeedItem

LEAGUE_OPTS = [("unsure", "About my level"), ("bronze", "Bronze"), ("silver", "Silver"), ("gold", "Gold"),
               ("platinum", "Platinum"), ("diamond", "Diamond"), ("masters", "Masters+")]


def match_table(page, games):
    """matchRow: result, races and opponent, map, length, rating change, when. A row opens the match."""
    t = W.Table([("Result", ""), ("Opponent", "", 1), ("Map", ""), ("Length", ""), ("", "r"), ("When", "r")])
    t.horizontalHeader().hide()
    for m in games:
        o = m.get("outcome") or ""
        res = W.color_span("WIN", C["win"], True) if o == "win" else W.color_span("LOSS", C["loss"], True) if o == "loss" else \
            W.color_span(o.upper(), C["mute"], True)
        vs = QWidget()
        r = QHBoxLayout(vs)
        r.setContentsMargins(0, 0, 0, 0)
        r.setSpacing(6)
        r.addWidget(W.race_chip(m.get("my_race")))
        r.addWidget(W.label("vs", dim=True, wrap=False))
        r.addWidget(W.race_chip(m.get("opp_race")))
        r.addWidget(rich(b(m.get("opp_name")), wrap=False))
        d = m.get("delta")
        if m.get("kind") == "friend":
            if m.get("placement"):
                dt = W.color_span("placement, friend", C["mute"])
            elif d:
                dt = W.color_span(W.signed(d), C["win"] if d >= 0 else C["loss"]) + " " + W.color_span("friend", C["mute"])
            else:
                dt = W.color_span("friend, not rated", C["mute"])
        elif m.get("kind") == "ranked" and o in ("win", "loss"):
            dt = W.color_span("placement", C["mute"]) if m.get("placement") else W.color_span(W.signed(d), C["win"] if (d or 0) >= 0 else C["loss"])
        else:
            k = m.get("kind")
            dt = W.color_span("tournament" if k == "event" else "Legend League" if k == "legend" else k, C["mute"])
        t.add([res, vs, (m.get("map_name"), "mute"), (W.fmt_dur(m.get("duration")), "mute"), dt, (W.ago(m.get("ts")), "dim")],
              on_click=lambda mid=m.get("id"): page.go(f"match/{mid}"), rich={0, 4})
    return t


def friend_line(page, f, extra=None):
    """friendLine: a shared-ladder friend: online dot, race, name, league and MMR, what they are doing."""
    st = f.get("state")
    what = (f"in a game vs {f.get('opp') or '?'}" + (f" on {f['map']}" if f.get("map") else "")) if st == "playing" else \
        "match found" if st == "found" else "online" if f.get("online") else "offline"
    w = QWidget()
    r = QHBoxLayout(w)
    r.setContentsMargins(0, 0, 0, 0)
    r.setSpacing(7)
    r.addWidget(W.dot("game" if st == "playing" else "on" if f.get("online") else ""))
    r.addWidget(W.race_chip(f.get("race")))
    lg = W.color_span(f"{f.get('league_name')} · {f.get('mmr')}" if f.get("ranked") else "Unranked", W.league_color(f.get("league")))
    r.addWidget(rich(b(f.get("name")) + " " + lg, wrap=False))
    r.addStretch(1)
    t = W.label(what, wrap=False)
    t.setStyleSheet(f"color:{C['dim']}; font-size:12.5px;")
    r.addWidget(t)
    if extra is not None:
        r.addWidget(extra)
    item = FeedItem(w, "", page)
    item.setCursor(Qt.PointingHandCursor)
    item.mouseReleaseEvent = lambda e, fid=f.get("id"): page.go(f"profile/{fid}")
    return item


@page("friends")
class FriendsPage(Page):
    def load(self):
        self.busy()
        sh = self.state.get("shared") or {}
        if sh.get("on") and sh.get("registered"):
            self.fetch_many([("friends", None)], ok=lambda r: self.fetch("net_friends", None, ok=lambda nf: self.render(r[0], nf),
                                                                        fail=lambda e: self.render(r[0], dict(friends=[], code=None))))
        else:
            self.fetch("friends", None, ok=lambda d: self.render(d, None))

    # -------------------------------------------------- shared ladder
    def shared_box(self, nf):
        cols = W.Columns((1, 1))
        fr = nf.get("friends") or []
        p = W.Panel()
        p.add(W.hbox(W.h2("Shared ladder friends"), None, W.label(f"{len([f for f in fr if f.get('online')])} online", muted=True, small=True, wrap=False)))
        if fr:
            for i, f in enumerate(fr):
                rm = W.Button("Remove", kind="ghost")
                rm.setFont(W.font(12, 700))
                rm.clicked.connect(lambda *_, code=f.get("code"): self.unfriend(code))
                p.add(friend_line(self, f, rm))
        else:
            p.add(W.empty("No friends added yet."))
        cols.cols[0].addWidget(p)
        q = W.Panel("Add by friend code")
        code = W.label(nf.get("code") or "", display=True, size=20, color="violet2", wrap=False, selectable=True)
        code.setStyleSheet(f"color:{C['violet2']}; letter-spacing:3px;")
        cp = W.Button("Copy", lambda: self.copy_code(nf.get("code")), kind="ghost")
        q.add(W.hbox(W.label("Your code:", muted=True, small=True, wrap=False), code, cp, None, spacing=8))
        self.ncode = W.line_edit("e.g. 7KQ2MX", max_len=8, width=170)
        self.ncode.textEdited.connect(lambda t: self.ncode.setText(t.upper()))
        self.ncode.returnPressed.connect(self.add_code)
        q.add(W.field("A friend's code", self.ncode))
        self.nadd = W.Button("Add friend", self.add_code, kind="red")
        q.add(W.hbox(self.nadd, None))
        q.add(W.label("You are both on the same ladder against the same bots. Adding a code makes you friends both ways: you each see "
                      "the other's rank, whether they are online, who they are playing, and their profile and match history.", muted=True, small=True))
        cols.cols[1].addWidget(q)
        return cols.finish()

    def copy_code(self, code):
        QApplication.clipboard().setText(code or "")
        self.toast("Code copied.")

    def add_code(self):
        self.nadd.setEnabled(False)

        def done(_=None):
            self.win.refresh_state(then=self.load)
        self.post("net_friend", dict(code=self.ncode.text()), ok=lambda r: (self.toast("Friend added."), done()),
                  fail=lambda e: (self.toast(e), done()))

    def unfriend(self, code):
        if not ask(self, "Remove this friend? You are removed from each other's lists."):
            return

        def done(_=None):
            self.win.refresh_state(then=self.load)
        self.post("net_friend", dict(code=code, remove=True), ok=done, fail=lambda e: (self.toast(e), done()))

    # -------------------------------------------------- the page
    def render(self, d, nf):
        self.clear()
        sh = self.state.get("shared") or {}
        self.add(W.h1("Friends"))
        if nf is not None:
            box = self.shared_box(nf)
        elif not sh.get("on"):
            box = banner('Want to see your friends\' ranks and games live, on one ladder you all share? Turn on the <b>shared ladder</b> in Settings.',
                           kind="violet", rich=True, buttons=[W.Button("Open settings", lambda: self.go("settings"))])
        else:
            box = None
        games = d.get("games") or []
        if sh.get("on"):
            if box is None:
                p = W.Panel()
                p.add(W.label("Finish joining the shared ladder to get your friend code.", muted=True))
                box = p
            self.add(box)
            cols = W.Columns((1, 1))
            p = W.Panel("Ranked games against a friend")
            p.add(W.label("Play a normal 1v1 custom game against a friend in StarCraft II (Battle.net, skins and all). StarCraft II saves "
                          "the replay for both of you. Each of your apps finds it and reports it, and once both have, the shared ladder "
                          "rates it for both players like any ranked game.", muted=True))
            p.add(W.label("You must be friends here (friend codes), and both of you need KuroLadder open at some point within two days "
                          "of the game. If you disagree about who won, the game is not counted.", muted=True, small=True))
            waiting = d.get("waiting") or []
            if waiting:
                p.add(W.h3("Waiting for your friend's app"))
                for w in waiting:
                    p.add(W.hbox(rich(f"vs {b(w.get('opp'))} on {esc(w.get('map'))}", small=True, wrap=False), None,
                                 W.label(W.ago(w.get("ts")), dim=True, small=True, wrap=False)))
            p.add(W.hbox(W.Button("Look for new replays now", self.scan_shared), None))
            if not d.get("folder_found"):
                p.add(W.label("Your StarCraft II replay folder was not found on this PC, so friend games can't be picked up here.",
                              small=True, color="loss"))
            cols.cols[0].addWidget(p)
            g = W.Panel("Friend games", pad=(8, 14, 8, 6))
            g.add(match_table(self, games) if games else W.empty("No friend games yet."))
            cols.cols[1].addWidget(g)
            self.add(cols.finish())
            self.finish()
            return

        if box is not None:
            self.add(box)
        self.add(W.sub("Play your friends in normal StarCraft II (a Battle.net custom game works, skins and all). StarCraft II saves the "
                       "replay by itself, and KuroLadder picks it up within a minute. Friend games are ranked: they move your ladder MMR "
                       "and league exactly like a ladder game."))
        if not d.get("folder_found"):
            self.add(banner("Your StarCraft II replay folder was not found, so friend games can't be picked up on this PC."))
        cols = W.Columns((1, 1))
        p = W.Panel(pad=(8, 14, 8, 6))
        mine = W.color_span("Unranked" if d.get("my_rating") is None else f"{d['my_rating']} MMR", W.league_color(d.get("my_league_key")), bold=True)
        hl = W.hbox(W.h2("Your friends"), None, rich(f'<span style="color:{C["mute"]};font-size:13px;">You: </span>{mine}', wrap=False),
                    margins=(12, 0, 12, 0))
        p.add(hl)
        fr = d.get("friends") or []
        if fr:
            t = Rows(["", "", "", "r", "r", "r", "r", "r"], stretch=1, head=["", "Name", "League", "Their MMR", "You vs them", "Win rate", "Last game", ""])
            for f in fr:
                setb = W.Button("set", lambda fid=f["id"]: self.set_mmr(fid), kind="ghost")
                setb.setFont(W.font(12, 700))
                mmr = W.hbox(rich(b(f.get("rating")), wrap=False), setb, spacing=6)
                t.add([W.emblem(f.get("league_key"), f.get("tier"), 30), rich(b(f.get("name")), wrap=False),
                       rich(W.color_span(f.get("league"), W.league_color(f.get("league_key"))), wrap=False), mmr,
                       f"{f.get('wins', 0)}–{f.get('losses', 0)}", (W.pct(f.get("wins", 0), f.get("losses", 0)), "mute"),
                       (W.ago(f["last_ts"]) if f.get("last_ts") else "no games yet", "dim"),
                       W.Button("Remove", lambda fid=f["id"]: self.remove(fid), kind="ghost")])
            p.add(t)
        else:
            p.add(W.empty("Add a friend to start. Past replays against them count too."))
        cols.cols[0].addWidget(p)

        q = W.Panel("Add a friend")
        self.fname = W.line_edit("Nightheart", max_len=24, width=260)
        q.add(W.field("Their StarCraft II name, exactly as it shows in game", self.fname))
        self.fmmr = W.line_edit("e.g. 2950", width=150)
        self.fmmr.setValidator(QIntValidator(0, 7500))
        q.add(W.field("Their KuroLadder MMR, if they have told you", self.fmmr))
        self.fleague = W.combo(LEAGUE_OPTS, "unsure", width=170)
        q.add(W.field("Otherwise, roughly what league are they?", self.fleague))
        self.fadd = W.Button("Add friend", self.add_friend, kind="red")
        q.add(W.hbox(self.fadd, W.Button("Look for new replays now", self.scan), None))
        sc = d.get("scan") or {}
        scan = (f"Last looked {W.ago(sc['ts'])}: {sc.get('replays', 0)} replays in your StarCraft II folder"
                + (f", {sc['left']} still to go through" if sc.get("left") else "") + ".") if sc.get("ts") else ""
        q.add(W.label((scan + " " if scan else " ") + "Only 1v1 games between you and one friend count, and only games played after you add "
                      "them are rated (older ones show as history).", muted=True, small=True))
        q.add(W.label("Your app can't see your friend's app yet, so \"Their MMR\" is the number you gave it, moved by your games together. "
                      "If it drifts from their real MMR (they post it in the Discord channel after every game), press \"set\" and type the "
                      "real one.", muted=True, small=True))
        cols.cols[1].addWidget(q)
        self.add(cols.finish())
        g = W.Panel("Friend games")
        g.add(match_table(self, games) if games else W.empty("No friend games found yet."))
        self.add(g)
        self.finish()

    # -------------------------------------------------- actions (private ladder)
    def add_friend(self):
        self.fadd.setEnabled(False)
        body = dict(name=self.fname.text(), league=self.fmmr.text() or self.fleague.currentData())
        self.post("friend_add", body, ok=lambda r: (self.toast("Added. Went through your old replays too."), self.load()),
                  fail=lambda e: (self.toast(e), self.load()))

    def scan(self):
        self.post("friend_scan", {}, ok=lambda r: self.load(), fail=lambda e: (self.toast(e), self.load()))

    def scan_shared(self):
        self.post("friend_scan", {}, ok=lambda r: (self.toast("Looked through your replays."), self.load()),
                  fail=lambda e: (self.toast(e), self.load()))

    def set_mmr(self, fid):
        v = ask_text(self, "Their current KuroLadder MMR:")
        try:
            n = float(v) if v else 0
        except ValueError:
            n = 0
        if n:
            self.post("friend_mmr", dict(id=int(fid), mmr=n), ok=lambda r: self.load())

    def remove(self, fid):
        if ask(self, "Remove this friend? Games already counted stay in your history."):
            self.post("friend_remove", dict(id=int(fid)), ok=lambda r: self.load())
