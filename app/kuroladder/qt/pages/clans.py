"""StarCraft II clans (the old web/clans.js): the clan ladder (route "clans") and one clan's roster ("clan/<id>").

The same pages serve the shared ladder (clans kept by the service) and the private one (kept on this PC)."""
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QWidget

from .. import widgets as W
from ..common import mem
from ..shell import Page
from ..theme import C
from . import page
from .social_kit import FeedItem, HScroll, Rows, a, ask, b, banner, esc, name_row, rich

NEWS = dict(founded="founded the clan", joined="joined", left="left", kicked="was kicked", declined="turned the invitation down",
            owner="took over as owner")


def tag_html(tag):
    return f'<b style="color:{C["dim"]}">&lt;{esc(tag)}&gt;</b>&nbsp;'


def badge_html(text, color=None, border=None):
    col = C.get(color, color) if color else C["mute"]
    bd = C.get(border, border) if border else (col if color else C["line2"])
    return f'<span style="color:{col}; border:1px solid {bd}; font-size:12px; font-weight:700;">&nbsp;{esc(text)}&nbsp;</span>'


class ClanBase(Page):
    """clanAct, clanSync and the clan form, shared by both pages."""

    def sync(self, m):
        """The menu's counter and my tag follow what the page just loaded."""
        st = self.win.state
        if not st or m is None:
            return
        c = m.get("clan")
        st["clan"] = dict(tag=c.get("tag") if c else "", name=c.get("name") if c else "", id=c.get("id") if c else None,
                          alerts=len(m.get("invites") or []) + len([p for p in (m.get("pending") or []) if p.get("kind") == "request"]))
        self.win.rail.draw()

    def clan_act(self, body, ok, redraw=None):
        def done(r):
            d = (r or {}).get("did") or {}
            self.toast(ok(d) if callable(ok) else ok)

            def after():
                if d.get("closed") and self.win.route.startswith("clan/"):
                    self.go("clans")
                    return
                (redraw or self.load)()
            self.win.refresh_state(then=after)
        self.post("sc2_clans", body, ok=done)

    def form(self, limits, c=None):
        cols = W.Columns((1, 1), spacing=14, breakpoint=500)
        self.cname = W.line_edit("Night Shift", (c or {}).get("name", ""), max_len=limits.get("name_max"))
        self.ctag = W.line_edit("NS", (c or {}).get("tag", ""), max_len=limits.get("tag_max"))
        cols.cols[0].addWidget(W.field("Name", self.cname))
        cols.cols[1].addWidget(W.field(f"Tag, {limits.get('tag_min')} to {limits.get('tag_max')} letters or numbers", self.ctag))
        self.cabout = W.line_edit("Day jobs, night queues.", (c or {}).get("about", ""), max_len=limits.get("about_max"))
        box = QWidget()
        col = W.vbox(cols, W.field("What the clan is about (optional)", self.cabout), spacing=0)
        box.setLayout(col)
        return box

    def form_values(self):
        return dict(name=self.cname.text(), tag=self.ctag.text().strip(), about=self.cabout.text())


@page("clans")
class ClansPage(ClanBase):
    def load(self):
        self.fetch("sc2_clans", None, ok=self.render)

    def render(self, v):
        y = self.win.area.verticalScrollBar().value()
        self.clear()
        M = mem(self.win, "clans", q="", form=False)
        m, L = v.get("mine") or {}, v.get("limits") or {}
        self.sync(m)
        shared = v.get("mode") == "shared"
        self.add(W.h1("Clans"))
        self.add(W.sub(f"A clan is a name, a tag and up to {L.get('max_members')} players, people and bots together. Its rating is the "
                       f"average MMR of its {L.get('top_n')} best members who have finished placements, and it takes {L.get('min_roster')} "
                       "of them to be on the clan ladder. A clan never changes anybody's MMR."))
        if not v.get("ok"):
            self.add(banner(v.get("why") or "Clans cannot be shown right now."))
        for i in m.get("invites") or []:
            size = i.get("size") or 0
            self.add(banner(f"<b>Invitation:</b> {tag_html(i.get('tag'))}{a(i.get('name'), 'clan/%d' % i.get('clan'))} wants you on the roster. "
                            f"{size} member{'' if size == 1 else 's'}" + (f", rated {W.fmt_num(i['rating'])}" if i.get("rating") else "") + ".",
                            kind="violet", rich=True,
                            buttons=[W.Button("Join", lambda c=i.get("clan"): self.clan_act(dict(what="accept", id=c), lambda d: "You joined " + (d.get("joined") or "the clan") + "."), kind="red"),
                                     W.Button("No thanks", lambda c=i.get("clan"): self.clan_act(dict(what="decline", id=c), "Invitation declined."), kind="ghost")]))
            self._link_banner()
        for i in m.get("requests") or []:
            self.add(banner(f"You asked to join {tag_html(i.get('tag'))}{a(i.get('name'), 'clan/%d' % i.get('clan'))} {esc(W.ago(i.get('ts')))}. "
                            + ("Its owner decides." if shared else "They answer within a few minutes."), kind="violet", rich=True,
                            buttons=[W.Button("Take it back", lambda c=i.get("clan"): self.clan_act(dict(what="cancel", id=c), "Request taken back."), kind="ghost")]))
            self._link_banner()
        for i in m.get("refused") or []:
            self.add(banner(f"{tag_html(i.get('tag'))}<b>{esc(i.get('name'))}</b> said no. You can ask again in a few days.", kind="", rich=True))
        waiting = len([p for p in (m.get("pending") or []) if p.get("kind") == "request"])
        mc = m.get("clan")
        if mc:
            p = W.Panel(kind="red", cut=True)
            p.add(W.label("Your clan", muted=True, small=True))
            p.add(rich(f'<span style="font-size:34px;">{tag_html(mc.get("tag"))}{esc(mc.get("name"))}</span>'))
            p.add(rich(esc(("You run it" if mc.get("role") == "owner" else "Member") + f" since {W.date_str(mc.get('since'))}.")
                       + (f' <b style="color:{C["violet2"]}">{waiting} waiting to join.</b>' if waiting else ""), muted=True))
            p.add(W.hbox(W.Button("Open the roster", lambda: self.go(f"clan/{mc['id']}"), kind="red"), W.Button("Leave", lambda: self.leave(mc), kind="ghost"), None))
        elif not v.get("can_act"):
            p = W.Panel("No clan")
            p.add(W.label(v.get("why") or "", muted=True))
        elif M["form"]:
            p = W.Panel("Start a clan")
            p.add(self.form(L))
            p.add(W.hbox(W.Button("Start it", self.create, kind="red"), W.Button("Not now", lambda: self._form(False), kind="ghost"),
                         W.label("Then invite people and bots from its roster page. Bots take a few minutes to answer, and they can say no.", muted=True, small=True), None))
        else:
            p = W.Panel("No clan")
            p.add(W.label("Start your own, or open a clan below and ask to join. " + ("Everyone on the shared ladder sees the same clans." if shared
                                                                                      else "On the private ladder the clans live on this PC."), muted=True))
            p.add(W.hbox(W.Button("Start a clan", lambda: self._form(True), kind="red"), None))
        self.add(p)

        clans = v.get("clans") or []
        rated = len([c for c in clans if c.get("rank")])
        q = W.line_edit("Search a clan, tag or owner", M["q"], width=250)
        q.editingFinished.connect(lambda: q.text().strip() != M["q"] and self._search(q.text().strip()))
        q.returnPressed.connect(lambda: self._search(q.text().strip()))
        self.q = q
        self.add(W.hbox(W.label(f"{len(clans)} clans, {rated} on the clan ladder.", muted=True, wrap=False), None, q))
        ql = M["q"].lower()
        rows = [c for c in clans if not ql or ql in str(c.get("name", "")).lower() or ql in str(c.get("tag", "")).lower()
                or ql in str(c.get("owner_name") or "").lower()]
        p = W.Panel(pad=(8, 6, 8, 6))
        if rows:
            t = W.Table([("Rank", ""), ("Clan", "", 1), ("Run by", ""), ("Members", "r"), ("Rating", "r")], row_h=58)
            for c in rows:
                bd = [("yours", "red")] if c.get("mine") else []
                if c.get("humans") and not c.get("mine"):
                    bd.append((f"{c['humans']} player{'' if c['humans'] == 1 else 's'}", None))
                name = name_row(tag_html(c.get("tag")) + b(c.get("name")), bd,
                                sub_html=f'<span style="color:{C["dim"]};font-size:13px;">{esc(c.get("about"))}</span>')
                owner = name_row(f'<b style="color:{C["red2"]}">you</b>' if c.get("owner_me") else esc(c.get("owner_name")),
                                 [("player", None)] if not c.get("bot_run") and not c.get("owner_me") else [])
                members = f'{esc(c.get("size"))}<span style="color:{C["dim"]}">/{esc(L.get("max_members"))}</span>'
                if c.get("rank"):
                    rating = b(W.fmt_num(c.get("rating")))
                elif c.get("rating") is not None:
                    rating = W.color_span(W.fmt_num(c.get("rating")), C["mute"])
                else:
                    rating = W.color_span("–", C["mute"])
                t.add([c.get("rank") or "–", name, owner, members, rating], on_click=lambda cid=c.get("id"): self.go(f"clan/{cid}"),
                      me=bool(c.get("mine")), rich={3, 4},
                      tip=None if c.get("rank") or c.get("rating") is None else f"Needs {L.get('min_roster', 3)} rated members for a place on the clan ladder")
            p.add(t)
        else:
            p.add(W.empty("No clan matches that search." if M["q"] else "No clans yet."))
        self.add(p)
        self.finish()
        self.win.area.verticalScrollBar().setValue(y)

    def _link_banner(self):
        """Clan names in a banner open the clan."""
        bn = self.lay.itemAt(self.lay.count() - 1).widget()
        bn.text.linkActivated.connect(self.go)

    def _form(self, on):
        mem(self.win, "clans")["form"] = on
        self.load()

    def _search(self, q):
        mem(self.win, "clans")["q"] = q
        self.load()

    def create(self):
        def ok(r):
            mem(self.win, "clans")["form"] = False
            self.toast("Clan started.")
            self.win.refresh_state(then=lambda: self.go(f"clan/{r['did']['clan']}"))
        self.post("sc2_clans", dict(what="create", **self.form_values()), ok=ok)

    def leave(self, mc):
        extra = " The member who has been there longest takes over; if you are the last one, the clan closes." if mc.get("role") == "owner" else ""
        if ask(self, f"Leave {mc.get('name')}?{extra}"):
            self.clan_act(dict(what="leave"), lambda d: "You left and the clan closed." if d.get("closed") else "You left the clan.")


@page("clan")
class ClanPage(ClanBase):
    def load(self):
        try:
            cid = int(self.arg or 0)
        except ValueError:
            cid = 0
        self.fetch("sc2_clan", dict(id=cid), ok=self.render)

    def render(self, v):
        y = self.win.area.verticalScrollBar().value()
        self.clear()
        E = mem(self.win, "clan", edit=False)
        c, m, L = v.get("clan") or {}, v.get("mine") or {}, v.get("limits") or {}
        self.c = c
        self.sync(m)
        shared = v.get("mode") == "shared"
        mc = m.get("clan")
        own = bool(c.get("mine") and mc and mc.get("role") == "owner")
        self.own = own
        cid = c.get("id")
        invited = next((i for i in m.get("invites") or [] if i.get("clan") == cid), None)
        asked = next((i for i in m.get("requests") or [] if i.get("clan") == cid), None)
        refused = next((i for i in m.get("refused") or [] if i.get("clan") == cid), None)

        self.add(rich(a("Clans", "clans", color="violet2"), self, small=True))
        title = rich(f'<span style="font-family:\'{W.theme.DISPLAY}\'; font-size:34px;">{tag_html(c.get("tag"))}{esc(c.get("name"))}</span>', wrap=False)
        self.add(W.hbox(title, W.badge("yours", "red") if c.get("mine") else None, None, spacing=10))
        self.add(W.sub(c.get("about") or "No description."))
        created = datetime.fromtimestamp(c["created"]).strftime("%b %-d, %Y") if c.get("created") else "–"
        rk = "rating" + ("" if c.get("rank") or c.get("rating") is None else f" (needs {L.get('min_roster')} rated)")
        self.add(W.tiles([(f"#{c['rank']}" if c.get("rank") else "–", "clan ladder"),
                          ("–" if c.get("rating") is None else W.fmt_num(c.get("rating")), rk),
                          (f"{c.get('size')}/{L.get('max_members')}", "members"), (created, "founded")]))

        again = self.load
        acts = []
        if c.get("mine"):
            if own:
                acts += [W.Button("Close" if E["edit"] else "Rename or edit", self.toggle_edit), W.Button("Disband", self.disband, kind="ghost")]
            acts.append(W.Button("Leave", self.leave, kind="ghost"))
        elif not v.get("can_act"):
            pass
        elif invited:
            acts += [W.Button("Accept the invitation", lambda: self.clan_act(dict(what="accept", id=cid), f"You joined {c.get('name')}.", again), kind="red"),
                     W.Button("No thanks", lambda: self.clan_act(dict(what="decline", id=cid), "Invitation declined.", again), kind="ghost")]
        elif asked:
            acts += [W.label(f"You asked to join {W.ago(asked.get('ts'))}.", muted=True, wrap=False),
                     W.Button("Take it back", lambda: self.clan_act(dict(what="cancel", id=cid), "Request taken back.", again), kind="ghost")]
        elif refused:
            acts.append(W.label("They said no. You can ask again in a few days.", muted=True, wrap=False))
        elif mc:
            acts.append(W.label(f"Leave {mc.get('name')} first if you want to join this one.", muted=True, small=True, wrap=False))
        elif (c.get("size") or 0) >= (L.get("max_members") or 30):
            acts.append(W.label("The roster is full.", muted=True, wrap=False))
        else:
            acts += [W.Button("Ask to join", lambda: self.clan_act(dict(what="join", id=cid), lambda d: "Asked. They answer within a few minutes."
                                                                   if d.get("bot_run") else "Asked. The owner decides.", again), kind="red"),
                     W.label("A bot runs this clan and answers within a few minutes. It can say no." if c.get("bot_run") else "Its owner decides.",
                             muted=True, small=True, wrap=False)]
        if acts:
            self.add(W.hbox(*acts, None))

        if own:
            p = W.Panel("Invite a player")
            self.cinv = W.line_edit("Exact name on the ladder", max_len=24, width=260)
            self.cinv.returnPressed.connect(self.invite)
            p.add(W.hbox(self.cinv, W.Button("Invite", self.invite, kind="red"),
                         W.label("Or use the Invite button on anyone's profile. " + ("People answer from their own Clans page; bots" if shared else "Bots")
                                 + " take a few minutes, and can say no.", muted=True, small=True), None))
            pend = m.get("pending") or []
            if pend:
                t = Rows(["", "", "r"], stretch=1)
                for pp in pend:
                    who = a(pp.get("name"), f"profile/{pp['id']}") if pp.get("id") else b(pp.get("name"))
                    k = pp.get("kind")
                    what = "asked to join" if k == "request" else "invited, no answer yet" if k == "invite" else "said no"
                    btns = []
                    if k == "request":
                        btns = [W.Button("Let in", lambda w=pp.get("id"): self.clan_act(dict(what="approve", who=int(w)), lambda r: (r.get("joined") or "They") + " joined.", again), kind="red"),
                                W.Button("No", lambda w=pp.get("id"): self.clan_act(dict(what="reject", who=int(w)), "Turned down.", again), kind="ghost")]
                    elif k == "invite":
                        btns = [W.Button("Take it back", lambda w=pp.get("id"): self.clan_act(dict(what="cancel", who=int(w)), "Invitation taken back.", again), kind="ghost")]
                    t.add([name_row(who, [("player", None)] if pp.get("human") else [], self), rich(f'<span style="color:{C["mute"]}">{what}</span> <span style="color:{C["dim"]};font-size:13px;">{esc(W.ago(pp.get("ts")))}</span>', wrap=False),
                           W.hbox(*btns, spacing=6) if btns else ""])
                p.add(t)
            if E["edit"]:
                h = W.h2("Rename or edit")
                h.setContentsMargins(0, 12, 0, 0)
                p.add(h)
                p.add(self.form(L, c))
                p.add(W.hbox(W.Button("Save", self.save, kind="red"), None))
            self.add(p)

        p = W.Panel(pad=(8, 14, 8, 6))
        p.add(W.hbox(W.h2("Roster", f"best first; the top {L.get('top_n')} rated members make the rating"), None, margins=(12, 0, 12, 0)))
        head = ["", "Player", "Server", "Race", "League", "MMR", "This act", "Joined"] + ([""] if own else [])
        t = Rows(["r", "", "", "", "", "r", "r", "r", "r"], stretch=1, head=head, hspace=12)
        for i, pl in enumerate(v.get("members") or []):
            dot = W.dot("on" if pl.get("online") else "")
            dot.setToolTip("Online" if pl.get("online") else "Offline")
            name = a(pl.get("name"), f"profile/{pl.get('id')}", color="red2" if pl.get("me") else None)
            bd = [("you", "red")] if pl.get("me") else [("player", None)] if pl.get("human") else []
            if pl.get("role") == "owner":
                bd.append(("owner", "violet2"))
            pw = QWidget()
            pr = QHBoxLayout(pw)
            pr.setContentsMargins(0, 0, 0, 0)
            pr.setSpacing(7)
            pr.addWidget(dot)
            pr.addWidget(name_row(name, bd, self))
            if pl.get("mmr") is None:
                mmr = W.label("–", muted=True)
            elif pl.get("counts"):
                mmr = rich(b(W.fmt_num(pl["mmr"])), wrap=False)
                mmr.setToolTip("Counts for the clan's rating")
            else:
                mmr = W.label(W.fmt_num(pl["mmr"]), muted=True, wrap=False)
                mmr.setToolTip(f"Not one of the best {L.get('top_n')}")
            cells = [(str(i + 1), "dim"), pw, W.region_tag(pl.get("region")), W.race_chip(pl.get("race")),
                     (pl.get("league"), None if pl.get("ranked") else "mute"), mmr, f"{pl.get('wins', 0)}–{pl.get('losses', 0)}",
                     (W.date_str(pl["joined"]) if pl.get("joined") else "", "dim")]
            if own:
                if pl.get("me"):
                    cells.append("")
                else:
                    cells.append(W.hbox(W.Button("Kick", lambda w=pl.get("id"), n=pl.get("name"): self.kick(w, n), kind="ghost"),
                                        W.Button("Make owner", lambda w=pl.get("id"), n=pl.get("name"): self.give(w, n), kind="ghost"), spacing=6))
            t.add(cells, me=bool(pl.get("me")))
        p.add(HScroll(t))
        self.add(p)

        p = W.Panel("Lately")
        ev = v.get("events") or []
        if ev:
            for k, e in enumerate(ev):
                if e.get("id") == 0:
                    who = f'<b style="color:{C["red2"]}">{esc(e.get("name"))}</b>'
                elif e.get("id"):
                    who = a(e.get("name"), f"profile/{e['id']}")
                else:
                    who = b(e.get("name"))
                txt = f"The clan is now <b>{esc(e.get('name'))}</b>" if e.get("kind") == "renamed" else f"{who} {esc(NEWS.get(e.get('kind'), e.get('kind')))}"
                p.add(FeedItem(txt, W.ago(e.get("ts")), self, last=k == len(ev) - 1))
        else:
            p.add(W.label("Nothing has happened here for a while.", muted=True))
        self.add(p)
        self.finish()
        self.win.area.verticalScrollBar().setValue(y)

    # -------------------------------------------------- owner and member actions
    def toggle_edit(self):
        E = mem(self.win, "clan")
        E["edit"] = not E["edit"]
        self.load()

    def save(self):
        mem(self.win, "clan")["edit"] = False
        self.clan_act(dict(what="edit", **self.form_values()), "Saved.", self.load)

    def invite(self):
        n = self.cinv.text().strip()
        if n:
            self.clan_act(dict(what="invite", name=n), lambda d: (d.get("joined") + " had asked already and is in.") if d.get("joined")
                          else f"{d.get('invited')} is invited." + (" The answer takes a few minutes." if d.get("bot") else ""), self.load)

    def leave(self):
        extra = " The member who has been there longest takes over; if you are the last one, the clan closes." if self.own else ""
        if ask(self, f"Leave {self.c.get('name')}?{extra}"):
            self.clan_act(dict(what="leave"), lambda d: "You left and the clan closed." if d.get("closed") else "You left the clan.",
                          lambda: self.go("clans"))

    def disband(self):
        if ask(self, f"Disband {self.c.get('name')}? Everyone is removed and the clan is gone for good."):
            self.clan_act(dict(what="disband"), "The clan is disbanded.", lambda: self.go("clans"))

    def kick(self, who, name):
        if ask(self, f"Kick {name} from {self.c.get('name')}?"):
            self.clan_act(dict(what="kick", who=int(who)), f"{name} is out.", self.load)

    def give(self, who, name):
        if ask(self, f"Hand {self.c.get('name')} to {name}? You stay as a member."):
            self.clan_act(dict(what="transfer", who=int(who)), f"{name} runs the clan now.", self.load)
