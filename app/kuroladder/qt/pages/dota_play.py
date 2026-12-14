"""Dota 2 Play: set-up, your medal and record, your last games, role queue, Find match (solo or with your party),
the found lineup, Start Dota, the lobby checklist and live game state while it runs, gg/ff, and the result.
Old app: pageDota, dotaSide, dotaChecklist."""
from PySide6.QtCore import Qt

from ... import brand
from .. import dota_common as D
from .. import widgets as W
from ..shell import Page
from ..theme import C
from . import page


def side_panel(rows, title, mine=None):
    """dotaSide: one team of the found lineup (name, party or bot, habit, medal, role, hero)."""
    p = W.Panel(title)
    t = D.BareTable([("Player", "", 1), ("Medal", ""), ("Role", ""), ("Hero", "")], row_h=54)
    for b in rows:
        cell = W.wrap(W.vbox(D.row_widget(W.label(b.get("name"), bold=True, wrap=False),
                                          W.badge("party", "violet") if b.get("party") else W.label("bot", dim=True, small=True, wrap=False), None),
                             W.label(b.get("habit") or "", muted=True, small=True, wrap=False), spacing=1))
        t.add([cell, D.medal_chip(b.get("medal_key"), b.get("medal") or ""), W.label(b.get("role_name") or "", small=True, wrap=False),
               b.get("hero_name") or ""], bold={3})
    if mine:
        t.add(["You", "", W.label(mine, small=True, wrap=False), W.label("your pick", muted=True, small=True, wrap=False)], bold={0})
    p.add(t)
    return p


def checklist(c):
    """dotaChecklist: how to make the lobby in Dota, plus the gg rule."""
    p = W.Panel("Make the lobby in Dota", kind="red", cut=True)
    steps = [
        "<b>Play Dota</b> (bottom right), then <b>Custom Lobbies</b>, then <b>+ Create</b>.",
        "Game name: anything. Game mode: <b>All Pick</b>. <b>Server Location: Local Host</b> (this one matters most).",
        "Set a password, and leave <b>Enable Cheats off</b>.",
        "Open <b>Advanced lobby settings</b> and tick <b>Fill empty slots with bots</b>.",
        f"Radiant and Dire difficulty: <b>{W.esc(c.get('difficulty'))}</b>. Radiant bots and Dire bots: <b>Local Dev Script</b>.",
        "<b>Create lobby</b>, take a slot on <b>The Radiant</b>, press <b>Start game</b>, and pick your hero.",
    ]
    for i, s in enumerate(steps):
        p.add(D.rich_label(f"{i + 1}.&nbsp;&nbsp;{s}", small=True))
    p.add(D.rich_label("Want out of a lost game? Type <b>gg</b> (or <b>ff</b>) in chat: your team concedes, it counts as a loss, and you "
                       "can leave right away. Only you can call it; the bots never give up.", small=True, muted=True))
    p.add(W.label("The app finds the game by itself. If the bots don't have the names above, the lobby settings are wrong and the game "
                  "won't count.", muted=True, small=True))
    return p


def found_title(c):
    if c.get("cup"):
        return f"Cup {str(c['cup'].get('round_name', '')).lower()} against {c['cup'].get('opp', '')}"
    if c.get("tmatch"):
        tm = c["tmatch"]
        return (f"{tm['league']}: " if tm.get("league") else "Team Ranked: ") + f"{tm.get('team', '')} against {tm.get('opp_name', '')}"
    return "Match found" + (" (placement)" if c.get("placement") else "")


@page("dota")
class DotaPlayPage(Page):
    def load(self, quiet=False):
        if not quiet:
            self.busy()
        self.fetch("dota", None, ok=lambda v: self.render(v, quiet))

    def refresh(self):
        self.load(quiet=True)

    # -------------------------------------------------- the page
    def render(self, v, quiet=False):
        y = self.win.area.verticalScrollBar().value()
        self.clear()
        self.v = v
        p, c, ds = v.get("profile") or {}, v.get("current"), v.get("dota") or {}
        self._poll(False)
        if not ds.get("found"):
            pn = W.Panel("Dota 2 isn't installed")
            pn.add(W.label("Install Dota 2 through Steam (it's free), launch it once, then come back here.", muted=True))
            self.add(pn)
            return self.finish()
        if str(ds.get("reader") or "").startswith("missing"):
            pn = W.Panel("The replay reader didn't load")
            pn.add(W.label(f"Results can't be read without it, so Dota games are off for now. Details: {ds.get('reader')}", muted=True))
            self.add(pn)
            return self.finish()
        if not p.get("onboarded"):
            return self.onboarding(v)

        cols = W.Columns()
        card = W.Panel(kind="red", cut=True, spacing=6)
        card.add(W.label(f"Dota 2 · {p.get('name', '')}", muted=True, small=True))
        card.add(D.rank_head(p))
        sk = p.get("streak") or 0
        card.add(W.tiles([(f"{p.get('wins', 0)}–{p.get('losses', 0)}", "record"), (W.pct(p.get("wins", 0), p.get("losses", 0)), "win rate"),
                          (D.streak_cell(sk)[0], "streak", C["win"] if sk > 0 else C["loss"] if sk < 0 else None),
                          (str(p.get("peak") or "–"), "peak")], min_w=110))
        cols.cols[0].addWidget(card)
        last = W.Panel("Your last games")
        recent = v.get("recent") or []
        if recent:
            t = D.BareTable([("Result", ""), ("Hero", ""), ("Role", ""), ("MMR", ""), ("When", "")])
            for m in recent:
                o = m.get("outcome")
                d = "" if o == "void" else "placement" if m.get("placement") else W.signed(m.get("delta"))
                t.add([(D.outcome_word(o), D.outcome_color(o)), m.get("hero_name") or "?", (m.get("role_name") or "", "mute"),
                       (d, "win" if (m.get("delta") or 0) >= 0 else "loss"),
                       (f"{W.fmt_dur(m.get('duration') or 0)}, {W.ago(m.get('ts'))}", "mute")],
                      on_click=lambda mid=m.get("id"): self.go(f"dmatch/{mid}"), bold={0}, small={2, 4})
            last.add(t)
        else:
            last.add(W.empty("No Dota games yet."))
        cols.cols[1].addWidget(last)
        cols.finish()
        self.add(cols)

        if not c:
            self.queue_panel(v, p)
        elif c.get("phase") == "found":
            self.found_panel(c)
        elif c.get("phase") in ("launching", "playing"):
            self.live_panel(c)
            self._poll(True)
        elif c.get("phase") in ("done", "void"):
            self.result_banner(c)
        self.finish()
        if quiet:
            self.win.area.verticalScrollBar().setValue(y)

    def onboarding(self, v):
        box = W.Panel("Set up your Dota 2 ladder", kind="red", cut=True)
        box.setMaximumWidth(620)
        box.add(W.label("A separate ladder from StarCraft II: medals from Herald to Immortal, 5 placement games, and named bot teammates "
                        "and opponents. Everything stays on this PC.", muted=True))
        self.name = W.line_edit("", (self.state.get("player") or {}).get("name") or "", max_len=24)
        box.add(W.field("Name", self.name))
        self.start = W.Seg([(k, t) for k, t in v.get("start_options") or []], None, self._onboard)
        box.add(W.field("How much Dota have you played?", W.wrap(W.hbox(self.start, None))))
        self.add(box)
        self.finish()

    def _onboard(self, k):
        self.post("dota_onboard", dict(name=self.name.text(), start=k), ok=lambda _: self.refresh())

    def queue_panel(self, v, p):
        pn = (v.get("social") or {}).get("party_names") or []
        box = W.Panel()
        roles = [(int(k), f"{k}. {n}") for k, n in sorted((v.get("roles") or {}).items(), key=lambda kv: int(kv[0]))]
        self.roles = W.Seg(roles, p.get("role"), lambda r: self.post("dota_role", dict(role=r), ok=lambda _: self.refresh()))
        box.add(W.hbox(W.label("Your role", muted=True, small=True, wrap=False), self.roles, None, spacing=8))
        box.body.addSpacing(8)
        self.find = W.Button("Find match with your party" if pn else "Find match", lambda: self.act("dota_find"), kind="big")
        if pn:
            line = f"Your party is on your team: <b>{W.esc(', '.join(pn))}</b>."
            if len(pn) < 4:
                n = 4 - len(pn)
                line += f" The other {n} {'seat is a ladder player' if len(pn) == 3 else 'seats are ladder players'}."
        else:
            line = "You get 4 named bot teammates and play 5 named bots."
        line += "<br>" + ("Ranked: your medal moves with every game." if p.get("ranked") else "Placement game.")
        box.add(W.hbox(self.find, (D.rich_label(line, small=True, muted=True), 1), spacing=18))
        if pn:
            party = (f"Party of {len(pn) + 1}. {D.link('Change your party', 'dfriends')} or {D.link('open party chat', 'dchat/party')}.")
        else:
            party = f"Playing solo. {D.link('Invite friends to a party', 'dfriends')} to have them on your team."
        self.party = D.link_label(party, self.go, small=True, muted=True)
        box.add(self.party)
        self.add(box)

    def found_panel(self, c):
        box = W.Panel()
        box.add(W.hbox(W.h2(found_title(c)), None, W.label(f"Opponents around {c.get('avg_enemy', '')}", muted=True, small=True, wrap=False)))
        self.start_btn = W.Button("Start Dota and load the bots", lambda: self.act("dota_launch"), kind="big")
        self.cancel = W.Button("Cancel", lambda: self.act("dota_cancel"), kind="ghost")
        box.add(W.hbox(self.start_btn, self.cancel, None, align=Qt.AlignVCenter))
        box.add(W.label(f"This puts {brand.NAME}'s bot script and this lineup into your Dota folder, then opens Dota. Steam may ask once "
                        "whether to allow the launch options: click OK.", muted=True, small=True))
        self.add(box)
        self.sides(c)

    def live_panel(self, c):
        lv = c.get("live") or {}
        me = lv.get("me") or {}
        if c.get("phase") == "playing":
            st = W.color_span("Game found.", C["win"], bold=True)
            if lv.get("clock") is not None:
                st += " " + W.esc("Game clock " + W.fmt_dur(max(0, lv["clock"])) + ".")
            if me.get("kills") is not None:
                st += " " + W.esc(f"You: {me.get('kills')}/{me.get('deaths')}/{me.get('assists')}, {me.get('last_hits')} last hits.")
        else:
            st = W.esc("Waiting for your game to start. " + ("Dota is talking to the app." if lv.get("seen") else
                       "Dota isn't sending live stats yet: if Dota was already open, close it and press Start again."))
        self.cancel = W.Button("Game running" if c.get("phase") == "playing" else "Cancel", lambda: self.act("dota_cancel"), kind="ghost")
        self.status = D.banner(st, kind="violet", buttons=[self.cancel], rich=True)
        self.add(self.status)
        self.add(checklist(c))
        self.sides(c)

    def result_banner(self, c):
        void = c.get("phase") == "void"
        text = ("That game didn't count: " + str(c.get("reason") or "")) if void else "Game over. Your score screen is ready."
        btns = []
        if c.get("result_id"):
            self.score = W.Button("Score screen", lambda: self.go(f"dmatch/{c['result_id']}"), kind="red")
            btns.append(self.score)
        self.ok_btn = W.Button("OK", lambda: self.act("dota_dismiss"))
        btns.append(self.ok_btn)
        self.add(D.banner(text, kind="" if void else "violet", buttons=btns))

    def sides(self, c):
        # the old g2: side by side when there is room for both lineups (names, habits, medals, heroes), else stacked
        cols = W.Columns((1, 1), breakpoint=1180)
        cols.cols[0].addWidget(side_panel(c.get("team") or [], "Your team (Radiant)", c.get("my_role_name")))
        cols.cols[1].addWidget(side_panel(c.get("enemy") or [], "Opponents (Dire)"))
        cols.finish()
        self.add(cols)

    # -------------------------------------------------- actions
    def act(self, name):
        self.post(name, {}, ok=lambda _: self.refresh())

    def _poll(self, on):
        """While Dota starts and the game runs, the page reads the game state every 3 seconds."""
        t = getattr(self, "_t", None)
        if on and t is None:
            self._t = self.every(3000, self.refresh)
        elif not on and t is not None:
            t.stop()
            self.timers.remove(t)
            self._t = None
